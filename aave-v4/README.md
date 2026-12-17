# Aave V4: Ethereum vs Algorand vs Casper EVM

On 16 Dec 2026 the Algorand Foundation [published](https://algorand.co/blog/algorand-solidity-solidity-contracts-in-the-algorand-virtual-machine)
a replay of Aave V4's Ethereum mainnet history (163,667 calls, 23 Mar to 21 Nov 2026), compiled to the Algorand VM
with puya-sol: $56,725 on Ethereum vs $1,482 on Algorand to run, and $765 vs $1.89 in fees plus a $96 refundable
deposit to deploy the 139 contracts. This directory adds Casper EVM to that comparison, with every input published.

## Results

| | Ethereum | Algorand (published) | Casper EVM |
|---|---|---|---|
| Running, 23 Mar to 21 Nov 2026 | $54,713 to $72,527 | $1,482 ($1,304 fees + $178 refundable deposit) | $269 to $346 (113,771 to 146,750 CSPR) |
| Deploying the 139 contracts | $765 (published) | $1.89 fees + $96 refundable deposit | $5.15 (1,648 CSPR, no deposit) |

The ranges are the two attribution bases described under Method, step 3. Charts: `charts/`.

## Method

### 1. Gas parity (measured)

Casper's EVM runs Ethereum bytecode on revm with Ethereum's gas schedule. To prove that each call costs the same
gas, we ran Aave's own deployment code and a lending lifecycle on two chains with the same key and nonces:

- **Code:** [`aave/aave-v4`](https://github.com/aave/aave-v4) at `c1856d5`, unmodified. `scripts/AaveV4DeployBench.s.sol`
  is Aave's Anvil example script set to the mainnet main-market topology (4 hubs, 14 spokes).
  `scripts/AaveV4BenchOps.s.sol` lists two assets with the parameters from Aave's own test setup, runs supply,
  collateral, two borrows, repay, supply, withdraw, a price drop, a `liquidationCall` and an LP withdrawal, then
  deploys the 37 tokenization spokes.
- **Casper:** a 4-validator local network on casper-node `feat-evm` at `d6e143633`, chainspec in
  `harness/casper-asset/`. Its EVM fee settings match casper-node's production chainspec (`base_fee = 5_000` motes
  per gas, 25% of unused gas charged). Differences from production are local-network settings: EVM enabled, local
  chain id, `max_nonce_gap` 64, per-transaction lane cap 16,777,216 gas (production: 15,000,000), standard
  preinstalls. Requests go through `harness/rpc-shim.py`, a JSON-RPC compatibility proxy (gas cap on `eth_call`,
  padded `eth_estimateGas`).
- **Control:** Foundry Anvil 1.5.1, `--hardfork osaka`.
- **Result:** all 151 transactions used identical gas with identical status on both chains, and every contract
  landed at the same address (`runs/deploy-compare.json`, `runs/ops-compare.json`, raw broadcasts in `runs/`).
  Deployment set: 329,596,176 gas. The largest transaction used 7.43M gas, under the production lane cap.

### 2. Mainnet census (measured)

`harness/census2.py` collects every Ethereum mainnet transaction that emitted an event from an Aave V4 system
contract up to block 26,461,500: `eth_getLogs` over the 107 addresses in `data/system-addresses.json` (Aave V4
hubs, spokes, configurators, oracles, gateways, position managers and IR strategies from the aave-address-book;
underlying tokens, price feeds and third-party adapters excluded), then each transaction's receipt.
Result: 110,356 transactions (`data/logs.jsonl.gz`, `data/receipts.jsonl.gz`). Reverted transactions emit no
events and are not included. Algorand counts outermost calls, and one transaction can contain several.

### 3. Cost model

- **Ethereum:** `gasUsed x effectiveGasPrice`, in USD at that day's ETH price.
- **Casper:** the same `gasUsed` x 5,000 motes, in USD at that day's CSPR price (`data/prices-daily.json`).
- **Attribution:** transactions sent directly to an Aave contract count at full gas. The 11,984 transactions routed
  through other contracts (aggregators, settlement and liquidation bots) count either at an Aave-sized share, capped
  at 204,790 gas, the average direct call (lower figure, within 3.5% of Algorand's Ethereum total), or at their full
  gas (upper figure).

### 4. Sensitivities and limits

- CSPR traded at $0.0015 to $0.0043 in the window. Casper stays below Algorand's total while CSPR is under about
  $0.010 to $0.013.
- Wallets pay 25% of unused gas on Casper. Our deployment, with Foundry's default 1.3x gas limits, paid about 9%
  above gas used.
- The EVM is not yet enabled on Casper mainnet, and 5,000 motes per gas is a governance parameter.
- Gas parity is proven over a full deployment and lending lifecycle (151 transactions); the mainnet history is
  priced with it, not re-executed on Casper.

## Reproduce

Requirements: Foundry 1.5.1, Python 3 with `requests` and `matplotlib`; for steps 1 and 2 also the casper-devnet
launcher and a casper-node `feat-evm` release build.

```bash
# 1. Casper local network and funded test keys
#    KEYS_FILE: {"deployer": {"address": ..., "private_key": ...}, "alice": ..., "bob": ..., "liquidator": ...}
export CASPER_DEVNET=/path/to/casper-devnet NODE_DIR=/path/to/casper-node KEYS_FILE=/path/to/test-keys.json
harness/casper-up.sh aave1

# 2. Aave V4 deployment and lifecycle on both chains
export AAVE_DIR=/path/to/aave-v4   # checkout at c1856d5, with scripts/*.s.sol copied to scripts/deploy/examples/
harness/deploy.sh anvil && harness/deploy.sh casper && harness/ops.sh anvil && harness/ops.sh casper

# 3. Costs and charts from the published data (no network needed)
gunzip -k data/*.gz && python3 harness/analysis.py && python3 harness/charts.py
#    or rebuild the census from mainnet first: python3 harness/census2.py
```

Step 3 on the published data reproduces `data/costs.json` and both charts byte for byte.
