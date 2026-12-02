"""Toolgraph MCP server: the agent sees two tools instead of every tool of every server.

  find_tools(task)            -> the tools for the task, prerequisites first, with why each is needed (from Relate)
  call_tool(name, arguments)  -> runs "server.tool" on the real MCP server

  .venv/bin/python serve.py servers.json demo.rl
"""
import json
import sys
from graphlib import CycleError, TopologicalSorter

import relate

import toolgraph as tg
from mcp_tools import Session

tg.V = "v2"  # final retrieval settings (two-hop closure)

FIND = {"name": "find_tools", "description": (
    "Find the tools needed for a task. Returns them in the order to run them: prerequisites (lookups, checks, "
    "validations) first, each with its input schema and why it is needed. Call this before call_tool."),
        "inputSchema": {"type": "object", "properties": {"task": {"type": "string", "description": "What you want to do"}},
                        "required": ["task"]}}
CALL = {"name": "call_tool", "description": "Run a tool returned by find_tools, by its full name (server.tool).",
        "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}, "arguments": {"type": "object"}},
                        "required": ["name"]}}


def find_tools(db, task):
    names = tg.find(db, task)
    rows = {r["name"]: r for r in db.execute(
        "MATCH (t:Tool) WHERE t.name IN $n OPTIONAL MATCH (t)-[d:DEPENDS_ON]->(p:Tool) WHERE p.name IN $n "
        "RETURN t.name AS name, t.description AS description, t.schema AS schema, "
        "collect(CASE WHEN p IS NULL THEN NULL ELSE {tool: p.name, reason: d.reason} END) AS needs", {"n": names})}
    try:  # prerequisites before the tools that need them
        order = list(TopologicalSorter({n: [x["tool"] for x in rows[n]["needs"] if x] for n in names if n in rows}).static_order())
    except CycleError:
        order = list(reversed(names))
    return [{"name": n, "role": "main" if n == names[0] else "prerequisite", "description": rows[n]["description"][:300],
             "input_schema": json.loads(rows[n]["schema"] or "{}"), "needs": [x for x in rows[n]["needs"] if x]}
            for n in order if n in rows]


def main(servers_path, store):
    db = relate.connect(store, read_only=True)
    specs = json.load(open(servers_path))["mcpServers"]
    sessions = {}

    def call(name, arguments):
        server, tool = name.split(".", 1)
        if server not in sessions:
            sessions[server] = Session(server, specs[server])
        return sessions[server].request("tools/call", {"name": tool, "arguments": arguments or {}})

    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        try:
            m, p = msg["method"], msg.get("params") or {}
            if m == "initialize":
                result = {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                          "serverInfo": {"name": "toolgraph", "version": "0.1"}}
            elif m == "tools/list":
                result = {"tools": [FIND, CALL]}
            elif m == "tools/call" and p["name"] == "find_tools":
                result = {"content": [{"type": "text", "text": json.dumps(find_tools(db, p["arguments"]["task"]), indent=1)}]}
            elif m == "tools/call" and p["name"] == "call_tool":
                result = call(p["arguments"]["name"], p["arguments"].get("arguments"))
            elif m == "ping":
                result = {}
            else:
                raise ValueError(f"unknown method {m}")
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": result}
        except Exception as e:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32000, "message": str(e)[:500]}}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
