#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["relate-db==1.5.0"]
# ///
"""Toolgraph hook for Claude Code: the graph on every MCP tool call, even when the agent never calls find_tools.

PreToolUse (mcp__<server>__<tool>, or mcp__toolgraph__call_tool with name server.tool): the tool's required DEPENDS_ON
prerequisites not run yet in this session (and theirs), and the store facts saying it fails on this setup, as additionalContext,
one line each with the edge's reason. A fact for any request ('*') also denies the call (TOOLGRAPH_DENY=off: context
only). PostToolUse / PostToolUseFailure: the call goes to ~/.toolgraph/sessions/<session_id>.jsonl; a failure a store
fact covers gets the tool to call instead. Same rules as serve.py (needs_first, failing, failure_notes), read here with
plain Cypher so the plugin needs only relate-db, not the repo.

Store: TOOLGRAPH_STORE, else the plugin's `store` option, else what `toolgraph init` wrote
(~/.toolgraph/claude-code.rl, claude-code-user.rl), else the repo's stores/large.rl. Any error: exit 0, no output.

  python plugin/hooks/guard.py < payload.json     # what Claude Code runs
  python plugin/hooks/guard.py check              # self-test
"""
import json
import os
import re
import sys
from pathlib import Path

HOME = Path.home()
SESSIONS = HOME / ".toolgraph" / "sessions"
REPO = Path(__file__).resolve().parents[2]
STORES = [HOME / ".toolgraph/claude-code.rl", HOME / ".toolgraph/claude-code-user.rl", REPO / "stores/large.rl",
          HOME / ".claude/plugins/marketplaces/toolgraph/stores/large.rl"]  # the marketplace's clone of the repo

TOOL = """MATCH (t:Tool) WHERE t.name = $n OR ($srv ENDS WITH '_' + t.server AND t.name = t.server + '.' + $tool)
RETURN t.name AS t LIMIT 1"""  # plugin servers: mcp__plugin_<plugin>_<server>__<tool>
NEEDS = """MATCH (:Tool {name: $n})-[d:DEPENDS_ON]->(p:Tool) WHERE coalesce(d.kind, '') <> 'fix' AND d.required IS NOT NULL
AND d.required AND p.name <> $n RETURN p.name AS p, d.reason AS why ORDER BY p"""
FACTS = """MATCH (a:Tool)-[d:DEPENDS_ON {kind: 'fix'}]->(b:Tool) WHERE a.name IN $ns AND d.instead_for IS NOT NULL
RETURN a.name AS a, b.name AS b, d.instead_for AS w, d.instead_why AS why ORDER BY a, b"""


def store():
    given = os.environ.get("TOOLGRAPH_STORE") or os.environ.get("CLAUDE_PLUGIN_OPTION_STORE")
    return given or next((str(p) for p in STORES if p.exists()), None)


def words(text):
    return {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", str(text).lower().replace("_", " "))}


def called(hook):
    """(server, tool, arguments) of an MCP call, or None. Through the toolgraph proxy: the tool call_tool runs."""
    name, args = hook.get("tool_name") or "", hook.get("tool_input") or {}
    server, _, tool = name.removeprefix("mcp__").partition("__")
    if not name.startswith("mcp__") or not tool:
        return None
    if server == "toolgraph":
        inner = str(args.get("name") or "").removeprefix("mcp__toolgraph__").removeprefix("mcp__") if tool == "call_tool" else ""
        server, _, tool = inner.partition(".") if "." in inner else inner.partition("__")
        args = {k: v for k, v in args.items() if k != "name"}
        if not tool:
            return None
    return server, tool, args


def done(session):
    """Tools that ran without error in this session."""
    path = SESSIONS / f"{session}.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []
    return {r["tool"] for r in rows if r.get("ok")}


def facts(db, names):
    return [r for r in db.execute(FACTS, {"ns": list(names)}) if {"a", "b"} <= set(r.keys())]


def matches(fact, args):
    """A store fact applies: for any request ('*'), or one of its words is in the call's arguments."""
    w = fact["w"] or []
    return "*" in w or bool(words(" ".join(w)) & words(json.dumps(args)))


def before(db, name, args, session):
    """PreToolUse: (context lines, deny reason or None)."""
    lines, deny = [], None
    for f in facts(db, [name]):
        if matches(f, args):
            lines.append(f"Toolgraph: not a step: {name} - {f['why']}: call {f['b']} instead.")
            deny = deny or ("*" in (f["w"] or []) and lines[-1])
    ran, seen, todo, steps = done(session), {name}, [name], []
    while todo:  # required steps not run yet, then theirs (a step that ran needs nothing more), 8 at most
        n = todo.pop(0)
        need = [(r["p"], " ".join(str(r["why"] or "").split())) for r in db.execute(NEEDS, {"n": n}) if "p" in r.keys()]
        fails = {f["a"]: f["b"] for f in facts(db, [p for p, _ in need]) if "*" in (f["w"] or [])}
        for p, why in need:
            q, why = (fails[p], f"in place of {p}, which fails here: {why}") if p in fails else (p, why)
            if q not in ran and q not in seen:
                seen.add(q)
                steps.append(f"Toolgraph: {n} needs {q} first, not called yet in this session ({why}).")
                todo += [q] if len(steps) < 8 else []
    lines += steps[::-1]  # run order: the deepest step first
    return lines, deny


def after(db, name, args):
    """PostToolUseFailure: the tools a store fact says do the failed call's operation here."""
    return [f"Toolgraph: {f['why']}. Call {f['b']} instead." for f in facts(db, [name]) if matches(f, args)]


def failed(hook):
    if hook.get("hook_event_name") == "PostToolUseFailure":
        return True
    r = hook.get("tool_response")
    return isinstance(r, dict) and bool(r.get("isError"))


def run(hook):
    """The hook's JSON output for one payload, or None."""
    import relate
    event, session, got = hook.get("hook_event_name"), str(hook.get("session_id") or "none"), called(hook)
    path = store()
    if not got or not path or not Path(path).exists() or "/" in session:
        return None
    server, tool, args = got
    db = relate.connect(path, read_only=True)
    row = next(iter(db.execute(TOOL, {"n": f"{server}.{tool}", "srv": server, "tool": tool})), None)
    if row is None:
        return None
    name = row["t"]
    if event == "PreToolUse":
        lines, deny = before(db, name, args, session)
        out = {"hookEventName": event, **({"additionalContext": "\n".join(lines)} if lines else {})}
        if deny and os.environ.get("TOOLGRAPH_DENY", "on") != "off":
            out.update(permissionDecision="deny", permissionDecisionReason=deny)
        return {"hookSpecificOutput": out} if len(out) > 1 else None
    if event in ("PostToolUse", "PostToolUseFailure"):
        bad = failed(hook)
        SESSIONS.mkdir(parents=True, exist_ok=True)
        with open(SESSIONS / f"{session}.jsonl", "a") as f:
            f.write(json.dumps({"tool": name, "ok": not bad}) + "\n")
        lines = after(db, name, args) if bad else []
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": "\n".join(lines)}} if lines else None
    return None


def check():
    import tempfile
    import time
    global SESSIONS
    SESSIONS = Path(tempfile.mkdtemp())
    os.environ["TOOLGRAPH_STORE"] = str(REPO / "stores/large.rl")

    def hook(event, tool, session="s1", **extra):
        t0 = time.perf_counter()
        out = run({"hook_event_name": event, "session_id": session, "tool_name": tool, "tool_input": extra.pop("args", {}), **extra})
        ms.append((time.perf_counter() - t0) * 1000)
        return out

    ms = []
    pre = lambda out: (out or {}).get("hookSpecificOutput", {}).get("additionalContext", "")
    # large.rl (the default store): list_tables is a required step of describe_table (it gives table_name)
    got = pre(hook("PreToolUse", "mcp__sqlite__describe_table", args={"table_name": "products"}))
    assert got == ("Toolgraph: sqlite.describe_table needs sqlite.list_tables first, not called yet in this session "
                   "(Produces the table_name value needed by sqlite.describe_table)."), got
    # through the toolgraph proxy: call_tool's name is the tool
    got = pre(hook("PreToolUse", "mcp__toolgraph__call_tool", args={"name": "sqlite.describe_table", "table_name": "x"}))
    assert "needs sqlite.list_tables first" in got, got
    assert hook("PreToolUse", "mcp__toolgraph__find_tools", args={"task": "x"}) is None
    assert hook("PreToolUse", "mcp__nosuch__tool") is None and hook("PreToolUse", "Bash", args={"command": "ls"}) is None
    # neo4j3.rl: write_query needs describe_table (the real columns), which needs list_tables; large.rl marks both
    # edges of write_query optional, so there its calls get no line
    os.environ["TOOLGRAPH_STORE"] = str(REPO / "stores/neo4j3.rl")
    q = {"query": "INSERT INTO products (name, price) VALUES ('Graph Mug', 12)"}
    got = pre(hook("PreToolUse", "mcp__sqlite__write_query", "s2", args=q)).splitlines()
    assert got[0].startswith("Toolgraph: sqlite.describe_table needs sqlite.list_tables first, not called yet"), got
    assert got[1].startswith("Toolgraph: sqlite.write_query needs sqlite.describe_table first, not called yet"), got
    hook("PostToolUse", "mcp__sqlite__list_tables", "s2", tool_response=[{"type": "text", "text": "products"}])
    got = pre(hook("PreToolUse", "mcp__sqlite__write_query", "s2", args=q))
    assert "list_tables" not in got and "needs sqlite.describe_table first" in got, got
    hook("PostToolUseFailure", "mcp__sqlite__describe_table", "s2", error="no such table")  # a failed call is no step
    assert "needs sqlite.describe_table first" in pre(hook("PreToolUse", "mcp__sqlite__write_query", "s2", args=q))
    hook("PostToolUse", "mcp__sqlite__describe_table", "s2", tool_response=[{"type": "text", "text": "name TEXT"}])
    assert hook("PreToolUse", "mcp__sqlite__write_query", "s2", args=q) is None
    assert "list_tables" in pre(hook("PreToolUse", "mcp__sqlite__write_query", "s9", args=q))  # another session
    # get_neo4j_schema needs APOC, which Relate lacks (a '*' fact): denied, relate.get_schema named
    out = hook("PreToolUse", "mcp__neo4j-cypher__get_neo4j_schema", "s3")["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and "not a step: neo4j-cypher.get_neo4j_schema" in out["additionalContext"], out
    assert "APOC" in out["permissionDecisionReason"] and "call relate.get_schema instead" in out["permissionDecisionReason"], out
    # a word-scoped fact (write_neo4j_cypher refuses CREATE CONSTRAINT): context only, and only for those words
    write = "mcp__neo4j-cypher__write_neo4j_cypher"
    out = hook("PreToolUse", write, "s3", args={"query": "CREATE CONSTRAINT p FOR (n:Person) REQUIRE n.id IS UNIQUE"})
    assert "permissionDecision" not in out["hookSpecificOutput"] and "call relate.write_cypher instead" in pre(out), out
    assert "relate.write_cypher" not in pre(hook("PreToolUse", write, "s3", args={"query": "CREATE (:Person {id: 1})"}))
    got = pre(hook("PostToolUseFailure", "mcp__neo4j-cypher__get_neo4j_schema", "s3", error="APOC not installed"))
    assert "Call relate.get_schema instead" in got, got
    os.environ["TOOLGRAPH_DENY"] = "off"
    assert "permissionDecision" not in hook("PreToolUse", "mcp__neo4j-cypher__get_neo4j_schema", "s3")["hookSpecificOutput"]
    print(f"guard check: ok, {len(ms)} hook calls, {min(ms):.0f}-{max(ms):.0f} ms each (median {sorted(ms)[len(ms) // 2]:.0f})")


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        check()
        sys.exit(0)
    try:
        out = run(json.load(sys.stdin))
        if out:
            print(json.dumps(out))
    except Exception:
        pass  # never break the session
    sys.exit(0)
