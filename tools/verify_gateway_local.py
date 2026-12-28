import http.client
import json
import os
import sys
import threading
import time
from http.server import ThreadingHTTPServer

MOD_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GP_DIR = os.path.join(os.path.dirname(MOD_DIR), "gamejack-protocol")
if GP_DIR not in sys.path:
    sys.path.insert(0, GP_DIR)

import mcp_http_gateway as gw


def send_req(port, method, path, body=None, headers=None, chunked=False):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        hdrs = dict(headers or {})
        if body is not None:
            raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
            if chunked:
                hdrs["Transfer-Encoding"] = "chunked"
                payload = f"{len(raw):x}\r\n".encode("ascii") + raw + b"\r\n0\r\n\r\n"
            else:
                hdrs["Content-Length"] = str(len(raw))
                payload = raw
        else:
            payload = None
        conn.request(method, path, body=payload, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read().decode("utf-8", "replace")
        sid = resp.getheader("Mcp-Session-Id")
        return resp.status, sid, data
    finally:
        conn.close()


def main():
    tok_path = os.path.join(MOD_DIR, "mcp_token_test.txt")
    gw.CFG.api_key = gw.load_or_create_token(tok_path)
    gw.CFG.gj_uri = "ws://127.0.0.1:8769"
    srv = ThreadingHTTPServer(("127.0.0.1", 0), gw.MCPHttpHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        st, _, d = send_req(port, "GET", "/health")
        print("HEALTH:", st, d)

        st, _, d = send_req(port, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        print("NO_TOKEN:", st, d[:120])

        st, _, d = send_req(
            port, "POST", "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"Authorization": "Bearer wrong_token"},
        )
        print("BAD_TOKEN:", st, d[:120])

        auth = {"Authorization": f"Bearer {gw.CFG.api_key}"}
        st, sid, d = send_req(
            port, "POST", "/mcp",
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "TestClient", "version": "1.0"},
                },
            },
            auth,
        )
        print("INIT:", st, "sid=", sid, d[:200])

        # Test chunked tools/list
        hdrs_sid = dict(auth, **({"Mcp-Session-Id": sid} if sid else {}))
        st, _, d = send_req(
            port, "POST", "/mcp",
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            hdrs_sid,
            chunked=True,
        )
        print("TOOLS_LIST_CHUNKED:", st, "len=", len(d), d[:180])

        # Test join (expected tool error JSON-RPC 200 or 500 when game isn't listening in sandbox, NEVER disconnect)
        st, _, d = send_req(
            port, "POST", "/mcp",
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "gamejack_join", "arguments": {"name": "Test"}}},
            hdrs_sid,
        )
        print("JOIN_NO_GAME:", st, d[:260])

        # Test forced exception inside _do_post_inner -> must return 500 JSON, never drop TCP
        orig = gw.SESSIONS.get_or_create
        gw.SESSIONS.get_or_create = lambda _sid: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            st, _, d = send_req(
                port, "POST", "/mcp",
                {"jsonrpc": "2.0", "id": 4, "method": "initialize", "params": {}},
                auth,
            )
            print("FORCED_ERR_500:", st, d)
        finally:
            gw.SESSIONS.get_or_create = orig
    finally:
        srv.shutdown()
        srv.server_close()
        if os.path.exists(tok_path):
            os.remove(tok_path)


if __name__ == "__main__":
    main()
