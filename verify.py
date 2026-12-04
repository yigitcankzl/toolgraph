"""VERIFIED_BY: the read-only tool that confirms what a state-changing tool did ("verify before you say done").

  verify.py build <store.rl> [--llm]   # (m:Tool)-[:VERIFIED_BY {reason, source}]->(r:Tool) by the fixed rule below;
                                       # --llm: a mutating tool the rule leaves without one is asked of the LLM (cached)
  verify.py check <store.rl>...        # each edge: m changes state, r read-only on m's server, a reason, one per m
  verify.py edges <store.rl>           # every VERIFIED_BY edge as one sorted line: the reviewable diff
                                       # (stores/{demo,large,large1k}.verified.txt; check.sh compares)

Rule (keyless, fixed before any agent run with it). m changes state: t.mutates (contracts.py risk), else the name
rule (contracts.mutates_by_name). The candidates are the read-only tools r of the same server: t.mutates false, or, unset,
not mutating by the name rule and the first word of r's name or description a read verb (git_branch: "List Git
branches"). r is linked to m if
  - r takes a type m produces: r CONSUMES a (:Type) that m PRODUCES, or its FITS neighbour, or
  - r's name or description holds m's object noun: the words of m's name that are not verbs (contracts.READ_VERBS,
    WRITE_VERBS) or the server's name it starts with (write_file -> file); else its words that are not write verbs (write_query ->
    query); a name of write verbs only uses its verb (git_commit -> commit).
The linked r kept is the best by: how many of the nouns r's name holds, then the type link, then how often the first
sentence of r's description says them, then required inputs r shares with m (same type or FITS: r can be pointed at what m changed), then fewer
required inputs, then the name. No link: no edge (a gap). Gaps on the stores' own servers are left to --llm, which
asks gpt-oss-120b to pick one read-only tool of the server or none; its answers are cached in data/verify-llm.json
(committed) and its edges carry source "llm:<model>".

Writing VERIFIED_BY touches no DEPENDS_ON edge: `contracts.py edges` stays the same (check.sh compares both files).
"""
import json
import re
import sys
from pathlib import Path

import relate

import contracts
import memory

STOP = {"a", "an", "the", "or", "and", "of", "to", "in", "on", "for", "with", "by", "from", "multiple", "new", "all"}
TOOLS = """MATCH (t:Tool) OPTIONAL MATCH (t)-[c:CONSUMES]->(v:Type)
RETURN t.name AS name, t.server AS server, t.description AS description, t.mutates AS mutates,
       collect(CASE WHEN v IS NULL THEN NULL ELSE [v.name, c.required] END) AS takes ORDER BY name"""
PRODUCED = "MATCH (t:Tool)-[:PRODUCES]->(v:Type) RETURN t.name AS name, collect(v.name) AS types"
FITS = "MATCH (a:Type)-[:FITS]->(b:Type) RETURN a.name AS a, b.name AS b"
EDGES = """MATCH (m:Tool)-[v:VERIFIED_BY]->(r:Tool)
RETURN m.name AS m, r.name AS r, v.source AS source, v.reason AS reason ORDER BY m, r"""


def stem(w):
    """files -> file, queries -> query, branches -> branch, entities -> entity (words() already cut one s)."""
    w = w.lower()
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith(("ches", "shes", "sses", "xes")):
        return w[:-2]
    if w.endswith("ie") and len(w) > 4:  # contracts.words cut entities -> entitie
        return w[:-2] + "y"
    return w[:-1] if w.endswith("s") and not w.endswith("ss") and len(w) > 3 else w


def stems(text):
    return [stem(w) for w in re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text or "").lower())]


def name_words(t):
    """The words of a tool's name after the server's name it starts with: git_commit -> [commit]; create_document on
    word-document-server -> [create, document]."""
    ws, srv = stems(short(t["name"])), set(stems(t["server"] or t["name"].split(".")[0]))
    while len(ws) > 1 and ws[0] in srv:
        ws = ws[1:]
    return ws


def short(name):
    return name.split(".", 1)[-1]


def mutating(t):
    return t["mutates"] if t["mutates"] is not None else contracts.mutates_by_name(t["name"])


def reads(t):
    """A candidate verifier: t.mutates false (MCP annotations), else not mutating by the name rule and its name's or its
    description's first word (the server's name left out) a read verb: git_branch "List Git branches"; not
    toggle-simulated-logging, slack_reply_to_thread or fork_repository."""
    if t["mutates"] is not None:
        return not t["mutates"]
    read = {stem(v) for v in contracts.READ_VERBS} | contracts.READ_VERBS
    first = name_words(t)[:1] + stems(t["description"])[:1]
    return not contracts.mutates_by_name(t["name"]) and any(w in read for w in first)


def summary(text):
    """A description's first sentence."""
    return re.split(r"(?<=[.!?])\s", " ".join((text or "").split()), maxsplit=1)[0]


def obj(t):
    """m's object noun(s): its name's words that are not verbs, stop words or the server's name; a verb-only name: its verb."""
    ws = [w for w in name_words(t) if w not in STOP]
    verb = lambda w, vs: w in vs or w in {stem(v) for v in vs}
    return ({w for w in ws if not verb(w, contracts.READ_VERBS | contracts.WRITE_VERBS)}  # write_file -> file
            or {w for w in ws if not verb(w, contracts.WRITE_VERBS)} or set(ws))  # write_query -> query; git_commit -> commit


def rule(ts, produced=(), fit=()):
    """{m: (r, reason)} by the fixed rule. ts: rows of TOOLS; produced: {tool: [types]}; fit: set of (type, type)."""
    produced, near = dict(produced), lambda a, b: a == b or (a, b) in fit or (b, a) in fit
    out = {}
    for m in ts:
        if not mutating(m):
            continue
        noun, m_req = obj(m), [v for v, req in m["takes"] if req]
        best = None
        for r in ts:
            if r["server"] != m["server"] or r["name"] == m["name"] or not reads(r):
                continue
            in_name = sorted(noun & set(name_words(r)))
            r_takes = [v for v, _ in r["takes"]]
            typed = sorted({v for v in r_takes for p in produced.get(m["name"], []) if near(v, p)})
            said = sum(w in noun for w in stems(summary(r["description"])))
            if not (in_name or typed or said):
                continue
            shared = sorted({v for v in m_req for u in r_takes if near(v, u)})
            r_req = sum(1 for _, req in r["takes"] if req)
            key = (len(in_name), bool(typed), said, len(shared), -r_req)
            if best is None or key > best[0] or key == best[0] and r["name"] < best[1]["name"]:
                best = (key, r, in_name, typed, said, shared)
        if best:
            _, r, in_name, typed, said, shared = best
            why = [f"its name holds {m['name'].split('.')[-1]}'s object ({', '.join(in_name)})"] if in_name else []
            why += [f"it takes {', '.join(typed)}, which {short(m['name'])} produces"] if typed else []
            why += [f"its description names {'/'.join(sorted(noun))} {said}x"] if said and not in_name else []
            why += [f"it takes the same {', '.join(shared)}"] if shared else []
            out[m["name"]] = (r["name"], f"read-only, same server: {'; '.join(why)}")
    return out


ASK = """An AI agent just called a tool that changes state. Which ONE read-only tool of the same server should it call
next to confirm the change really happened (that the effect is visible), before it tells the user the task is done?

Tool that changed state:
{m}

Read-only tools of the same server:
{rs}

Pick the tool whose output would show the change. If none of them can show it, answer null.
Reply with JSON only: {{"tool": "<server.tool>" or null, "reason": "<one short sentence>"}}"""


LLM_CACHE = Path(__file__).resolve().parent / "data/verify-llm.json"  # committed: a rebuild needs no key


def ask(m, rs):
    """The LLM's pick for a gap, cached in data/verify-llm.json by tool name and candidate list (the key only on a miss)."""
    import toolgraph as tg
    cache = json.load(open(LLM_CACHE)) if LLM_CACHE.exists() else {}
    key = m["name"] + " <- " + ",".join(r["name"] for r in rs)
    if key in cache:
        return cache[key]
    line = lambda t: f"- {t['name']}: {' '.join((t['description'] or '').split())[:300]}"
    text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": ASK.format(
        m=line(m), rs="\n".join(line(r) for r in rs))}]})["choices"][0]["message"]["content"] or ""
    try:
        got = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        got = {"tool": None, "reason": "unparsed: " + text[:200]}
    got = {"tool": got.get("tool") if got.get("tool") in {r["name"] for r in rs} else None, "reason": str(got.get("reason") or "")[:200]}
    cache = json.load(open(LLM_CACHE)) if LLM_CACHE.exists() else {}
    cache[key] = got
    json.dump(cache, open(LLM_CACHE, "w"), indent=1, sort_keys=True)
    return got


def build(store, llm=False):
    import toolgraph as tg
    db = relate.connect(str(store))
    db.execute(contracts.GRAPH_TYPE)
    ts = [dict(r, takes=[tuple(x) for x in r["takes"] if x]) for r in db.execute(TOOLS)]
    fit = {(r["a"], r["b"]) for r in db.execute(FITS)}
    edges = {m: (r, why, "rule") for m, (r, why) in rule(ts, {r["name"]: r["types"] for r in db.execute(PRODUCED)}, fit).items()}
    gaps = [m for m in ts if mutating(m) and m["name"] not in edges
            and any(r["server"] == m["server"] and r["name"] != m["name"] and reads(r) for r in ts)]
    if llm:
        for m in gaps:
            got = ask(m, [r for r in ts if r["server"] == m["server"] and r["name"] != m["name"] and reads(r)])
            if got["tool"]:
                edges[m["name"]] = (got["tool"], f"read-only, same server: {got['reason'] or 'picked by the LLM'}", f"llm:{tg.LLM}")

    def write(db):  # one transaction: the old VERIFIED_BY edges out, the new ones in
        db.execute("MATCH (:Tool)-[v:VERIFIED_BY]->(:Tool) DELETE v")
        db.execute("UNWIND $e AS e MATCH (m:Tool {name: e.m}), (r:Tool {name: e.r}) "
                   "CREATE (m)-[:VERIFIED_BY {reason: e.why, source: e.src}]->(r)",
                   {"e": [{"m": m, "r": r, "why": why, "src": src} for m, (r, why, src) in sorted(edges.items())]})
    memory.atomic(db, write)
    db.close()
    n_mut = sum(map(mutating, ts))
    print(f"{store}: {len(edges)} VERIFIED_BY edges for {n_mut} state-changing tools ({sum(s == 'rule' for *_, s in edges.values())} "
          f"by the rule, {sum(s != 'rule' for *_, s in edges.values())} by the LLM); {len(gaps) - sum(s != 'rule' for *_, s in edges.values())} "
          f"gaps left, {n_mut - len(gaps) - sum(s == 'rule' for *_, s in edges.values())} with no read-only tool on their server")
    return edges


def edges(store):
    db = relate.connect(str(store), read_only=True)
    try:
        return list(db.execute(EDGES))
    except Exception:  # a store built before VERIFIED_BY: none
        return []
    finally:
        db.close()


def check(store):
    """Violations of what the rule promises: m changes state, r is read-only on m's server, a reason, one edge per m."""
    db = relate.connect(str(store), read_only=True)
    ts = {r["name"]: dict(r, takes=[]) for r in db.execute(TOOLS)}
    db.close()
    es, bad = edges(store), []
    for e in es:
        m, r = ts[e["m"]], ts[e["r"]]
        bad += [f"{e['m']} -> {e['r']}: {why}" for ok, why in (
            (mutating(m), "the tool doesn't change state"), (reads(r), "the verify tool is not read-only"),
            (m["server"] == r["server"], "another server"), ((e["reason"] or "").strip(), "no reason"),
            (sum(x["m"] == e["m"] for x in es) == 1, "more than one VERIFIED_BY edge")) if not ok]
    return es, bad


def lines(store):
    return [f"{e['m']} -> {e['r']}  [{e['source']}]  {e['reason']}" for e in edges(store)]


if __name__ == "__main__":
    assert stem("queries") == "query" and stem("branches") == "branch" and stem("files") == "file" and stem("entitie") == "entity"
    t = lambda n, m=None, d="", takes=(): {"name": n, "server": n.split(".")[0], "description": d, "mutates": m, "takes": list(takes)}
    assert obj(t("filesystem.write_file")) == {"file"} and obj(t("git.git_commit")) == {"commit"}
    assert obj(t("word-document-server.create_document")) == {"document"} and obj(t("slack.slack_post_message")) == {"message"}
    assert obj(t("memory.add_observations")) == {"observation"} and obj(t("sqlite.write_query")) == {"query"}
    demo = [t("sqlite.write_query", d="Execute an INSERT query", takes=[("query", True)]),
            t("sqlite.read_query", d="Execute a SELECT query", takes=[("query", True)]),
            t("sqlite.list_tables", d="List all tables"), t("sqlite.append_insight", d="Add a business insight"),
            t("git.git_commit", d="Records changes", takes=[("repo_path", True), ("message", True)]),
            t("git.git_diff_staged", d="Shows changes that are staged for commit", takes=[("repo_path", True)]),
            t("git.git_log", d="Shows the commit log, newest commit first", takes=[("repo_path", True)]),
            t("git.git_add", d="Adds file contents to the staging area", takes=[("repo_path", True)]),
            t("memory.add_observations", d="Add new observations to existing entities", takes=[("observations", True)]),
            t("memory.read_graph", d="Read the entire knowledge graph: every entity with its observations"),
            t("memory.delete_entities", d="Delete whole entities", takes=[("entitynames", True)]),
            t("memory.open_nodes", d="Retrieve specific entities by their exact names", takes=[("entitynames", True)])]
    got = rule(demo)
    assert got["sqlite.write_query"][0] == "sqlite.read_query" and got["git.git_commit"][0] == "git.git_log", got
    assert got["memory.add_observations"][0] == "memory.read_graph" and "git.git_add" not in got and "sqlite.append_insight" not in got
    assert got["memory.delete_entities"][0] == "memory.open_nodes", got  # same count in the description: the shared input wins
    assert all(r.startswith(m.split(".")[0] + ".") and reads(next(x for x in demo if x["name"] == r)) for m, (r, _) in got.items())
    assert reads(t("git.git_branch", d="List Git branches")) and not reads(t("everything.toggle-simulated-logging", d="Toggles logging"))
    assert not reads(t("slack.slack_reply_to_thread", d="Reply to a thread")) and reads(t("x.query", m=False))
    if len(sys.argv) < 3:
        print("verify: ok", file=sys.stderr)
        sys.exit(0 if len(sys.argv) == 1 else __doc__)
    import toolgraph as tg
    sys.argv[2:] = map(tg.locate, sys.argv[2:])  # bare store names: stores/
    cmd, store = sys.argv[1:3]
    if cmd == "build":
        build(store, "--llm" in sys.argv)
    elif cmd == "check":  # check <store.rl>...: exit 1 on a violation
        bad = 0
        for st in sys.argv[2:]:
            es, why = check(st)
            print(f"{st}: {len(es)} VERIFIED_BY edges, {len(why)} violations" + "".join(f"\n  {w}" for w in why))
            bad += bool(why)
        sys.exit(bad and 1)
    elif cmd == "edges":
        print("\n".join(lines(store)))
    else:
        sys.exit(__doc__)
