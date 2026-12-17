#!/usr/bin/env python3
"""Census v2: every Ethereum mainnet transaction that emitted an event from an Aave V4 system contract,
up to block 26,461,500 (the end of Algorand's replay), with its exact receipt gas and price.

1. eth_getLogs over all system addresses in 10,000-block chunks (MEV Blocker free RPC) -> tx hashes + timestamps.
2. eth_getTransactionReceipt for each tx, spread over four free RPCs -> status, gasUsed, effectiveGasPrice, from, to.
Everything is cached under data/ so a crash resumes. Transactions that reverted emit no events, so they are not in
this census; census-summary.json says so and Blockscout counters are used separately to size that gap.
"""
import json, os, sys, time, threading, queue, requests
from concurrent.futures import ThreadPoolExecutor

START, END, STEP = 24_000_000, 26_461_500, 10_000
B = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); D = os.path.join(B, "data")  # repo layout: harness/ next to data/
LOG_RPC = "https://rpc.mevblocker.io"
RCPT_RPCS = ["https://ethereum-rpc.publicnode.com", "https://gateway.tenderly.co/public/mainnet"]
tls = threading.local()


def post(url, method, params, tries=10):
    s = getattr(tls, "s", None) or requests.Session(); tls.s = s
    err = None
    urls = [url] + [u for u in RCPT_RPCS if u != url] if method == "eth_getTransactionReceipt" else [url]
    for i in range(tries):
        u = urls[i % len(urls)]  # receipts: rotate providers on failure (some return null under load)
        try:
            j = s.post(u, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=90).json()
            if "result" in j and j["result"] is not None:
                return j["result"]
            err = j.get("error") or "null result"
        except Exception as e:
            err = repr(e)
        time.sleep(min(2 ** (i // len(urls)), 60))
    raise RuntimeError(f"{url} {method} {params[:1]}: {err}")


def scan_logs(addrs):
    path = os.path.join(D, "logs.jsonl")
    done = set()
    if os.path.exists(path):
        for line in open(path):
            done.add(json.loads(line)["from"])
    with open(path, "a") as f:
        for a in range(START, END + 1, STEP):
            if a in done:
                continue
            b = min(a + STEP - 1, END)
            res = post(LOG_RPC, "eth_getLogs", [{"address": addrs, "fromBlock": hex(a), "toBlock": hex(b)}])
            rows = [dict(tx=l["transactionHash"], block=int(l["blockNumber"], 16), ts=int(l["blockTimestamp"], 16),
                         addr=l["address"].lower(), topic0=(l["topics"] or [""])[0]) for l in res if not l.get("removed")]
            f.write(json.dumps({"from": a, "to": b, "logs": rows}) + "\n"); f.flush()
            if rows:
                print(f"logs {a}-{b}: {len(rows)}", flush=True)


def fetch_receipts(txs):
    path = os.path.join(D, "receipts.jsonl")
    have = set()
    if os.path.exists(path):
        for line in open(path):
            have.add(json.loads(line)["hash"])
    todo = [h for h in txs if h not in have]
    print(f"receipts: {len(have)} cached, {len(todo)} to fetch", flush=True)
    lock = threading.Lock(); f = open(path, "a"); n = [0]

    def one(i_h):
        i, h = i_h
        try:
            r = post(RCPT_RPCS[i % len(RCPT_RPCS)], "eth_getTransactionReceipt", [h])
        except Exception as e:  # left for the next run (resume skips only cached hashes)
            print(f"receipt failed {h}: {str(e)[:120]}", flush=True)
            return
        row = dict(hash=h, block=int(r["blockNumber"], 16), status=int(r["status"], 16), gasUsed=int(r["gasUsed"], 16),
                   price=int(r["effectiveGasPrice"], 16), frm=r["from"].lower(), to=(r.get("to") or "").lower(),
                   created=(r.get("contractAddress") or "").lower())
        with lock:
            f.write(json.dumps(row) + "\n"); f.flush(); n[0] += 1
            if n[0] % 5000 == 0:
                print(f"receipts {n[0]}/{len(todo)}", flush=True)

    with ThreadPoolExecutor(12) as ex:
        list(ex.map(one, enumerate(todo)))
    f.close()


def main():
    addrs = list(json.load(open(os.path.join(D, "system-addresses.json"))).keys())
    scan_logs(addrs)
    txs = {}
    for line in open(os.path.join(D, "logs.jsonl")):
        for l in json.loads(line)["logs"]:
            txs.setdefault(l["tx"], l["ts"])
    print(f"unique txs with Aave V4 events: {len(txs)}", flush=True)
    fetch_receipts(list(txs))
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
