"""Toolgraph MCP server: the agent sees a few tools instead of every tool of every server.

  find_tools(task)            -> the tools for the task, prerequisites first, with why each is needed (from Relate);
                                 tools with the same `step` don't depend on each other and can run at the same time
  call_tool(name, arguments)  -> runs "server.tool" on the real MCP server; a tools/call by a tool's own name
                                 (execute_sql, filesystem.read_file, ...) takes the same path
  plan_code(task), run_code(code)  (TOOLGRAPH_CODE=on, off by default: PREREG "MCPMark's own harness, after the fix")
                              -> the same subgraph as a Python program, and a runner whose call("server.tool", {...})
                                 goes to the real MCP servers

Off by default until measured (PREREG "Using the found tools"): TOOLGRAPH_EXPOSE=on lists each tool find_tools returned
as a tool of its own (server__tool, its own input schema; tools/list_changed), called through the same path as
call_tool; TOOLGRAPH_STATE=on adds the live state of the answer's servers (facts.py: tables, columns, foreign keys, join
paths; the directory tree) to find_tools' answer and "did you mean" to a call that failed on a name or path.
TOOLGRAPH_LEDGER=on (ledger.py; PREREG "The session's effect ledger") records each call's effect as graph data, (:Call)
-[:READ|WROTE]->(:File|:Dir|:Table), and adds the session's running tally to each write's result and to find_tools' answer;
a host that asks toolgraph/ledger when the agent replies gets one line if the session wrote nothing.
TOOLGRAPH_GRAIN=on (PREREG "Grain guard", off by default; grain.py): an SQL server's data profile (rows per key, history
tables, common values) in find_tools' answer, and one note on an SQL result that aggregates at the wrong grain, with the
multiplier measured on that query (TOOLGRAPH_GRAIN_STORE=<path> keeps the profile and the flagged queries as a graph).
TOOLGRAPH_FSINDEX=on (PREREG "File contents in the graph", off by default; fsindex.py): a file server's text files, line
by line, as graph data with a full-text index (TOOLGRAPH_FSINDEX_STORE=<path> keeps it); one more tool, grep_files (every
matching file and line, counted), one line about it in find_tools' answer, and after a read a coverage line about the
last search; re-read after a write.
TOOLGRAPH_DATA=on (PREREG "The data graph", off by default; datagraph.py): call results profiled into a data graph
(datasets and fields, tables and columns, files and lines; TOOLGRAPH_DATA_STORE=<path> keeps it, or serves what
`toolgraph data add` loaded); an UPDATE/DELETE gets one line with the rows it changed ("matched 0 rows" with the values
seen), a name the catalog doesn't have as written gets "did you mean", and grain.py's fan-out note runs too. No new tool.

TOOLGRAPH_LEAN=on (off by default): find_tools answers in text, one line per tool (role and step, name(arguments), the
first sentence of its description, what it needs first), about a fifth of the JSON answer; the skill resource is not
offered; the instructions and find_tools' description ask for one find_tools call on the whole request.

TOOLGRAPH_CONTEXT_NOTE=off (on by default) drops the first find_tools answer's last line: the running servers' tools and
their schemas' tokens (chars/4) against what this session loaded; toolgraph://session/context has the running total.

It also serves Toolgraph's own skill over MCP (Skills over MCP, SEP-2640): skill://toolgraph/SKILL.md, with
skills/list, skills/get, resources/list and resources/read (TOOLGRAPH_SKILLS=<dir> serves <dir>/<path>/SKILL.md instead).
The host reports the task's outcome with the JSON-RPC request toolgraph/outcome {"done": true|false}: the experience
memory distils skills only from sessions reported done (memory.py; a session with no report never becomes a skill).

  .venv/bin/python serve.py catalogs/servers.demo.json stores/demo.rl   # bare names are looked up in catalogs/ and stores/
"""
import ast
import atexit
import base64
import builtins
import difflib
import hashlib
import io
import json
import mimetypes
import os
import re
import sys
import threading
import time
import traceback
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import relate

import contracts
import datagraph
import facts
import fsindex
import grain
import hybrid
import ledger as ledger_mod
import memory
import toolgraph as tg
import workflow
from mcp_tools import Session

tg.V = "v5"  # final retrieval settings (two-hop closure)
tg.TRIES, tg.TIMEOUT, tg.LIVE = 2, 30, True  # a live request falls back to full-text instead of waiting minutes
RUN_TIMEOUT = 60  # seconds for run_code
NO_MATCH = "No tool in this catalog can do this task."


NO_FIT = ("No tool in this catalog holds any of the request's words ({}) (no API key: word match only, so a tool that "
          "does it under other words is missed).")


def no_match(db, task):
    """NO_MATCH plus the nearest search hits: the LLM's no-match check can be wrong, and main=... gets a hit's chain.
    Keyless (tg.no_fit): what word match found, said as such."""
    near = list(tg.search(db, task))[:5]
    words = not os.environ.get("OPENAI_API_KEY") and tg.no_fit(db, task)
    return (NO_FIT.format(", ".join(words)) if words else NO_MATCH) + (f" Nearest tools, if one fits: {', '.join(near)} (call find_tools again with main set to it)." if near else "")

TASK = {"type": "object", "properties": {"task": {"type": "string", "description": "What you want to do"}}, "required": ["task"]}
FIND = {"name": "find_tools", "description": (
    "Find the tools needed for a task. Returns them in the order to run them: prerequisites (lookups, checks, "
    "validations) first, each with its input schema and why it is needed. Tools with the same step number don't "
    "depend on each other and can be called at the same time. Call this before call_tool. If the main tool is the "
    "wrong one, call it again with main set to the right tool (a candidate or one of other_matches) to get its chain."),
        "inputSchema": {**TASK, "properties": {**TASK["properties"], "main": {
            "type": "string", "description": "Optional: the main tool (server.tool) to use instead of the search's pick"},
        "whole_request": {"type": "boolean", "description": "Optional: true when task is the user's whole request (several "
                          "parts): the 20 tools for all its parts, without the no-match check"}}},
        "_meta": {"anthropic/alwaysLoad": True}}  # Claude Code would otherwise keep it behind its own tool search
PLAN = {"name": "plan_code", "description": (
    "Like find_tools, but returns a Python program that calls the tools in dependency order, running independent "
    "tools of a step in parallel. Fill in its ARG(...) placeholders, then run it with run_code."), "inputSchema": FIND["inputSchema"]}
RUN = {"name": "run_code", "description": (
    "Run a Python program such as plan_code returns. call(\"server.tool\", {...}) runs a tool and returns its text. "
    "Returns what the program printed and the log of tool calls."),
       "inputSchema": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}
CALL = {"name": "call_tool", "description": (
    "Run a tool returned by find_tools: name is its full name (server.tool) and the tool's own arguments go next to it, "
    'e.g. {"name": "postgres-mcp.execute_sql", "sql": "SELECT 1"} (each find_tools entry shows its call).'),
        "inputSchema": {"type": "object", "properties": {"name": {"type": "string", "description": "server.tool"}},
                        "required": ["name"], "additionalProperties": True}, "_meta": {"anthropic/alwaysLoad": True}}
WORKFLOW = {"name": "run_workflow", "description": (  # listed only when the experience memory has an accepted skill (workflow.py)
    "Run a learned skill (a find_tools entry of kind skill) as a workflow: Toolgraph calls its steps in order with the "
    "arguments of the runs it was learned from and your params, no call per step, and stops at the first failed step. "
    "Without its required params it runs nothing and lists them with example values."),
            "inputSchema": {"type": "object", "properties": {
                "skill": {"type": "string", "description": "the skill's name as find_tools gives it (skill.<name>)"},
                "params": {"type": "object", "description": "the skill's parameters by name", "additionalProperties": True}},
                "required": ["skill"]}}


def call_args(a):
    """call_tool's arguments for the tool: every key next to name (flat form); a nested "arguments" object or JSON
    text still works (merged under the flat keys); nothing flat: the nested value as before."""
    flat = {k: v for k, v in a.items() if k not in ("name", "arguments")}
    nested = a.get("arguments")
    if not flat:
        return nested
    return {**coerce({}, nested), **flat} if isinstance(nested, (dict, str)) and nested else flat


def with_calls(found):
    """find_tools' answer for the host, each tool with its call in call_tool's flat form (required arguments, or up to 4
    when none is required, as placeholders); a tool with its own "name" or "arguments" argument shows the nested form."""
    out = []
    for t in found:
        props = set((t.get("input_schema") or {}).get("properties") or {})
        if "input_schema" in t and "." in str(t.get("name")):
            want = {k: f"<{k}>" for k in (t["input_schema"].get("required") or sorted(props)[:4])}  # none required: up to 4 shown
            t = {**t, "call": {"name": t["name"], "arguments": want} if props & {"name", "arguments"} else {"name": t["name"], **want}}
        out.append(t)
    return out


def signature(schema, depth=0):
    """A tool's arguments in one line: name: type, * for required; an object or an array of objects shows its fields
    (two levels), an enum its values."""
    props, req = (schema or {}).get("properties") or {}, set((schema or {}).get("required") or [])

    def kind(v, d):
        v = v if isinstance(v, dict) else {}
        if v.get("enum"):
            return "|".join(map(str, v["enum"][:6]))
        t = v.get("type") or ("object" if v.get("properties") else "any")
        if t == "array":
            return f"[{kind(v.get('items'), d)}]"
        if t == "object" and v.get("properties") and d < 2:
            return "{" + signature(v, d + 1) + "}"
        return t if isinstance(t, str) else "|".join(t)
    return ", ".join(f"{k}{'*' if k in req else ''}: {kind(v, depth)}" for k, v in props.items())


def lean(found):
    """TOOLGRAPH_LEAN=on: find_tools' answer as text, one line per tool: role and step, name(arguments), the first
    sentence of its description, and what it needs first; candidates on one line each, after the steps."""
    first = lambda d: (" ".join(str(d or "").split()).split(". ")[0])[:160]
    lines = ["Run in this order with call_tool (name = server.tool, arguments next to it); * = required:"]
    for t in found:
        if t.get("kind") == "skill" or "input_schema" not in t:
            lines.append(json.dumps({k: t[k] for k in t if k in ("name", "kind", "steps", "role", "step", "reason")}))
            continue
        if t.get("only_if_needed"):  # not a run-order step: say why instead of listing it as a prerequisite
            lines.append(f"- not a step: {t['name']} - {first(t.get('how'))}: {first('; '.join(t['only_if_needed']))}")
            continue
        tag = f"step {t['step']} {t.get('role', '')}" if t.get("step") else t.get("role", "candidate")
        if t.get("only_if"):  # a fix: runs right after its check, and only if that check reports a problem
            tag = f"step {t['step']} only if {', '.join(t['only_if'])}" if t.get("step") else f"only if {', '.join(t['only_if'])}"
        needs = "; ".join(f"after {x['tool']}" + (f" ({first(x.get('reason'))[:80]})" if x.get("reason") else "")
                          for x in t.get("needs") or [] if x.get("required"))
        sig = signature(t["input_schema"])
        lines.append(f"- {tag}: {t['name']}({sig if len(sig) <= 300 else sig[:300] + ' ...'}) - {first(t.get('description'))}"
                     + (f". Needs: {needs}" if needs else "") + (f". Why: {first(t['reason'])[:100]}" if t.get("reason") else ""))
        if t.get("fails_here"):
            lines.append(f"  FAILS HERE: {t['fails_here'][:300]}")
        if t.get("unconfirmed"):  # a weak keyless pick: say so, with the best match of each server to choose from
            lines.append("  UNCONFIRMED: word match only, it may not do this task. Best matches per server: "
                         + "; ".join(f"{s}: {', '.join(ns)}" for s, ns in (t.get("by_server") or {}).items() if ns)
                         + ". Call find_tools again with main set to the one that does the task.")
    return "\n".join(lines)


SKILLS_EXT = "io.modelcontextprotocol/skills"  # Skills over MCP (SEP-2640)
SKILLS = Path(os.environ.get("TOOLGRAPH_SKILLS") or Path(__file__).resolve().parent / "skills")
INSTRUCTIONS = "Read skill://toolgraph/SKILL.md first: call find_tools before any other tool, then run its steps in order."
LEAN = os.environ.get("TOOLGRAPH_LEAN", "off") == "on"  # off by default: a compact find_tools text answer, no skill
# resource offered, one find_tools call per request as the norm
SANDBOX_NOTE = ("Your own sandbox or read-only mode does not apply to the tools behind Toolgraph: files, git, databases, "
                "memory and the web are read and written through call_tool. ")
LEAN_INSTRUCTIONS = (SANDBOX_NOTE + "So call find_tools first, with the user's whole request as task, instead of giving up or "
                     "using a built-in editor; call it once. It returns the tools for every part of the "
                     "request, in run order, with each tool's arguments. Then run them with call_tool; a candidate or nearest "
                     "tool it names can be called the same way. Call find_tools again only if no tool you need is named.")
FIND_LEAN = {"name": "find_tools", "description": (
    SANDBOX_NOTE + "Call once per request, with the user's whole request, before call_tool: returns the tools for all its parts in run order (step 1 first), each "
    "with its arguments (* = required) and why it is needed; candidates after them. Call again only if a needed tool is "
    "missing."), "inputSchema": {**TASK, "properties": {**TASK["properties"], "main": FIND["inputSchema"]["properties"]["main"]}}}


class InvalidParams(ValueError):
    code = -32602  # SEP-2640: an unknown skill or resource


def skill_listing(root=None):
    """{SKILL.md uri: skills/list entry} for every <root>/<path>/SKILL.md: its frontmatter, and every file of the skill
    with its sha256 digest and size. Read from disk on each request, so an edit is a new version at once."""
    import skills as sk
    root, out = Path(root or SKILLS), {}
    for md in sorted(root.rglob("SKILL.md")):
        rel = md.parent.relative_to(root).as_posix()
        if rel == ".":
            continue
        files = [f for f in sorted(md.parent.rglob("*")) if f.is_file()]
        out[f"skill://{rel}/SKILL.md"] = {
            "uri": f"skill://{rel}/SKILL.md", "frontmatter": sk.frontmatter(md.read_text(), keys=None)[0],
            "resources": [{"uri": f"skill://{rel}/{f.relative_to(md.parent).as_posix()}",
                           "digest": "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest(), "size": f.stat().st_size} for f in files]}
    return out


def skill_method(m, p, root=None):
    """skills/list, skills/get, resources/list and resources/read over the served skills (only listed files are read)."""
    root, entries = Path(root or SKILLS), skill_listing(root)
    files = {r["uri"]: e for e in entries.values() for r in e["resources"]}
    mime = lambda uri: "text/markdown" if uri.endswith(".md") else mimetypes.guess_type(uri)[0] or "application/octet-stream"
    if m == "skills/list":
        return {"resultType": "complete", "skills": list(entries.values())}
    if m == "skills/get":
        if p.get("uri") not in entries:
            raise InvalidParams(f"no skill {p.get('uri')} on this server")
        return {"resultType": "complete", "skill": entries[p["uri"]]}
    if m == "resources/list":
        return {"resources": [{"uri": u, "mimeType": mime(u), "size": next(r["size"] for r in e["resources"] if r["uri"] == u),
                               **({"name": e["frontmatter"].get("name"), "description": e["frontmatter"].get("description")}
                                  if u == e["uri"] else {"name": u.rsplit("/", 1)[-1]})} for u, e in files.items()]}
    if p.get("uri") not in files:  # resources/read
        raise InvalidParams(f"no resource {p.get('uri')} on this server")
    data = (root / p["uri"][len("skill://"):]).read_bytes()
    try:
        body = {"text": data.decode()}
    except UnicodeDecodeError:
        body = {"blob": base64.b64encode(data).decode()}
    return {"contents": [{"uri": p["uri"], "mimeType": mime(p["uri"]), **body}]}


def levels(ordered, needs, after, required=None):
    """Topological levels of ordered over non-fix edges, plus after: {tool: [tools it must follow]}. required: the
    (tool, prerequisite) pairs of required edges, to order by when optional edges close a cycle."""
    ts = TopologicalSorter({n: [p for p, k in needs[n] if k != "fix" and p in needs] + after.get(n, []) for n in ordered})
    step, level = {}, 0
    try:
        ts.prepare()
        while ts.is_active():
            ready, level = ts.get_ready(), level + 1
            step.update(dict.fromkeys(ready, level))
            ts.done(*ready)
    except CycleError:
        if required is not None:  # a cycle through an optional edge: the required edges alone set the order
            return levels(ordered, {n: [(p, k) for p, k in ps if (n, p) in required] for n, ps in needs.items()}, after)
        step = {n: i for i, n in enumerate(reversed(ordered), 1)}  # no levels in a cycle: one tool per step, main tool last
    return step


def steps(main, needs, level=None, required=None, mains=(), seq=()):
    """Topological levels. needs: {tool: [(prerequisite, kind)]}, main tool first. Returns ({tool: step}, {fix: [checks]}).
    level: {tool: level} from Relate (tool_entries' query, None on a cycle), used as the levels unless two state
    readers share a level; otherwise graphlib (the same levels on an acyclic chain: tests/test_steps.py compares them).
    required: the (tool, prerequisite) pairs of required edges, the order when optional edges close a cycle.
    mains: the other main tools (per-action picks): a main tool is never a fix-only step. seq: the request's actions'
    tools in order (keyless, tg.keyless_actions): each one runs after the one before it, and the last one ends the steps.

    Tools with the same step don't depend on each other. A tool reached only through "fix" edges runs only if its
    check reports a problem, so it orders nothing: it gets its check's step and runs right after that check."""
    fix_only = {p for ds in needs.values() for p, k in ds if k == "fix"} - \
               {p for ds in needs.values() for p, k in ds if k != "fix"} - {main} - set(mains)
    ordered = [n for n in needs if n not in fix_only]
    # Two tools that read the same state before changing it (state_read edges to one tool, e.g. set_wifi_status and
    # set_airplane_mode_status) must not share a step: the later name waits for the earlier. No such pair: unchanged.
    state = {n: {p for p, k in needs[n] if k == "state_read"} for n in ordered}
    after = {b: [a] for a, b in zip(seq, seq[1:])}
    acyclic = level and all(level.get(n) for n in ordered)  # tool_entries passes None when the query found a cycle
    while True:
        step = {n: level[n] for n in ordered} if acyclic and not after else levels(ordered, needs, after, required)
        same = [(a, b) for a in ordered for b in ordered
                if main not in (a, b) and a < b and state[a] & state[b] and step[a] == step[b]]
        if not same:
            break
        for a, b in same:
            after.setdefault(b, []).append(a)
    end = seq[-1] if seq else main
    step[end] = max([s for n, s in step.items() if n != end], default=0) + 1
    checks = {f: [c for c in ordered if (f, "fix") in needs[c]] for f in fix_only}
    step.update({f: max([step[c] for c in cs], default=1) for f, cs in checks.items()})
    return step, checks


SKILL_WHY = """MATCH (s:Skill) WHERE s.name IN $s
OPTIONAL MATCH (x)-[r:REQUIRES|GUIDED_BY]->(s) WHERE x.name IN $all
OPTIONAL MATCH (s)-[u:USES|REQUIRES]->(y) WHERE y.name IN $all
RETURN s.name AS name, s.description AS description, s.path AS path, s.server AS server, s.body AS body, s.steps AS steps,
       collect(DISTINCT CASE WHEN x IS NULL THEN NULL ELSE x.name + ' needs it: ' + r.reason END) AS needed_by,
       collect(DISTINCT CASE WHEN y IS NULL THEN NULL ELSE y.name + ': ' + u.reason
                             + CASE WHEN u.stale THEN ' [stale: the skill changed since it was linked]' ELSE '' END END) AS uses"""


def skill_entries(db, skills, found):
    """Skills for the task: what each is for, why it is needed, and where its SKILL.md is (loaded only on demand; a
    skill imported over MCP: its skill:// uri on that server)."""
    if not skills:
        return []
    rows = {r["name"]: r for r in db.execute(SKILL_WHY, {"s": skills, "all": skills + found})}
    return [{"name": n, "kind": "skill", "path": rows[n]["path"], **({"server": rows[n]["server"]} if rows[n]["server"] else {}),
             "description": (rows[n]["description"] or "")[:300], "needed_by": rows[n]["needed_by"], "uses": rows[n]["uses"],
             **({"steps": rows[n]["steps"], "how": SKILL_HOW} if rows[n]["steps"] else {}), **({"avoid": dont} if (dont := learned_dont(rows[n]["body"])) else {})}
            for i, n in enumerate(skills) if n in rows]


SKILL_HOW = "a skill, not a tool: don't call its name; call each of its steps with call_tool, in order"


def not_a_tool(plan, name):
    """call_tool's refusal for a skill of the last find_tools answer: what to call instead."""
    sk = next((t for t in plan if t.get("kind") == "skill" and t["name"] == name), None)
    if sk:
        return (f"{name!r} is a skill, not a tool: call its steps with call_tool, in order: {', '.join(sk['steps'])}." if sk.get("steps")
                else f"{name!r} is a skill, not a tool: its SKILL.md is {sk.get('path')}; call the tools it uses with call_tool.")


def learned_dont(body):
    """The Don't lines of a skill distilled from runs (memory.skill_md): each failed call and its real error."""
    return [line[2:] for line in (body or "").splitlines() if line.startswith("- Don't call `")]


LEARNED_SKILLS = ("MATCH (s:Skill {status: 'accepted'})-[:USES]->(:Tool {name: $m}) WHERE $m IN s.steps "
                  "RETURN s.name AS n ORDER BY last(s.steps) <> $m, n")  # its own main tool first


WEAK = ("few of the request's words match this tool (no API key: word match only); it may not be able to do this task. "
        "If one of other_matches fits better, call find_tools again with main set to it")
CONTESTED = ("under half of the request's words match this tool, and tools of other servers match about as well (no API key: "
             "word match only); it may be the wrong server. by_server lists the best matches of each server: call find_tools "
             "again with main set to the one that does the task")
CONFIRM = ("picked by word search (no key) and it deletes or overwrites data: confirm with the user that this is the tool "
           "before calling it; other_matches lists the next search hits")
RIVAL = ("another tool of this server names the request's action ({}) and this one does not (no API key: word match "
         "only); it may be the wrong tool. close_matches lists them: call find_tools again with main set to the one that "
         "does the task")
OFF_OBJECT = ("this tool matches the request's verb but none of the words for what it acts on ({}), and tools of other "
              "servers match about as well (no API key: word match only); it may be the wrong server. by_server lists the "
              "best matches of each server: call find_tools again with main set to the one that does the task")
UNCONFIRMED = ("no steps: the main tool is unconfirmed (weak_match). Call find_tools again with main set to the tool that "
               "does the task to get its steps in run order")
ONLY_IF_NEEDED = "not a run-order step: it changes state and no tool here requires it. Call it only if the reason holds"
ONLY_FOR_FIX = ("not a run-order step: it only serves a step that runs if a check reports a problem (only_if names the "
                "check). Call it only if that step runs")
ROUTED = ("measured running this kind of statement on this database (results/schema-probe.json): the main tool for "
          "the request")
FAILS_HERE = ("not a run-order step: a measurement on this database says it fails for any request; only_if_needed names "
              "the tool that does its operation here")
ONLY_FOR_WRITE = ("not a run-order step: it only serves an optional step that changes state (only_if_needed names it). Call "
                  "it only if that step runs")
ONE_SOURCE = ("not a run-order step: one of several tools that can supply the same input (only_if_needed names it); "
              "call one of them only if you don't have that value yet")
OPTIONAL_READ = ("not a run-order step: no tool here requires it (its edges say not required, and why: only_if_needed). Call "
                 "it only if the reason holds")
# an edge's reason that says itself the prerequisite is optional ("not required but can be used to verify ...")
HEDGED = re.compile(r"\b(?:optional(?:ly)?|not required|not needed|if needed|may|might|could|can be used|useful|helpful)\b", re.I)
GENERATOR = ("this tool changes nothing: it produces an input for tools that do, and the request asks for a change ({}) (no "
             "API key: word match only). run_by lists the tools that take its result and make the change: call find_tools "
             "again with main set to the one that does the task")
RUN_BY_ONE = ("the request asks for a change; {} (the first pick) only produces its input, and this is the one tool here "
              "that takes that input and makes the change")
SAME_OP = ("tools of other servers do the same operation ({}) and the request names none of their servers (no API key: word "
           "match only); it may be the wrong server. one_of lists them: ask the user which one, or call find_tools again "
           "with main set to it")


# Edges the store's own invariants flag (contracts.py check --invariants: a required cycle, an edge to another server's
# tool with no data flow, a reason that says the step runs after its tool): find_tools leaves them out of its steps
# and needs (fix edges aside: they only add a step that runs if a check fails). One statement, read once per store.
# Also left out: an edge whose reason says the prerequisite runs after its tool created something ("Reads the newly created
# PR's details ... after creation"): contracts.READS_AFTER, kept out of the invariants so check.sh's pinned counts stay.
FLAGGED = "\nUNION\n".join(q.split("RETURN")[0] + "RETURN a.name AS tool, b.name AS needs" for n, _, q in contracts.INVARIANTS
                           if n in ("required-acyclic", "cross-server-dataflow", "reason-direction")) + \
          "\nUNION\n" + contracts.READS_AFTER.split("RETURN")[0] + "RETURN a.name AS tool, b.name AS needs"
SETTINGS = ("MATCH (m:Meta)", "MATCH (t:Tool) WHERE t.emb IS NOT NULL", "MATCH (s:Skill) RETURN s.name LIMIT 1",
            "MATCH ()-[r:DEPENDS_ON]->() WHERE r.votes IS NOT NULL", FLAGGED, tg.TEXTS)  # a store's settings: walk rule, vectors, skills, flagged edges, tool words
SERVED = {}  # read-only stores being served (serve.main, app.main) -> their settings, read on the first call only


def served(db):
    SERVED[db] = {}
    return db


class Once:
    """One find_tools call reads the graph only: a statement it runs twice with the same parameters (the main tool's
    walk, read again when its steps are set) goes to Relate once, and a served store's settings once per process."""
    def __init__(self, db):
        self.db, self.seen, self.walks = db, {}, {}  # walks: toolgraph.walk_many's chains already read
        conn = db
        while hasattr(conn, "db"):  # app.Recorder wraps the connection
            conn = conn.db
        self.settings = SERVED.get(conn, self.seen)

    def execute(self, q, p=None):
        key = (q, json.dumps(p or {}, sort_keys=True, default=str))
        seen = self.settings if q.startswith(SETTINGS) else self.seen
        if key not in seen:
            seen[key] = list(self.db.execute(q, p or {}))
        return seen[key]


def weak_why(db, task, main):
    """Why a main tool word search picked (no key, or the LLM's pick failed) may be wrong, and the close matches of its
    own server (tg.rivals: {"close_matches": [...]}), the same operation on other servers (tg.same_operation, the main
    tool first: {"one_of": [...]}) or the tools that run what it produces (tg.generator: {"run_by": [...]}), or (None, {})."""
    text = f"{main['name']} {main.get('description', '')}"
    if tg.weak_match(task, text):
        return WEAK, {}
    if not os.environ.get("OPENAI_API_KEY") or tg.SEARCH_NOTE:  # full-text scores only (cached: the same statement as the search)
        scores = tg.search(db, task, scores=True)
        if same := tg.same_operation(task, main["name"], scores):
            return SAME_OP.format(", ".join(same)), {"one_of": same}
        if tg.contested(task, text, main["name"], scores):
            return CONTESTED, {}
        if close := tg.rivals(task, main["name"], scores):
            return RIVAL.format(tg.action(task)), {"close_matches": close}
        if obj := tg.off_object(task, text, main["name"], scores):
            return OFF_OBJECT.format(", ".join(sorted(obj))), {}
        if run := tg.generator(db, task, main["name"], scores):
            return GENERATOR.format(tg.action(task)), {"run_by": run}
    return None, {}


def settle(found):
    """find_tools' answer as an agent should read it: a weak main pick's steps left out (UNCONFIRMED), and an optional
    step that changes state (only_if_needed) not numbered. Run again after the steps are recomputed (with_learned)."""
    main = next((t for t in found if t.get("role") == "main"), None)
    for t in found:
        if t.get("kind") != "skill" and t.get("role") != "verify" and (
                "only_if_needed" in t or (main and main.get("weak_match") and t.get("role") in ("main", "prerequisite"))):
            t["step"] = None
    if main and main.get("weak_match"):
        main["unconfirmed"] = UNCONFIRMED
    return found


# Request-level needs: an input the request implies without naming a tool. A date relative to today ("last month",
# "yesterday", "this week") needs today's date: the data's latest month need not be the current one (the graph-removed
# runs: report_sales read "last month" as October, the data's latest month was November, and no run asked the time
# server). (need, request pattern, the serving tool's name words, why); the serving tool is found by its name words
# among the host's tools, so the table names no server. site/find.js does the same.
REL_DATE = re.compile(r"\b(?:today|tonight|yesterday|tomorrow|(?:this|last|next|past|previous|coming) (?:week|month|year|quarter|"
                      r"weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|(?:last|past|next) \d+ (?:days|weeks|months|years)|"
                      r"\d+ (?:days|weeks|months|years) ago|current (?:date|day|time))\b", re.I)
NEEDS = [("today's date", REL_DATE, {"current", "time"},
          "the request gives a date relative to today ({}): get today's date first instead of assuming it from the data")]
SERVES = "MATCH (t:Tool) WHERE $s IS NULL OR t.server IN $s RETURN t.name AS n, t.description AS d, t.schema AS s ORDER BY n"


def with_needs(db, task, found):
    """found plus, first, the tool that serves each request-level need the request has (NEEDS), as step 1 with the
    others' steps one later; a candidate entry of that tool moves up. Nothing when no host tool serves it or it is
    already a step or the main tool."""
    for need, pattern, name_words, why in NEEDS:
        hit = pattern.search(task or "")
        tool = next((r for r in db.execute(SERVES, {"s": tg.HOST_SERVERS}) if name_words <= set(contracts.words(r["n"].split(".", 1)[-1]))), None) if hit else None
        have = next((t for t in found if t["name"] == tool["n"]), None) if tool else None
        if not tool or not found or (have and have.get("role") != "candidate"):
            continue
        numbered = any(t.get("step") for t in found)
        for t in found:
            t["step"] = t["step"] + 1 if t.get("step") else t.get("step")
        found[:] = [{"name": tool["n"], "role": "prerequisite", "step": 1 if numbered else None, "need": need,
                     "reason": why.format(hit.group(0)), "description": (tool["d"] or "")[:300],
                     "input_schema": json.loads(tool["s"] or "{}"), "needs": []}] + [t for t in found if t is not have]
    return found


# a fix edge's store fact into the tool a request was routed to (tg.route): the tool measured refusing that statement
INTO = """MATCH (a:Tool)-[d:DEPENDS_ON {kind: 'fix'}]->(:Tool {name: $m}) WHERE d.instead_for IS NOT NULL
RETURN a.name AS a, d.instead_for AS w, d.instead_why AS why ORDER BY a"""


def find_tools(db, task, main=None, whole=False):
    once = Once(db)
    if main and "." not in main and not list(once.execute("MATCH (t:Tool {name: $n}) RETURN t.name", {"n": main})):
        # a server's name where a tool's was meant (Codex: main="neo4j-cypher"): that server's best hit for the task
        main = next((h for h in tg.search(once, task, 50) if h.split(".", 1)[0] == main), main)
    routed = tg.route(once, task, tg.search(once, task)) if main is None and not whole else []
    if routed:  # measured running the statement the request asks for: the main tool, as if the caller chose it
        # a tool whose required prerequisite is measured failing here goes after one whose prerequisites run here
        # (read_neo4j_cypher needs get_neo4j_schema: no APOC on Relate; relate.read_cypher needs relate.get_schema)
        pre = {r["a"]: r["p"] for r in once.execute(
            "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE a.name IN $n AND d.required AND d.kind <> 'fix' "
            "RETURN a.name AS a, collect(b.name) AS p", {"n": routed})}
        bad = failing(once, sorted({p for ps in pre.values() for p in ps})) if pre else {}
        routed = sorted(routed, key=lambda t: any(p in bad for p in pre.get(t, [])))
        main = routed[0]
    found = _find_tools(once, task, main, whole)
    main, chosen = next((t for t in found if t.get("role") == "main"), None), main
    guessed = not os.environ.get("OPENAI_API_KEY") or (tg.PICK_NOTE and not chosen)  # the top search hit, not the LLM's pick
    swaps = dict(tg.INSTEAD_OF) if not chosen else {}
    picked = main  # a pick a store fact replaced (tg.instead): word match is judged on the tool the words picked
    if main and main["name"] in swaps:
        picked = {"name": swaps[main["name"]][0], "description": next(iter(once.execute(
            "MATCH (t:Tool {name: $n}) RETURN t.description AS d", {"n": swaps[main["name"]][0]})))["d"] or ""}
    why, extra = weak_why(once, task, picked) if main and not chosen and guessed else (None, {})
    # the pick only produces the change's input and one tool here runs it (tg.generator; keyless, the reason it is weak):
    # that tool is the main one, also with a key ("Create a uniqueness constraint on Person.name": the LLM picked
    # get_constraints_cypher_queries). Set after judge panel 13, post hoc
    one = tg.generator(once, task, main["name"], tg.search(once, task)) if main and not chosen and not whole and (not why or "run_by" in extra) else []
    if len(one) == 1:
        swaps = {one[0]: (main["name"], RUN_BY_ONE.format(main["name"]))}
        found = _find_tools(once, task, one[0], whole)
        main, why, extra = next((t for t in found if t.get("role") == "main"), None), None, {}
    for t in found:  # a store fact or the one tool that runs the generated input replaced the pick: say which and why
        if t.get("role") == "main" and t["name"] in swaps:
            t["instead_of"] = {"tool": swaps[t["name"]][0], "why": swaps[t["name"]][1]}
    bad = failing(once, [x["name"] for x in found if x.get("kind") != "skill"]) if found else {}
    for x in found:  # a tool measured failing here (the caller's choice, a candidate): say so on its entry
        if x["name"] in bad and not x.get("only_if_needed"):
            x["fails_here"] = "; ".join(f"{why}: call {b} instead" for b, why in bad[x["name"]].items())
    if routed and main:
        main["ran_here"] = ROUTED + (f"; it also ran here: {', '.join(routed[1:])}" if routed[1:] else "")
        w = tg.words(task)
        into = [r for r in once.execute(INTO, {"m": main["name"]}) if {"a", "w"} <= set(r.keys())
                and ("*" in (r["w"] or []) or w & tg.words(" ".join(r["w"] or [])))]
        if into:
            main["instead_of"] = {"tool": into[0]["a"], "why": into[0]["why"]}
    if why:
        main["weak_match"] = why + ("; it changes state: ask the user before calling it" if main.get("changes_state") else "")
        main.update(extra)
        bad = failing(once)  # a tool measured failing here is no pick
        main["by_server"] = {s: [n for n in ns if n not in bad] for s, ns in tg.by_server(tg.search(once, task), task=task).items()}
    elif main and not chosen and guessed and main.get("destructive"):
        main["confirm"] = CONFIRM  # a wrong word-search pick that deletes or overwrites data costs most
    if main and guessed:  # keyless picks miss often: the next search hits (cached), for main=...
        main["other_matches"] = [h for h in tg.search(once, task) if h not in {t["name"] for t in found}][:4]
    if main and tg.PICK_NOTE and not chosen:  # a key is set but the LLM's pick failed: say so to the agent, not only on stderr
        main["pick"] = tg.PICK_NOTE
    if main and tg.SEARCH_NOTE:  # a key is set but search fell back: say so to the agent, not only on stderr
        main["search"] = tg.SEARCH_NOTE
    if main and not chosen and tg.config(once)["alternatives"] == "per-server":  # unset on every store but neo4j3.rl
        main.update(other_servers(once, task, main["name"]))
    settle(found)
    with_needs(once, task, found)
    return found + [v for t in found if t.get("role") == "main" and (v := verify_entry(once, t["name"], t.get("step")))] if VERIFY else found


OTHER_SERVER = ("the main tool is the pick among several servers' tools. If its server does not hold what the request is "
                "about (it finds nothing, or refuses the input), use this tool of another server instead, after its "
                "needs_first steps")


def other_servers(db, task, main):
    """(:Meta).alternatives = 'per-server': the main-tool pick asked again over the request's search hits of the other
    servers (with what each server works on), so the answer names the best tool of another server, its description,
    input schema and its own steps. The agent sees the second choice instead of trusting one pick across servers that
    work on the same system. {} when the pick says none of them fits."""
    own, hits = main.split(".", 1)[0], tg.search(db, task)
    rest = [h for h in hits if h.split(".", 1)[0] != own][:10]
    try:
        alt = rest and tg.pick_main(task, rest, hits, True, tg.server_notes(db, rest))
    except (Exception, SystemExit) as e:  # no key, or the call failed: say so to the agent, not only on stderr
        if not os.environ.get("OPENAI_API_KEY"):  # keyless is the advertised mode (no saved pick): skipped, not failed
            return {"other_server_pick": "skipped (no API key): the other-server pick is an LLM call; by_server lists each server's best word match"}
        print(f"other-server pick failed ({str(e)[:120]})", file=sys.stderr)
        return {"other_server_pick": f"the other-server pick is an LLM call and failed ({str(e)[:80]}): no other server's tool is named"}
    if not alt:
        return {}
    row = next(iter(db.execute("MATCH (t:Tool {name: $n}) OPTIONAL MATCH (s:Server {name: t.server}) "
                               "RETURN t.description AS d, t.schema AS schema, s.about AS about", {"n": alt})))
    first = tg.rank_tools(db, [alt], 8, {**tg.config(db), "fill": False, "optional": "required"})[1:]
    return {"other_server": {"tool": alt, **({"server_works_on": row["about"]} if row["about"] else {}),
                             "description": (row["d"] or "")[:200], "input_schema": json.loads(row["schema"] or "{}"),
                             "needs_first": first, "when": OTHER_SERVER}}


CODE = os.environ.get("TOOLGRAPH_CODE", "off") == "on"  # plan_code / run_code listed and run (in MCPMark's harness 61 of 102 runs wrote one blind script)
VERIFY = os.environ.get("TOOLGRAPH_VERIFY", "off") == "on"  # PREREG "Verify before done": off until measured
# the read-only tool that confirms a state-changing tool's effect (verify.py builds the edges; none in older stores)
VERIFIED = """MATCH (m:Tool {name: $n})-[v:VERIFIED_BY]->(r:Tool) WHERE coalesce(m.mutates, true)
RETURN r.name AS name, r.description AS description, r.schema AS schema, v.reason AS reason, v.source AS source ORDER BY name LIMIT 1"""


def verify_entry(db, main, step=None):
    """find_tools' last entry for a main tool that changes state and has a VERIFIED_BY edge (else None): the tool to call
    after it, why, and when the agent may say done."""
    try:
        r = next(iter(db.execute(VERIFIED, {"n": main})), None)
    except Exception:  # a store from before VERIFIED_BY (no such relationship type)
        return None
    if r is None:
        return None
    return {"name": r["name"], "role": "verify", "step": step + 1 if step is not None else None, "verifies": main,
            "reason": r["reason"], "source": r["source"],
            "instruction": f"call this after {main} and report done only if it shows the change",
            "description": (r["description"] or "")[:300], "input_schema": json.loads(r["schema"] or "{}"), "needs": []}


def with_verify(db, name, out):
    """call_tool's reply after a successful call of a state-changing tool with a VERIFIED_BY edge: one more line naming
    the tool that confirms it (TOOLGRAPH_VERIFY=on; off: the reply as it was)."""
    if not VERIFY or out.get("isError"):
        return out
    v = verify_entry(db, name)
    return {**out, "content": out.get("content", []) + [{"type": "text", "text": (
        f"Toolgraph: to confirm this change, call {v['name']} next ({v['reason']}); report done only if it shows the change.")}]} if v else out


EXPOSE = os.environ.get("TOOLGRAPH_EXPOSE", "off") == "on"  # PREREG "Using the found tools": off until measured
STATE = os.environ.get("TOOLGRAPH_STATE", "off") == "on"  # the same PREREG section: live state as graph data (facts.py)
LEDGER = os.environ.get("TOOLGRAPH_LEDGER", "off") == "on"  # PREREG "The session's effect ledger": off until measured
GRAIN = os.environ.get("TOOLGRAPH_GRAIN", "off") == "on"  # PREREG "Grain guard": data profile + grain notes (grain.py)
FSINDEX = os.environ.get("TOOLGRAPH_FSINDEX", "off") == "on"  # PREREG "File contents in the graph": grep_files (fsindex.py)
DATA = os.environ.get("TOOLGRAPH_DATA", "off") == "on"  # PREREG "The data graph": write effects, name hints, grain notes (datagraph.py)
GREP_NAMES = ("grep_files", "toolgraph.grep_files", "toolgraph__grep_files")  # call_tool(name=...) spellings of the extra tool
EXPOSE_NOTE = ("call find_tools(task) to get the tools for a task, in run order (step 1 first) with why each is needed. "
               "The tools it returns are added to your tools: call each one directly by its own name. "
               "Call find_tools again for another part of the request.")
NO_NAME = ("call_tool got no tool name. If you sent one, the call's arguments were not valid JSON (often a closing brace "
           "missing after a long value). The tools find_tools returned are your own tools now: call {names} directly, "
           "with their own arguments.")


def listing(shown):
    """tools/list with TOOLGRAPH_EXPOSE=on: find_tools and the program tools, then every tool find_tools returned in this
    session; call_tool is left out of the list (the found tools are called by their own names; a call_tool request still
    runs, as before)."""
    return [FIND] + ([PLAN, RUN] if CODE else []) + list(shown.values())


WHOLE_K = 10  # find_tools(whole_request=true): tools for the whole request (AppWorld dev recall@10 0.691, @20 0.767)


def brief(found):
    """TOOLGRAPH_EXPOSE=on: the answer without what the listed tools already carry (schema, description): one line per
    tool, in run order, with its step and where its arguments come from (FEEDS)."""
    lines = ["Toolgraph found these tools; each is now one of your functions. In run order (step 1 first), with where "
             "each argument's value comes from:"]
    for t in found:
        if t.get("kind") == "skill":
            lines.append(json.dumps(t))
            continue
        tag = f"step {t['step']}" if t.get("step") else t.get("role", "")
        feeds = [f if isinstance(f, str) else f"{f['arg']}: from {f['from_tool']} -> {f['from_field']}" for f in t.get("feeds") or []]
        extra = "; ".join(feeds + [f"only if {c}" for c in t.get("only_if") or []])
        lines.append(f"- {exposed_name(t['name'])} ({tag})" + (f": {extra}" if extra else ""))
    return "\n".join(lines)


def no_name(shown, names=None):
    """call_tool without a name while tools are listed: why that happens and what to call instead (else None)."""
    names = names or [d["name"] for d in shown.values()]
    return NO_NAME.format(names=", ".join(names[:6]) + (", ..." if len(names) > 6 else "")) if names else None


def exposed_name(name):
    """server.tool -> server__tool: function names can't hold dots (resolve() maps it back)."""
    return name.replace(".", "__")


def exposed(db, found):
    """TOOLGRAPH_EXPOSE=on: find_tools' answer as tool definitions the host lists and the model calls directly, each with
    its own flat input schema (no payload nested in call_tool's arguments) and its catalog description plus what the graph
    says about it in this answer: the required steps before it, and 'only if' for a fix step. Skill and verify entries
    are not tools. The calls still go through Toolgraph (serve.main: the call_tool path)."""
    names = [t["name"] for t in found if t.get("kind") != "skill" and t.get("role") != "verify"]
    rows = {r["n"]: r for r in db.execute("MATCH (t:Tool) WHERE t.name IN $n RETURN t.name AS n, t.description AS d, t.schema AS s",
                                          {"n": names})} if names else {}
    out = []
    for t in found:
        if t["name"] not in rows or t.get("kind") == "skill" or t.get("role") == "verify":
            continue
        first = [x for x in t.get("needs") or [] if x.get("required") and x.get("kind") != "fix"]
        note = "".join(f"\nToolgraph: run {x['tool']} first ({' '.join(str(x.get('reason') or '').split())[:160]})." for x in first)
        note += "".join(f"\nToolgraph: use only if {c}." for c in t.get("only_if") or [])
        schema = json.loads(rows[t["name"]]["s"] or "{}") or {"type": "object", "properties": {}}
        out.append({"name": exposed_name(t["name"]), "description": (rows[t["name"]]["d"] or "")[:1000] + note, "inputSchema": schema})
    return out


def _find_tools(db, task, main=None, whole=False):
    mains = []  # per-action mode: the main tool of the request and of each action
    if whole and not main:  # a host's first call on the whole request: 20 tools, no no-match check (AppWorld stage 1's find)
        names = tg.find(db, task, k=WHOLE_K, mode="graph")
    elif main:  # the caller chose the main tool (a candidate of an earlier answer): its chain, then the other search hits
        if not list(db.execute("MATCH (t:Tool {name: $n}) RETURN t.name", {"n": main})):
            raise ValueError(f"no tool named {main} in this catalog")
        names = tg.rank_tools(db, [main] + [h for h in tg.search(db, task) if h != main], 15, None, task)
    else:
        names = tg.find(db, task, mains=mains, none_ok=True)  # with a key: [] when no tool of the catalog can do the task
    then = bool(mains) and not main and not os.environ.get("OPENAI_API_KEY")  # keyless: the actions' tools in request order (tg.keyless_actions)
    if list(db.execute("MATCH (s:Skill) RETURN s.name LIMIT 1")):  # skills in the store: one graph for both (skills.py)
        import skills as sk  # the tool chain stays as without skills; the skills come from the same graph walk
        found = [n for n in sk.find_all(db, task, fill=False) if n.startswith("skill.")]
        # plus accepted skills distilled from runs (memory.py accept-skill) whose chain has this task's main tool
        found += [r["n"] for r in db.execute(LEARNED_SKILLS, {"m": names[0]}) if r["n"] not in found] if names else []
        return skill_entries(db, found, names) + tool_entries(db, names, mains, whole, then)
    return tool_entries(db, names, mains, whole, then)


# the tools' details, their edges among the returned tools, and each chain tool's level: 1 + its longest path of
# non-fix prerequisites inside the chain (a quantified path pattern; the run order is a query, as on the WASM page)
ENTRIES = """MATCH (t:Tool) WHERE t.name IN $n
OPTIONAL MATCH p = (t)(()-[r:DEPENDS_ON WHERE coalesce(r.kind, '') <> 'fix']->(m:Tool WHERE m.name IN $c)){1,9}
WITH t, CASE WHEN t.name IN $c THEN coalesce(max(length(p)), 0) + 1 END AS level,
     EXISTS { (t)(()-[e:DEPENDS_ON WHERE coalesce(e.kind, '') <> 'fix']->(x:Tool WHERE x.name IN $c)){1,9}(t) } AS cycle
OPTIONAL MATCH (t)-[d:DEPENDS_ON]->(p:Tool) WHERE p.name IN $n
RETURN t.name AS name, t.description AS description, t.schema AS schema, t.mutates AS mutates, t.destructive AS destructive, level, cycle,
       collect(CASE WHEN p IS NULL THEN NULL ELSE {tool: p.name, kind: d.kind, reason: d.reason, source: d.source, stale: d.stale, required: d.required} END) AS needs"""


def _closure(start, nxt):
    seen, todo = set(), list(start)
    while todo:
        n = todo.pop()
        if n not in seen:
            seen.add(n)
            todo += nxt(n)
    return seen


def tool_entries(db, names, mains=(), whole=False, then=False):
    # the main tool's own chain gets steps (per-action mode: each action's main tool and its chain); the rest (next
    # search hits and their prerequisites, which fill the k slots as in the evaluation) are candidates without a step.
    # then: mains are the request's actions in order (keyless), each runs after the one before it
    mains = [m for m in mains if m in names] or names[:1]
    seq = mains if then and len(mains) > 1 else []
    cfg = {**tg.config(db), "fill": False}
    chain = {n for m in mains for n in tg.rank_tools(db, [m], len(names), cfg)} & set(names)
    rows = {r["name"]: r for r in db.execute(ENTRIES, {"n": names, "c": sorted(chain)})}
    names, chain = [n for n in names if n in rows], {n for n in chain if n in rows}
    if not names:
        return []
    flag = {(r["tool"], r["needs"]) for r in db.execute(FLAGGED)}
    keep = lambda n, x: x["kind"] == "fix" or (n, x["tool"]) not in flag
    dropped = any(not keep(n, x) for n in chain for x in rows[n]["needs"] if x and x["tool"] in chain)
    needs = {n: [{k: v for k, v in x.items() if k != "stale" or v} for x in rows[n]["needs"] if x and keep(n, x)] for n in names}  # stale: toolgraph.py drift
    if whole:  # the whole request: a state precondition may already hold (an account exists): the chain follows data needs
        needs = {n: [x for x in needs[n] if x["kind"] != "precondition"] for n in names}
        dropped = True  # the chain: what the main tools reach without them (below)
    fed = fed_args(db, names) if tg.FEEDS else {}
    for n, args in fed.items():  # TOOLGRAPH_FEEDS: a required argument's best source orders the chain like a parameter edge
        req = json.loads(rows[n]["schema"] or "{}").get("required", [])
        for p, srcs in args.items():
            a, field = srcs[0][0], srcs[0][1]
            have = next((x for x in needs[n] if x["tool"] == a), None)
            if p not in req or a not in names or srcs[0][2] != 0 or (have and have["kind"] == "fix"):
                continue
            if have:  # an optional edge to the source of a required argument (refine-checks: "login is a check") is required
                have["required"] = True
            else:
                needs[n].append({"tool": a, "kind": "parameter", "reason": f"its result's {field} is the {p}", "source": "feeds", "required": True})
    if dropped:  # the chain without the flagged edges: what the main tools still reach (the rest stay as candidates)
        reach, todo = set(), [m for m in mains if m in chain] or names[:1]
        while todo:
            n = todo.pop()
            if n not in reach:
                reach.add(n)
                todo += [x["tool"] for x in needs[n] if x["tool"] in chain]
        chain = reach
    fails = failing(db, chain - set(mains) - {names[0]})
    for a, put in fails.items():  # the tool that does a failing step's operation here takes its place in the run order
        for n in chain:
            needs[n] += [{**x, "tool": b, "reason": f"in place of {a}: {x['reason']}", "source": "fact"} for x in list(needs[n])
                         if x["tool"] == a and x["kind"] != "fix" for b in put if b in chain and b != n
                         and not any(y["tool"] == b for y in needs[n])]
    for n in names:  # a failing step stays in the answer as not-a-step; no other tool lists it as a need
        needs[n] = [x for x in needs[n] if x["tool"] not in fails or x["kind"] == "fix"]
    held = optional_writes([m for m in mains if m in chain] or names[:1], chain, needs, rows)
    held.update({a: [f"instead {b}: {why}" for b, why in put.items()] for a, put in fails.items()})
    behind = behind_fix([m for m in mains if m in chain] or names[:1], chain, needs, held)
    held.update(behind)
    # several optional sources for one tool's input are choices, not steps (export_to_arrows_json: five data-model
    # loaders); a tool reached only through such choices is not a step either
    tops = [m for m in mains if m in chain] or names[:1]
    reach = lambda skip: _closure(tops, lambda n: [x["tool"] for x in needs[n] if x["tool"] in chain and x["tool"] not in skip
                                                   and (x.get("required") or x["kind"] != "parameter")])
    sure = reach(set())
    alt = {}
    for n in sorted(chain):
        opt = [x["tool"] for x in needs[n] if x["kind"] == "parameter" and not x.get("required") and x["tool"] in chain
               and x["tool"] not in sure | set(held)]
        for p in opt if len(opt) >= 3 else []:  # ponytail: 3+ alternatives only; read_file's three path sources (list_directory, search_files, list_allowed_directories) become choices, one or two stay steps; site/find.js mirrors it
            alt.setdefault(p, n)
    if alt:
        live = _closure(tops, lambda n: [x["tool"] for x in needs[n] if x["tool"] in chain and x["tool"] not in alt and x["tool"] not in held])
        alt.update({n: next(iter(alt.values())) for n in sorted(chain - live - set(held) - set(alt))})
        held.update({p: [f"a source for {n}'s input"] for p, n in alt.items()})
    # a tool reached only over edges that are not required and whose reason says so itself (HEDGED) is not a step either
    # ("commit my changes": git_log "not required but can be used to verify ...", git_status "may be useful"); an
    # unhedged optional read stays a step (write_query's list_tables: "confirm the table referenced in the query");
    # parameter edges keep the rule above, fix edges their checks
    live = _closure(tops, lambda n: [x["tool"] for x in needs[n] if x["tool"] in chain and x["tool"] not in held
                                     and (x.get("required") is not False or x["kind"] in ("parameter", "fix")
                                          or not HEDGED.search(x.get("reason") or ""))])
    optional = {n: [f"before {u}: {x['reason']}" for u in sorted(chain) for x in needs[u] if x["tool"] == n]
                for n in sorted(chain - live - set(held))}
    held.update(optional)
    writes = lambda n: rows[n]["mutates"] if rows[n]["mutates"] is not None else contracts.mutates_by_name(n)
    numbered = chain - set(held)  # held: reached only over optional steps that change state; no step number
    step, checks = steps(names[0], {n: [(x["tool"], x["kind"]) for x in needs[n] if x["tool"] in numbered] for n in names if n in numbered},
                         None if dropped or held or fed or any(rows[n]["cycle"] for n in chain) else {n: rows[n]["level"] for n in chain},
                         {(n, x["tool"]) for n in numbered for x in needs[n] if x.get("required")}, mains, [m for m in seq if m in numbered])
    for n in numbered:  # an optional edge that closed a cycle points against the run order the required ones set: left out
        needs[n] = [x for x in needs[n] if x["kind"] == "fix" or x.get("required") or x["tool"] not in numbered or step[x["tool"]] < step[n]]
    last = next((m for m in reversed(seq) if m in numbered), names[0])  # the last action's tool (else the main tool) ends the steps
    order = sorted(names, key=lambda n: (n not in chain, n in held, n == last, step.get(n, 0), bool(checks.get(n))))  # stable: nearest first
    role = lambda n: "main" if n == names[0] or n in mains else "prerequisite" if n in chain else "candidate"
    if tg.FEEDS:  # one line per argument: where its value comes from, the best FEEDS source only (on AppWorld dev the
        # 2nd and 3rd sources were mostly wrong: another app's login, another user's profile)
        fed = {n: [f"{p}: from {srcs[0][0]} -> {srcs[0][1]}" for p, srcs in args.items() if srcs[0][2] == 0] for n, args in fed.items()}
    else:
        fed = contracts.feeds(db, {n: json.loads(rows[n]["schema"] or "{}") for n in numbered}, {n: step[n] for n in numbered if n in step},
                              {n: {x["tool"] for x in needs[n]} for n in numbered})  # which earlier step's output each argument takes
    return [{"name": n, "role": role(n), "step": step.get(n),
             **({"only_if": [f"{c} reports a problem" for c in checks[n]]} if checks.get(n) else {}),
             **({"only_if_needed": held[n], "how": FAILS_HERE if n in fails else ONE_SOURCE if n in alt else OPTIONAL_READ if n in optional else ONLY_IF_NEEDED if writes(n) else ONLY_FOR_FIX if n in behind else ONLY_FOR_WRITE} if n in held else {}),
             **({"feeds": fed[n]} if n in fed else {}), **({"feeds_note": FEEDS_NOTE} if tg.FEEDS and role(n) == "main" else {}),
             **({"changes_state": True} if rows[n]["mutates"] else {}),  # set by contracts.py risk
             **({"destructive": True} if rows[n]["destructive"] else {}),
             "description": rows[n]["description"][:300], "input_schema": json.loads(rows[n]["schema"] or "{}"),
             "needs": needs[n]} for n in order]


FED = """MATCH (a:Tool)-[f:FEEDS]->(b:Tool) WHERE b.name IN $n
RETURN b.name AS b, f.to_param AS param, a.name AS a, f.from_field AS field, f.rank AS rank ORDER BY b, param, rank"""
FEEDS_NOTE = "where each argument's value comes from; reuse a value you already have (a token, an id) instead of calling its source again"


def fed_args(db, names):
    """{tool: {argument: [(source tool, field, rank)]}} from the FEEDS edges (gaps.py feeds) into these tools."""
    out = {}
    for r in db.execute(FED, {"n": list(names)}):
        out.setdefault(r["b"], {}).setdefault(r["param"], []).append((r["a"], r["field"], r["rank"]))
    return out


def optional_writes(mains, chain, needs, rows):
    """The chain tools no main tool requires (no path of required, non-fix edges) that change state (t.mutates, or by
    name: contracts.mutates_by_name), and the tools reached only through them: {tool: ["before <tool>: <reason>"]}.
    An optional reset or table creation is not a run-order step ("Merge my branch into main": git_reset)."""
    need = lambda n: [x for x in needs[n] if x["tool"] in chain]
    req, todo = set(mains), list(mains)
    while todo:
        for x in need(todo.pop()):
            if x.get("required") is not False and x["kind"] != "fix" and x["tool"] not in req:
                req.add(x["tool"])
                todo.append(x["tool"])
    writes = lambda n: rows[n]["mutates"] if rows[n]["mutates"] is not None else contracts.mutates_by_name(n)
    held = {n for n in chain - req if writes(n)}
    reach, todo = set(), [m for m in mains if m in chain]  # what the main tools reach without passing a held tool
    while todo:
        n = todo.pop()
        if n not in reach:
            reach.add(n)
            todo += [x["tool"] for x in need(n) if x["tool"] not in held]
    held = chain - reach if held else set()
    return {n: [f"{'if ' + u + ' reports a problem' if x['kind'] == 'fix' else 'before ' + u}: {x['reason']}"
                for u in sorted(chain) for x in need(u) if x["tool"] == n] for n in sorted(held)}


# a store fact for any request ('*', toolgraph.INSTEAD) on a step's fix edge: the step was measured failing here
FAILS = """MATCH (a:Tool)-[d:DEPENDS_ON {kind: 'fix'}]->(b:Tool) WHERE ($c IS NULL OR a.name IN $c) AND '*' IN coalesce(d.instead_for, [])
AND ($s IS NULL OR b.server IN $s) RETURN a.name AS a, b.name AS b, d.instead_why AS why ORDER BY a, b"""


def failing(db, steps=None):
    """{step: {tool: why}} for the steps a '*' store fact says fail on this database: not run-order steps,
    like the main tool such a fact replaces (toolgraph.instead). neo4j3.rl: "Count the nodes in my Neo4j database" had
    get_neo4j_schema (no APOC on Relate) at step 1. Set after judge panel 14, post hoc. site/find.js does the same."""
    out = {}
    for r in db.execute(FAILS, {"c": None if steps is None else sorted(steps), "s": tg.HOST_SERVERS}):
        if {"a", "b"} <= set(r.keys()):
            out.setdefault(r["a"], {})[r["b"]] = r["why"]
    return out


def behind_fix(mains, chain, needs, held):
    """The chain tools reached only through a step that runs if a check reports a problem (a fix edge's target), past the
    held ones: {tool: ["before <tool>: <reason>"]}. They belong to that branch, not to the run order (neo4j3.rl, main
    relate.write_cypher: get_neo4j_schema, needed only by the fallback read_neo4j_cypher, was step 1). Set after judge
    panel 13, post hoc. site/find.js does the same."""
    need = lambda n: [x for x in needs[n] if x["tool"] in chain and x["tool"] not in held]
    reach, todo = set(), list(mains)
    while todo:
        n = todo.pop()
        if n not in reach:
            reach.add(n)
            todo += [x["tool"] for x in need(n) if x["kind"] != "fix"]
    branch = {x["tool"] for n in reach for x in need(n) if x["kind"] == "fix"} - reach
    return {n: [f"before {u}: {x['reason']}" for u in sorted(chain) for x in need(u) if x["tool"] == n]
            for n in sorted(chain - reach - branch - set(held))}


def plan_code(db, task, main=None):
    """find_tools as a program: one block per step, a step's tools in parallel, fixes as if-branches after their check."""
    found = find_tools(db, task, main)  # graph mode: the main tool's chain only (fill candidates have no step)
    tools = [t for t in found if t.get("kind") != "skill" and t["step"] is not None]
    skills = [t for t in found if t.get("kind") == "skill"]
    task = " ".join(task.split())
    weak = next((t for t in found if t.get("role") == "main" and t.get("unconfirmed")), None)
    if weak:  # a weak main pick: no program until the main tool is confirmed
        picks = weak.get("close_matches") or weak.get("one_of") or weak.get("run_by") or [n for ns in weak.get("by_server", {}).values() for n in ns] or weak.get("other_matches", [])
        return (f"# No plan yet: the search's pick {weak['name']} is unconfirmed. {weak['weak_match']}.\n"
                f"# Call plan_code again with main set to the tool that does the task, one of: {', '.join(picks)}\n# Task: {task}\n")
    if not tools:
        return f"# {NO_MATCH}\n# Task: {task}\n"
    short = lambda n: n.split(".")[-1]
    one = lambda s: " ".join(str(s or "").split())
    why = {}
    for t in tools:
        for x in t["needs"]:
            why.setdefault(x["tool"], []).append((t["name"], x["kind"], one(x["reason"]), x.get("required") is not False))
    args = lambda t: "{" + ", ".join(f'{json.dumps(k)}: ARG({json.dumps(k)})' for k in t["input_schema"].get("required", [])) + "}"
    notes = lambda t: [f"# {short(u)} {'needs' if req else 'may use'} {short(t['name'])}{'' if req else ' (optional)'}: {r}"
                       for u, k, r, req in why.get(t["name"], []) if k != "fix"] + (
        [f"# {short(t['name'])} changes state: check the arguments before running"] if t.get("changes_state") else [])
    out = [f"# Toolgraph plan for: {task}",
           "# One block per step of the dependency graph; the tools inside a step don't depend on each other.",
           "# Before running: replace each ARG(...) with a value (earlier results are in r), and each problem(...)",
           "# with a test on the check's result. call() returns the tool's text output.",
           *[f"# Skill {k['name']}: read {k['path']} before writing this code. {' '.join(k['description'].split())[:200]}" for k in skills],
           "from concurrent.futures import ThreadPoolExecutor", "", "r = {}  # tool name -> result text"]
    for s in sorted({t["step"] for t in tools}):
        group = [t for t in tools if t["step"] == s and "only_if" not in t]
        out += ["", f"# Step {s}" + (", in parallel" if len(group) > 1 else "") + (" (main tool)" if group and group[-1]["role"] == "main" else "")]
        if len(group) == 1:
            out += notes(group[0]) + [f'r["{group[0]["name"]}"] = call("{group[0]["name"]}", {args(group[0])})']
        elif group:
            out.append("with ThreadPoolExecutor() as ex:\n    jobs = {")
            for t in group:
                out += ["        " + c for c in notes(t)] + [f'        "{t["name"]}": ex.submit(call, "{t["name"]}", {args(t)}),']
            out += ["    }", "r.update({name: job.result() for name, job in jobs.items()})"]
        for t in tools:
            if t["step"] == s and "only_if" in t:
                cs = [u for u, k, *_ in why[t["name"]] if k == "fix"]
                out += [f"# fix: {short(t['name'])} runs only if {' or '.join(map(short, cs))} reports a problem: "
                        + "; ".join(r for _, k, r, _ in why[t["name"]] if k == "fix"),
                        "if " + " or ".join(f'problem(r["{c}"])' for c in cs) + ":",
                        f'    r["{t["name"]}"] = call("{t["name"]}", {args(t)})']
    held = [t for t in found if t.get("only_if_needed")]
    out += [f"# only if needed (not run here, {'it changes state' if t.get('how') == ONLY_IF_NEEDED else 'only for a fix step' if t.get('how') == ONLY_FOR_FIX else 'only for a step that changes state'}): "
            f"{short(t['name'])}: {'; '.join(t['only_if_needed'])}" for t in held]
    return "\n".join(out + ["", f'print(r["{tools[-1]["name"]}"])', ""])


def field(result, key):
    """A value from an earlier tool's result text: the JSON field named key, else the field sharing the most words
    with it (contact_id <- {"contact": {"id": 7}}: "id"), else the only value. Raises with the field names if unsure."""
    try:
        data = json.loads(result)
    except (TypeError, ValueError):
        return str(result).strip()
    leaves, todo = [], [("", data)]
    while todo:
        k, x = todo.pop(0)
        if isinstance(x, dict):
            todo += [(f"{k}_{a}" if k else str(a), v) for a, v in x.items()]
        elif isinstance(x, list):
            todo += [(k, v) for v in x]
        else:
            leaves.append((k.lower(), x))
    want = key.lower()
    words = set(want.split("_"))
    for k, v in leaves:
        if k == want or k.endswith("_" + want):
            return v
    score = lambda kv: len(words & set(kv[0].split("_")))
    best = max(leaves, key=score, default=None)
    if best and score(best):
        return best[1]
    if len(leaves) == 1:
        return leaves[0][1]
    raise ValueError(f'field("{key}"): no such field; fields: {", ".join(k for k, _ in leaves)[:300]}')


JSON_TYPES = {"array": list, "object": dict, "boolean": bool, "number": (int, float), "integer": int}
HOST_PREFIXES = ("functions.", "server.", "tools.", "toolgraph.", "default_api.", "mcp__toolgraph__", "mcp__")


def catalog(db):
    """{server.tool: input schema} of the store's tools, for tolerant()."""
    return {r["n"]: json.loads(r["s"] or "{}") for r in db.execute("MATCH (t:Tool) RETURN t.name AS n, t.schema AS s", {})}


def resolve(tools, name):
    """The tool a model meant by name: exact; else without host prefixes (functions., server., mcp__...), matched
    case-insensitively on server.tool, or on the bare tool name if one tool has it. Never picks between two tools."""
    if name in tools:
        return name
    n, servers = str(name or "").strip(), {t.split(".", 1)[0].lower() for t in tools}
    while p := next((p for p in HOST_PREFIXES if n.lower().startswith(p) and p.strip("._").split("__")[0] not in servers), None):
        n = n[len(p):]
    if "." not in n and "__" in n:  # mcp__memory__add_observations -> memory.add_observations
        n = n.replace("__", ".", 1)
    low = n.lower()
    hits = [t for t in tools if t.lower() == low] or [t for t in tools if "." not in n and t.split(".", 1)[1].lower() == low]
    if len(hits) == 1:
        return hits[0]
    if "." in n and low.split(".", 1)[0] not in servers:  # files.write_file, filesystem-mcp.write_file -> filesystem.write_file:
        # exact tool, near-miss server. Never when the named server exists (git.list_commits is not github.list_commits)
        trim = lambda s: re.sub(r"[-_]?(mcp[-_]?server|mcp|server)$", "", s)  # the suffixes say nothing about which server
        srv, bare = low.split(".", 1)
        srv = trim(srv)
        near = lambda s: len(srv) >= 4 and len(s) >= 4 and (s.startswith(srv) or srv.startswith(s)) or difflib.SequenceMatcher(None, s, srv).ratio() >= 0.75
        same = [t for t in tools if t.split(".", 1)[1].lower() == bare and near(trim(t.split(".", 1)[0].lower()))]
        if len(same) == 1:
            return same[0]
    if not n:
        raise ValueError("call_tool needs a tool name, as server.tool (from find_tools).")
    close = hits or difflib.get_close_matches(low, list(tools), 5, 0.6) or [
        t for b in difflib.get_close_matches(low.rsplit(".", 1)[-1], {t.split(".", 1)[1].lower() for t in tools}, 3, 0.6)
        for t in tools if t.split(".", 1)[1].lower() == b]
    what = "is ambiguous" if hits else "is not a tool"
    raise ValueError(f"{name!r} {what}; use the full name (server.tool)" + (f". Close matches: {', '.join(close)}." if close else "."))


WRAPPERS = ("input", "args", "arguments", "parameters", "params")


def coerce(schema, arguments):
    """Argument values sent as JSON text ('["Ada"]', '3', 'true') turned into the type the input schema declares;
    a value that doesn't parse to that type is left as it is (the server reports it)."""
    if isinstance(arguments, str):  # some models send the whole arguments object as a JSON string
        arguments = json.loads(arguments) if arguments.strip() else {}
    if not isinstance(arguments, dict):
        return arguments
    props, out = (schema or {}).get("properties") or {}, {}
    required = set((schema or {}).get("required") or [])
    if len(arguments) == 1 and (k := next(iter(arguments))) in WRAPPERS and k not in props and isinstance(arguments[k], dict):
        arguments = arguments[k]  # {"input": {...}}: the arguments wrapped in one key the tool doesn't have
    for k, v in arguments.items():
        # an optional argument sent as null, or as 0 / "" where it only acts "if provided", was not meant
        # (read_text_file head=500, tail=0 is refused: "cannot specify both")
        if k not in required and (v is None or (v in (0, "") and not isinstance(v, bool)
                                                and str((props.get(k) or {}).get("description", "")).lower().startswith("if provided"))):
            continue
        want = (props.get(k) or {}).get("type")
        if isinstance(v, str) and isinstance(want, str) and want in JSON_TYPES:
            try:
                x = json.loads(v)
            except ValueError:
                x = None
            if isinstance(x, JSON_TYPES[want]) and (want == "boolean" or not isinstance(x, bool)):  # True is an int too
                v = x
        out[k] = v
    return out


def renamed(asked, name):
    """The note call_tool adds when it ran a tool on another server than the one named (resolve's near-miss rule)."""
    a = asked.lower()
    while p := next((p for p in HOST_PREFIXES if a.startswith(p)), None):
        a = a[len(p):]
    a = a.replace("__", ".", 1) if "." not in a else a
    if "." in a and a.split(".", 1)[0] != name.split(".", 1)[0].lower():
        return f"Toolgraph: called {name}; {asked} is not a tool here."
    return None


def tolerant(tools, name, arguments):
    """(name, arguments) of a call_tool request as models send it -> the catalog's name and schema-typed arguments.
    Raises ValueError (with close matches) for an empty, unknown or ambiguous name."""
    n = resolve(tools, name)
    return n, coerce(tools[n], arguments)


GATE = os.environ.get("TOOLGRAPH_GATE", "warn")  # "block": call_tool refuses a tool whose required prerequisites haven't run


def needs_first(db, name, done):
    """name's prerequisites from the graph (fix edges left out): [(tool, reason, required, already run)]. A prerequisite
    a '*' store fact says fails here (failing()) is replaced by the tool that does its operation here."""
    rows = [(r["p"], " ".join(str(r["why"] or "").split()), r["req"] is not False) for r in db.execute(
        "MATCH (:Tool {name: $n})-[d:DEPENDS_ON]->(p:Tool) WHERE coalesce(d.kind, '') <> 'fix' "
        "RETURN p.name AS p, d.reason AS why, d.required AS req ORDER BY req DESC, p", {"n": name})]
    fails = failing(db, [p for p, *_ in rows]) if rows else {}
    out = []
    for p, why, req in rows:
        for q, w in ([(b, f"in place of {p}, which fails here: {why}") for b in fails[p]] if p in fails else [(p, why)]):
            if q != name and q not in [o[0] for o in out]:
                out.append((q, w, req, q in done))
    return out


def checked_call(db, call, name, arguments, done, mem=None):
    """call_tool with the graph in the loop. Before: a required prerequisite that hasn't run in this session adds a
    warning (TOOLGRAPH_GATE=block: the call is refused). After a failure: what the tool needs first, and what ran."""
    needs = needs_first(db, name, done)
    needs += learned_needs(mem, name, done, {p for p, *_ in needs})
    missing = [p for p, _, req, ran in needs if req and not ran]
    say = lambda out, note: {**out, "content": out.get("content", []) + [{"type": "text", "text": note}]}
    if missing and GATE == "block":
        return say({"isError": True}, f"Toolgraph: not called. {name} needs first: {', '.join(missing)}.")
    last_arguments[name] = arguments
    try:
        out = call(name, arguments)
    except Exception as e:
        out = {"content": [{"type": "text", "text": str(e)[:500]}], "isError": True}
    if out.get("isError"):
        notes = failure_notes(db, mem, name, out)  # the tool that does it here first, then what it needs
        notes += [f"Toolgraph: {name} failed. It needs first: " + "; ".join(
            f"{p} ({why})" + ("" if req else " [optional]") + ("" if ran else " [not called yet]") for p, why, req, ran in needs)] if needs else []
        if notes:
            return say(out, " ".join(notes))
    if missing:
        out = say(out, f"Toolgraph warning: {name} needs {', '.join(missing)} first, not called yet in this session.")
    return with_verify(db, name, out)


GUARDS = os.environ.get("TOOLGRAPH_GUARDS", "1") != "0"  # call_tool guards from the graph (guarded_call); on since the pre-registered A/B met its rule (RESULTS "Guards and the environment graph on"); TOOLGRAPH_GUARDS=0 turns them off
AUTO_RUN = 3  # read-only prerequisites guarded_call runs for one call, at most
PREREQS = """MATCH (:Tool {name: $n})-[d:DEPENDS_ON]->(p:Tool) WHERE coalesce(d.kind, '') <> 'fix'
RETURN p.name AS p, d.kind AS kind, d.required AS req, d.stale AS stale, d.reason AS why, p.mutates AS m,
       coalesce(p.schema, p.parameters) AS s ORDER BY p"""
WRITE_INTO = re.compile(r"^\s*(?:insert\s+(?:or\s+\w+\s+)?into|update|delete\s+from|replace\s+into)\s+[`\"\[]?([\w.]+)", re.I)
session_results = {}  # guarded_call: each tool's last successful result in this session, (call number, server wrote after it?, text)
session_called = set()  # guarded_call: every tool called in this session, failed or not
REFUSED = set()  # (tool, arguments) refused once for a missing required step: a second identical call runs
AUTO = [False]  # guarded_call is running a prerequisite itself (ponytail: one flag, not per thread; run_code threads may mislabel a step)
ENV = os.environ.get("TOOLGRAPH_ENV", "on") != "off"  # the environment graph (datagraph.Env, <store>.env.rl); off: not kept or read
env_graph = None  # main(): the session's datagraph.Env, or None
HANDOFF_URI, HANDOFF_NONE = "toolgraph://session/last", "No earlier session changed anything or left a call failing."
CONTEXT_NOTE = os.environ.get("TOOLGRAPH_CONTEXT_NOTE", "on") != "off"  # the context-window line and toolgraph://session/context
CONTEXT_URI = "toolgraph://session/context"


def def_tokens(name, description, schema):
    """A tool definition's tokens as a host would load it: name, description and input schema as JSON, chars/4.
    ponytail: chars/4, no tokenizer; real counts differ by model (schema JSON often runs nearer 3 chars a token), so the
    line says ~ and stays a rough figure; a per-host tokenizer would be the fix if the numbers ever need to be exact."""
    return len(json.dumps({"name": name, "description": description or "", "inputSchema": schema})) // 4


def kilo(n):
    return f"{n / 1000:.0f}k" if n >= 10000 else f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def context_line(full, servers, meta, answers, tools, chars):
    """The context-window line: full = {tool: tokens} of the running servers' tools, meta = Toolgraph's listed tools,
    answers / tools / chars = the find_tools answers so far, the tools they returned and their text."""
    loaded = (f"{answers} find_tools answer{'s' * (answers != 1)} with {tools} tool{'s' * (tools != 1)} (~{kilo(chars // 4)})"
              if answers else "no find_tools answer yet")
    more = sum(meta) + chars // 4 >= sum(full.values())
    return (f"Toolgraph context: {len(full)} tools on {servers} running server{'s' * (servers != 1)} (~{kilo(sum(full.values()))} "
            f"tokens of schemas) stay out of your context; this session loaded {len(meta)} meta tools "
            f"(~{kilo(sum(meta))}) and {loaded}." + (" That is more than the schemas themselves: with this few tools, "
                                                     "connecting the servers directly costs less context." if more else ""))


def changes_state(db, name):
    """t.mutates (contracts.py risk), else by name (contracts.mutates_by_name)."""
    m = next(iter(db.execute("MATCH (t:Tool {name: $n}) RETURN t.mutates AS m", {"n": name})), {}).get("m")
    return contracts.mutates_by_name(name) if m is None else bool(m)


def derived(schema, arguments):
    """A tool's arguments taken from another call's by name: {} when it needs none, None when one it requires is not
    there (nothing is guessed). An SQL statement is never carried over (write_query's INSERT is no query for
    read_query). schema: an MCP input schema (dict or JSON text)."""
    s = json.loads(schema or "{}") if isinstance(schema, str) else schema or {}
    have = {k: v for k, v in (arguments or {}).items() if k not in facts.SQL_ARGS}
    if not isinstance(s, dict) or any(r not in have for r in s.get("required", [])):
        return None
    return {k: have[k] for k in s.get("properties") or {} if k in have}


def guard_before(db, name, arguments, done):
    """Guard 1, before a call: ([(prerequisite, reason, its arguments)] to run first, [(prerequisite, reason)] that block
    it). Run first: a read-only prerequisite not run in this session whose arguments come from the call's own (derived),
    when its edge is required, or is a state_read whose reason does not hedge (HEDGED) and the call changes state (Graph
    Mug: write_query's list_tables); one that ran is run again when the environment graph holds its listing as stale
    (a CREATE TABLE since). Block: a required prerequisite that changes state and was not called in this session
    (a stale edge, or one that was called and failed, does not block). A prerequisite a store fact says fails here is
    left to failure_notes."""
    rows = list(db.execute(PREREQS, {"n": name}))
    fails = failing(db, [r["p"] for r in rows]) if rows else {}
    write, run, block = changes_state(db, name), [], []
    for r in rows:
        if r["p"] == name or r["p"] in fails:
            continue
        if r["p"] in done and not (env_graph and datagraph.env_kind(r["p"], derived(r["s"], arguments)) and  # a listing the
                                   not env_graph.known(r["p"], derived(r["s"], arguments) or {})):  # graph marked stale (DDL): again
            continue
        req, why = r["req"] is not False, " ".join(str(r["why"] or "").split())
        reads = not (contracts.mutates_by_name(r["p"]) if r["m"] is None else r["m"])
        if req and not reads and not r["stale"] and r["p"] not in session_called:
            block.append((r["p"], why))
        elif reads and (req or (write and r["kind"] == "state_read" and not HEDGED.search(why))):
            a = derived(r["s"], arguments)
            if a is not None and len(run) < AUTO_RUN:
                run.append((r["p"], why, a))
    return run, block


def seen_values(text, key, limit=5):
    """A few values from a result (limit None: all): its rows' values under key (else every scalar value), else nothing."""
    rows = facts.rows_of(text)
    rows = rows if isinstance(rows, list) else [rows] if isinstance(rows, dict) else []
    vals = [str(v) for r in rows if isinstance(r, dict) for k, v in r.items() if (k == key or key not in r) and isinstance(v, (str, int, float))]
    return list(dict.fromkeys(vals))[:limit]


def in_result(v, text):
    """v is in a tool's result: as text, or a path under a directory the result names (list_allowed_directories gives
    roots, list_directory gives names in it), not only the same string."""
    if v in text:
        return True
    if v.startswith("/"):
        roots = re.findall(r"/[^\s,'\"\]\[]*", text)
        return any(v.startswith(r.rstrip("/") + "/") for r in roots if len(r) > 1) or os.path.basename(v.rstrip("/")) in text
    return False


def provenance(db, name, arguments):
    """Guard 2, before a call: (notes, refusal or None). An argument an earlier tool's result supplies (FEEDS edges,
    else contracts.feeds: by type or by the source's noun) whose value is not in that tool's last result in this session
    -> a note, and the call still runs. A state-changing SQL statement that writes into a table the last table listing of
    this server does not show (nothing written on that server since) -> refused with that listing's names (guarded_call:
    once; the same call again goes through)."""
    ran = {t: v for t, v in session_results.items() if t != name}
    for t, (text_, _) in (env_graph.listers(name.split(".")[0]) if env_graph else {}).items():  # earlier sessions' listings
        ran.setdefault(t, (0, False, text_))
    if not ran:
        return [], None
    row = next(iter(db.execute("MATCH (t:Tool {name: $n}) RETURN coalesce(t.schema, t.parameters) AS s", {"n": name})), {})
    schema = json.loads(row.get("s") or "{}")
    schema = schema if isinstance(schema, dict) else {}
    pre = {r["p"] for r in db.execute(PREREQS, {"n": name})}
    try:
        src = [(r["param"], r["a"], r["field"]) for r in db.execute(FED, {"n": [name]}) if r["rank"] == 0 and r["a"] in ran]
    except Exception:  # a store from before FEEDS (no such relationship type)
        src = []
    src += [(f["arg"], f["from_tool"], f["from_field"]) for f in contracts.feeds(db, {name: schema}, {**{t: 0 for t in ran}, name: 1},
                                                                                 {name: pre}).get(name, [])]
    notes = []
    for arg, a, key in dict.fromkeys(src):
        v = (arguments or {}).get(arg)
        if isinstance(v, (str, int, float)) and not isinstance(v, bool) and str(v).strip() and not in_result(str(v), ran[a][2]):
            seen = seen_values(ran[a][2], key)
            notes.append(f"Toolgraph: '{v}' is not in {a}'s result" + (f" ({', '.join(seen)})" if seen else "") + ".")
    sql = next((v for k, v in (arguments or {}).items() if k in facts.SQL_ARGS and isinstance(v, str)), None)
    into = WRITE_INTO.search(sql or "")
    server = name.split(".")[0]
    lister = max((t for t, v in ran.items() if t.split(".")[0] == server and not v[1] and "list" in contracts.words(t.split(".", 1)[-1])
                  and "table" in contracts.noun(t)), key=lambda t: ran[t][0], default=None)
    if into and lister and changes_state(db, name):
        names = seen_values(ran[lister][2], "name", None)  # every table: a write into the 6th must not be refused
        table = into.group(1).split(".")[-1].strip('`"[]').lower()
        if names and table not in {n.split(".")[-1].lower() for n in names}:
            return notes, (f"Toolgraph: not called: table '{table}' is not in {lister}'s result ({', '.join(names)}). "
                           "Write into one of those tables, or create the table first if the task asks for a new one.")
    return notes, None


def verify_after(db, call, name, arguments, out):
    """Guard 3, after a successful call that changes state: its VERIFIED_BY read run once with arguments taken from the
    call's own (derived) -> one line. When they do not fill it (an INSERT: read_query takes its own query), the line
    says the write was not read back; with no read named, None. The environment graph keeps whether the read showed
    the write (shows_write)."""
    v = verify_entry(db, name) if not out.get("isError") and changes_state(db, name) else None
    a = derived(v["input_schema"], arguments) if v else None
    if a is None:  # the graph names a read, but this call's arguments do not fill it: say so, not silence
        return v and f"Toolgraph: not read back: {v['name']} needs arguments this call does not give; check the write yourself if it matters."
    AUTO[0] = True  # like a step run first: memory keeps the read, skills leave it out
    try:
        got = call(v["name"], a)
    except Exception as e:
        got = {"content": [{"type": "text", "text": str(e)[:300]}], "isError": True}
    finally:
        AUTO[0] = False
    remember(db, v["name"], got)
    ok = not got.get("isError") and shows_write(arguments, a, error_text(got))
    kept("checked", name, v["name"], ok)
    return (f"Toolgraph checked with {v['name']} ({v['reason']}): " + ("FAILED: " if got.get("isError") else "" if ok else
            "it does not show what was written: ") + " ".join(error_text(got).split())[:600])


def shows_write(arguments, read_args, text):
    """Does the read's result show what the write wrote? Each string argument the read was not given (a file's content,
    a commit message) must be in it, its first 200 characters, whitespace aside; an SQL statement (create_table read back
    by list_tables) shows as the tables it wrote, by name; with none (a path the read takes as well), the read
    succeeding on that path is the check."""
    flat = " ".join((text or "").split())
    def want(v):
        if ledger_mod.is_sql(v):  # a table name as a whole name: 'item' is not shown by 'items'
            return [re.compile(r"(?<![\w$])" + re.escape(n.split(".")[-1].strip('`"[]')) + r"(?![\w$])", re.I)  # SQL names ignore case
                    for op, n, label in ledger_mod.sql_effects(v)[1] if label == "Table"]
        return [" ".join(v.split())[:200]]
    return all((w.search(flat) if isinstance(w, re.Pattern) else w in flat) for k, v in arguments.items()
               if isinstance(v, str) and v.strip() and v not in read_args.values() for w in want(v))


def remember(db, name, out):
    """session_results after a call: its result if it worked; a write marks the earlier results of its server."""
    session_called.add(name)
    if out.get("isError"):
        return
    if changes_state(db, name):
        for t, (i, _, text_) in list(session_results.items()):
            if t.split(".")[0] == name.split(".")[0]:
                session_results[t] = (i, True, text_)
    session_results[name] = (max([i for i, *_ in session_results.values()], default=0) + 1, False, error_text(out))


def kept(what, *args):
    """A guard's decision into the environment graph (Env.refused / Env.checked); a failure there never stops the call."""
    if env_graph is not None:
        try:
            getattr(env_graph, what)(*args)
        except Exception as e:
            print(f"environment graph: {type(e).__name__}: {str(e)[:120]}", file=sys.stderr)


def guarded_call(db, call, name, arguments, done, mem=None):
    """checked_call with the guards (on by default; TOOLGRAPH_GUARDS=0 turns them off): guard_before (run read-only prerequisites first,
    refuse when a required one that changes state has not run), provenance (an argument not in its source's result: a
    note; a write into a table the listing lacks: refused), then the call, then verify_after. What ran first goes
    before the tool's result, the check after it."""
    if not GUARDS:
        return checked_call(db, call, name, arguments, done, mem)
    say = lambda note: {"content": [{"type": "text", "text": note}], "isError": True}
    run, block = guard_before(db, name, arguments, done)
    pre, key = [], (name, json.dumps(arguments, sort_keys=True, default=str))
    blocked = "; ".join(f"{p} must run first ({why})" for p, why in block)
    if block and key not in REFUSED:  # the graph only sees this session's calls: the same call again goes through
        REFUSED.add(key)
        kept("refused", name, blocked)
        return say("Toolgraph: not called: " + blocked + ". If it already ran outside this session, call again with the same arguments.")
    if block:
        pre.append("Toolgraph: called on the second try, though " + ", ".join(p for p, _ in block) + " did not run in this session.")
        kept("retried", name, blocked)
    for p, why, a in run:
        if (seen := env_graph.known(p, a) if env_graph else None):  # a fresh answer in the environment graph: not run again
            session_results[p] = (max([i for i, *_ in session_results.values()], default=0) + 1, False, seen[0])
            done.add(p)
            pre.append(f"Toolgraph, from the environment graph (seen {seen[1]}) in place of running {p} ({why}): {seen[0][:800]}")
            continue
        AUTO[0] = True  # the call wrapper marks this step auto: memory keeps it, skills leave it out
        try:
            got = call(p, a)
        except Exception as e:
            got = {"content": [{"type": "text", "text": str(e)[:300]}], "isError": True}
        finally:
            AUTO[0] = False
        remember(db, p, got)
        pre.append(f"Toolgraph ran {p} first ({why}): " + ("FAILED: " if got.get("isError") else "") + " ".join(error_text(got).split())[:800])
    notes, refused = provenance(db, name, arguments)
    if refused and key not in REFUSED:  # once, as for a skipped step: the table may exist outside what was listed
        REFUSED.add(key)
        kept("refused", name, refused.removeprefix("Toolgraph: not called: "))
        refused += " If it is there already, call again with the same arguments."
        return {**say(refused), "content": [{"type": "text", "text": t} for t in pre + [refused]]}
    if refused:
        pre.append("Toolgraph: called on the second try, though " + refused.removeprefix("Toolgraph: not called: ").split(". ")[0] + ".")
        kept("retried", name, refused.removeprefix("Toolgraph: not called: "))
    out = checked_call(db, call, name, arguments, done, mem)
    remember(db, name, out)
    check = verify_after(db, call, name, arguments, out)
    head = [{"type": "text", "text": t} for t in pre + notes]
    return {**out, "content": head + out.get("content", []) + ([{"type": "text", "text": check}] if check else [])}


SCOPE = os.environ.get("TOOLGRAPH_SCOPE", "off")  # "plan": call_tool / run_code run only tools of the last find_tools answer


def out_of_scope(plan, name, mode=None):
    """TOOLGRAPH_SCOPE=plan: the refusal for a tool outside the last find_tools answer (chain and candidates), or None.
    Nothing is fenced before find_tools has answered (or after an answer with no tools)."""
    scope = {t["name"] for t in plan if t.get("kind") != "skill"}
    if (mode or SCOPE) != "plan" or not scope or name in scope:
        return None
    return (f"Toolgraph: not called. {name} is outside the {len(scope)} tools find_tools gave for this task "
            "(TOOLGRAPH_SCOPE=plan). To widen it, call find_tools again for the new task.")


PREFLIGHT = os.environ.get("TOOLGRAPH_PREFLIGHT", "off") == "on"  # off by default (PREREG: not claimed on dev); on: run them


def preflight_targets(db, name, done):
    """name's required prerequisites the server may run for the agent: read-only, no required input, not run yet.
    Read-only = t.mutates false (contracts.py risk) or, unset, a read verb first and no write verb in the name."""
    # ponytail: one hop; a prerequisite's own prerequisites are not chased (they get their own warning instead)
    out = []
    for r in db.execute("MATCH (:Tool {name: $n})-[d:DEPENDS_ON]->(p:Tool) WHERE coalesce(d.kind, '') <> 'fix' "
                        "RETURN p.name AS p, d.required AS req, p.mutates AS m, coalesce(p.schema, p.parameters) AS s "
                        "ORDER BY p", {"n": name}):
        s = json.loads(r["s"] or "{}")
        takes_input = bool(s.get("required")) if isinstance(s, dict) else bool(s)  # MCP schema, or a ToolLinkOS list
        w = contracts.words(r["p"].split(".")[-1])
        reads = r["m"] is False or (r["m"] is None and bool(w) and w[0] in contracts.READ_VERBS and not set(w) & contracts.WRITE_VERBS)
        if r["req"] is not False and reads and not takes_input and r["p"] not in done and r["p"] != name:
            out.append(r["p"])
    return out


def preflight(db, call, name, done):
    """Runs preflight_targets with no arguments: [(tool, result text, failed)]. call adds a success to done."""
    ran = []
    for p in preflight_targets(db, name, done) if PREFLIGHT else []:
        try:
            out = call(p, {})
        except Exception as e:
            out = {"content": [{"type": "text", "text": str(e)[:300]}], "isError": True}
        ran.append((p, "\n".join(c.get("text", "") for c in out.get("content", []) if c.get("type") == "text")[:1500], bool(out.get("isError"))))
    return ran


def ran_first_note(ran):
    return "Toolgraph ran first (read-only prerequisites, no arguments): " + "; ".join(
        f"{p} -> {'FAILED: ' if bad else ''}{t}" for p, t, bad in ran) if ran else ""


def steps_not_run(plan, name, done):
    """After the plan's main tool ran: its prerequisite steps that never ran (conditional checks and optional state
    changes left out)."""
    if not any(t.get("role") == "main" and t["name"] == name for t in plan):
        return []
    return [t["name"] for t in plan if t.get("role") == "prerequisite" and "only_if" not in t and "only_if_needed" not in t
            and t["name"] not in done]


def preflight_covered(db, warn, code):
    """check_plan warnings the pre-flight makes moot: prerequisites the server runs itself before the tool."""
    if not (PREFLIGHT and warn):
        return warn
    cover = {(t, p) for _, t in calls_in(code) for p in preflight_targets(db, t, set())}
    return [w for w in warn if not any(f" {t} needs {p} first," in w or f" {t} is called before its prerequisite {p} " in w for t, p in cover)]


def with_notes(out, ran, plan, name, done):
    """call_tool reply: what the server ran first goes before the tool's result; plan steps never run go after."""
    pre = [{"type": "text", "text": ran_first_note(ran)}] if ran else []
    left = steps_not_run(plan, name, done) if not out.get("isError") else []
    post = [{"type": "text", "text": f"Toolgraph: plan steps that never ran: {', '.join(left)}."}] if left else []
    return {**out, "content": pre + out.get("content", []) + post} if pre or post else out


def after_run(ran, plan, called, done):
    """run_code reply fields: what the server ran first, and plan steps never run once the plan's main tool ran."""
    main = next((t["name"] for t in plan if t.get("role") == "main"), None)
    left = steps_not_run(plan, main, done) if main in done and main in called else []
    return {**({"toolgraph_ran_first": [{"tool": p, "result": t[:300], **({"failed": True} if bad else {})} for p, t, bad in ran]} if ran else {}),
            **({"plan_steps_not_run": left} if left else {})}


CREATES = {"create", "add", "make", "write", "new", "init", "insert"}


DOWN = re.compile(r"unknown server\b|server (?:is )?not running", re.I)  # a call's error saying its server isn't there
DOWN_NOTE = "Toolgraph: left out the tools of servers that failed in this session: {}."


def error_text(out):
    return " ".join(c.get("text", "") for c in out.get("content", []) if c.get("type") == "text")


def error_producers(db, name, text):
    """[(tool, why)]: tools of the failed tool's server that make what its error message mentions, by name (a creating
    verb plus the word: "Entity ... not found" -> memory.create_entities) or by PRODUCES type (search_nodes returns
    entitynames). No LLM."""
    # ponytail: word stems (5 letters) against tool names and Type names; no parsing of error formats
    stem = {w[:5]: w for w in contracts.words(text or "") if len(w) >= 4 and w not in contracts.GENERIC}
    out = []
    for r in db.execute("MATCH (t:Tool) WHERE t.name STARTS WITH $s AND t.name <> $n OPTIONAL MATCH (t)-[:PRODUCES]->(v:Type) "
                        "RETURN t.name AS t, collect(v.name) AS v ORDER BY t", {"s": name.split(".")[0] + ".", "n": name}) if stem else []:
        ws = contracts.words(r["t"].split(".", 1)[-1])
        named = [stem[w[:5]] for w in ws if w[:5] in stem]
        typ = [v for v in r["v"] if any(k in v for k in stem)]
        if named and CREATES & set(ws):
            out.append((r["t"], f"creates {named[0]}"))
        elif typ:
            out.append((r["t"], f"returns {typ[0]}"))
    return out


OTHER_SERVER = """MATCH (:Tool {name: $n})-[d:DEPENDS_ON {kind: 'fix'}]->(b:Tool) WHERE d.source = 'alternatives'
RETURN b.name AS t, b.server AS s, d.reason AS why ORDER BY t"""


# a word-scoped store fact on a tool's fix edge (constraint, index: write_neo4j_cypher -> relate.write_cypher)
INSTEAD_FROM = """MATCH (:Tool {name: $n})-[d:DEPENDS_ON {kind: 'fix'}]->(b:Tool) WHERE d.instead_for IS NOT NULL
RETURN b.name AS b, d.instead_for AS w, d.instead_why AS why ORDER BY b"""
last_arguments = {}  # checked_call: each tool's last arguments, so a failure note can match a fact's words to them


def failure_notes(db, mem, name, out):
    """Extra recovery hints after a failed call: what the error points to, and alternatives the memory has seen."""
    notes = [f"Toolgraph: {why}. Call {b} instead." for b, why in failing(db, [name]).get(name, {}).items()]
    notes += [f"Toolgraph: {r['why']}." for r in db.execute(INSTEAD_FROM, {"n": name})
              if {"b", "why"} <= set(r.keys()) and "*" not in (r["w"] or [])
              and tg.words(" ".join(r["w"] or [])) & tg.words(json.dumps(last_arguments.get(name, "")))]
    hits = error_producers(db, name, error_text(out))
    if hits:
        notes.append("The error points to: " + "; ".join(f"{t} ({why})" for t, why in hits) + ".")
    other = [r for r in db.execute(OTHER_SERVER, {"n": name})
             if {"t", "s"} <= set(r.keys()) and (tg.HOST_SERVERS is None or r["s"] in tg.HOST_SERVERS)]
    if other:  # the store's fix edges (gaps.py alternatives): the same operation on another server
        notes.append(f"{name} may refuse this input; the same operation on another server: "
                     + ", ".join(r["t"] for r in other) + ". Call it with the same arguments.")
    alts = memory.alternatives_of(mem, name)
    if alts:
        notes.append("In earlier runs, when this failed, the task was done with: " + ", ".join(
            f"{s} (runs {', '.join(r[-3:])})" for s, r in alts) + ".")
    return notes


def verify_later(mem, lock, specs, run, steps, seen):
    """Replay this run's new fail -> fix pairs in throwaway sandboxes (memory.replay) on a background thread, so the
    agent's calls don't wait, and store the verdicts. seen: pairs already queued in this session."""
    todo = memory.pending(steps, seen)
    seen.update((t, x) for t, x, *_ in todo)

    def work():
        for t, x, at, ax in todo:
            v = memory.replay(specs, t, x, at, ax)
            with lock:
                memory.add_check(mem, run, t, x, v)
    if todo:
        threading.Thread(target=work, daemon=True).start()
    return todo


def learned_needs(mem, name, done, have=()):
    """Promoted LEARNED prerequisites from the experience memory, in needs_first's shape."""
    return [(p, f"learned: {name} failed until {p} ran (runs {', '.join(runs[-3:])})", True, p in done)
            for p, _, runs in memory.promoted(mem, name) if p not in have]


def with_learned(db, mem, tools):
    """find_tools' answer plus the promoted LEARNED prerequisites of its tools (source: learned), steps recomputed."""
    skills, tools = [t for t in tools if t.get("kind") == "skill"], [t for t in tools if t.get("kind") != "skill"]
    tools, ver = [t for t in tools if t.get("role") != "verify"], [t for t in tools if t.get("role") == "verify"]  # stays last
    for t in tools if mem is not None else []:  # alternatives the memory has seen for a tool that failed
        alts = memory.alternatives_of(mem, t["name"])
        if alts:
            t["alternatives"] = [{"tool": s, "source": "learned", "runs": r} for s, r in alts]
    add = {t["name"]: memory.promoted(mem, t["name"]) for t in tools} if mem is not None and tools else {}
    if not any(add.values()):
        return skills + tools + ver
    have = {t["name"]: t for t in tools}
    for t in list(tools):
        for p, sup, runs in add[t["name"]]:
            if p not in {x["tool"] for x in t["needs"]}:
                t["needs"].append({"tool": p, "kind": "learned", "reason": f"{t['name']} failed until {p} ran", "source": "learned", "runs": runs})
            if p not in have:
                row = next(iter(db.execute("MATCH (x:Tool {name: $n}) RETURN x.description AS d, x.schema AS s", {"n": p})), None)
                if row:
                    have[p] = {"name": p, "role": "prerequisite", "step": 0, "description": (row["d"] or "")[:300],
                               "input_schema": json.loads(row["s"] or "{}"), "needs": [], "source": "learned"}
    main = next(t["name"] for t in tools if t["role"] == "main")
    run = {n for n, t in have.items() if "only_if_needed" not in t}  # optional state changes stay unnumbered
    needs = {n: [(x["tool"], x["kind"]) for x in have[n]["needs"] if x["tool"] in run] for n in run}
    step, checks = steps(main, {main: needs[main], **{n: v for n, v in needs.items() if n != main}})
    for n, t in have.items():
        t["step"] = step.get(n)
    main_step = max(t["step"] for t in have.values() if t["step"] is not None)
    return skills + settle(sorted(have.values(), key=lambda t: (t["step"] is None, t["name"] == main, t["step"] or 0, t["name"] in checks))) + [
        {**v, "step": main_step + 1} if v["step"] is not None else v for v in ver]


def calls_in(code):
    """[(line, tool)] for call("server.tool", ...) and ex.submit(call, "server.tool", ...), in source order."""
    # ponytail: source order stands for run order (plan_code programs are straight-line); loops/branches aren't traced
    out = []
    for n in ast.walk(ast.parse(code)):
        if isinstance(n, ast.Call):
            a = n.args
            if isinstance(n.func, ast.Name) and n.func.id == "call" and a and isinstance(a[0], ast.Constant):
                out.append((n.lineno, a[0].value))
            elif len(a) > 1 and isinstance(a[0], ast.Name) and a[0].id == "call" and isinstance(a[1], ast.Constant):
                out.append((n.lineno, a[1].value))
    return sorted(out)


def check_plan(db, code):
    """Warnings for a program before it runs: a tool called before a required prerequisite, or without it."""
    try:
        calls = calls_in(code)
    except SyntaxError:
        return []
    first = {}
    for line, t in calls:
        first.setdefault(t, line)
    warn = []
    for t, line in first.items():
        for p, _, req, _ in needs_first(db, t, set()):
            if req and p not in first:
                warn.append(f"line {line}: {t} needs {p} first, and the program never calls it")
            elif req and first[p] > line:
                warn.append(f"line {line}: {t} is called before its prerequisite {p} (line {first[p]})")
    return warn


def run_code(code, call_tool):
    """Runs a plan_code-style program. call() forwards to call_tool and is logged; print() goes to a buffer."""
    # Trust model: the code runs in this process with the same reach as call_tool (any tool of the configured servers,
    # plus Python itself). The MCP host already lets the agent use call_tool and decides whether to allow run_code;
    # this is not a sandbox. The timeout only stops waiting: a stuck program is left running in its daemon thread.
    printed, log, t0 = io.StringIO(), [], time.time()

    def call(name, arguments=None):
        entry = {"tool": name, "arguments": arguments or {}, "start_s": round(time.time() - t0, 2)}
        log.append(entry)
        try:
            res = call_tool(name, arguments)
        except Exception as e:
            entry["error"] = str(e)[:300]
            raise
        text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        entry.update(end_s=round(time.time() - t0, 2), result=text[:300])
        if res.get("isError"):
            entry["error"] = entry.pop("result")
            raise RuntimeError(f"{name}: {text[:300]}")
        return text

    def ARG(name):
        raise ValueError(f'ARG("{name}") is a placeholder: put the value in the code')

    def problem(result):
        raise ValueError("problem(...) is a placeholder: replace it with a test on the check's result")

    env = {"call": call, "ARG": ARG, "problem": problem, "field": field,
           "print": lambda *a, **k: builtins.print(*a, **{**k, "file": printed})}
    error = []

    def run():
        try:
            exec(compile(code, "<plan>", "exec"), env)
        except Exception as e:
            at = [f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == "<plan>"]
            error.append(f"line {at[-1] if at else '?'}: {type(e).__name__}: {str(e)[:500]}")

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(RUN_TIMEOUT)
    if th.is_alive():
        error.append(f"timed out after {RUN_TIMEOUT}s")
    return {"printed": printed.getvalue()[-4000:], "calls": list(log), **({"error": error[0]} if error else {})}


def main(servers_path, store):
    db = served(relate.connect(store, read_only=True))
    specs = json.load(open(servers_path))["mcpServers"]
    tg.HOST_SERVERS = sorted(specs)  # the graph may describe more servers than this host runs: offer only callable tools
    tools = catalog(db)  # call_tool resolves names and argument types against the store's tools
    host_tools = {n: s for n, s in tools.items() if n.split(".", 1)[0] in specs}  # a bare name called directly: this host's tools
    auto = hybrid.listing(db, tg.HOST_SERVERS)  # TOOLGRAPH_MODE=auto and the tools fit: (catalog, every tool, with hints)
    sessions, locks = {}, {s: threading.Lock() for s in specs}
    atexit.register(lambda: [x.close() for x in list(sessions.values())])  # stdin closed: stop the servers it started
    run, log = f"{os.getpid()}-{time.time():.0f}", open(f"{store}.calls.jsonl", "a")  # call log: contracts.py mine
    done = set()  # tools that ran without error in this session (checked_call)
    # experience memory (memory.py): this session is one run; TOOLGRAPH_MEMORY=off turns it off
    # Relate connections are thread-affine and run_code / replays call from other threads: one owner thread each
    mem = memory.Owned(lambda: memory.open_store(store)) if os.environ.get("TOOLGRAPH_MEMORY", "on") != "off" else None
    hdb = memory.Owned(lambda: relate.connect(store, read_only=True)) if mem is not None else None  # error hints from any thread
    trail, task, mlock, queued = [], [""], threading.RLock(), set()  # run_code calls tools from threads; replays run on one
    pdb = memory.Owned(lambda: relate.connect(store, read_only=True))  # preflight from run_code's thread
    plan = [[]]  # the last find_tools answer: its steps that never ran are named once its main tool has run
    shown, new = {}, {}  # TOOLGRAPH_EXPOSE=on: {server__tool: definition} of every tool find_tools returned in this session
    down, told = set(), set()  # servers that failed in this session (left out of find_tools from then on), and those said so
    global env_graph
    try:  # the environment graph: kept next to the store across sessions; serve.py is its only writer
        env_graph = datagraph.Env(f"{store}.env.rl") if ENV else None
    except Exception as e:  # another session holds it: this one goes without
        print(f"environment graph not opened ({str(e)[:120]})", file=sys.stderr)
        env_graph = None
    if env_graph:
        atexit.register(env_graph.close)

    def failed(server):  # a server that didn't start, exited, or says it is unknown / not running: its tools aren't offered
        if server in specs and server not in down:
            down.add(server)
            tg.HOST_SERVERS = sorted(set(specs) - down)  # search and the walk: the next-best tool on a live server instead

    def request(name, arguments):  # the server's own reply, nothing logged (facts.py's state reads use it directly)
        server, tool = name.split(".", 1) if "." in name else (name, "")
        if server not in specs:
            raise ValueError(f"unknown server {server}")
        with locks[server]:  # one stdio pipe per server: calls to the same server take turns, other servers run in parallel
            try:
                if server not in sessions:
                    sessions[server] = Session(server, specs[server])
                out = sessions[server].request("tools/call", {"name": tool, "arguments": arguments or {}})
            except OSError:  # the command can't start
                failed(server)
                raise
            except RuntimeError as e:
                if "server exited" in str(e):
                    failed(server)
                raise
            if out.get("isError") and DOWN.search(error_text(out)):
                failed(server)
            return out

    def call(name, arguments):
        if name.split(".", 1)[0] not in specs:
            raise ValueError(f"unknown server {name.split('.', 1)[0]}")
        out = {"isError": True}
        try:
            out = request(name, arguments)
            return out
        finally:
            log.write(json.dumps({"run": run, "tool": name, "error": bool(out.get("isError"))}) + "\n")
            log.flush()
            if not out.get("isError"):
                done.add(name)
            if env_graph is not None:
                try:  # listings into the environment graph; a write marks what it touched stale; the session handoff
                    env_graph.observe(name, arguments or {}, out)
                    env_graph.record(name, arguments or {}, out, not out.get("isError") and changes_state(pdb, name), auto=AUTO[0])
                except Exception as e:
                    print(f"environment graph: {type(e).__name__}: {str(e)[:120]}", file=sys.stderr)
            if mem is not None:
                with mlock:
                    bad = bool(out.get("isError"))
                    trail.append({"tool": name, "ok": not bad, "error": json.dumps(out)[:300] if bad else "", "args": arguments or {}, "auto": AUTO[0],
                                  "out": "" if bad else error_text(out)[:memory.OUT_MAX],  # what run_workflow fills later steps from
                                  "hint": [t for t, _ in error_producers(hdb, name, error_text(out))] if bad else []})
                    memory.record(mem, run, task[0], trail)
                    verify_later(mem, mlock, specs, run, trail, queued)

    state = facts.Facts(request, facts.catalog(db)) if STATE else None  # TOOLGRAPH_STATE=on: live state (facts.py)
    ledger = ledger_mod.Ledger() if LEDGER else None  # TOOLGRAPH_LEDGER=on: each call's effect, the session's tally
    gr = grain.Grain(request, facts.catalog(db), os.environ.get("TOOLGRAPH_GRAIN_STORE")) if GRAIN or DATA else None  # grain.py
    dg = datagraph.DataGraph(request, facts.catalog(db), os.environ.get("TOOLGRAPH_DATA_STORE"), set(specs)) if DATA else None
    fsx = fsindex.FsIndex(request, facts.catalog(db), os.environ.get("TOOLGRAPH_FSINDEX_STORE"), set(specs)) if FSINDEX else None
    fsx = fsx if fsx and fsx.providers else None  # TOOLGRAPH_FSINDEX=on and this host runs a file server: grep_files
    grep = [fsindex.GREP] if fsx else []
    text = lambda s: {"content": [{"type": "text", "text": s}]}
    listed = lambda: (listing(shown) if EXPOSE else [FIND_LEAN if LEAN else FIND, *([PLAN, RUN] if CODE else []), CALL]) + grep \
        + ([WORKFLOW] if workflow.accepted(mem) else [])  # tools/list when not auto
    defs = {r["n"]: def_tokens(r["n"].split(".", 1)[-1], r["d"], json.loads(r["s"] or "{}"))
            for r in db.execute("MATCH (t:Tool) RETURN t.name AS n, t.description AS d, t.schema AS s", {})} if CONTEXT_NOTE else {}
    seen = {"answers": 0, "chars": 0, "tools": set()}  # the find_tools answers of this session, for the context line

    def context():  # only the servers running now (tg.HOST_SERVERS): tools a store lists but this host doesn't run aren't counted
        full = {n: k for n, k in defs.items() if n.split(".", 1)[0] in tg.HOST_SERVERS}
        meta = [def_tokens(t["name"], t.get("description"), t.get("inputSchema")) for t in listed()]
        return context_line(full, len({n.split(".", 1)[0] for n in full}), meta, seen["answers"], len(seen["tools"]), seen["chars"])
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        try:
            m, p = msg["method"], msg.get("params") or {}
            a = p.get("arguments") or {}
            if m == "initialize":
                result = {"protocolVersion": p.get("protocolVersion", "2025-06-18"),
                          **({} if auto else {"instructions": LEAN_INSTRUCTIONS if LEAN else INSTRUCTIONS}),
                          "capabilities": {"tools": {"listChanged": True} if EXPOSE and not auto else {},
                                           **({} if LEAN else {"resources": {}, "extensions": {SKILLS_EXT: {}}})},
                          "serverInfo": {"name": "toolgraph", "version": "0.1"}}
            elif m == "resources/templates/list":  # no templates (a host that asks gets an empty list, not an error)
                result = {"resourceTemplates": []}
            elif m == "resources/list" and LEAN:  # TOOLGRAPH_LEAN=on: the skill is not offered
                result = {"resources": []}
            elif m == "resources/read" and p.get("uri") == CONTEXT_URI and CONTEXT_NOTE and not auto:  # the context line, this session so far
                result = {"contents": [{"uri": CONTEXT_URI, "mimeType": "text/plain", "text": context()}]}
            elif m == "resources/read" and p.get("uri") == HANDOFF_URI and env_graph:  # the session handoff as a resource
                result = {"contents": [{"uri": HANDOFF_URI, "mimeType": "text/plain", "text": env_graph.last() or HANDOFF_NONE}]}
            elif m in ("skills/list", "skills/get", "resources/list", "resources/read"):
                result = skill_method(m, p)
                if m == "resources/list" and env_graph and env_graph.last():  # listed once there is one
                    result["resources"].append({"uri": HANDOFF_URI, "name": "last-session", "mimeType": "text/plain",
                                                "description": "What the last session changed and left failing, from its calls"})
                if m == "resources/list" and CONTEXT_NOTE and not auto and seen["answers"]:  # listed once find_tools answered
                    result["resources"].append({"uri": CONTEXT_URI, "name": "session-context", "mimeType": "text/plain",
                                                "description": "Tool schemas kept out of the context window vs what this session loaded"})
            elif m == "tools/list":
                result = {"tools": auto[1] if auto else listed()}
            elif m == "tools/call" and auto:  # auto mode: any tool by name; a name that isn't one runs the nearest, said so
                try:
                    name, args, note = hybrid.route(auto[0], p["name"], a)
                    result = hybrid.noted(call(name, args), note)
                except ValueError as e:
                    result = {**text(f"Toolgraph: not called. {e}"), "isError": True}
            elif m == "tools/call" and p["name"] == "find_tools":
                task[0] = task[0] or a["task"]
                with mlock:  # the memory store is shared with the replay thread
                    plan[0] = with_learned(db, mem, find_tools(db, a["task"], a.get("main"), a.get("whole_request") is True))
                    result = text((brief(plan[0]) if EXPOSE else lean(plan[0]) if LEAN else json.dumps(with_calls(plan[0]), indent=1))
                                  if plan[0] else no_match(db, a["task"]))
                    if state and (note := state.for_answer(plan[0], a["task"])):  # the answer's servers as they are now
                        result["content"].append({"type": "text", "text": note})
                    top = next((t["name"] for t in plan[0] if t.get("role") == "main"), None)
                    # before the answer, not after it: a long answer (12k-19k characters keyless) buries a note at its end
                    if env_graph and top and (note := env_graph.context(top.split(".")[0])):  # what the environment holds, fresh only
                        result["content"].insert(0, {"type": "text", "text": note})
                    if env_graph and (note := env_graph.handoff(a["task"])):  # once: what the last session changed, left failing
                        result["content"].insert(0, {"type": "text", "text": note})
                    if ledger and (note := ledger.tally()):  # what this session read and changed so far
                        result["content"].append({"type": "text", "text": note})
                    if mem is not None and (note := workflow.mention(mem, plan[0], db)):  # an accepted skill: run_workflow runs it
                        result["content"].append({"type": "text", "text": note})
                    if GRAIN and (note := gr.for_answer(plan[0], a["task"])):  # rows per key, history tables, common values
                        result["content"].append({"type": "text", "text": note})
                    if fsx and (note := fsx.for_answer(plan[0], a["task"])):  # once per file server: grep_files exists
                        result["content"].append({"type": "text", "text": note})
                    if dg and (note := dg.for_answer(plan[0], a["task"])):  # once: what `toolgraph data add` loaded
                        result["content"].append({"type": "text", "text": note})
                    if down - told:  # once per server: why its tools no longer come
                        result["content"].append({"type": "text", "text": DOWN_NOTE.format(", ".join(sorted(down - told)))})
                        told |= down
                    if CONTEXT_NOTE:  # informational, so last: the running servers' schemas vs what this session loaded
                        seen["answers"] += 1
                        seen["chars"] += sum(len(c.get("text", "")) for c in result["content"])
                        seen["tools"] |= {t["name"] for t in plan[0]}
                        if seen["answers"] == 1:  # once a session; the resource has it cumulatively
                            result["content"].append({"type": "text", "text": context()})
                new = {d["name"]: d for d in exposed(db, plan[0]) if d["name"] not in shown} if EXPOSE else {}
                shown.update(new)  # TOOLGRAPH_EXPOSE=on: the answer's tools become callable tools (tools/list_changed below)
            elif m == "tools/call" and p["name"] == "run_workflow" and mem is not None:  # an accepted skill's steps, call_tool's path
                task[0] = task[0] or f"run_workflow {a.get('skill')} {json.dumps(a.get('params') or {})}"
                with mlock:
                    result = workflow.result(*workflow.run(mem, a.get("skill"), a.get("params"),
                                                           lambda n, x: guarded_call(db, call, n, x, done, mem), db))
            elif m == "tools/call" and p["name"] in ("plan_code", "run_code") and not CODE:
                result = {**text(f"Toolgraph: not called. {p['name']} is off on this server (TOOLGRAPH_CODE=on turns it on); "
                                 "call the tools find_tools returned, by name or with call_tool."), "isError": True}
            elif m == "tools/call" and p["name"] == "plan_code":
                result = text(plan_code(db, a["task"], a.get("main")))
            elif m == "tools/call" and p["name"] == "run_code":
                warn, ran = preflight_covered(db, check_plan(db, a["code"]), a["code"]), []
                kinds = []  # TOOLGRAPH_LEDGER=on: the program's calls are recorded as they run
                logged = lambda n, x: (r := call(n, x), ledger and kinds.append(ledger.record(n, x, r)), fsx and fsx.after(n, x, r))[0]
                fenced = lambda n, x: {**text(no), "isError": True} if (no := out_of_scope(plan[0], n)) else ran.extend(preflight(pdb, call, n, done)) or logged(n, x)
                out = {**({"plan_warnings": warn} if warn else {}), **run_code(a["code"], fenced)}
                out.update(after_run(ran, plan[0], [c["tool"] for c in out["calls"]], done))
                result = {**text(json.dumps(out, indent=1)), "isError": "error" in out}
                if "write" in kinds and (note := ledger.tally()):
                    result["content"].append({"type": "text", "text": note})
            elif m == "tools/call" and fsx and (p["name"] in GREP_NAMES or p["name"] == "call_tool" and a.get("name") in GREP_NAMES):
                result = fsx.grep(a if p["name"] in GREP_NAMES else call_args(a))  # the file contents index (fsindex.py)
            elif m == "tools/call":  # call_tool, a listed found tool, or any tool by its own name: the same path
                name, args, result = (a.get("name"), call_args(a), None) if p["name"] == "call_tool" else (p["name"], a, None)
                asked = str(name or "")
                try:  # names with host prefixes or in another case, argument values sent as JSON text (tolerant)
                    name, args = tolerant(tools if p["name"] == "call_tool" else host_tools or tools, name, args)
                except ValueError as e:
                    if str(name).split(".", 1)[0] in specs and "." in str(name):  # a tool the store doesn't know (yet): as before
                        args = coerce({}, args)
                    else:
                        why = not_a_tool(plan[0], name) or (EXPOSE and not name and no_name(shown)) or e
                        result = {**text(f"Toolgraph: not called. {why}"), "isError": True}
                if result is None and (no := out_of_scope(plan[0], name)):
                    result = {**text(no), "isError": True}
                if result is None:
                    with mlock:
                        ran = preflight(db, call, name, done)
                        pre = dg.before(name, args) if dg else None  # rows an UPDATE/DELETE will match, read before it runs
                        result = with_notes(guarded_call(db, call, name, args, done, mem), ran, plan[0], name, done)
                        result = dg.after(name, args, result, pre) if dg else result  # profiled; rows changed, did you mean
                        result = state.after(name, args, result) if state else result  # "did you mean"; stale after a write
                        result = ledger.after(name, args, result) if ledger else result  # the tally after a write
                        result = gr.after(name, args, result) if gr else result  # a grain note on an SQL result
                        result = fsx.after(name, args, result) if fsx else result  # reads recorded (coverage line), writes re-indexed
                    if (moved := renamed(asked, name)):  # a near-miss server name: say which tool ran
                        result.setdefault("content", []).append({"type": "text", "text": moved})
            elif m == "toolgraph/outcome":  # the host's report on this session's task (memory.outcome)
                if mem is not None:
                    with mlock:
                        memory.outcome(mem, run, bool(p["done"]))
                result = {"recorded": mem is not None}
            elif m == "toolgraph/ledger":  # the host, when the agent replies: one line if the session changed nothing
                note = ledger.end_note(p.get("task") or task[0]) if ledger else None
                result = {"tally": ledger.tally() if ledger else None, "note": note}
            elif m == "ping":
                result = {}
            else:
                raise ValueError(f"unknown method {m}")
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": result}
        except (Exception, SystemExit) as e:  # one bad request never stops the server
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": e.code if isinstance(e, InvalidParams) else -32000, "message": str(e)[:500]}}
        print(json.dumps(reply), flush=True)
        if new:  # MCP: the host re-reads tools/list and offers the found tools as its own functions
            print(json.dumps({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}), flush=True)
            new = {}


if __name__ == "__main__":
    saved_gate, GATE = GATE, "warn"  # the self-checks below expect warn; TOOLGRAPH_GATE=block applies to the server
    assert field('{"contact": {"id": 7}}', "contact_id") == 7 and field('{"timezone": "UTC"}', "timezone") == "UTC"
    assert field('{"date": "2026-12-03"}', "start_date") == "2026-12-03" and field("plain text", "x") == "plain text"
    cat = {"memory.create_entities": {"properties": {"entities": {"type": "array"}, "limit": {"type": "number"}}},
           "memory.open_nodes": {}, "github.create_branch": {}, "gitlab.create_branch": {}, "filesystem.list_directory": {}}
    for asked in ("memory.open_nodes", "server.memory.open_nodes", "functions.memory.open_nodes", "Memory.Open_Nodes",
                  "open_nodes", "mcp__memory__open_nodes", "mcp__toolgraph__memory.open_nodes"):
        assert resolve(cat, asked) == "memory.open_nodes", asked
    fs = {"filesystem.write_file": {}, "filesystem.read_text_file": {"properties": {
        "path": {"type": "string"}, "head": {"type": "integer", "description": "If provided, returns only the first N lines"},
        "tail": {"type": "integer", "description": "If provided, returns only the last N lines"}}, "required": ["path"]},
        "github.create_branch": {}}
    for asked in ("files.write_file", "filesystem-mcp.write_file", "file.write_file"):
        assert resolve(fs, asked) == "filesystem.write_file", asked
    gh = {"git.git_log": {}, "github.list_commits": {}, "strava.check-strava-connection": {}, "postgres.query": {}}
    for asked in ("git.list_commits", "postgres-mcp-server.check-strava-connection", "gi.list_commits"):
        try:  # a server that exists, or a short or unrelated name: never another server's tool
            resolve(gh, asked)
            raise AssertionError(asked)
        except ValueError:
            pass
    assert resolve(gh, "strava-mcp-server.check-strava-connection") == "strava.check-strava-connection"
    assert renamed("files.write_file", "filesystem.write_file") and not renamed("functions.memory.open_nodes", "memory.open_nodes")
    assert not renamed("Memory.Open_Nodes", "memory.open_nodes") and not renamed("open_nodes", "memory.open_nodes")
    assert not renamed("mcp__toolgraph__memory.open_nodes", "memory.open_nodes") and not renamed("mcp__memory__open_nodes", "memory.open_nodes")
    try:
        resolve(fs, "gitlab.create_branch")  # a different server, not a near miss
        raise AssertionError("gitlab")
    except ValueError:
        pass
    assert coerce(fs["filesystem.read_text_file"], {"path": "a", "head": 500, "tail": 0}) == {"path": "a", "head": 500}
    assert coerce(fs["filesystem.read_text_file"], {"path": "", "head": None}) == {"path": ""}
    assert coerce({}, {"input": {}}) == {} and coerce(fs["filesystem.read_text_file"], {"input": {"path": "a"}}) == {"path": "a"}
    assert coerce({"properties": {"input": {"type": "object"}}}, {"input": {"x": 1}}) == {"input": {"x": 1}}  # its own argument
    for asked, why in (("", "needs a tool name"), (None, "needs a tool name"), ("create_branch", "ambiguous"),
                       ("server.bash", "not a tool"), ("list_directories", "list_directory")):
        try:
            resolve(cat, asked)
            raise AssertionError(asked)
        except ValueError as e:
            assert why in str(e), (asked, str(e))
    try:
        resolve(cat, "create_branch")
    except ValueError as e:
        assert "Close matches: github.create_branch, gitlab.create_branch." in str(e), str(e)
    got = tolerant(cat, "create_entities", {"entities": '[{"name": "Ada"}]', "limit": "3", "other": "[1]"})
    assert got == ("memory.create_entities", {"entities": [{"name": "Ada"}], "limit": 3, "other": "[1]"}), got
    assert coerce(cat["memory.create_entities"], '{"entities": "not json", "limit": "true"}') == {"entities": "not json", "limit": "true"}
    assert coerce({"properties": {"b": {"type": "boolean"}, "o": {"type": "object"}}}, {"b": "false", "o": '{"x": 1}'}) == {"b": False, "o": {"x": 1}}
    assert coerce({}, {"names": ["Ada"]}) == {"names": ["Ada"]} and coerce(None, "") == {}
    stub = type("DB", (), {"execute": lambda self, q, p: [{"p": "s.a", "why": "w", "req": True}]})()
    assert "needs first: s.a (w) [not called yet]" in checked_call(stub, lambda n, a: {"isError": True}, "s.b", {}, set())["content"][-1]["text"]
    assert "warning" in checked_call(stub, lambda n, a: {"content": []}, "s.b", {}, set())["content"][-1]["text"]
    saved, PREFLIGHT = PREFLIGHT, True  # the self-check runs the same with TOOLGRAPH_PREFLIGHT=off
    pdb = type("DB", (), {"execute": lambda self, q, p: [
        {"p": "s.list_dirs", "req": True, "m": None, "s": "{}"}, {"p": "s.get_x", "req": True, "m": None, "s": '{"required": ["id"]}'},
        {"p": "s.get_y", "req": False, "m": None, "s": "[]"}, {"p": "s.connect_wifi", "req": True, "m": None, "s": "[]"},
        {"p": "s.read_graph", "req": None, "m": False, "s": None}, {"p": "s.delete_all", "req": True, "m": None, "s": "[]"}]})()
    assert preflight_targets(pdb, "s.b", set()) == ["s.list_dirs", "s.read_graph"], preflight_targets(pdb, "s.b", set())
    assert preflight_targets(pdb, "s.b", {"s.list_dirs"}) == ["s.read_graph"]
    ran = preflight(pdb, lambda n, a: {"content": [{"type": "text", "text": f"{n} ok"}]}, "s.b", set())
    assert ran == [("s.list_dirs", "s.list_dirs ok", False), ("s.read_graph", "s.read_graph ok", False)]
    plan = [{"name": "s.p", "role": "prerequisite"}, {"name": "s.c", "role": "prerequisite", "only_if": ["x"]}, {"name": "s.b", "role": "main"}]
    got = with_notes({"content": [{"type": "text", "text": "r"}]}, ran, plan, "s.b", {"s.b"})["content"]
    assert got[0]["text"].startswith("Toolgraph ran first") and got[1]["text"] == "r" and got[2]["text"].endswith("never ran: s.p."), got
    assert after_run([], plan, ["s.b"], {"s.b"}) == {"plan_steps_not_run": ["s.p"]} and after_run([], plan, ["s.p"], {"s.p"}) == {}
    w = ["line 1: s.b needs s.list_dirs first, and the program never calls it", "line 1: s.b needs s.get_x first, and the program never calls it"]
    assert preflight_covered(pdb, w, 'call("s.b", {})') == w[1:]
    PREFLIGHT = saved
    bad = 'r = call("s.b", {})\nr2 = call("s.a", {})\n'
    assert calls_in(bad) == [(1, "s.b"), (2, "s.a")]
    assert check_plan(stub, bad) == ["line 1: s.b is called before its prerequisite s.a (line 2)"], check_plan(stub, bad)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        mem = memory.open_store(None, f"{d}/m.rl")
        for r in ("r1", "r2"):
            memory.record(mem, r, "t", [{"tool": "s.b", "ok": False}, {"tool": "s.a", "ok": True}, {"tool": "s.b", "ok": True}])
        rowdb = type("DB", (), {"execute": lambda self, q, p: [{"d": "a", "s": "{}", "p": "s.c", "why": "w", "req": True}]})()
        got = with_learned(rowdb, mem, [{"name": "s.b", "role": "main", "step": 1, "needs": [], "description": "", "input_schema": {}}])
        assert [(t["name"], t["step"]) for t in got] == [("s.a", 1), ("s.b", 2)] and got[1]["needs"][0]["source"] == "learned", got
        assert with_learned(rowdb, None, got[1:]) == got[1:]
        sk = {"name": "skill.x", "kind": "skill"}  # skill entries pass through untouched, first
        assert with_learned(rowdb, mem, [sk, {"name": "s.b", "role": "main", "step": 1, "needs": [], "description": "", "input_schema": {}}])[0] == sk
        assert "learned: s.b failed until s.a ran" in checked_call(rowdb, lambda n, a: {"isError": True}, "s.b", {}, set(), mem)["content"][-1]["text"]
        mem.close()
    edb = type("DB", (), {"execute": lambda self, q, p: [{"t": "memory.create_entities", "v": []}, {"t": "memory.delete_entities", "v": []},
                                                         {"t": "memory.search_nodes", "v": ["entitynames"]}]})()
    assert error_producers(edb, "memory.add_observations", "Entity with name Ada not found") == [
        ("memory.create_entities", "creates entity"), ("memory.search_nodes", "returns entitynames")], error_producers(edb, "memory.add_observations", "Entity with name Ada not found")
    assert error_producers(edb, "memory.add_observations", "") == []
    GATE = saved_gate
    saved, SCOPE = SCOPE, "plan"  # the scope: only the last find_tools answer's tools, nothing fenced before one
    plan = [{"name": "s.a", "role": "prerequisite"}, {"name": "s.b", "role": "main"}, {"name": "s.c", "role": "candidate"}]
    assert out_of_scope(plan, "s.c") is None and out_of_scope([], "s.x") is None
    assert "s.x is outside the 3 tools" in out_of_scope(plan, "s.x") and "call find_tools again" in out_of_scope(plan, "s.x")
    SCOPE = "off"
    assert out_of_scope(plan, "s.x") is None
    SCOPE = saved
    own = Path(__file__).resolve().parent / "skills"  # Toolgraph's own skill as SEP-2640 serves it (tests/test_skills_mcp.py: over stdio)
    sk = skill_method("skills/get", {"uri": "skill://toolgraph/SKILL.md"}, own)["skill"]
    md = (own / "toolgraph/SKILL.md").read_bytes()
    assert sk["frontmatter"]["name"] == "toolgraph" and sk["resources"] == [
        {"uri": sk["uri"], "digest": "sha256:" + hashlib.sha256(md).hexdigest(), "size": len(md)}], sk
    assert sk in skill_method("skills/list", {}, own)["skills"]
    assert skill_method("resources/read", {"uri": sk["uri"]}, own)["contents"][0]["text"].encode() == md
    for m, uri in (("skills/get", "skill://nope/SKILL.md"), ("resources/read", "skill://toolgraph/../../serve.py")):
        try:
            skill_method(m, {"uri": uri}, own)
            raise AssertionError(uri)
        except InvalidParams:
            pass
    assert not_a_tool([{"kind": "skill", "name": "skill.a", "steps": ["s.x", "s.y"]}], "skill.a").endswith("in order: s.x, s.y.")
    assert not_a_tool([{"kind": "skill", "name": "skill.a"}], "skill.b") is None
    saved, VERIFY = VERIFY, False  # TOOLGRAPH_VERIFY: off leaves every reply as it was; on adds the verify entry and line
    vdb = type("DB", (), {"execute": lambda self, q, p: [{"name": "s.read", "description": "reads", "schema": "{}", "reason": "why",
                                                          "source": "rule"}] if q == VERIFIED else [{"p": "s.a", "why": "w", "req": True}]})()
    ok = {"content": [{"type": "text", "text": "r"}]}
    assert with_verify(vdb, "s.write", ok) == ok and checked_call(vdb, lambda n, a: ok, "s.write", {}, {"s.a"}) == ok
    VERIFY = True
    assert with_verify(vdb, "s.write", ok)["content"][-1]["text"] == (
        "Toolgraph: to confirm this change, call s.read next (why); report done only if it shows the change.")
    assert with_verify(vdb, "s.write", {"isError": True}) == {"isError": True} and with_verify(type("DB", (), {"execute": lambda self, q, p: []})(), "s.b", ok) == ok
    assert checked_call(vdb, lambda n, a: ok, "s.write", {}, set())["content"][-1]["text"].startswith("Toolgraph: to confirm")
    v = verify_entry(vdb, "s.write", 2)
    assert v["role"] == "verify" and v["step"] == 3 and v["instruction"] == "call this after s.write and report done only if it shows the change"
    plan = [{"name": "s.a", "role": "prerequisite", "step": 1, "needs": [], "description": "", "input_schema": {}},
            {"name": "s.b", "role": "main", "step": 2, "needs": [{"tool": "s.a", "kind": "parameter", "reason": "w"}], "description": "", "input_schema": {}}, v]
    assert with_learned(vdb, None, plan)[-1] is v and steps_not_run(plan, "s.b", {"s.b"}) == ["s.a"] and out_of_scope(plan, "s.read", "plan") is None
    with relate.connect(str(Path(__file__).resolve().parent / "stores/large.rl"), read_only=True) as ldb:  # the edges in the store
        task = "Change the price of the Node Notebook to 8.5 in the shop database."
        got = find_tools(ldb, task, "sqlite.write_query")
        assert got[-1]["role"] == "verify" and got[-1]["name"] == "sqlite.read_query" and got[-1]["verifies"] == "sqlite.write_query", got[-1]
        assert got[-1]["step"] == next(t["step"] for t in got if t["role"] == "main") + 1 and got[-1]["reason"]
        assert sum(t["role"] == "verify" for t in got) == 1 and "call(\"sqlite.read_query\"" in plan_code(ldb, task, "sqlite.write_query").split("(main tool)")[-1]
        VERIFY = False
        assert not any(t["role"] == "verify" for t in find_tools(ldb, task, "sqlite.write_query"))
        assert not any(t["role"] == "verify" for t in find_tools(ldb, "what time is it in Tokyo", "time.get_current_time"))
    VERIFY = saved
    assert signature({"type": "object", "required": ["entities"], "properties": {"entities": {"type": "array", "items": {
        "type": "object", "required": ["name"], "properties": {"name": {"type": "string"}, "tags": {"type": "array", "items": {
            "type": "string"}}}}}, "mode": {"enum": ["a", "b"]}}}) == "entities*: [{name*: string, tags: [string]}], mode: a|b"
    lt = lean([{"name": "s.a", "role": "prerequisite", "step": 1, "description": "Reads a. More.", "input_schema": {}, "needs": []},
               {"name": "s.b", "role": "main", "step": 2, "description": "Writes b", "input_schema": {"properties": {"x": {"type": "string"}},
                "required": ["x"]}, "needs": [{"tool": "s.a", "required": True, "reason": "gives x"}]}]).splitlines()
    assert lt[1:] == ["- step 1 prerequisite: s.a() - Reads a", "- step 2 main: s.b(x*: string) - Writes b. Needs: after s.a (gives x)"], lt
    print("serve: ok", file=sys.stderr)
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(tg.locate(sys.argv[1]), tg.locate(sys.argv[2]))
