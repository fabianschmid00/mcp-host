#!/usr/bin/env bash
# Run on your PC: asks for the claude-mcp Home Assistant token (no echo), writes
# it to /etc/mcp-host/homeassistant.env on VM 103 (mode 600, owner fabian) via
# the Proxmox host, recreates the homeassistant container and runs its checks.
# The token is sent on stdin only; it never appears in argv, logs or output.
set -euo pipefail
PVE=${PVE:-baba}
VMID=${VMID:-103}

read -rsp "claude-mcp HA token: " tok
echo
[[ $tok =~ ^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$ ]] || { echo "that does not look like an HA token" >&2; exit 1; }

remote='umask 077
cat > /etc/mcp-host/homeassistant.env.new
chown fabian: /etc/mcp-host/homeassistant.env.new
mv /etc/mcp-host/homeassistant.env.new /etc/mcp-host/homeassistant.env
cd /opt/mcp-host
runuser -u fabian -- ./mcp dc up -d homeassistant >/dev/null 2>&1
sleep 3
runuser -u fabian -- ./mcp verify homeassistant'

printf 'HA_TOKEN=%s\n' "$tok" |
	LC_ALL=C ssh "$PVE" "qm guest exec $VMID --pass-stdin 1 --timeout 120 -- bash -c $(printf '%q' "$remote")" |
	python3 -c 'import json, sys; d = json.load(sys.stdin); print(d.get("out-data", ""), d.get("err-data", ""), sep=""); sys.exit(d.get("exitcode", 1))'
unset tok
