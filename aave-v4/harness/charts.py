#!/usr/bin/env python3
"""Charts for the Aave V4 cost comparison (Ethereum / Algorand / Casper).

Ethereum and Casper come from our census of every Aave V4 mainnet transaction (data/costs.json) and our measured
deployment gas. Algorand figures are Algorand Foundation's published totals (blog, 16 Dec 2026); we have no
per-day Algorand series, so Algorand is drawn as its published totals only, never as an invented curve.
"""
import json, os, datetime, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter

B = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # repo layout: harness/ next to data/
D = os.path.join(B, "data"); OUT = os.path.join(B, "charts")
os.makedirs(OUT, exist_ok=True)
COSTS = json.load(open(os.path.join(D, "costs.json")))
C = COSTS["call"]; CTX = COSTS["tx"]["summary"]
DEP = json.load(open(os.path.join(D, "deploy-costs.json")))
ALGO = dict(deploy_fees=1.89, deploy_mbr=96.0, run_fees=1304.0, run_mbr=178.0, run_total=1482.0, eth_run=56725.0, eth_deploy=765.0)

ETH_C, ALGO_C, ALGO_MBR_C, CSPR_C, INK, GRID = "#627EEA", "#F5A623", "#2BB3A3", "#FF2D2E", "#1D1D1F", "#E5E5EA"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "axes.edgecolor": "#C7C7CC", "axes.labelcolor": INK,
                     "text.parse_math": False,  # dollar amounts must not be parsed as mathtext
                     "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False})
usd = lambda v: f"${v:,.0f}" if v >= 10 else f"${v:,.2f}"


def footer(fig, text):
    fig.text(0.01, 0.012, text, fontsize=8.5, color="#6E6E73", ha="left", va="bottom", wrap=True)


def running_cost():
    s = C["summary"]; series = C["series"]
    days = [datetime.datetime.strptime(d, "%Y-%m-%d") for d, _ in series]
    eth = [v[0] for _, v in series]; cs = [v[1] for _, v in series]
    fig, ax = plt.subplots(figsize=(12, 6.6)); fig.subplots_adjust(top=0.82, bottom=0.17, left=0.08, right=0.83)
    ax.plot(days, eth, color=ETH_C, lw=2.6, label="Ethereum (gas actually paid)")
    ax.plot(days, cs, color=CSPR_C, lw=2.6, label="Casper EVM (same gas, 5,000 motes/gas)")
    ax.scatter([days[-1]], [ALGO["run_total"]], color=ALGO_C, s=90, zorder=5, label="Algorand (published total)")
    ax.set_yscale("log"); ax.set_ylim(10, 200_000)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.grid(axis="y", color=GRID); ax.set_ylabel("Accumulated cost (USD, log scale)")
    for v, c, lab in ((eth[-1], ETH_C, "Ethereum"), (ALGO["run_total"], ALGO_C, "Algorand"), (cs[-1], CSPR_C, "Casper")):
        ax.annotate(f"{lab}\n{usd(v)}", xy=(days[-1], v), xytext=(14, 0), textcoords="offset points", va="center",
                    color=c, fontsize=13, fontweight="bold", annotation_clip=False)
    fig.suptitle(f"Running Aave V4: {usd(eth[-1])} on Ethereum, {usd(ALGO['run_total'])} on Algorand, {usd(cs[-1])} on Casper",
                 x=0.08, ha="left", fontsize=17, fontweight="bold", color=INK, y=0.965)
    fig.text(0.08, 0.875, f"Accumulated cost of every Aave V4 call on Ethereum mainnet, 23 Mar to 21 Nov 2026 "
             f"({s['window_txs']:,} transactions), USD at each day's price", fontsize=11.5, color="#3A3A3C")
    ax.legend(loc="upper left", frameon=False, fontsize=11)
    footer(fig, "Ethereum and Casper: every mainnet transaction that emitted an Aave V4 event up to block 26,461,500; Ethereum at the "
           f"gas and price paid; transactions routed through other contracts counted at an Aave-call share ({COSTS['call_cap_gas']:,} gas, "
           f"the average direct call). Casper: the same gas x 5,000 motes/gas (gas measured identical to Ethereum's EVM in 151 of 151 "
           f"transactions). Charging every routed transaction's full gas instead: Ethereum ${CTX['eth_usd']:,.0f}, Casper "
           f"${CTX['casper_usd']:,.0f}. Algorand: Algorand Foundation's published total (fees $1,304 + refundable minimum balance $178).")
    p = os.path.join(OUT, "aave-v4-running-cost.png"); fig.savefig(p, dpi=200); plt.close(fig); return p


def deployment():
    cs_usd = DEP["casper_usd"]
    fig, ax = plt.subplots(figsize=(12, 5.6)); fig.subplots_adjust(top=0.78, bottom=0.2, left=0.13, right=0.95)
    y = [2, 1, 0]
    ax.barh(2, ALGO["eth_deploy"], color=ETH_C, height=0.55)
    ax.barh(1, ALGO["deploy_fees"], color=ALGO_C, height=0.55)
    ax.barh(1, ALGO["deploy_mbr"], left=ALGO["deploy_fees"], color=ALGO_MBR_C, height=0.55)
    ax.barh(0, cs_usd, color=CSPR_C, height=0.55)
    ax.set_yticks(y, ["Ethereum", "Algorand", "Casper EVM"], fontsize=13)
    ax.set_xlim(0, 860); ax.grid(axis="x", color=GRID); ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax.text(ALGO["eth_deploy"] + 8, 2, usd(ALGO["eth_deploy"]) + " gas", va="center", fontsize=12.5, color=ETH_C, fontweight="bold")
    ax.text(ALGO["deploy_fees"] + ALGO["deploy_mbr"] + 8, 1, f"${ALGO['deploy_fees']:.2f} fees + ${ALGO['deploy_mbr']:.0f} refundable deposit",
            va="center", fontsize=12.5, color="#8A5A00", fontweight="bold")
    ax.text(cs_usd + 8, 0, f"${cs_usd:.2f} gas, no deposit", va="center", fontsize=12.5, color=CSPR_C, fontweight="bold")
    fig.suptitle("Deploying Aave V4: the same 139 contracts", x=0.13, ha="left", fontsize=17, fontweight="bold", color=INK, y=0.955)
    fig.text(0.13, 0.84, f"Casper: {DEP['gas']/1e6:,.1f}M gas measured on a local Casper EVM network = {DEP['cspr']:,.0f} CSPR, "
             f"at CSPR's price on Aave V4's launch day (${DEP['cspr_price']:.4f})", fontsize=11, color="#3A3A3C")
    footer(fig, "Casper: Aave's own deploy scripts, unmodified bytecode, mainnet main-market topology (4 hubs, 14 spokes, 37 tokenization "
           "spokes); every transaction used the same gas as on a stock Ethereum EVM (Anvil). Ethereum and Algorand: Algorand "
           "Foundation's published figures.")
    p = os.path.join(OUT, "aave-v4-deployment-cost.png"); fig.savefig(p, dpi=200); plt.close(fig); return p


if __name__ == "__main__":
    print(running_cost()); print(deployment())
