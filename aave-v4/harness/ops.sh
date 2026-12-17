#!/usr/bin/env bash
# Run the Aave V4 operations scenario (AaveV4BenchOps) on one chain after deploy.sh.
# Usage: ops.sh <anvil|casper>
set -euo pipefail
CHAIN=$1
export PATH=$HOME/.foundry/bin:$PATH
H=$(cd "$(dirname "$0")" && pwd); B=$(dirname "$H")
: "${AAVE_DIR:?set AAVE_DIR to an aave/aave-v4 checkout at c1856d5 with ../scripts/*.s.sol copied into scripts/deploy/examples/}"
: "${KEYS_FILE:?set KEYS_FILE to a JSON file {deployer,alice,bob,liquidator: {address, private_key}} (test keys only)}"
A=$AAVE_DIR; cd $A
K=$KEYS_FILE
kv() { python3 -c "import json;print(json.load(open('$K'))['$1']['private_key'])"; }
export ADMIN_PK=$(kv deployer) ALICE_PK=$(kv alice) BOB_PK=$(kv bob) LIQUIDATOR_PK=$(kv liquidator)
REP=$(ls $B/runs/$CHAIN/reports/*.json | head -1)
eval "$(python3 - "$REP" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
def find(o, key):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key: return v
            x = find(v, key)
            if x is not None: return x
    return None
print(f"export HUB={find(r,'hub')['core']} SPOKE={find(r,'spoke')['main']} IR_STRATEGY={find(r,'irStrategy')['core']}")
print(f"export HUB_CONFIGURATOR={find(r,'hubConfigurator')} SPOKE_CONFIGURATOR={find(r,'spokeConfigurator')} TREASURY_SPOKE={find(r,'treasurySpoke')}")
PY
)"
case $CHAIN in
  anvil)  RPC=http://127.0.0.1:8555; cast rpc evm_setIntervalMining 8 --rpc-url $RPC >/dev/null
          for r in alice bob liquidator; do a=$(python3 -c "import json;print(json.load(open('$K'))['$r']['address'])"); cast rpc anvil_setBalance $a 0xd3c21bcecceda1000000 --rpc-url $RPC >/dev/null; done ;;
  casper) RPC=http://127.0.0.1:18555 ;;
esac
OUT=$B/runs/$CHAIN
echo "[$(date -u +%T)] ops on $CHAIN: hub $HUB spoke $SPOKE"
forge script scripts/deploy/examples/AaveV4BenchOps.s.sol:AaveV4BenchOps --rpc-url $RPC --legacy --with-gas-price 5000gwei \
  --broadcast --slow --gas-estimate-multiplier 130 > $OUT/ops.log 2>&1 || { tail -30 $OUT/ops.log; exit 1; }
cp broadcast/AaveV4BenchOps.s.sol/$(cast chain-id --rpc-url $RPC)/run-latest.json $OUT/ops-run.json
echo "[$(date -u +%T)] DONE ops $CHAIN"
