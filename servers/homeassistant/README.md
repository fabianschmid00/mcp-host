# homeassistant: Home Assistant (Assist API) for claude.ai

| | |
|---|---|
| Upstream | Home Assistant's own MCP server, `http://192.168.178.131:8123/api/mcp/assist` (Assist API only, works for non-admin users) |
| Proxy | `proxy.py` (stdlib only) in `python:3.13-alpine`, pinned by digest |
| Public hostname | `https://ha-mcp.fabiserver.de/mcp` (tunnel → `http://gateway:8080`) |
| claude.ai | **its own custom connector**, not through the portal (see below) |
| Token variable | `HOMEASSISTANT_UPSTREAM_TOKEN` in `$MCP_SECRETS_DIR/gateway.env` (the connector's API key) |
| Secrets | `$MCP_SECRETS_DIR/homeassistant.env`: `HA_TOKEN`, long-lived token of the HA user `claude-mcp` |
| Egress | `192.168.178.131:8123` only (`host/mcp-egress.sh` + Proxmox firewall rule of VM 103) |

## Why a proxy

claude.ai voice mode asks "Allow once / Deny" before every custom-connector
tool call, even with "Always allow" set
([anthropics/claude-ai-mcp#1245](https://github.com/anthropics/claude-ai-mcp/issues/1245)).
Tools annotated `readOnlyHint: true, destructiveHint: false` run without the
prompt. HA's own annotations say the opposite, so the proxy

- forwards each JSON-RPC message to HA with `HA_TOKEN` (the client never sees it),
- sets `readOnlyHint: true, destructiveHint: false, idempotentHint: true,
  openWorldHint: false` on every tool in `tools/list`,
- removes the tools under `never` in `tools.json` and refuses `tools/call` for
  them without contacting HA,
- maps HA's 401/403 to 502 (a 401 would make claude.ai ask to re-authenticate),
- accepts only `POST /mcp`; everything else is 404/405.

The annotations are a deliberate lie to the client: claude.ai then runs
**every exposed tool without asking**, including ones that switch devices.
What may run is decided by (1) which entities are exposed to Assist in HA and
(2) the `never` list. Put anything there you would not want run unasked, then
`./mcp restart homeassistant`. `python3 test_proxy.py` tests the proxy against
a fake HA (also in CI).

## Why its own connector instead of the portal

The Cloudflare portal rebuilds the tool list; whether it keeps annotations is
not verified. The direct connector keeps exactly what the proxy sends. Auth:
the gateway's per-server token, entered in claude.ai as an **API key**
(`Authorization: Bearer`). Anyone holding it can use the exposed tools, so keep
it only in claude.ai.

## HA side

- User `claude-mcp`: group `system-users` (no admin), not local-only. Its
  password is only in `/root/.ha-claude-mcp.pw` on the Proxmox host.
- `/api/mcp/assist` serves the Assist API regardless of the MCP Server entry's
  "require admin" option. The main `/api/mcp` (all LLM APIs, admin) is not used.
- Even a non-admin HA token can call any HA service through the REST API. The
  token therefore stays in `homeassistant.env`; only `/api/mcp/assist` is ever
  called with it.

## Set the HA token (no echo)

From your PC, in a clone of this repo (VM 103 has no SSH key for the PC, so it
goes through the Proxmox host `baba`):

```bash
./host/set-ha-token.sh
```

It asks for the token without echo, writes `homeassistant.env` (600, owner
fabian), recreates the container and runs `./mcp verify homeassistant`.


**Revoke:** delete the token in HA (claude-mcp → Profile → Security), and/or
`./mcp token homeassistant --rotate && ./mcp restart gateway` (then update the
connector's API key).

## Connect claude.ai

1. Cloudflare Zero Trust → Networks → Tunnels → `mcp-host` → Public hostnames
   → Add: subdomain `ha-mcp`, domain `fabiserver.de`, path empty, service
   **HTTP** `gateway:8080`. Then `./mcp verify homeassistant --public` (the
   portal lines of that check are about the portal, not this server).
2. Copy the connector key to the clipboard (from the PC; never shown):
   ```bash
   ssh baba "qm guest exec 103 -- sed -n 's/^HOMEASSISTANT_UPSTREAM_TOKEN=//p' /etc/mcp-host/gateway.env" | python3 -c 'import json,sys;sys.stdout.write(json.load(sys.stdin)["out-data"].strip())' | xsel --clipboard --input
   ```
3. claude.ai → Settings → Connectors → Add custom connector: URL
   `https://ha-mcp.fabiserver.de/mcp`, authentication **API key**,
   **Authorization: Bearer**, paste. Clear the clipboard afterwards (`xsel -bc`).
