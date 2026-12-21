#!/bin/sh
# Egress filters for MCP server bridges (Docker DOCKER-USER chain).
# Installed as /usr/local/sbin/mcp-egress.sh, run by mcp-egress.service after
# docker.service. Idempotent.
#
# homeassistant (bridge mcp-ha-egress): may reach Home Assistant's HTTP port
# and nothing else (no DNS needed, HA_URL is an IP). No other container may
# reach Home Assistant at all.
set -eu

HA_IP=192.168.178.131
HA_PORT=8123

iptables -N MCP-HA 2>/dev/null || iptables -F MCP-HA
iptables -A MCP-HA -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
iptables -A MCP-HA -d "$HA_IP" -p tcp --dport "$HA_PORT" -j RETURN
iptables -A MCP-HA -j DROP

iptables -N DOCKER-USER 2>/dev/null || true
iptables -C DOCKER-USER -i mcp-ha-egress -j MCP-HA 2>/dev/null ||
	iptables -I DOCKER-USER -i mcp-ha-egress -j MCP-HA
iptables -C DOCKER-USER -d "$HA_IP" ! -i mcp-ha-egress -j DROP 2>/dev/null ||
	iptables -I DOCKER-USER -d "$HA_IP" ! -i mcp-ha-egress -j DROP
