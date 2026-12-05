"""A stdio MCP server for one AppWorld app, as serve.py starts each server of a servers.json (AppWorld stage 2): tools/call
<api> goes to the task's world (eval/appworld_world.py at $AW_URL) as apis.<app>.<api>(**arguments), so serve.py's own
request loop, unmodified, sits between the agent and AppWorld. Stdlib only.  python3 -I appworld_shim.py <app>"""
import json
import os
import sys
import urllib.request


def post(path, body):
    req = urllib.request.Request(os.environ["AW_URL"] + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.load(e)


app = sys.argv[1]
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    m, p = msg["method"], msg.get("params") or {}
    if m == "initialize":
        result = {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                  "serverInfo": {"name": f"appworld-{app}", "version": "0.1"}}
    elif m == "tools/list":
        result = {"tools": []}  # the catalog is in the store; serve.py only calls
    elif m == "tools/call":
        out = post("/call", {"app": app, "api": p["name"], "args": p.get("arguments") or {}})
        text = out.get("text", out.get("error", ""))
        result = {"content": [{"type": "text", "text": text}], "isError": "error" in out or text.startswith("Execution failed")}
    else:
        result = {}
    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
