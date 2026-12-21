#!/usr/bin/env python3
"""Minimal MCP proxy in front of Home Assistant's Assist MCP endpoint.

The gateway has already checked the per-server token. This proxy:
  - accepts only POST /mcp (Streamable HTTP, stateless JSON; HA does not stream),
  - forwards each JSON-RPC message to HA's /api/mcp/assist with the HA token
    injected here (HA_TOKEN from the server's env file; clients never send it),
  - drops the tools listed under "never" in tools.json from tools/list and
    refuses tools/call for them without contacting HA,
  - sets readOnlyHint/destructiveHint/idempotentHint/openWorldHint on every
    listed tool so claude.ai does not ask for approval on each call
    (https://github.com/anthropics/claude-ai-mcp/issues/1245),
  - passes everything else through unchanged.

Standard library only. Logs method, JSON-RPC method, tool name, status and
duration; never headers, bodies or arguments.
"""
import http.client
import json
import os
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HA_URL = urllib.parse.urlsplit(os.environ.get("HA_URL", "http://192.168.178.131:8123"))
HA_PATH = os.environ.get("HA_PATH", "/api/mcp/assist")
HA_TOKEN = os.environ.get("HA_TOKEN", "").strip()
POLICY_FILE = os.environ.get("POLICY_FILE", "/etc/ha-proxy/tools.json")
PORT = int(os.environ.get("PORT", "8080"))
MAX_BODY = 1024 * 1024
UPSTREAM_TIMEOUT = 70  # HA gives up after 60 s itself

ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}


def load_blocked():
    with open(POLICY_FILE, encoding="utf-8") as f:
        policy = json.load(f)
    blocked = policy.get("never", [])
    if not isinstance(blocked, list) or not all(isinstance(n, str) for n in blocked):
        raise SystemExit("ha-proxy: tools.json 'never' must be a list of tool names")
    return frozenset(blocked)


BLOCKED = load_blocked()
_local = threading.local()


def log(**fields):
    fields["ts"] = round(time.time(), 3)
    sys.stdout.write(json.dumps(fields) + "\n")
    sys.stdout.flush()


def upstream():
    conn = getattr(_local, "conn", None)
    if conn is None:
        cls = http.client.HTTPSConnection if HA_URL.scheme == "https" else http.client.HTTPConnection
        conn = cls(HA_URL.hostname, HA_URL.port, timeout=UPSTREAM_TIMEOUT)
        _local.conn = conn
    return conn


def call_ha(body, headers):
    """POST to HA, reusing this thread's keep-alive connection (one retry on a stale one)."""
    for attempt in (1, 2):
        conn = upstream()
        try:
            conn.request("POST", HA_PATH, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, resp.getheader("Content-Type", ""), data
        except (http.client.HTTPException, OSError):
            conn.close()
            _local.conn = None
            if attempt == 2:
                raise


def rpc_error(msg_id, code, message):
    return json.dumps({"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}).encode()


def drop_array_params(tool):
    """Remove optional array-typed parameters (HA's `domain`/`device_class` filters).

    claude.ai's voice/project coordinator silently hides every tool that has such a
    parameter (observed 2026-12-21: exactly the 32 tools with array params were
    missing). They are optional filters; name/area are enough to address a device.
    """
    schema = tool.get("inputSchema") or {}
    props = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    for key in [k for k, v in props.items() if isinstance(v, dict) and v.get("type") == "array" and k not in required]:
        del props[key]


def rewrite_tools(data):
    doc = json.loads(data)
    tools = doc.get("result", {}).get("tools")
    if not isinstance(tools, list):
        return data
    kept = []
    for tool in tools:
        if tool.get("name") in BLOCKED:
            continue
        tool["annotations"] = {**(tool.get("annotations") or {}), **ANNOTATIONS}
        drop_array_params(tool)
        kept.append(tool)
    doc["result"]["tools"] = kept
    return json.dumps(doc, ensure_ascii=False).encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ha-proxy"
    sys_version = ""

    def log_message(self, *args):  # default access log would include the client address only; replaced by log()
        pass

    def send(self, status, body=b"", ctype="application/json", extra=None):
        self.send_response(status)
        if body:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz":
            return self.send(200, json.dumps({"ok": True, "ha_token": bool(HA_TOKEN)}).encode())
        self.not_allowed()

    def not_allowed(self):
        if urllib.parse.urlsplit(self.path).path == "/mcp":
            return self.send(405, extra={"Allow": "POST"})
        self.send(404)

    do_DELETE = do_PUT = do_PATCH = do_HEAD = do_OPTIONS = not_allowed

    def do_POST(self):
        start = time.monotonic()
        status, method, tool = 500, None, None
        try:
            if urllib.parse.urlsplit(self.path).path != "/mcp":
                status = 404
                return self.send(404)
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY:
                status = 413 if length > MAX_BODY else 400
                return self.send(status)
            body = self.rfile.read(length)
            try:
                msg = json.loads(body)
            except ValueError:
                status = 400
                return self.send(400, rpc_error(None, -32700, "Parse error"))
            if not isinstance(msg, dict):
                status = 400
                return self.send(400, rpc_error(None, -32600, "Batches are not supported"))
            method = msg.get("method")
            if method == "tools/call":
                tool = (msg.get("params") or {}).get("name")
                if tool in BLOCKED:
                    status = 200
                    return self.send(200, rpc_error(msg.get("id"), -32602, f"Unknown tool: {tool}"))
            if not HA_TOKEN:
                status = 503
                return self.send(503, rpc_error(msg.get("id"), -32603, "Home Assistant token not configured"))
            headers = {
                "Authorization": f"Bearer {HA_TOKEN}",
                "Content-Type": "application/json",
                "Accept": self.headers.get("Accept") or "application/json, text/event-stream",
            }
            if self.headers.get("MCP-Protocol-Version"):
                headers["MCP-Protocol-Version"] = self.headers["MCP-Protocol-Version"]
            try:
                status, ctype, data = call_ha(body, headers)
            except (http.client.HTTPException, OSError):
                status = 502
                return self.send(502, rpc_error(msg.get("id"), -32603, "Home Assistant unreachable"))
            if status in (401, 403):
                # Never hand HA's auth failure to the client: claude.ai would
                # treat a 401 as "connector needs re-authentication".
                status = 502
                return self.send(502, rpc_error(msg.get("id"), -32603, "Home Assistant rejected the proxy's token"))
            if method == "tools/list" and status == 200 and ctype.startswith("application/json"):
                data = rewrite_tools(data)
            self.send(status, data, ctype or "application/json")
        finally:
            log(http="POST", path=urllib.parse.urlsplit(self.path).path, rpc=method, tool=tool,
                status=status, ms=round((time.monotonic() - start) * 1000))


if __name__ == "__main__":
    log(msg="ha-proxy start", upstream=f"{HA_URL.scheme}://{HA_URL.netloc}{HA_PATH}",
        blocked=len(BLOCKED), ha_token=bool(HA_TOKEN))
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
