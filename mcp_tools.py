"""Talk to real MCP servers over stdio JSON-RPC (stdlib only).

  .venv/bin/python mcp_tools.py servers.json > catalog.json     # list every server's tools
  .venv/bin/python mcp_tools.py call servers.json git.git_status '{"repo_path": "."}'   # run one tool, print its text
servers.json uses the usual {"mcpServers": {"name": {"command": ..., "args": [...], "env": {...}}}} shape.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys


SKILLS_EXT = "io.modelcontextprotocol/skills"  # Skills over MCP (SEP-2640)


class Session:
    def __init__(self, name, spec, skills=False):
        self.name, self.next_id = name, 1
        self.p = subprocess.Popen([spec["command"], *spec.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, env={**os.environ, **spec.get("env", {})},
                                  start_new_session=True)  # its own group: close() also stops what a launcher (uvx, npx) started
        self.info = self.request("initialize", {"protocolVersion": "2025-06-18",
                                                "capabilities": {"extensions": {SKILLS_EXT: {}}} if skills else {},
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

    def skills(self):
        """skills/list entries (SEP-2640), [] when the server doesn't declare the extension."""
        if SKILLS_EXT not in (self.info.get("capabilities") or {}).get("extensions", {}):
            return []
        out, cursor = [], None
        while True:
            r = self.request("skills/list", {"cursor": cursor} if cursor else {})
            out += r["skills"]
            cursor = r.get("nextCursor")
            if not cursor:
                return out

    def read_skill(self, uri):
        """(skills/get entry, SKILL.md text), the text checked against the entry's sha256 digest and size."""
        entry = self.request("skills/get", {"uri": uri})["skill"]
        c = self.request("resources/read", {"uri": uri})["contents"][0]
        data = c["text"].encode() if "text" in c else base64.b64decode(c["blob"])
        want = next((r for r in entry["resources"] if r["uri"] == uri), None) if isinstance(entry["resources"], list) else None
        if want and (want["size"] != len(data) or want["digest"] != "sha256:" + hashlib.sha256(data).hexdigest()):
            raise RuntimeError(f"{self.name}: {uri} does not match its digest")
        return entry, data.decode()

    def close(self):
        try:
            os.killpg(self.p.pid, 9)
        except ProcessLookupError:
            pass
        self.p.wait()


def catalog_entry(server, t):
    schema = t.get("inputSchema") or {}
    return {"server": server, "name": t["name"], "description": (t.get("description") or "").strip(),
            "parameters": [{"name": k, "type": v.get("type"), "description": v.get("description", "")}
                           for k, v in schema.get("properties", {}).items()],
            "input_schema": schema}


def fetch(specs, timeout=120):
    """(catalog entries, names of the servers that answered): every server asked at once; one that fails or gives no
    answer within timeout seconds is skipped with one line on stderr."""
    import threading
    import time
    got = {}

    def ask(name, spec):
        try:
            s = Session(name, spec)
            got[name] = [catalog_entry(name, t) for t in s.tools()]
            s.close()
        except Exception as e:
            got[name] = e

    threads = [threading.Thread(target=ask, args=item, daemon=True) for item in specs.items()]
    for t in threads:
        t.start()
    end = time.time() + timeout
    for t in threads:
        t.join(max(0, end - time.time()))
    for name in specs:
        r = got.get(name, TimeoutError(f"no answer in {timeout} s"))
        print(f"{name}: {len(r)} tools" if isinstance(r, list) else f"{name}: failed ({r}), skipped", file=sys.stderr)
    ok = [n for n in specs if isinstance(got.get(n), list)]
    return [e for n in ok for e in got[n]], ok


if __name__ == "__main__":
    cat = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalogs")  # a bare servers.<name>.json: catalogs/ (as
    sys.argv[1:3] = [a if os.path.exists(a) or not os.path.isfile(os.path.join(cat, a)) else os.path.join(cat, a) for a in sys.argv[1:3]]  # toolgraph.locate)
    if len(sys.argv) in (4, 5) and sys.argv[1] == "call":  # call <servers.json> <server.tool> ['{json arguments}']
        server, tool = sys.argv[3].split(".", 1)
        s = Session(server, json.load(open(sys.argv[2]))["mcpServers"][server])
        r = s.request("tools/call", {"name": tool, "arguments": json.loads(sys.argv[4]) if len(sys.argv) == 5 else {}})
        s.close()
        print("\n".join(c["text"] if c.get("type") == "text" else json.dumps(c) for c in r.get("content", [])))
        sys.exit(1 if r.get("isError") else 0)
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    json.dump(fetch(json.load(open(sys.argv[1]))["mcpServers"])[0], sys.stdout, indent=1)
