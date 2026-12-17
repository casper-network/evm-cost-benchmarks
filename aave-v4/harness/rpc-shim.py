#!/usr/bin/env python3
"""JSON-RPC shim in front of a Casper EVM sidecar (spike-only; prototypes the Casper-side fixes).

1. eth_call / eth_estimateGas without `gas` default to 30M in the sidecar, above the EVM lane's
   16,777,216 cap -> "couldn't associate a transaction lane". Inject the lane cap.
2. eth_estimateGas rejects the optional block parameter. Drop it.
3. Shadow headers: Casper reports the Casper (blake2b) block hash as the eth block hash, so
   keccak(rlp(header)) != hash and Ethereum tooling (op-deployer fork check, op-node, proof
   programs) breaks. The shim rewrites every block's `hash` to keccak(rlp(header)) with
   `parentHash` chained to the parent's shadow hash, rewrites `blockHash` in receipts/logs/txs,
   and maps shadow hashes in requests back to real ones. Blocks at or below ANCHOR keep their
   real parentHash (chain starts there).
4. Optional --deployer-fees: op-deployer's gas estimator pads base fee by 50% and forces a
   >= 1 gwei tip, but Casper rejects any non-zero effective tip. Report baseFeePerGas 1665 gwei
   and a 1 gwei suggested tip so it lands on tip 5 gwei + 2 * 2497.5 gwei = exactly 5000 gwei
   fee cap (effective tip 0). Only for the deploy step: it skews the L1 fee op-node would see.
Usage: rpc-shim.py <listen_port> <upstream_url> [anchor_height] [--deployer-fees]
"""
import json, sys, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from Crypto.Hash import keccak

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
DEPLOYER_FEES = "--deployer-fees" in sys.argv
PORT, UPSTREAM = int(ARGS[0]), ARGS[1]
ANCHOR = int(ARGS[2]) if len(ARGS) > 2 else 0
LANE_GAS_CAP = 16_777_216
lock = threading.Lock()
fake_by_num, real2fake, fake2real = {}, {}, {}


def upstream(body):
    data = json.dumps(body).encode()
    r = urllib.request.urlopen(urllib.request.Request(UPSTREAM, data=data, headers={"content-type": "application/json"}), timeout=60)
    return json.loads(r.read())


# --- RLP / header hash (matches go-ethereum types.Header.Hash; verified against op-deployer) ---
def _len(l, off):
    if l < 56:
        return bytes([off + l])
    b = l.to_bytes((l.bit_length() + 7) // 8, "big")
    return bytes([off + 55 + len(b)]) + b


def _b(x):
    return x if len(x) == 1 and x[0] < 0x80 else _len(len(x), 0x80) + x


def _h(x):
    return _b(bytes.fromhex(x[2:]))


def _i(x):
    v = int(x, 16)
    return _b(v.to_bytes((v.bit_length() + 7) // 8, "big") if v else b"")


OPT = [("baseFeePerGas", _i), ("withdrawalsRoot", _h), ("blobGasUsed", _i), ("excessBlobGas", _i),
       ("parentBeaconBlockRoot", _h), ("requestsHash", _h)]


def header_hash(b):
    f = [_h(b["parentHash"]), _h(b["sha3Uncles"]), _h(b["miner"]), _h(b["stateRoot"]), _h(b["transactionsRoot"]),
         _h(b["receiptsRoot"]), _h(b["logsBloom"]), _i(b["difficulty"]), _i(b["number"]), _i(b["gasLimit"]),
         _i(b["gasUsed"]), _i(b["timestamp"]), _h(b["extraData"]), _h(b.get("mixHash") or "0x" + "00" * 32),
         _h(b.get("nonce") or "0x" + "00" * 8)]
    last = max([i for i, (n, _) in enumerate(OPT) if b.get(n) is not None], default=-1)
    for n, enc in OPT[: last + 1]:
        f.append(b"\x80" if b.get(n) is None else enc(b[n]))
    p = b"".join(f)
    k = keccak.new(digest_bits=256)
    k.update(_len(len(p), 0xC0) + p)
    return "0x" + k.digest().hex()


def shadow(block):
    """Rewrite a block object's parentHash/hash in place to the shadow chain."""
    n = int(block["number"], 16)
    if DEPLOYER_FEES and block.get("baseFeePerGas"):
        block["baseFeePerGas"] = hex(1_665_000_000_000)  # before hashing, so header.Hash() still matches
    if n > ANCHOR:
        block["parentHash"] = fake_hash(n - 1)
    real = block["hash"]
    fake = header_hash(block)
    with lock:
        fake_by_num[n], real2fake[real], fake2real[fake] = fake, fake, real
    block["hash"] = fake
    for tx in block.get("transactions") or []:
        if isinstance(tx, dict) and tx.get("blockHash"):
            tx["blockHash"] = fake
    return block


def fake_hash(n):
    with lock:
        if n in fake_by_num:
            return fake_by_num[n]
    with compute_lock:  # one chain walker at a time; concurrent callers reuse its cache
        with lock:
            if n in fake_by_num:
                return fake_by_num[n]
        todo = []
        m = n
        while True:
            with lock:
                if m in fake_by_num or m < ANCHOR:
                    break
            todo.append(m)
            if m == ANCHOR:
                break
            m -= 1
        for k in reversed(todo):
            b = upstream({"jsonrpc": "2.0", "id": 1, "method": "eth_getBlockByNumber", "params": [hex(k), False]})["result"]
            shadow(b)
        if len(todo) > 1 or n % 25 == 0:
            persist()
    with lock:
        return fake_by_num[n]


CACHE = f"{__import__('os').path.dirname(__import__('os').path.abspath(__file__))}/.shim-cache-{PORT}-{ANCHOR}-{int(DEPLOYER_FEES)}.json"
compute_lock = threading.RLock()


def persist():
    with lock:
        data = {"fake_by_num": fake_by_num, "fake2real": fake2real}
    tmp = CACHE + ".tmp"
    json.dump(data, open(tmp, "w"))
    __import__("os").replace(tmp, CACHE)


def load():
    try:
        d = json.load(open(CACHE))
    except (OSError, ValueError):
        return
    for k, v in d["fake_by_num"].items():
        fake_by_num[int(k)] = v
    for f, r in d["fake2real"].items():
        fake2real[f], real2fake[r] = r, f


def unmap(x):
    if isinstance(x, str):
        return fake2real.get(x.lower(), fake2real.get(x, x))
    if isinstance(x, list):
        return [unmap(v) for v in x]
    if isinstance(x, dict):
        return {k: unmap(v) for k, v in x.items()}
    return x


def remap(x):
    """Rewrite blockHash fields (receipts, logs, txs) to shadow hashes."""
    if isinstance(x, list):
        return [remap(v) for v in x]
    if isinstance(x, dict):
        if "stateRoot" in x and "parentHash" in x and "number" in x and "hash" in x:
            return shadow(x)
        y = {k: remap(v) for k, v in x.items()}
        if isinstance(y.get("blockHash"), str) and isinstance(y.get("blockNumber"), str):
            y["blockHash"] = fake_hash(int(y["blockNumber"], 16))
        return y
    return x


def fix(req):
    if not isinstance(req, dict):
        return req
    m, p = req.get("method"), req.get("params")
    if isinstance(p, list):
        p = unmap(p)
    if m in ("eth_call", "eth_estimateGas") and isinstance(p, list) and p and isinstance(p[0], dict):
        call = dict(p[0])
        g = call.get("gas")
        if g is None or int(g, 16) > LANE_GAS_CAP:
            call["gas"] = hex(LANE_GAS_CAP)
        p = [call] + p[1:]
        if m == "eth_estimateGas":
            p = p[:1]
    return {**req, "params": p} if p is not None else req


def handle(req):
    if isinstance(req, dict) and req.get("method") == "eth_blobBaseFee":
        # Casper has no blobs; sidecar lacks the method and txmgr's estimator calls it unconditionally.
        return {"jsonrpc": "2.0", "id": req.get("id"), "result": "0x1"}
    if DEPLOYER_FEES and isinstance(req, dict) and req.get("method") == "eth_maxPriorityFeePerGas":
        return {"jsonrpc": "2.0", "id": req.get("id"), "result": hex(1_000_000_000)}
    resp = upstream(fix(req))
    if isinstance(resp, dict) and resp.get("result") is not None:
        resp["result"] = remap(resp["result"])
        r = resp["result"]
        if isinstance(req, dict) and req.get("method") == "eth_estimateGas" and isinstance(r, str):
            # sidecar returns raw gasUsed of one speculative run (no binary search), which is too low
            # for CREATE2 factories and nested calls (63/64 rule). Pad it.
            resp["result"] = hex(min(int(int(r, 16) * 1.3) + 50_000, LANE_GAS_CAP))
    return resp


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"null")
        try:
            out = [handle(r) for r in body] if isinstance(body, list) else handle(body)
            code = 200
        except urllib.error.HTTPError as e:
            out, code = json.loads(e.read() or b"{}"), e.code
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


load()


def prewarm():
    head = int(upstream({"jsonrpc": "2.0", "id": 1, "method": "eth_blockNumber", "params": []})["result"], 16)
    fake_hash(head)


threading.Thread(target=prewarm, daemon=True).start()
ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
