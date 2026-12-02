"""List the tools of real MCP servers (stdio JSON-RPC, stdlib only).

  .venv/bin/python mcp_tools.py servers.json > catalog.json
servers.json uses the usual {"mcpServers": {"name": {"command": ..., "args": [...], "env": {...}}}} shape.
"""
import json
import os
import subprocess
import sys


def list_tools(name, spec):
    p = subprocess.Popen([spec["command"], *spec.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, env={**os.environ, **spec.get("env", {})})

    def rpc(msg):
        p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()
        while "id" in msg:  # notifications get no reply
            line = p.stdout.readline()
            if not line:
                raise RuntimeError("server exited")
            reply = json.loads(line)
            if reply.get("id") == msg["id"]:
                return reply

    try:
        rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "toolgraph", "version": "0.1"}}})
        rpc({"jsonrpc": "2.0", "method": "notifications/initialized"})
        tools, cursor = [], None
        while True:
            r = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {"cursor": cursor} if cursor else {}})["result"]
            tools += r["tools"]
            cursor = r.get("nextCursor")
            if not cursor:
                break
    finally:
        p.kill()
    return [{"server": name, "name": t["name"], "description": (t.get("description") or "").strip(),
             "parameters": [{"name": k, "type": v.get("type"), "description": v.get("description", "")}
                            for k, v in (t.get("inputSchema") or {}).get("properties", {}).items()]} for t in tools]


if __name__ == "__main__":
    out = []
    for name, spec in json.load(open(sys.argv[1]))["mcpServers"].items():
        try:
            got = list_tools(name, spec)
            print(f"{name}: {len(got)} tools", file=sys.stderr)
            out += got
        except Exception as e:
            print(f"{name}: failed ({e})", file=sys.stderr)
    json.dump(out, sys.stdout, indent=1)
