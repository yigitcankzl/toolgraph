"""Auto mode (TOOLGRAPH_MODE=auto; PREREG "Hybrid auto mode"): if the running servers' tool definitions fit under a
token budget, serve.py lists every tool directly instead of find_tools / call_tool, and the graph still helps twice:

  - each tool's description ends with the tools it needs first and why, from the store's required DEPENDS_ON edges
    (not stale, fix edges left out): "Needs first: git__git_add (Changes must be staged before a commit can succeed)."
  - a call to a tool name that doesn't exist runs the nearest real tool (same server first, by name, description and
    the call's own arguments), only if the call's arguments fit that tool, and the result says so in its first line:
    "Toolgraph: sqlite.query is not a tool; ran sqlite.read_query instead (nearest tool of sqlite)." Never silent.

Over the budget (or TOOLGRAPH_MODE unset / route): find_tools routing, as before. The budget is in tokens of the tool
definitions as a host sends them, estimated as JSON characters / 4 (TOOLGRAPH_AUTO_BUDGET, default 50,000): the
measured catalogs where all tools in the prompt matched or beat find_tools are 19.7k (126 tools) and 41.5k (157 tools,
Neo4j's servers); at 300 tools (76k) all tools fell behind (RESULTS "Catalog size").

  .venv/bin/python hybrid.py            # self-check -> "hybrid: ok"
"""
import difflib
import json
import os
import re

MODE = os.environ.get("TOOLGRAPH_MODE", "route")  # route: find_tools / call_tool (default); auto: as above
BUDGET = int(os.environ.get("TOOLGRAPH_AUTO_BUDGET", "50000"))
NEEDS = ("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE d.required AND d.stale IS NULL AND coalesce(d.kind, '') <> 'fix' "
         "RETURN a.name AS a, b.name AS b, d.reason AS why ORDER BY a, b")
TOOLS = "MATCH (t:Tool) RETURN t.name AS n, t.description AS d, t.schema AS s ORDER BY n"


def exposed(name):
    """server.tool -> the name a host can take (no dots): server__tool."""
    return name.replace(".", "__", 1)


def hints(db, name_of=exposed):
    """{tool: "Needs first: a (reason); b (reason)."} from the required, non-stale, non-fix edges."""
    out = {}
    for r in db.execute(NEEDS, {}):
        out.setdefault(r["a"], []).append(f"{name_of(r['b'])} ({' '.join(str(r['why'] or '').split())[:160].rstrip('.')})")
    return {a: "Needs first: " + "; ".join(v) + "." for a, v in out.items()}


def definition(name, description, schema, hint=None):
    """One tool as an OpenAI-style function definition (the host's view), the hint on its own last line."""
    text = (description or "")[:1000] + (f"\n{hint}" if hint else "")
    return {"type": "function", "function": {"name": exposed(name), "description": text,
                                             "parameters": schema or {"type": "object", "properties": {}}}}


def tokens(defs):
    return len(json.dumps(defs)) // 4


def catalog(db, servers=None):
    """{server.tool: {"description", "input_schema"}} of the store's tools (only `servers`' tools if given)."""
    return {r["n"]: {"description": r["d"] or "", "input_schema": json.loads(r["s"] or "{}")} for r in db.execute(TOOLS, {})
            if servers is None or r["n"].split(".", 1)[0] in servers}


def listing(db, servers=None, budget=None):
    """Auto mode's tools/list: (catalog, [MCP tool]) with hints, or None if TOOLGRAPH_MODE isn't auto or the
    definitions are over the budget (then find_tools routing)."""
    if MODE != "auto":
        return None
    cat, hint = catalog(db, servers), hints(db)
    defs = [definition(n, t["description"], t["input_schema"], hint.get(n)) for n, t in cat.items()]
    if not defs or tokens(defs) > (BUDGET if budget is None else budget):
        return None
    return cat, [{"name": f["function"]["name"], "description": f["function"]["description"], "inputSchema": f["function"]["parameters"]}
                 for f in defs]


def words(s):
    return set(re.findall(r"[a-z]+", str(s).lower())) - {"a", "an", "the", "of", "to", "in", "on", "and", "or", "for"}


def fit(schema, arguments):
    """True if the arguments hold every property the schema requires."""
    return all(k in arguments for k in (schema or {}).get("required") or [])


def nearest(cat, name, arguments):
    """The real tools nearest to a name that isn't one, best first: the same server's tools if it has any, else all;
    scored by name likeness plus shared words between (name, arguments) and (tool name, description)."""
    n = str(name or "").strip()
    n = n.replace("__", ".", 1) if "." not in n else n
    server, _, tool = n.rpartition(".")
    pool = [t for t in cat if t.split(".", 1)[0].lower() == server.lower()] or list(cat)
    asked = words(tool.replace("_", " ") + " " + json.dumps(arguments)[:500])
    score = lambda t: (difflib.SequenceMatcher(None, tool.lower(), t.split(".", 1)[1].lower()).ratio()
                       + len(asked & words(t.replace("_", " ") + " " + cat[t]["description"])) / max(len(asked), 1))
    return [t for t in sorted(pool, key=score, reverse=True) if score(t) >= 0.5], server  # 0.5: not just any tool


def redirect(cat, name, arguments):
    """(real tool, arguments, note) for a tool name that isn't in the catalog; ValueError if no near tool takes these
    arguments (the message names the nearest ones)."""
    arguments = arguments if isinstance(arguments, dict) else {}
    ranked, server = nearest(cat, name, arguments)
    known = lambda t: set(arguments) <= set((cat[t]["input_schema"] or {}).get("properties") or {})
    for t in sorted(ranked[:3], key=lambda t: not known(t)):  # a tool that knows every argument first (stable: by score)
        if fit(cat[t]["input_schema"], arguments):
            where = f"nearest tool of {server}" if t.split(".", 1)[0].lower() == server.lower() else "nearest tool in the catalog"
            return t, arguments, f"Toolgraph: {name} is not a tool; ran {t} instead ({where})."
    raise ValueError(f"{name!r} is not a tool" + (f", and the nearest tools don't take these arguments: {', '.join(ranked[:3])}." if ranked else "."))


def route(cat, name, arguments):
    """A direct tool call in auto mode -> (real tool, arguments, note or None): serve.tolerant's resolution (host
    prefixes, case, JSON-text arguments) first, else the nearest tool. ValueError for an ambiguous or empty name."""
    import serve
    schemas = {k: v["input_schema"] for k, v in cat.items()}
    try:
        n, args = serve.tolerant(schemas, name, arguments)
        return n, args, None
    except ValueError as e:
        if "is not a tool" not in str(e):
            raise
    t, args, note = redirect(cat, name, serve.coerce({}, arguments))
    return t, serve.coerce(cat[t]["input_schema"], args), note


def noted(out, note):
    """The server's result with the redirect note as its first line."""
    return {**out, "content": [{"type": "text", "text": note}] + list(out.get("content") or [])} if note else out


if __name__ == "__main__":
    cat = {"sqlite.read_query": {"description": "Execute a SELECT query on the SQLite database",
                                 "input_schema": {"properties": {"query": {"type": "string"}}, "required": ["query"]}},
           "sqlite.write_query": {"description": "Execute an INSERT, UPDATE, or DELETE query on the SQLite database",
                                  "input_schema": {"properties": {"query": {"type": "string"}}, "required": ["query"]}},
           "sqlite.list_tables": {"description": "List all tables in the SQLite database", "input_schema": {"properties": {}}},
           "git.git_add": {"description": "Adds file contents to the staging area",
                           "input_schema": {"properties": {"repo_path": {}, "files": {"type": "array"}}, "required": ["repo_path", "files"]}},
           "git.git_status": {"description": "Shows the working tree status",
                              "input_schema": {"properties": {"repo_path": {}}, "required": ["repo_path"]}},
           "postgres.query": {"description": "Run a read-only SQL query", "input_schema": {"properties": {"sql": {}}, "required": ["sql"]}}}
    got = route(cat, "sqlite__query", {"query": "SELECT count(*) FROM items"})
    assert got[:2] == ("sqlite.read_query", {"query": "SELECT count(*) FROM items"}) and "ran sqlite.read_query instead (nearest tool of sqlite)" in got[2], got
    assert route(cat, "sqlite.query", {"query": "UPDATE items SET cost = 8.5"})[0] == "sqlite.write_query"
    assert route(cat, "SQLITE__READ_QUERY", {"query": "SELECT 1"}) == ("sqlite.read_query", {"query": "SELECT 1"}, None)
    assert route(cat, "git.git_stage", {"repo_path": "/r", "files": '["a"]'})[:2] == ("git.git_add", {"repo_path": "/r", "files": ["a"]})
    try:
        route(cat, "git.git_push", {"remote": "origin"})
        raise AssertionError("pushed")
    except ValueError as e:
        assert "nearest tools don't take these arguments" in str(e), e
    assert route(cat, "mysql.query", {"sql": "SELECT 1"})[0] == "postgres.query"  # no such server: the whole catalog
    assert noted({"content": [{"type": "text", "text": "r"}]}, "n")["content"][0]["text"] == "n" and noted({"x": 1}, None) == {"x": 1}
    edges = type("DB", (), {"execute": lambda self, q, p: [{"a": "git.git_commit", "b": "git.git_add", "why": "Changes must be  staged."},
                                                          {"a": "git.git_commit", "b": "git.git_status", "why": None}]})()
    assert hints(edges) == {"git.git_commit": "Needs first: git__git_add (Changes must be staged); git__git_status ()."}, hints(edges)
    d = definition("git.git_commit", "Records changes", {}, "Needs first: x.")
    assert d["function"]["name"] == "git__git_commit" and d["function"]["description"] == "Records changes\nNeeds first: x."
    import relate
    from pathlib import Path
    with relate.connect(str(Path(__file__).resolve().parent / "stores/large.rl"), read_only=True) as db:
        h = hints(db)
        assert h["git.git_commit"].startswith("Needs first: git__git_add (Changes must be staged") and "sqlite.write_query" not in h, h["git.git_commit"]
        real = catalog(db)  # the logged misses of the all-tools runs (RESULTS "New domains"; gpt-oss's leaked channel tag)
        assert route(real, "sqlite__query", {"query": "SELECT label FROM items"})[0] == "sqlite.read_query"
        assert route(real, "sqlite.query", {"query": "UPDATE items SET cost = 8.5 WHERE sku = 'A-101'"})[0] == "sqlite.write_query"
        assert route(real, "filesystem.list_directory<|channel|>commentary", {"path": "/tmp"})[0] == "filesystem.list_directory"
        MODE = "auto"
        cat, tools = listing(db, ["git", "sqlite"])
        assert len(tools) == len(cat) and all("__" in t["name"] for t in tools) and listing(db, budget=100) is None
        MODE = "route"
        assert listing(db) is None
    print("hybrid: ok")
