#!/usr/bin/env python3
"""Cost model: every Aave V4 mainnet transaction (census2) priced on Ethereum (as paid) and on Casper
(same gas at Casper's fixed 5,000 motes/gas), both in USD at the daily price of the tx's day.

Casper charges gas used plus 25% of unused gas (75% refund). Mainnet receipts don't carry the gas limit,
so the Casper figure is reported on gas used, with the deploy run's measured headroom charge as the upper band.
Writes data/costs.json (totals, daily cumulative series) used by charts.py.
"""
import json, os, datetime, collections

B = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); D = os.path.join(B, "data")  # repo layout: harness/ next to data/
MOTES_PER_GAS = 5_000          # [evm] base_fee, feat-evm production chainspec
START_TS = int(datetime.datetime(2026, 3, 23, tzinfo=datetime.timezone.utc).timestamp())
END_BLOCK = 26_461_500


def day(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d")


def main():
    prices = json.load(open(os.path.join(D, "prices-daily.json")))
    eth, cspr = prices["ethereum"], prices["casper-network"]
    sysaddr = set(json.load(open(os.path.join(D, "system-addresses.json"))))
    ts_of, addrs_of = {}, collections.defaultdict(set)
    for line in open(os.path.join(D, "logs.jsonl")):
        for l in json.loads(line)["logs"]:
            ts_of.setdefault(l["tx"], l["ts"]); addrs_of[l["tx"]].add(l["addr"])
    rc = {}
    for line in open(os.path.join(D, "receipts.jsonl")):
        r = json.loads(line); rc[r["hash"]] = r
    direct = [r["gasUsed"] for r in rc.values() if r["to"] in sysaddr]
    call_cap = sum(direct) // len(direct)  # Aave-sized share for routed txs: average direct-call gas
    rows = []
    for h, r in rc.items():
        ts = ts_of[h]; d = day(ts)
        routed = r["to"] not in sysaddr and not r["created"]
        for basis, gas in (("tx", r["gasUsed"]), ("call", min(r["gasUsed"], call_cap) if routed else r["gasUsed"])):
            eth_native = gas * r["price"] / 1e18
            cspr_native = gas * MOTES_PER_GAS / 1e9
            rows.append(dict(basis=basis, h=h, ts=ts, d=d, gas=gas, gwei=r["price"] / 1e9, eth=eth_native,
                             eth_usd=eth_native * eth[d], cspr=cspr_native, cspr_usd=cspr_native * cspr[d],
                             status=r["status"], to=r["to"], created=r["created"], routed=routed))
    rows.sort(key=lambda x: x["ts"])
    out = dict(call_cap_gas=call_cap)
    for basis in ("call", "tx"):
        out[basis] = summarize([x for x in rows if x["basis"] == basis and x["ts"] >= START_TS])
    json.dump(out, open(os.path.join(D, "costs.json"), "w"), indent=1)
    for b in ("call", "tx"):
        print(f"== basis {b}")
        for k, v in out[b]["summary"].items():
            if k != "top_eth_usd_txs":
                print(" ", k, v if not isinstance(v, float) else round(v, 4))


def summarize(win):
    def tot(xs, k): return sum(x[k] for x in xs)
    summary = dict(
        first_day=win[0]["d"], last_day=win[-1]["d"], window_from="2026-03-23", window_txs=len(win),
        routed_txs=sum(1 for x in win if x["routed"]),
        window_gas=tot(win, "gas"), median_gas=sorted(x["gas"] for x in win)[len(win) // 2],
        eth_paid_eth=tot(win, "eth"), eth_usd=tot(win, "eth_usd"),
        casper_cspr=tot(win, "cspr"), casper_usd=tot(win, "cspr_usd"),
        avg_eth_usd_per_tx=tot(win, "eth_usd") / len(win), avg_casper_usd_per_tx=tot(win, "cspr_usd") / len(win),
        median_gwei=sorted(x["gwei"] for x in win)[len(win) // 2],
        creations=sum(1 for x in win if x["created"]),
    )
    # daily cumulative series for the chart
    cum_e = cum_c = 0.0; series = collections.OrderedDict()
    for x in win:
        cum_e += x["eth_usd"]; cum_c += x["cspr_usd"]
        series[x["d"]] = (cum_e, cum_c)
    # biggest single txs (outliers inflate tx-level attribution: one tx can do many things besides Aave)
    top = sorted(win, key=lambda x: -x["eth_usd"])[:10]
    summary["top_eth_usd_txs"] = [(x["h"], x["d"], x["gas"], round(x["eth_usd"], 2)) for x in top]
    return dict(summary=summary, series=list(series.items()))


if __name__ == "__main__":
    main()
