"""Talk to real MCP servers over stdio JSON-RPC (stdlib only).

  .venv/bin/python mcp_tools.py servers.json > catalog.json     # list every server's tools
servers.json uses the usual {"mcpServers": {"name": {"command": ..., "args": [...], "env": {...}}}} shape.
"""
import json
import os
import subprocess
import sys


class Session:
    def __init__(self, name, spec):
        self.name, self.next_id = name, 1
        self.p = subprocess.Popen([spec["command"], *spec.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, env={**os.environ, **spec.get("env", {})})
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "toolgraph", "version": "0.1"}})
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def send(self, msg):
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()

    def request(self, method, params):
        self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError(f"{self.name}: server exited")
            reply = json.loads(line)
            if reply.get("id") == self.next_id:
                if "error" in reply:
                    raise RuntimeError(f"{self.name}: {reply['error'].get('message')}")
                return reply["result"]

    def tools(self):
        tools, cursor = [], None
        while True:
            r = self.request("tools/list", {"cursor": cursor} if cursor else {})
            tools += r["tools"]
            cursor = r.get("nextCursor")
            if not cursor:
                return tools

    def close(self):
        self.p.kill()


def catalog_entry(server, t):
    schema = t.get("inputSchema") or {}
    return {"server": server, "name": t["name"], "description": (t.get("description") or "").strip(),
            "parameters": [{"name": k, "type": v.get("type"), "description": v.get("description", "")}
                           for k, v in schema.get("properties", {}).items()],
            "input_schema": schema}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = []
    for name, spec in json.load(open(sys.argv[1]))["mcpServers"].items():
        try:
            s = Session(name, spec)
            got = [catalog_entry(name, t) for t in s.tools()]
            s.close()
            print(f"{name}: {len(got)} tools", file=sys.stderr)
            out += got
        except Exception as e:
            print(f"{name}: failed ({e})", file=sys.stderr)
    json.dump(out, sys.stdout, indent=1)
