#!/usr/bin/env bash
# Usage: l1-up.sh <asset> <network-name> <node-worktree> [port-offset]
# Sets up a casper-devnet EVM net, applies the three casper-devnet 0.11 fixes, starts it in unit op-casper-l1.
set -euo pipefail
ASSET=$1; NET=$2; NODE=$3; OFF=${4:-700}
W=${LOG_DIR:-$PWD}; D=${CASPER_DEVNET:?set CASPER_DEVNET to the casper-devnet launcher binary}
# Requires a casper-devnet custom asset named <asset>: copy casper-asset/ into ~/.local/share/casper-devnet/assets/custom/<asset>/.
export PATH=$HOME/.cargo/bin:/usr/local/go/bin:/usr/local/bin:/usr/bin:/bin
systemctl --user stop op-casper-l1 2>/dev/null || true; systemctl --user reset-failed op-casper-l1 2>/dev/null || true
$D start --custom-asset "$ASSET" --network-name "$NET" --port-offset "$OFF" --force-setup --setup-only > $W/l1-setup.log 2>&1
N=$HOME/.local/share/casper-devnet/networks/$NET
for cfg in $N/nodes/node-*/config/*/; do
  n=$(basename $(dirname $(dirname $cfg)) | sed 's/node-//')
  cp -r $NODE/resources/evm/preinstalls $cfg
  g=$((22100 + OFF + n))
  sed -i "s/^public_address = \"<IP ADDRESS>:0\"/public_address = \"127.0.0.1:$g\"/" $cfg/config.toml
  python3 - "$cfg/sidecar.toml" "$N/nodes/node-$n/sidecar-data" "$((14100 + OFF + n))" <<'PY'
import re, sys, os
p, d, rest = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(d + "/binary_port_cache", exist_ok=True)
s = open(p).read()
s = s.replace('path = "/var/lib/casper-sidecar/binary_port_cache"', f'path = "{d}/binary_port_cache"')
s = s.replace('storage_folder = "/var/lib/casper-sidecar"', f'storage_folder = "{d}"')
s = re.sub(r'(\[admin_api_server\]\nenable_server = )true', r'\1false', s)
s = re.sub(r'(\[sse_server\]\ndisable_event_persistence = true\nenable_server = )true', r'\1false', s)
s = re.sub(r'rest_port = 8888', f'rest_port = {rest}', s)
open(p, "w").write(s)
PY
done
systemd-run --user --unit op-casper-l1 --setenv=PATH=$PATH --working-directory=$W \
  bash -c "$D start --custom-asset $ASSET --network-name $NET --port-offset $OFF ${L1_LOG_LEVEL:+--log-level $L1_LOG_LEVEL} > $W/l1.log 2>&1"
echo "started $NET ($ASSET) offset $OFF"
