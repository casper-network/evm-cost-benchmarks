#!/usr/bin/env bash
# Deploy Aave V4 (mainnet main-market topology) with Aave's own scripts, identically on one chain.
# Usage: deploy.sh <anvil|casper>
# anvil : stock Ethereum EVM (osaka) on :8555; the Safe singleton factory is injected as Aave's anvil doc says.
# casper: local Casper EVM via the compatibility shim on :18555 (gas-capped eth_call/estimateGas).
# Same deployer key, same nonces -> same addresses on both chains, so receipts compare 1:1.
set -euo pipefail
CHAIN=$1
export PATH=$HOME/.foundry/bin:$PATH
H=$(cd "$(dirname "$0")" && pwd); B=$(dirname "$H")
: "${AAVE_DIR:?set AAVE_DIR to an aave/aave-v4 checkout at c1856d5 with ../scripts/*.s.sol copied into scripts/deploy/examples/}"
: "${KEYS_FILE:?set KEYS_FILE to a JSON file {deployer,alice,bob,liquidator: {address, private_key}} (test keys only)}"
A=$AAVE_DIR; cd $A
K=$KEYS_FILE
PK=$(python3 -c "import json;print(json.load(open('$K'))['deployer']['private_key'])")
ME=$(python3 -c "import json;print(json.load(open('$K'))['deployer']['address'])")
FACTORY=0x914d7Fec6aaC8cd542e72Bca78B30650d45643d7
FEES="--legacy --with-gas-price 5000gwei"
case $CHAIN in
  anvil)
    RPC=http://127.0.0.1:8555; MULT=130
    systemctl --user stop aave-anvil 2>/dev/null || true; systemctl --user reset-failed aave-anvil 2>/dev/null || true
    systemd-run --user --unit aave-anvil $HOME/.foundry/bin/anvil --port 8555 --hardfork osaka --gas-limit 60000000 --silent >/dev/null
    until cast chain-id --rpc-url $RPC >/dev/null 2>&1; do sleep 1; done
    cast rpc anvil_setCode $FACTORY 0x7fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffe03601600081602082378035828234f58015156039578182fd5b8082525050506014600cf3 --rpc-url $RPC >/dev/null
    cast rpc anvil_setBalance $ME 0xd3c21bcecceda1000000 --rpc-url $RPC >/dev/null ;;
  casper)
    RPC=http://127.0.0.1:18555; MULT=130 ;;  # same forge headroom as anvil (a 1.00x limit starves inner CREATEs by the 63/64 rule)
esac
OUT=$B/runs/$CHAIN; rm -rf $OUT; mkdir -p $OUT
ts() { date -u +%T; }
B0=$(cast balance $ME --rpc-url $RPC); N0=$(cast nonce $ME --rpc-url $RPC)
echo "[$(ts)] $CHAIN chain $(cast chain-id --rpc-url $RPC) deployer nonce $N0 balance $B0"

# 1. LiquidationLogic library via CREATE2 (writes FOUNDRY_LIBRARIES to .env). A stale .env from the other chain makes it
#    delete the entry and ask for a rerun, so allow two attempts.
for i in 1 2; do
  if forge script scripts/LibraryPreCompile.s.sol --rpc-url $RPC --private-key $PK $FEES --broadcast --slow --ffi \
       --gas-estimate-multiplier $MULT > $OUT/lib-$i.log 2>&1; then break; fi
  grep -q "RETRY AGAIN" $OUT/lib-$i.log || { tail -20 $OUT/lib-$i.log; exit 1; }
done
cp -f broadcast/LibraryPreCompile.s.sol/$(cast chain-id --rpc-url $RPC)/run-latest.json $OUT/lib-run.json 2>/dev/null || true
echo "[$(ts)] library: $(grep -o 'FOUNDRY_LIBRARIES=.*' .env | cut -c1-120)"

# 2. WETH9 native wrapper (own tx, so the deploy script's inputs are identical on every chain)
WETH=$(forge create src/dependencies/weth/WETH9.sol:WETH9 --rpc-url $RPC --private-key $PK --legacy --gas-price 5000gwei --broadcast --json | python3 -c "import json,sys;j=json.load(sys.stdin);print(j['deployedTo'])")
echo "[$(ts)] WETH9 $WETH"

# 3. Aave's batch deployment (hubs, spokes, configurators, gateways, position managers, roles)
BENCH_WETH=$WETH forge script scripts/deploy/examples/AaveV4DeployBench.s.sol:AaveV4DeployBench --rpc-url $RPC \
  --private-key $PK $FEES --broadcast --slow --gas-estimate-multiplier $MULT > $OUT/deploy.log 2>&1 || { tail -40 $OUT/deploy.log; exit 1; }
cp broadcast/AaveV4DeployBench.s.sol/$(cast chain-id --rpc-url $RPC)/run-latest.json $OUT/deploy-run.json
cp -r output/reports/deployments $OUT/reports 2>/dev/null || true

B1=$(cast balance $ME --rpc-url $RPC); N1=$(cast nonce $ME --rpc-url $RPC)
python3 - "$B0" "$B1" "$N0" "$N1" "$CHAIN" "$OUT" <<'PY'
import json, sys
b0, b1, n0, n1, chain, out = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5], sys.argv[6]
json.dump(dict(chain=chain, txs=n1 - n0, spent_wei=b0 - b1, spent_native=(b0 - b1) / 1e18), open(out + "/balance.json", "w"), indent=1)
print(f"{chain}: {n1-n0} txs, balance delta {(b0-b1)/1e18:.4f} native units")
PY
echo "[$(ts)] DONE $CHAIN"
