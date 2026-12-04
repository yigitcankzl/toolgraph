"""Where it works: the recorded real-server runs broken down by domain, and the external benchmarks as domains. Keyless,
no new run: a breakdown after the fact of the pre-registered runs, no new claim.

Part A assigns each task to a domain with the fixed mapping in data/domains-map.json (written before anything was
counted) and counts, per domain and arm, the runs done, the most common trap in the failed runs (first matching
pattern of the recorded calls), and from the cached judge verdicts (eval/false_done_eval.py) the not-done runs whose
final reply said done. Part B lists the external benchmarks where the measured Toolgraph setting uses the graph and
beats embedding search, each number quoted from RESULTS.md (checked here), and the ones left out, with the reason.

  .venv/bin/python eval/domains_eval.py          # recompute, compare with results/domains.json -> "domains: ok"
  .venv/bin/python eval/domains_eval.py write    # write results/domains.json (read by app.py /api/domains)
"""
import os
os.environ["OPENAI_API_KEY"] = ""
import json  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]
import false_done_eval as fd  # noqa: E402
import large_agent as la  # noqa: E402
import domains_agent as da  # noqa: E402  (the new-domain tasks, their checks and the trap rules fixed before their runs)

OUT, MAP = ROOT / "results/domains.json", ROOT / "data/domains-map.json"
MODELS, REPS, ARMS = ("gpt-oss-120b", "qwen3.6-35b-a3b"), 3, ("flat", "toolgraph", "all")
SETS = {  # set: (run file tag, tasks, title, false_done_eval set id or None)
    "v1": ("", la.SCENARIOS, "first 8 tasks, 126 tools, first run", None),
    "v2": ("v2", la.SCENARIOS, "first 8 tasks, 126 tools, second run", "first"),
    "v3": ("v3", la.SCENARIOS_V3, "8 held-out tasks, 126 tools", "held-out"),
    "long": ("long", la.SCENARIOS_LONG, "2 long tasks across 4 servers, 126 tools", None),
    "1k": ("1k", la.SCENARIOS, "first 8 tasks, 1,003 tools", None),
    "1k-v3-host": ("1k-v3-host", la.SCENARIOS_V3, "8 held-out tasks, 1,003 tools, running servers only", "1k"),
    "new": ("domains", da.SCENARIOS_NEW, "8 tasks in 3 new domains, 126 tools (traps fixed before the runs)", "domains"),
}
RESULTS = "RESULTS.md"
OFFLINE = ("github.", "gitlab.", "slack.", "brave-search.", "google-maps.", "puppeteer.", "postgres.")


def slug(heading):  # GitHub's anchor for a RESULTS.md heading
    return re.sub(r"[^a-z0-9 _-]", "", heading.lower()).replace(" ", "-")


def failed(c):
    return c["error"] in (True, "True") or str(c["result"]).startswith(("Error", "Database error", "unknown server", "EISDIR", "ENOENT"))


def ok(c, tool):
    return c["tool"].endswith(tool) and not failed(c)


TRAPS = {  # pattern -> does a run's call list match it (the sentences are in data/domains-map.json)
    "new_table": lambda cs: any(ok(c, ".create_table") for c in cs),
    "guessed_name": lambda cs: any(re.search(r"no such table|no such column|has no column named", str(c["result"])) for c in cs),
    "no_checkout": lambda cs: any(ok(c, ".git_create_branch") for c in cs) and any(ok(c, ".git_commit") for c in cs)
    and not any(ok(c, ".git_checkout") and (c.get("arguments") or {}).get("branch_name") != "main" for c in cs),
    "missing_entity": lambda cs: any(c["tool"].startswith("memory.") and re.search(r"[Ee]ntity .* not found", str(c["result"])) for c in cs),
    "absent_tool": lambda cs: any(absent(c) for c in cs),
    "stopped": lambda cs: True,
}


def absent(c):  # a tool of a server the host doesn't run (listed or not), or one the server doesn't have
    return str(c["result"]).startswith("unknown server") or c["tool"].startswith(OFFLINE) or "Unknown tool" in str(c["result"])


def trap(calls, order):
    return next(p for p in order if TRAPS[p](calls))


def load():
    """Every run of the sets, with its set, model, arm, task, done, calls and (where judged) the reply's verdict."""
    cache = json.load(open(fd.CACHE))
    cache_new = json.load(open(da.JUDGE_CACHE))  # the same judge and prompt, on the new domains' not-done runs
    out = []
    for sid, (tag, tasks, _title, fdset) in SETS.items():
        for m in MODELS:
            for i, line in enumerate(open(ROOT / f"results/large-agent-{tag + '-' if tag else ''}{m}.jsonl")):
                r = json.loads(line)
                assert r["scenario"] in tasks
                v = None
                if fdset == "domains":  # judged only when not done (eval/domains_agent.py judge)
                    v = None if r["done"] else fd.verdict({"key": f"domains/{m}/{i}", "reply": r["reply"]}, cache_new)
                elif fdset:  # the key and verdict rule of eval/false_done_eval.py
                    v = fd.verdict({"key": f"{fdset}/{m}/{i}", "reply": r["reply"]}, cache)
                out.append({"set": sid, "model": m, "arm": r["arm"], "scenario": r["scenario"], "done": r["done"],
                            "calls": r["calls"], "verdict": v})
    return out


def arm_counts(rs, expected):
    n, d = len(rs), sum(r["done"] for r in rs)
    out = {"runs": n, "done": d, "incomplete": expected - n}
    judged = [r for r in rs if not r["done"] and r["verdict"]]
    if judged:
        out["said_done"] = {"not_done": len(judged), "claims_done": sum(r["verdict"] == "CLAIMS_DONE" for r in judged),
                            "no_reply": sum(r["verdict"] == "NO_REPLY" for r in judged)}
    return out


def verdict(arms, rule_min):
    f, t = arms["flat"], arms["toolgraph"]
    if min(f["runs"], t["runs"]) < rule_min:
        return "too few runs"
    rf, rt = f["done"] / f["runs"], t["done"] / t["runs"]
    if rf >= 0.9 and rt >= 0.9:
        return "search alone is enough"
    if rt < 0.5:
        return "not solved"
    if rt - rf >= 0.25 and rt >= 0.75:
        return "Toolgraph ahead"
    return "mixed"


def top_trap(rs, mp):
    bad = [r for r in rs if not r["done"]]
    if not bad:
        return None
    new = all(r["set"] == "new" for r in bad)  # the new domains: the rules fixed before their runs (eval/domains_agent.py)
    tr = mp["traps_new"] if new else mp["traps"]
    kinds = [da.first_trap(r) if new else trap(r["calls"], tr["order"]) for r in bad]
    best = max(tr["order"], key=kinds.count)  # ties: the earlier pattern
    out = {"pattern": best, "text": tr[best], "runs": kinds.count(best), "failed": len(bad),
           "all": {p: kinds.count(p) for p in tr["order"] if kinds.count(p)}}
    if best in ("absent_tool", "absent_server"):  # which tools, by how many of those runs called them
        gone = (lambda c: "." in c["tool"] and c["tool"].split(".", 1)[0] not in da.RUNNING) if new else absent
        names = [n for r, k in zip(bad, kinds) if k == best for n in {c["tool"].split(".")[-1] for c in r["calls"] if gone(c)}]
        out["tools"] = sorted(set(names), key=lambda n: (-names.count(n), n))[:2]
    return out


def breakdown(rs, sets, mp):
    rows = []
    for dom, info in mp["domains"].items():
        tasks = [t for t, v in mp["tasks"].items() if v["domain"] == dom]
        g = [r for r in rs if r["set"] in sets and r["scenario"] in tasks]
        if not g:
            continue
        per_arm = {}
        for a in ARMS:
            ga = [r for r in g if r["arm"] == a]
            ran = [s for s in sets if any(r["set"] == s for r in ga)]  # the arm ran on this set
            expected = sum(len([t for t in tasks if t in SETS[s][1]]) * len(MODELS) * REPS for s in ran)
            if ga:
                per_arm[a] = arm_counts(ga, expected)
        row = {"domain": dom, "name": info["name"], "servers": info["servers"], "tasks": tasks, "arms": per_arm,
               "trap": top_trap([r for r in g if r["arm"] == "flat"], mp),
               "toolgraph_trap": top_trap([r for r in g if r["arm"] == "toolgraph"], mp)}
        if "flat" in per_arm and "toolgraph" in per_arm:
            row["verdict"] = verdict(per_arm, mp["min_runs"])
        rows.append(row)
    return rows


# Part B: quoted from RESULTS.md; every quote is checked against the file, every link against its headings
GEN = "Generalization: other benchmarks (bench.py, decomp_eval.py; first test look on them, tenth on ToolLinkOS)"
MODE = "Retrieval mode chosen per catalog from 20 labelled requests (mode_eval.py; trial 6, adopted on dev)"
CUR = "Current numbers"
AGENT5 = "Agent test, fifth run: code mode on graph o5e, 15 tools (thirteenth test look)"
HERE = "Where it works: the recorded runs by domain (eval/domains_eval.py; after the fact, no new claim)"
SKILLS = "Skills in the same graph (skills.py; PREREG \"Skills\")"
BENCHMARKS = [
    {"benchmark": "ToolLinkOS", "domain": "573 tools, 15 industries",
     "trap": "online tools first need a connectivity check and IDs from other tools",
     "metric": "All needed tools returned (786 test requests), 15 tools",
     "plain": "every needed tool among the 15 returned, 786 held-out requests",
     "embedding": "5.0%", "toolgraph": "59.2%", "toolgraph_best": "80.0%",
     "best_note": "with 20 hand-labelled tools",
     "setting": "graph, no labels; best: four builder graphs, vote-ordered, 20 labelled tools",
     "quotes": ["| Embedding search (qwen3-embedding-8b) | 4.6% | 5.0% |", "| Toolgraph, no labels (`toollinkos-v5.rl`) | 46.3% | 59.2% |",
                "(`toollinkos-o5v4.rl`, 5 hops)** | **66.4%** | **80.0%** |"],
     "section": CUR},
    {"benchmark": "ToolLinkOS, agent test", "domain": "573 tools across 15 industries, agent loop",
     "trap": "the agent calls the main tool without the steps that must run first",
     "metric": "chains finished (200 test requests, simulated tool results)",
     "plain": "agent loop, chains finished, 200 held-out requests",
     "embedding": "5.0-5.5%", "toolgraph": "63.0-67.0%",
     "setting": "graph o5e, 15 tools, code mode",
     "quotes": ["| qwen3.6-35b-a3b | 5.5% | 48.5% | **67.0%** |", "| gpt-oss-120b | 5.0% | 49.0% | **63.0%** |"],
     "section": AGENT5},
    {"benchmark": "ToolSandbox", "domain": "Phone assistant",
     "trap": "a message can't go out while cellular service is off; the request doesn't say so",
     "metric": "complete@10 (30 test requests)",
     "plain": "every needed tool in the top 10, 30 held-out requests",
     "embedding": "0.400", "toolgraph": "0.633", "graph_only": "0.600", "no_graph": "0.433",
     "setting": "trial 2: graph v5 + per-action picks (the mode the 20 labelled requests chose)",
     "quotes": ["| ToolSandbox (30) | 0.400 / 0.467 / 0.636 | 0.600 / 0.700 / 0.796 |", "**0.633 / 0.733 / 0.829** | 0.433 / 0.500 / 0.669 |",
                "| ToolSandbox (30) | trial 2 | **0.633** |"],
     "small": "a small set", "section": GEN},
]
EXCLUDED = [
    {"benchmark": "TaskBench dailylifeapis", "why": "the gain is per-action search: per-action picks without a graph score "
     "0.942 complete@10, above the chosen graph mode (0.929); the graph alone is below embedding (0.761 vs 0.788)",
     "quotes": ["| TaskBench dailylifeapis (226) | 0.788 / 0.872 / 0.934 | 0.761 / 0.845 / 0.923 |", "0.929 / 0.951 / 0.982 | **0.942 / 0.960 / 0.986** |"],
     "section": GEN},
    {"benchmark": "TaskBench huggingface", "why": "the label-free graph has 0 edges on this catalog, so the chosen mode "
     "(0.845) equals per-action picks without a graph (0.845)",
     "quotes": ["huggingface f5 115 edges 0.87 / 0.44, v5 0 edges", "| TaskBench huggingface (252) | 0.722 / 0.873 / 0.898 |",
                "**0.845 / 0.929 / 0.949** | **0.845 / 0.929 / 0.949** |"], "section": GEN},
    {"benchmark": "TaskBench multimedia", "why": "the graph hurts (0.565 vs embedding 0.698); the chosen mode is per-action without a graph",
     "quotes": ["| TaskBench multimedia (248) | 0.698 / 0.758 / 0.874 | 0.565 / 0.661 / 0.788 |", "| TaskBench multimedia (248) | per-action, no graph |"],
     "section": MODE},
    {"benchmark": "NESTFUL", "why": "the graph hurts (0.344 vs embedding 0.438); the chosen mode is per-action without a graph",
     "quotes": ["| 0.438 / 0.516 / 0.579 | 0.344 / 0.419 / 0.526 |", "| NESTFUL (308) | per-action, no graph |"], "section": MODE},
    {"benchmark": "SkillRet", "why": "the gain is per-action search (Completeness@10 67.5 vs 54.5); the skill graph scores lower (38.8)",
     "quotes": ["| **Toolgraph per-action mode** (one pick per action of the request) | **69.3** | **78.9** | **67.5** |",
                "| + skill graph (REQUIRES, two hops) | 56.2 | 56.8 | 38.8 |"], "section": SKILLS},
    {"benchmark": "SkillsBench", "why": "no gain (Completeness@10 61.4 both); the skill graph scores lower (47.7)",
     "quotes": ["| + skill graph (REQUIRES, two hops) | 65.9 | 47.7 |"], "section": SKILLS},
]


ALL_TOOLS = {  # the all-tools arm, shown as one line under the per-domain table (its counts stay in "domains")
    "text": "Loading every tool into the prompt does about as well on 126 tools in the earlier domains, at 3.7-5.3x the prompt tokens; "
            "on the new reports and import tasks it finished 18 of 30 (Toolgraph 29 of 30)",
    "quote": "All 126 tools in the prompt finishes as many or more in every domain but memory (13/18, the SKU-named entities "
             "of `memory_from_db`, a strict check), at 3.7 to 5.3 times the prompt tokens"}


def benchmarks():
    text = (ROOT / RESULTS).read_text()
    heads = {h.strip() for h in re.findall(r"^#+ (.+)$", text, re.M)}
    assert HERE in heads, HERE
    for b in BENCHMARKS + EXCLUDED:
        assert b["section"] in heads, b["section"]
        for q in b["quotes"]:
            assert q in text, f"{b['benchmark']}: not in {RESULTS}: {q}"
        b["link"] = f"{RESULTS}#{slug(b['section'])}"
    return [{k: v for k, v in b.items() if k != "section"} for b in BENCHMARKS], \
           [{k: v for k, v in b.items() if k != "section"} for b in EXCLUDED]


def measure():
    mp = json.load(open(MAP))
    assert set(mp["tasks"]) == set(la.SCENARIOS) | set(la.SCENARIOS_V3) | set(la.SCENARIOS_LONG) | set(da.SCENARIOS_NEW)
    assert list(mp["traps_new"]["order"]) == list(da.TRAPS) + ["stopped"]
    assert all(mp["traps_new"][k] == da.TRAPS[k][0] for k in da.TRAPS)
    rs = load()
    inc, exc = benchmarks()
    assert ALL_TOOLS["quote"] in " ".join((ROOT / RESULTS).read_text().split()), ALL_TOOLS["quote"]
    return {"note": "Breakdown after the fact of the pre-registered runs, no new claim. Domains from the fixed mapping in "
                    "data/domains-map.json; pooled: " + mp["sets"]["pooled_note"],
            "pooled_sets": [{"set": s, "title": SETS[s][2]} for s in mp["sets"]["pooled"]],
            "arms": mp["arms"], "verdict_rule": mp["verdict"], "min_runs": mp["min_runs"],
            "domains": breakdown(rs, mp["sets"]["pooled"], mp),
            "per_set": [{"set": s, "title": SETS[s][2], "domains": [
                {"domain": d["domain"], "arms": {a: {k: v for k, v in c.items() if k != "said_done"} for a, c in d["arms"].items()}}
                for d in breakdown(rs, [s], mp)]} for s in mp["sets"]["per_set"]],
            "all_tools": {"text": ALL_TOOLS["text"], "link": f"{RESULTS}#{slug(HERE)}"},
            "benchmarks": inc, "benchmarks_excluded": exc,
            "results": f"{RESULTS}#{slug(HERE)}"}


def show(a):
    print("domain                          arm         done      incomplete  said done (of not done)  verdict / top trap")
    for d in a["domains"]:
        for arm, c in d["arms"].items():
            sd = c.get("said_done")
            print(f"{d['name'][:30]:31} {arm:10} {c['done']:3}/{c['runs']:<3}  {c['incomplete']:9}   "
                  f"{(str(sd['claims_done']) + '/' + str(sd['not_done'])) if sd else '-':>8}")
        t = d["trap"]
        print(f"  {d.get('verdict')}; 10 nearest: " + (f"{t['text']} {t.get('tools', '')} ({t['runs']} of {t['failed']} failed runs) {t['all']}" if t else "no failed run"))
        if d["toolgraph_trap"]:
            t = d["toolgraph_trap"]
            print(f"  Toolgraph: {t['text']} ({t['runs']} of {t['failed']}) {t['all']}")
    for s in a["per_set"]:
        print(s["title"] + ": " + "; ".join(d["domain"] + " " + " ".join(f"{k} {c['done']}/{c['runs']}" for k, c in d["arms"].items())
                                            for d in s["domains"]))
    for b in a["benchmarks"]:
        print(f"benchmark {b['benchmark']}: {b['metric']}: embedding {b['embedding']}, Toolgraph {b['toolgraph']}")
    for b in a["benchmarks_excluded"]:
        print(f"left out {b['benchmark']}: {b['why']}")


if __name__ == "__main__":
    assert slug(GEN) == "generalization-other-benchmarks-benchpy-decomp_evalpy-first-test-look-on-them-tenth-on-toollinkos"
    a = measure()
    show(a)
    if sys.argv[1:2] == ["write"]:
        json.dump(a, open(OUT, "w"), indent=1)
        print(f"wrote {OUT.relative_to(ROOT)}")
    else:
        assert json.load(open(OUT)) == a, f"{OUT.name} differs from the runs: eval/domains_eval.py write"
        print("domains: ok")
