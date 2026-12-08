#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["relate-db==1.5.0", "sqlglot==30.38.0"]
# ///
"""Toolgraph hook for Claude Code: the graph on every MCP tool call, even when the agent never calls find_tools.

PreToolUse (mcp__<server>__<tool>, or mcp__toolgraph__call_tool with name server.tool): the tool's required DEPENDS_ON
prerequisites not run yet in this session (and theirs), and the store facts saying it fails on this setup, as additionalContext,
one line each with the edge's reason. A fact for any request ('*') also denies the call (TOOLGRAPH_DENY=off: context
only). PostToolUse / PostToolUseFailure: the call goes to ~/.toolgraph/sessions/<session_id>.jsonl; a failure a store
fact covers gets the tool to call instead. Same rules as serve.py (needs_first, failing, failure_notes), read here with
plain Cypher so the plugin needs only relate-db, not the repo.

Skills (memory.py's experience memory): before a call that one of a skill's AntiPatterns covers (same tool, a step it
failed without has not run in this session), the failure and the skill's steps; SessionStart lists the accepted skills.

Store: TOOLGRAPH_STORE, else the plugin's `store` option, else what `toolgraph init` wrote
(~/.toolgraph/claude-code.rl, claude-code-user.rl), else the repo's stores/large.rl. Memory: TOOLGRAPH_MEMORY (a path;
"off" as for serve.py), else the plugin's `memory` option, else <store>.memory.rl as serve.py writes it; none: no
skills. Any error: exit 0, no output.

Environment (datagraph.Env, <store>.env.rl as serve.py writes it; TOOLGRAPH_ENV=off: not read): what the listing tools
returned in past sessions, fresh listings only (a stale one, after a CREATE TABLE or a file write, says nothing). Before
a call on a server with fresh listings, one line of its tables (with columns when described) and folders, 600 characters
at most, as find_tools gives it; a write whose SQL names a table the listing lacks, or a read of a path in a listed
folder that the listing lacks, gets a note. The write is denied (as serve.py refuses it), once: the same call again
goes through, said so (TOOLGRAPH_DENY=off: a note only). PostToolUse on a direct MCP call (not through the proxy) puts
the result into that environment graph as serve.py would, so the plugin alone builds it. SessionStart: one line per
such server, after the skills.
Then the session handoff: the line of the last serve.py session that changed something or left a call failing.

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
MARKET = HOME / ".claude/plugins/marketplaces/toolgraph"  # the marketplace's clone of the repo
# the repo's code (datagraph.py): beside this file in a clone, else the marketplace's clone (an install copies plugin/ only)
CODE = next((d for d in (REPO, MARKET) if (d / "datagraph.py").exists()), REPO)
STORES = [HOME / ".toolgraph/claude-code.rl", HOME / ".toolgraph/claude-code-user.rl", REPO / "stores/large.rl",
          MARKET / "stores/large.rl"]

TOOL = """MATCH (t:Tool) WHERE t.name = $n OR ($srv ENDS WITH '_' + t.server AND t.name = t.server + '.' + $tool)
RETURN t.name AS t LIMIT 1"""  # plugin servers: mcp__plugin_<plugin>_<server>__<tool>
NEEDS = """MATCH (:Tool {name: $n})-[d:DEPENDS_ON]->(p:Tool) WHERE coalesce(d.kind, '') <> 'fix' AND d.required IS NOT NULL
AND d.required AND p.name <> $n RETURN p.name AS p, d.reason AS why ORDER BY p"""
FACTS = """MATCH (a:Tool)-[d:DEPENDS_ON {kind: 'fix'}]->(b:Tool) WHERE a.name IN $ns AND d.instead_for IS NOT NULL
RETURN a.name AS a, b.name AS b, d.instead_for AS w, d.instead_why AS why ORDER BY a, b"""
# memory store: a skill's anti-patterns for a tool, accepted skills first, then the latest failure
AVOIDS = """MATCH (s:Skill)-[:AVOIDS]->(a:AntiPattern {tool: $t}) WHERE coalesce(s.status, '') <> 'refused'
OPTIONAL MATCH (a)-[g:GROUNDED_IN]->(r:Run)
RETURN s.name AS s, s.status = 'accepted' AS acc, s.steps AS steps, a.before AS b, a.error AS e, r.id AS run, g.i AS i
ORDER BY acc DESC, r.seq DESC, g.i DESC"""
# environment store: fresh table listings (with columns when described) and fresh folder listings, every server
ENV_TABLES = """MATCH (x:Table)-[:LISTED_BY]->(t:Tool) WHERE t.seen_at IS NOT NULL AND NOT coalesce(t.stale, false)
AND NOT coalesce(x.stale, false) OPTIONAL MATCH (x)-[:HAS_COLUMN]->(c:Column) WITH x, t, c ORDER BY c.name
RETURN x.server AS s, x.name AS n, t.name AS t, t.seen_at AS at, x.described_at AS d, collect(c.name) AS c ORDER BY n"""
ENV_DIRS = """MATCH (d:Dir) WHERE d.seen_at IS NOT NULL AND NOT coalesce(d.stale, false) OPTIONAL MATCH (d)-[:LISTED_BY]->(t:Tool)
WITH d, collect(t.name) AS t OPTIONAL MATCH (d)-[:CONTAINS]->(e) WITH d, t, e ORDER BY e.path
RETURN d.server AS s, d.path AS p, d.seen_at AS at, t, collect([labels(e)[0], e.path]) AS e ORDER BY p"""
HANDOFF = """MATCH (s:Session) WHERE s.id <> $id AND s.handoff IS NOT NULL AND s.handoff <> ''
RETURN s.handoff AS h ORDER BY s.started_at DESC LIMIT 1"""  # the last serve.py session's handoff line, as datagraph.HANDOFF
ENV_BUDGET = 600  # characters, as datagraph.ENV_BUDGET
WRITE_INTO = re.compile(r"^\s*(?:insert\s+(?:or\s+\w+\s+)?into|update|delete\s+from|replace\s+into)\s+[`\"\[]?([\w.]+)", re.I)  # serve.py's
READS = {"read", "get", "head", "tail", "view", "open", "cat", "info", "stat", "list", "directory", "tree", "search", "find"}
ACCEPTED = "MATCH (s:Skill {status: 'accepted'}) RETURN s.name AS n, s.description AS d, s.steps AS st ORDER BY n LIMIT 8"


def store():
    given = os.environ.get("TOOLGRAPH_STORE") or os.environ.get("CLAUDE_PLUGIN_OPTION_STORE")
    return given or next((str(p) for p in STORES if p.exists()), None)


def memory_store(tools):
    given = os.environ.get("TOOLGRAPH_MEMORY", "")
    if given == "off":
        return None
    path = (given if given != "on" else "") or os.environ.get("CLAUDE_PLUGIN_OPTION_MEMORY") or (f"{tools}.memory.rl" if tools else "")
    return path if path and Path(path).exists() else None


def env_store(tools):
    path = f"{tools}.env.rl" if tools and os.environ.get("TOOLGRAPH_ENV", "on") != "off" else ""
    return path if path and Path(path).exists() else None


def open_memory(path):
    """The memory store (or the environment store), read from a copy: serve.py holds it open for writing all session
    (Relate locks it), and a reader holding it would make serve.py's own open fail. Read-only loads the file once, so the
    copy goes right away."""
    import relate
    import shutil
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        shutil.copyfile(path, f"{d}/m.rl")
        return relate.connect(f"{d}/m.rl", read_only=True)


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
        inner = args.get("arguments")  # call_tool's own schema: {name, arguments}
        args = inner if isinstance(inner, dict) else {k: v for k, v in args.items() if k != "name"}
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


def before(db, name, args, ran):
    """PreToolUse: (context lines, deny reason or None)."""
    lines, deny = [], None
    for f in facts(db, [name]):
        if matches(f, args):
            lines.append(f"Toolgraph: not a step: {name} - {f['why']}: call {f['b']} instead.")
            deny = deny or ("*" in (f["w"] or []) and lines[-1])
    seen, todo, steps = {name}, [name], []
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


def avoided(mem, name, ran):
    """PreToolUse, from the memory store: the latest failure of this tool that a skill's AntiPattern recorded, when a
    step it failed without has not run in this session; accepted skills first. At most one finding, two lines."""
    for r in mem.execute(AVOIDS, {"t": name}):
        if set(r["b"] or []) - ran:  # no steps recorded: it failed on its arguments, not on the order
            err = re.split(r"\s*Toolgraph:", str(r["e"] or ""))[0].strip()[:160]
            at = f" (run {r['run']}, call {r['i']})" if r["run"] is not None else ""
            return [f"Toolgraph: last time {name} failed here: {err}{at}.",
                    f"Skill {r['s']}: {' -> '.join(r['steps'] or [])}."]
    return []


def accepted(mem):
    """SessionStart: the accepted skills, one line each."""
    rows = list(mem.execute(ACCEPTED))
    if not rows:
        return None
    return "\n".join(["Toolgraph skills, learned from past runs (memory graph):"]
                     + [f"- {r['n']}: {str(r['d'] or '').split('. ')[0][:140].rstrip('.')}. Steps: {' -> '.join(r['st'] or [])}." for r in rows]
                     + ["The toolgraph MCP server, if connected, serves them (skills/list) and find_tools returns them first."])


def environment(env):
    """{server: (tables, folders)} of the fresh listings in the environment store."""
    out = {}
    for r in env.execute(ENV_TABLES):
        out.setdefault(r["s"], ({}, []))[0].setdefault(r["n"], r)  # a table two listers returned: once
    for r in env.execute(ENV_DIRS):
        out.setdefault(r["s"], ({}, []))[1].append(r)
    return out


def env_line(server, tables, dirs):
    """One line, as datagraph.Env.context: the server's tables (columns when described) and folders, capped."""
    parts = []
    if tables:
        at = max(t["d"] or t["at"] or "" for t in tables.values())
        parts.append(f"{server} tables (environment graph, seen {at}): " + ", ".join(
            n + (f"({', '.join(t['c'])})" if t["c"] else "") for n, t in tables.items()))
    parts += [f"{server} folder {d['p']} (environment graph, seen {d['at']}): " + (", ".join(
        os.path.basename(p) + ("/" if k == "Dir" else "") for k, p in d["e"] if p) or "empty") for d in dirs]
    text = "; ".join(parts)
    return text if len(text) <= ENV_BUDGET else text[:ENV_BUDGET - 3] + "..."


def env_notes(tool, args, tables, dirs):
    """(notes, deny reason or None): a write into a table the fresh listing lacks is denied, as serve.py's provenance
    refuses it (run() lets the same call through the second time); a read of a path in a listed folder the listing
    lacks gets a note."""
    notes, deny = [], None
    sql = next((v for k, v in args.items() if k in ("sql", "query", "statement") and isinstance(v, str)), "")
    into = WRITE_INTO.search(sql)
    if into and tables:
        table = into.group(1).split(".")[-1].strip('`"[]')
        if table.lower() not in {n.split(".")[-1].lower() for n in tables}:
            t = next(iter(tables.values()))
            names = list(tables)[:8] + (["..."] if len(tables) > 8 else [])
            deny = (f"Toolgraph: not called: table '{table}' is not in {t['t']}'s result ({', '.join(names)}; environment graph, seen "
                    f"{t['at']}). Write into one of those tables, or create it first if the task asks for a new one.")
    if READS & set(re.split(r"[^a-z]+", tool.lower())) and dirs:
        listed = {d["p"]: d for d in dirs}
        paths = [v for k, v in args.items() if "path" in k.lower() for v in (v if isinstance(v, list) else [v]) if isinstance(v, str)]
        for p in [os.path.normpath(p) for p in paths if p.strip()][:4]:
            d = listed.get(os.path.dirname(p))
            if d and p not in {e for _, e in d["e"]}:
                seen = [os.path.basename(e) + ("/" if k == "Dir" else "") for k, e in d["e"] if e]
                notes.append(f"Toolgraph: '{p}' is not in {(d['t'] or ['the listing'])[0]}'s result for {d['p']} ("
                             f"{', '.join(seen[:8] + (['...'] if len(seen) > 8 else [])) or 'empty'}; environment graph, seen {d['at']}).")
    return notes, deny


def denied_before(session, key):
    """True if this exact call was denied earlier in the session (the graph sees only what it was told: the table may
    exist after all), and records the denial otherwise."""
    path = SESSIONS / f"{session}.denied"
    seen = set(path.read_text().splitlines()) if path.exists() else set()
    if key in seen:
        return True
    SESSIONS.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(key + "\n")
    return False


def observe(path, name, args, response):
    """PostToolUse on a direct MCP call (not through the toolgraph proxy, which observes for itself): the result goes
    into the environment graph as serve.py's would (datagraph.Env.observe: listings, described columns, a write marks
    what it touched stale), so a plugin without the proxy builds the same graph."""
    sys.path.insert(0, str(CODE))
    import datagraph
    out = response if isinstance(response, dict) and "content" in response else {
        "content": response if isinstance(response, list) else [{"type": "text", "text": response if isinstance(response, str) else json.dumps(response)}]}
    env = datagraph.Env(path)
    try:
        env.observe(name, args, out)
    finally:
        env.close()


def failed(hook):
    if hook.get("hook_event_name") == "PostToolUseFailure":
        return True
    r = hook.get("tool_response")
    return isinstance(r, dict) and bool(r.get("isError"))


def run(hook):
    """The hook's JSON output for one payload, or None."""
    import relate
    event, session = hook.get("hook_event_name"), str(hook.get("session_id") or "none")
    path = store()
    path = path if path and Path(path).exists() else None
    mem_path = memory_store(path)
    env_path = env_store(path)
    if event == "SessionStart":
        text = accepted(open_memory(mem_path)) if mem_path else None
        try:
            edb = open_memory(env_path) if env_path else None
            env = environment(edb) if edb else {}
        except Exception:
            edb, env = None, {}
        try:  # the session handoff: what the last serve.py session changed and left failing
            last = [r["h"] for r in edb.execute(HANDOFF, {"id": ""})] if edb else []
        except Exception:
            last = []
        text = "\n".join([text] * bool(text) + [env_line(s, *v) for s, v in sorted(env.items())] + last) or None
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}} if text else None
    got = called(hook)
    if not got or "/" in session:
        return None
    server, tool, args = got
    db = relate.connect(path, read_only=True) if path else None
    row = next(iter(db.execute(TOOL, {"n": f"{server}.{tool}", "srv": server, "tool": tool})), None) if db else None
    name = row["t"] if row else f"{server}.{tool}"  # a tool the store lacks may still be in the memory's skills
    if event == "PreToolUse":
        ran = done(session)
        lines, deny = before(db, name, args, ran) if row else ([], None)
        try:
            lines += avoided(open_memory(mem_path), name, ran) if mem_path else []
        except Exception:
            pass  # the memory store unreadable (a copy taken mid-write): the graph's lines still go out
        try:
            tables, dirs = environment(open_memory(env_path)).get(name.split(".")[0], ({}, [])) if env_path else ({}, [])
            notes, refuse = env_notes(tool, args, tables, dirs)
            if refuse and os.environ.get("TOOLGRAPH_DENY", "on") != "off":
                if denied_before(session, json.dumps([name, args], sort_keys=True, default=str)):
                    notes.append("Toolgraph: called on the second try, though the table is not in the environment graph's listing.")
                else:
                    deny = deny or refuse
            elif refuse:
                notes.append(refuse.replace("Toolgraph: not called: table", "Toolgraph: table"))
            lines += notes + ([env_line(name.split(".")[0], tables, dirs)] if tables or dirs else [])
        except Exception:
            pass  # the same for the environment store
        out = {"hookEventName": event, **({"additionalContext": "\n".join(lines)} if lines else {})}
        if deny and os.environ.get("TOOLGRAPH_DENY", "on") != "off":
            out.update(permissionDecision="deny", permissionDecisionReason=deny)
        return {"hookSpecificOutput": out} if len(out) > 1 else None
    if event in ("PostToolUse", "PostToolUseFailure"):
        bad = failed(hook)
        SESSIONS.mkdir(parents=True, exist_ok=True)
        with open(SESSIONS / f"{session}.jsonl", "a") as f:
            f.write(json.dumps({"tool": name, "ok": not bad}) + "\n")
        direct = not str(hook.get("tool_name") or "").startswith("mcp__toolgraph__")
        mine = path and Path(path).parent.resolve() not in {(REPO / "stores").resolve(), (MARKET / "stores").resolve()}  # not the repo's committed stores
        if direct and not bad and mine and os.environ.get("TOOLGRAPH_ENV", "on") != "off":
            try:
                observe(f"{path}.env.rl", name, args, hook.get("tool_response"))
            except Exception:
                pass  # the environment store held open by serve.py, or unreadable: the call's record above still stands
        lines = after(db, name, args) if bad and row else []
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": "\n".join(lines)}} if lines else None
    return None


def check():
    import tempfile
    import time
    global SESSIONS
    SESSIONS = Path(tempfile.mkdtemp())
    os.environ["TOOLGRAPH_STORE"], os.environ["TOOLGRAPH_MEMORY"] = str(REPO / "stores/large.rl"), "off"  # skills: below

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
    # skills: a memory store as serve.py and memory.py write it, the skill-loop demo's two runs (git_checkout fails with
    # git's error before git_create_branch, then a run goes create, checkout), distilled keyless and accepted
    os.environ["TOOLGRAPH_STORE"], os.environ["OPENAI_API_KEY"] = str(REPO / "stores/large.rl"), ""
    sys.path.insert(0, str(REPO))
    import memory
    err = ('{"content": [{"type": "text", "text": "Error executing tool git_checkout: Ref \'feature-a\' did not resolve to an '
           'object"}], "isError": true}')
    mem = memory.open_store(None, SESSIONS / "m.rl")
    memory.record(mem, "skillloop-1", "Switch to a new branch feature-a", [{"tool": "git.git_checkout", "ok": False, "error": err},
                  {"tool": "git.git_create_branch", "ok": True}, {"tool": "git.git_checkout", "ok": True}], done=True)
    memory.record(mem, "skillloop-2", "Switch to a new branch feature-b", [{"tool": "git.git_create_branch", "ok": True},
                  {"tool": "git.git_checkout", "ok": True}], done=True)
    assert memory.distil(mem) == ["git-create-branch-then-git-checkout"]
    mem.close()
    os.environ["TOOLGRAPH_MEMORY"] = str(SESSIONS / "m.rl")
    assert hook("SessionStart", None, "s4", source="startup") is None  # a candidate skill is not listed
    got = pre(hook("PreToolUse", "mcp__git__git_checkout", "s4", args={"repo_path": "/tmp/r", "branch_name": "feature-c"}))
    assert got.startswith("Toolgraph: last time git.git_checkout failed here: Error executing tool git_checkout: Ref 'feature-a' "
                          "did not resolve to an object (run skillloop-1, call 0).\nSkill git-create-branch-then-git-checkout: "
                          "git.git_create_branch -> git.git_checkout."), got  # no skill accepted: a candidate's warning counts
    mem = memory.open_store(None, SESSIONS / "m.rl")
    mem.execute("MATCH (s:Skill) SET s.status = 'accepted'")  # what memory.py accept-skill marks in the memory store
    mem.close()
    got = pre(hook("SessionStart", None, "s4", source="startup"))
    assert got.splitlines()[1] == ("- git-create-branch-then-git-checkout: Use when a request needs git_checkout: run git_create_branch, "
                                   "then git_checkout. Steps: git.git_create_branch -> git.git_checkout."), got
    mem = memory.open_store(None, SESSIONS / "m.rl")  # serve.py holds it open for writing all session
    assert "last time git.git_checkout failed" in pre(hook("PreToolUse", "mcp__toolgraph__call_tool", "s4", args={"name": "git.git_checkout"}))
    mem.execute("MATCH (r:Run) RETURN count(r) AS c")  # and the writer still works
    mem.close()
    hook("PostToolUse", "mcp__git__git_create_branch", "s4", tool_response=[{"type": "text", "text": "Created branch"}])
    assert hook("PreToolUse", "mcp__git__git_checkout", "s4", args={"branch_name": "feature-c"}) is None
    # the environment graph: <store>.env.rl as serve.py's datagraph.Env writes it from the listing tools' results
    import datagraph
    (SESSIONS / "g.rl").symlink_to(REPO / "stores/large.rl")
    os.environ["TOOLGRAPH_STORE"] = str(SESSIONS / "g.rl")
    env = datagraph.Env(SESSIONS / "g.rl.env.rl")
    reply = lambda text: {"content": [{"type": "text", "text": text}]}
    env.observe("sqlite.list_tables", {}, reply(json.dumps([{"name": n} for n in ("items", "orders", "products")])))
    env.observe("sqlite.describe_table", {"table_name": "items"}, reply(json.dumps([{"name": c, "type": "TEXT"} for c in ("sku", "label", "cost")])))
    env.observe("filesystem.list_directory", {"path": "/w/project"}, reply("[FILE] notes.txt\n[DIR] data"))
    env.close()
    at, dir_at = next(iter(open_memory(SESSIONS / "g.rl.env.rl").execute(  # the minute each listing was seen
        "MATCH (t:Tool {name: 'sqlite.list_tables'}), (d:Dir {path: '/w/project'}) RETURN t.seen_at AS a, d.seen_at AS b"))).values()
    tables = f"sqlite tables (environment graph, seen {at}): items(cost, label, sku), orders, products"
    folder = f"filesystem folder /w/project (environment graph, seen {dir_at}): data/, notes.txt"
    got = pre(hook("PreToolUse", "mcp__sqlite__read_query", "s6", args={"query": "SELECT * FROM items"}))
    assert got == tables, got  # read_query has no required step in large.rl: the environment line only
    typo, was = {"query": "INSERT INTO prodcts (sku) VALUES ('a')"}, os.environ.pop("TOOLGRAPH_DENY", None)  # denies on
    out = hook("PreToolUse", "mcp__sqlite__write_query", "s6", args=typo)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and out["permissionDecisionReason"] == (
        f"Toolgraph: not called: table 'prodcts' is not in sqlite.list_tables's result (items, orders, products; environment "
        f"graph, seen {at}). Write into one of those tables, or create it first if the task asks for a new one."), out
    assert out["additionalContext"].splitlines()[-1] == tables, out
    out = hook("PreToolUse", "mcp__sqlite__write_query", "s6", args=typo)["hookSpecificOutput"]  # the same call again: through
    assert "permissionDecision" not in out and "called on the second try" in out["additionalContext"], out
    os.environ["TOOLGRAPH_DENY"] = "off"  # a note only
    got = pre(hook("PreToolUse", "mcp__sqlite__write_query", "s7", args=typo))
    assert got.startswith("Toolgraph: table 'prodcts' is not in sqlite.list_tables's result"), got
    del os.environ["TOOLGRAPH_DENY"]
    assert "permissionDecision" not in hook("PreToolUse", "mcp__toolgraph__call_tool", "s6",
                                            args={"name": "sqlite.write_query", "arguments": {"query": "UPDATE Products SET x = 1"}})["hookSpecificOutput"]
    out = hook("PreToolUse", "mcp__toolgraph__call_tool", "s6", args={"name": "sqlite.write_query", "arguments": {"query": "DELETE FROM prodcts"}})
    assert "'prodcts' is not in" in out["hookSpecificOutput"]["permissionDecisionReason"], out
    os.environ.update({"TOOLGRAPH_DENY": was} if was else {})
    got = pre(hook("PreToolUse", "mcp__filesystem__read_text_file", "s6", args={"path": "/w/project/notes.md"})).splitlines()
    assert got[-2:] == [f"Toolgraph: '/w/project/notes.md' is not in filesystem.list_directory's result for /w/project (data/, notes.txt; "
                        f"environment graph, seen {dir_at}).", folder], got
    assert "is not in" not in pre(hook("PreToolUse", "mcp__filesystem__read_text_file", "s6", args={"path": "/w/project/notes.txt"}))
    assert "is not in" not in pre(hook("PreToolUse", "mcp__filesystem__write_file", "s6", args={"path": "/w/project/new.txt", "content": "x"}))
    assert "is not in" not in pre(hook("PreToolUse", "mcp__filesystem__read_text_file", "s6", args={"path": "/elsewhere/a.txt"}))
    got = pre(hook("SessionStart", None, "s6", source="startup")).splitlines()  # the accepted skill, then one line per server
    assert got[1].startswith("- git-create-branch-then-git-checkout:") and got[-2:] == [folder, tables], got
    env = datagraph.Env(SESSIONS / "g.rl.env.rl")  # a CREATE TABLE: the table listing is stale, so nothing is said of it
    env.observe("sqlite.write_query", {"query": "CREATE TABLE prodcts (sku TEXT)"}, reply("[{'affected_rows': 0}]"))
    env.close()
    got = pre(hook("PreToolUse", "mcp__sqlite__write_query", "s6", args={"query": "INSERT INTO prodcts (sku) VALUES ('a')"}))
    assert "sqlite tables" not in got and "is not in" not in got, got
    assert pre(hook("SessionStart", None, "s6", source="startup")).splitlines()[-1] == folder
    env = datagraph.Env(SESSIONS / "g.rl.env.rl")  # the session handoff: serve.py's last session, one line after the servers'
    env.handoff("Add a mug")
    env.record("sqlite.write_query", {"query": "INSERT INTO items (sku) VALUES ('a')"}, reply("[{'affected_rows': 1}]"), True)
    env.record("git.git_push", {"repo_path": "/w"}, {**reply("Error: rejected"), "isError": True}, True)
    env.close()
    got = pre(hook("SessionStart", None, "s6", source="startup")).splitlines()
    assert got[-2] == folder and re.fullmatch(r'Last session \(.{16}, task "Add a mug"\): inserted 1 row into items \(cost, label, sku\); '
                                              r'git.git_push failed: Error: rejected \(not resolved\)\.', got[-1]), got
    # the plugin alone (a direct MCP call, no proxy) puts a listing into the environment graph: the new table is known
    hook("PostToolUse", "mcp__sqlite__list_tables", "s8", tool_response=[{"type": "text", "text": json.dumps(
        [{"name": n} for n in ("items", "orders", "products", "gadgets")])}])
    was = os.environ.pop("TOOLGRAPH_DENY", None)
    out = hook("PreToolUse", "mcp__sqlite__write_query", "s8", args={"query": "INSERT INTO gadgets (sku) VALUES ('g')"})
    assert "permissionDecision" not in out["hookSpecificOutput"] and "gadgets" in pre(out), out
    assert hook("PreToolUse", "mcp__sqlite__write_query", "s8", args={"query": "INSERT INTO gizmos (sku) VALUES ('g')"}
                )["hookSpecificOutput"]["permissionDecision"] == "deny"
    os.environ.update({"TOOLGRAPH_DENY": was} if was else {})
    os.environ["TOOLGRAPH_ENV"] = "off"
    assert "Last session" not in json.dumps(hook("SessionStart", None, "s6", source="startup"))
    assert "environment graph" not in pre(hook("PreToolUse", "mcp__filesystem__read_text_file", "s6", args={"path": "/w/project/x"}))
    del os.environ["TOOLGRAPH_ENV"]
    os.environ["TOOLGRAPH_STORE"] = str(REPO / "stores/large.rl")
    os.environ["TOOLGRAPH_MEMORY"] = "off"
    assert hook("SessionStart", None, "s5", source="startup") is None and hook("PreToolUse", "mcp__git__git_checkout", "s5") is None
    import shutil
    shutil.rmtree(SESSIONS)
    import bash_memory  # the Bash hooks (a sibling file, run by hooks.json directly): their own self-test
    bash_memory.check()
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
