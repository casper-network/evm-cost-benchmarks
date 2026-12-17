#!/usr/bin/env bash
# Fresh local Casper EVM L1 (evmgap asset, same as the L2 campaign) + shim + funded bench keys.
set -euo pipefail
export PATH=$HOME/.foundry/bin:$PATH
H=$(cd "$(dirname "$0")" && pwd); NET=${1:-aave1}
: "${CASPER_DEVNET:?set CASPER_DEVNET to the casper-devnet launcher binary}"
: "${NODE_DIR:?set NODE_DIR to a casper-node feat-evm checkout with release builds}"
: "${KEYS_FILE:?set KEYS_FILE (see deploy.sh)}"
systemctl --user stop aave-shim 2>/dev/null || true; systemctl --user reset-failed aave-shim 2>/dev/null || true
$H/l1-up.sh evmgap $NET $NODE_DIR 700
UP=http://127.0.0.1:11801/rpc
until [ "$(cast block-number --rpc-url $UP 2>/dev/null || echo 0)" -ge 3 ]; do sleep 3; done
systemd-run --user --unit aave-shim python3 $H/rpc-shim.py 18555 $UP 0 >/dev/null
FK=0x$($CASPER_DEVNET derive --account user-1 --secret-key --secret-key-format raw $NET | tail -1 | sed 's/^0x//')
K=$KEYS_FILE; n=0
for r in deployer alice bob liquidator; do
  a=$(python3 -c "import json;print(json.load(open('$K'))['$r']['address'])")
  cast send --async --rpc-url $UP --private-key $FK --legacy --gas-price 5000gwei --gas-limit 21000 --nonce $n $a --value 1000000ether >/dev/null; n=$((n+1))
done
a=$(python3 -c "import json;print(json.load(open('$K'))['liquidator']['address'])")
until [ "$(cast balance $a --rpc-url $UP)" != "0" ]; do sleep 2; done
echo "fresh $NET at block $(cast block-number --rpc-url $UP), keys funded, shim on :18555"
