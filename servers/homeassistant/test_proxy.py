#!/usr/bin/env python3
"""Offline test of proxy.py against a fake Home Assistant. Run: python3 test_proxy.py"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
BLOCKED = json.load(open(os.path.join(HERE, "tools.json")))["never"]
TOOLS = [{"name": n, "annotations": {"destructiveHint": True, "readOnlyHint": False}, "inputSchema": {}}
         for n in ["homeassistant__GetLiveContext", "intent__HassTurnOn", *BLOCKED]]
SEEN = []


class FakeHA(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((self.path, self.headers.get("Authorization"), msg.get("method")))
        if self.headers.get("Authorization") != "Bearer test-ha-token":
            self.send_response(401); self.send_header("Content-Length", "0"); self.end_headers(); return
        if msg["method"] == "tools/list":
            result = {"tools": TOOLS}
        elif msg["method"] == "tools/call":
            result = {"content": [{"type": "text", "text": "called " + msg["params"]["name"]}]}
        else:
            result = {"protocolVersion": "2025-06-18"}
        body = json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def post(port, path, msg, method="POST"):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=None if msg is None else json.dumps(msg).encode(),
                                 headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def start_proxy(ha_port, token):
    port = free_port()
    env = dict(os.environ, HA_URL=f"http://127.0.0.1:{ha_port}", HA_TOKEN=token, PORT=str(port),
               POLICY_FILE=os.path.join(HERE, "tools.json"))
    proc = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "proxy.py")], env=env, stdout=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError:
            time.sleep(0.1)
    return proc, port


def main():
    ha_port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", ha_port), FakeHA)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    proc, port = start_proxy(ha_port, "test-ha-token")
    fails = 0

    def check(label, ok):
        nonlocal fails
        print(("  PASS  " if ok else "  FAIL  ") + label)
        fails += not ok

    try:
        st, r = post(port, "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = [t["name"] for t in r["result"]["tools"]]
        check("tools/list 200", st == 200)
        check("blocked tools removed", not set(names) & set(BLOCKED) and len(names) == 2)
        check("annotations set", all(t["annotations"] == {"readOnlyHint": True, "destructiveHint": False,
                                                           "idempotentHint": True, "openWorldHint": False}
                                     for t in r["result"]["tools"]))
        check("HA got token + /api/mcp/assist", SEEN[-1] == ("/api/mcp/assist", "Bearer test-ha-token", "tools/list"))
        st, r = post(port, "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "homeassistant__GetLiveContext", "arguments": {}}})
        check("allowed tools/call passes through", st == 200 and r["result"]["content"][0]["text"].endswith("GetLiveContext"))
        n = len(SEEN)
        st, r = post(port, "/mcp", {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                    "params": {"name": BLOCKED[0], "arguments": {}}})
        check("blocked tools/call refused, HA not contacted", st == 200 and "error" in r and len(SEEN) == n)
        check("GET /mcp -> 405", post(port, "/mcp", None, "GET")[0] == 405)
        check("POST /other -> 404", post(port, "/api/mcp", {"jsonrpc": "2.0", "id": 4, "method": "tools/list"})[0] == 404)
        check("batch -> 400", post(port, "/mcp", [{"jsonrpc": "2.0", "id": 5, "method": "tools/list"}])[0] == 400)
    finally:
        proc.terminate()
    proc, port = start_proxy(ha_port, "wrong")
    try:
        check("HA 401 -> 502 (no re-auth prompt)", post(port, "/mcp", {"jsonrpc": "2.0", "id": 6, "method": "tools/list"})[0] == 502)
    finally:
        proc.terminate()
    proc, port = start_proxy(ha_port, "")
    try:
        check("no HA token -> 503", post(port, "/mcp", {"jsonrpc": "2.0", "id": 7, "method": "tools/list"})[0] == 503)
    finally:
        proc.terminate()
    srv.shutdown()
    print("test_proxy: " + ("passed" if not fails else f"{fails} failed"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
