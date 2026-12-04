"""Skills in the graph (PREREG "Skills"): SkillRet (arXiv 2605.05726, Apache-2.0) as the skill benchmark, with the
same pipeline as tools: embedding search, LLM main pick, a skill graph built by an LLM from plain SKILL.md files
(REQUIRES edges, never from the labels), per-action decomposition; dev/test split of the corrected test queries.

  .venv/bin/python skills.py fetch            # data/skills/raw/ (SkillRet test split, ~125 MB, git-ignored)
  .venv/bin/python skills.py build            # LLM -> skill graph, skills/skillret-v5.rl (needs a key; cached)
  .venv/bin/python skills.py eval dev [n]     # NDCG@10, Recall@10, Completeness@10 per arm
  .venv/bin/python skills.py mcp-import <servers.json> <store.rl>   # skills the servers serve over MCP (SEP-2640),
                                              # linked to the store's tools (keyless: the tools each SKILL.md names)
"""
import json
import math
import random
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import relate

import decompose
import toolgraph as tg

RAW = tg.ROOT / "data/skills/raw"
HF = "https://huggingface.co/datasets/ThakiCloud/SKILLRET/resolve/main/data/"
INSTRUCT = "Instruct: Given a skill search query, retrieve relevant skills that match the query\nQuery: "  # the paper's Qwen3 prompt (its Table 16)
DOC_CHARS = 60000  # the paper encodes the whole document up to the model's limit (32k tokens for Qwen3-Embedding-8B)
STORE = tg.ROOT / "skills/skillret-v5.rl"


def fetch():
    RAW.mkdir(parents=True, exist_ok=True)
    for f in ("skills/test.jsonl", "queries/test.jsonl", "qrels/test.jsonl"):
        urllib.request.urlretrieve(HF + f, RAW / f.replace("/", "-"))


def data():
    """Skills keyed by id; queries with their gold skill ids. The corrected evaluation set: 6,006 skills, 4,392 queries."""
    sk = [json.loads(l) for l in open(RAW / "skills-test.jsonl")]
    qs = [json.loads(l) for l in open(RAW / "queries-test.jsonl")]
    return {s["id"]: s for s in sk}, [{"id": q["id"], "query": q["query"], "gold": sorted(set(q["skill_ids"]))} for q in qs]


def split(qs):
    """Queries in two halves (seed 5): dev for every choice, test looked at once."""
    ids = sorted(q["id"] for q in qs)
    random.Random(5).shuffle(ids)
    dev = set(ids[: len(ids) // 2])
    return [q for q in qs if q["id"] in dev], [q for q in qs if q["id"] not in dev]


def label(s):
    return f"{s['name']} ({s['namespace']})"


def embed(texts, name):
    """tg.embed with a float32 .npy cache (the JSON cache would be ~500 MB for 6,006 4096-dim vectors)."""
    f = tg.CACHE / f"emb-{name}.npy"
    if f.exists():
        return np.load(f)
    one = lambda i: [d["embedding"] for d in tg.api("/embeddings", {"model": tg.EMBEDDER, "input": texts[i:i + 8]})["data"]]
    with ThreadPoolExecutor(8) as pool:
        out = np.array([v for part in pool.map(one, range(0, len(texts), 8)) for v in part], dtype=np.float32)
    np.save(f, out)
    return out


def vectors(sk, qs, qname="skillret-queries-p"):
    """Skill text as in the paper's protocol (name | description | SKILL.md, whole up to 60,000 characters); queries with a
    skill-retrieval instruction, as the paper does for Qwen3-Embedding."""
    ids, se = skill_vectors(sk)
    qe = np.array(embed([INSTRUCT + q["query"][:8000] for q in qs], qname))
    assert len(qe) == len(qs), "stale query embedding cache"
    return ids, se, qe / np.linalg.norm(qe, axis=1, keepdims=True)


def rankings(sk, qs, n=100, qname="skillret-queries-p"):
    ids, se, qe = vectors(sk, qs, qname)
    return {q["id"]: [ids[i] for i in np.argsort(-row)[:n]] for q, row in zip(qs, qe @ se.T)}


BUILD = """You are wiring a library of agent skills (SKILL.md instruction files an AI agent loads on demand). For the
skill below, list the skills from the candidates that an agent must ALSO load to do this skill's job:
1. prerequisite: a skill whose setup, output or knowledge this skill builds on (for example the framework skill a
   deployment skill for that framework assumes).
2. companion: a skill this one hands off to or names, or another step of the same workflow.
Mark required=true only if this skill usually cannot be done well without it. Do not list skills that merely cover a
similar topic, or that are alternatives to this one (another skill for the same job).

Skill:
{skill}

Candidates (name: description):
{catalog}

Reply with JSON only:
{{"requires": [{{"skill": "name from the candidates", "kind": "prerequisite|companion", "required": true,
               "reason": "short reason"}}]}}"""


def names(sk):
    """A readable unique name per skill id: the skill name, with its namespace when the name is not unique."""
    from collections import Counter
    c = Counter(s["name"] for s in sk.values())
    return {i: s["name"] if c[s["name"]] == 1 else label(s) for i, s in sk.items()}


def skill_vectors(sk):
    """Skill ids and unit vectors. SkillRet's skills come from their own cache; others (SkillsBench) are embedded once."""
    text = lambda i: f"{sk[i]['name']} | {sk[i]['description']} | {sk[i]['skill_md'][:DOC_CHARS]}"
    base = [i for i in sk if not i.startswith("sb:")]
    extra = [i for i in sk if i.startswith("sb:")]
    se = embed([text(i) for i in base], "skillret-skills-full")
    if extra:
        se = np.vstack([se, embed([text(i) for i in extra], f"skills-extra-{len(extra)}")])
    return base + extra, se / np.linalg.norm(se, axis=1, keepdims=True)


def build(sk=None, store=STORE, near=40, prefix="skillret-v5"):
    """One LLM call per skill: its 40 nearest skills (embedding) as candidates. No labels are shown. Results are
    cached per skill id, so a corpus that adds skills (SkillsBench) only calls the LLM for the new ones."""
    sk = sk or data()[0]
    ids, se = skill_vectors(sk)
    nm = names(sk)
    by_name = {v: k for k, v in nm.items()}
    nb = np.argsort(-(se @ se.T), axis=1)[:, 1:near + 1]
    line = lambda i: f"- {nm[i]}: {sk[i]['description'][:160]}"
    (tg.CACHE / prefix).mkdir(exist_ok=True)

    def one(j):
        i = ids[j]
        f = tg.CACHE / prefix / f"{i}.json"
        if f.exists():
            return json.load(open(f))
        s = sk[i]
        try:
            text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": BUILD.format(
                skill=f"name: {nm[i]}\ndescription: {s['description'][:600]}\nSKILL.md (start):\n{s['skill_md'][:2000]}",
                catalog="\n".join(line(ids[x]) for x in nb[j]))}]})["choices"][0]["message"]["content"] or ""
        except Exception:  # the API gave up after its retries: not cached, so a rerun asks again
            failed.append(i)
            return []
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("requires", [])
        except Exception:
            got = []
        cands = {nm[ids[x]] for x in nb[j]}
        got = [{"to": by_name[d["skill"]], "kind": d.get("kind"), "required": d.get("required") is not False, "reason": d.get("reason") or ""}
               for d in got if isinstance(d, dict) and d.get("skill") in cands]
        json.dump(got, open(f, "w"))
        return got

    failed = []
    with ThreadPoolExecutor(12) as pool:
        edges = {(ids[j], d["to"]): d for j, ds in enumerate(pool.map(one, range(len(ids)))) for d in ds}
    if failed:
        sys.exit(f"{len(failed)} skills failed (API); rerun to fill them in")
    load(sk, nm, edges, store)
    print(f"{store.name}: {len(sk)} skills, {len(edges)} REQUIRES edges ({sum(d['required'] for d in edges.values())} required)")


def load(sk, nm, edges, store):
    store.parent.mkdir(exist_ok=True)
    if store.exists():
        store.unlink()
    db = relate.connect(str(store))
    db.execute("UNWIND $s AS s CREATE (:Skill {id: s.id, name: s.name, description: s.d})",
               {"s": [{"id": i, "name": nm[i], "d": s["description"]} for i, s in sk.items()]})
    db.execute("CREATE INDEX skill_id IF NOT EXISTS FOR (s:Skill) ON (s.id)")
    db.execute("UNWIND $e AS e MATCH (a:Skill {id: e.a}), (b:Skill {id: e.b}) "
               "CREATE (a)-[:REQUIRES {kind: e.kind, required: e.required, reason: e.reason}]->(b)",
               {"e": [{"a": a, "b": b, **d} for (a, b), d in edges.items()]})
    db.close()


def metrics(got, gold, k=10):
    """NDCG@k (binary), Recall@k, Completeness@k (all gold in the top k), as in the paper."""
    got, gold = got[:k], set(gold)
    dcg = sum(1 / math.log2(i + 2) for i, g in enumerate(got) if g in gold)
    idcg = sum(1 / math.log2(i + 2) for i in range(min(k, len(gold))))
    hit = len(gold & set(got))
    return dcg / idcg, hit / len(gold), float(hit == len(gold))


def report(name, rows):
    m = np.mean(rows, axis=0) * 100
    print(f"  {name:28} NDCG@10 {m[0]:5.1f}  Recall@10 {m[1]:5.1f}  Completeness@10 {m[2]:5.1f}")


def frontmatter(text, keys=("name", "description")):
    """(fields, body) of a Markdown file with a YAML front matter: name and description (keys=None: every top-level
    field, as text), including folded (>, |) values."""
    if not text.startswith("---"):
        return {}, text
    head, _, body = text[3:].partition("\n---")
    meta, key = {}, None
    for line in head.splitlines():
        k, _, v = line.partition(":")
        if not line.startswith((" ", "\t")) and k.strip():
            key = k.strip() if keys is None or k.strip() in keys else None
            if key:
                v = v.strip()
                meta[key] = "" if v in (">", "|", ">-", "|-") else v.strip('"').strip("'")
        elif key and line.strip():
            meta[key] = (meta[key] + " " + line.strip()).strip()
    return meta, body.lstrip("-\n")


def skillsbench():
    """SkillsBench (Apache-2.0): each task's instruction (task.md without its front matter) and its curated skills
    (environment/skills/<name>/). The corpus is those skills plus SkillRet's 6,006 test skills as distractors."""
    import glob
    d = RAW / "skillsbench"
    sb = {}
    for f in sorted(glob.glob(str(d / "*__SKILL.md"))):
        name = f.split("__")[-2]
        meta, body = frontmatter(open(f).read())
        sb[f"sb:{name}"] = {"id": f"sb:{name}", "name": name, "namespace": "skillsbench",
                            "description": meta.get("description", ""), "skill_md": body}
    tasks = []
    for f in sorted(glob.glob(str(d / "*__task.md"))):
        t = f.split("/")[-1].split("__")[1]
        gold = sorted({f"sb:{g.split('__')[-2]}" for g in glob.glob(str(d / f"tasks__{t}__environment__skills__*__SKILL.md"))})
        if gold:
            tasks.append({"id": t, "query": frontmatter(open(f).read())[1].strip(), "gold": gold})
    return sb, tasks


COMBINED = """An AI agent has MCP tools and skills (SKILL.md instruction files it loads on demand). For the skill below,
list what an agent doing this skill's job must also have:
- requires: other skills from the skill list whose rules or output this skill's work depends on;
- uses: tools from the tool list the work needs (to read its input, write or save its output, look something up);
- guides: tools whose correct use this skill explains (it says how to call them or what to pass).
Only list what this skill's typical job needs; leave a list empty if nothing applies. Mark required=true only if the
job usually cannot be done without it.

Skill:
{skill}

Skills (name: description):
{skills}

Tools (name: description):
{tools}

Reply with JSON only:
{{"requires": [{{"name": "skill name", "required": true, "reason": "short reason"}}],
  "uses": [{{"name": "tool name", "required": true, "reason": "short reason"}}],
  "guides": [{{"name": "tool name", "required": true, "reason": "short reason"}}]}}"""

SKILLS_DIR = tg.ROOT / "data/skills/anthropic"
COMBINED_STORE = tg.ROOT / "skills/demo-skills.rl"


def local_skills(d=SKILLS_DIR):
    """{"skill.<name>": {name, description, body, path}} from <dir>/<name>/SKILL.md."""
    out = {}
    for f in sorted(d.glob("*/SKILL.md")):
        meta, body = frontmatter(f.read_text())
        out[f"skill.{f.parent.name}"] = {"description": meta.get("description", ""), "body": body,
                                         "path": str(f.relative_to(tg.ROOT))}
    return out


def add_skills(store, sk, prefix):
    """Skill nodes (with vectors and a full-text index) and their REQUIRES / USES / GUIDED_BY edges, added to a store
    that already holds the tools. One LLM call per skill sees every skill and tool name."""
    db = relate.connect(str(store))
    tools = {r["n"]: r["d"] for r in db.execute("MATCH (t:Tool) RETURN t.name AS n, t.description AS d")}
    db.close()
    emb = embed([f"{n} | {s['description']} | {s['body'][:8000]}" for n, s in sk.items()], f"{prefix}-skills").tolist()
    edges = llm_links(sk, tools, prefix)
    db = relate.connect(str(store))
    db.execute("UNWIND $s AS s CREATE (:Skill {name: s.name, description: s.d, body: s.body, path: s.path, emb: s.emb, "
               "words: replace(replace(replace(s.name, '.', ' '), '-', ' '), '_', ' ')})",
               {"s": [{"name": n, "d": s["description"], "body": s["body"][:4000], "path": s["path"], "emb": e} for (n, s), e in zip(sk.items(), emb)]})
    db.execute("CREATE VECTOR INDEX skill_emb IF NOT EXISTS FOR (s:Skill) ON s.emb OPTIONS {indexConfig: "
               f"{{`vector.dimensions`: {len(emb[0])}, `vector.similarity_function`: 'cosine'}}}}")
    db.execute("CREATE FULLTEXT INDEX skill_text IF NOT EXISTS FOR (s:Skill) ON EACH [s.words, s.description]")
    write_links(db, edges)
    db.close()
    from collections import Counter
    print(f"{store}: {len(sk)} skills; " + ", ".join(f"{r} {c}" for r, c in Counter(e["rel"] for e in edges).items()))


def llm_links(sk, tools, prefix, cache=lambda n: n):
    """REQUIRES / USES / GUIDED_BY edges with reasons: one LLM call per skill sees every skill and tool name (cached
    under cache/<prefix>/<cache(name)>.json)."""
    skills_list = "\n".join(f"- {n}: {s['description'][:160]}" for n, s in sk.items())
    tools_list = "\n".join(f"- {n}: {d[:110]}" for n, d in tools.items())
    (tg.CACHE / prefix).mkdir(parents=True, exist_ok=True)

    def one(n):
        f = tg.CACHE / prefix / f"{cache(n)}.json"
        if f.exists():
            return json.load(open(f))
        s = sk[n]
        text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": COMBINED.format(
            skill=f"name: {n}\ndescription: {s['description']}\nSKILL.md (start):\n{s['body'][:3000]}",
            skills=skills_list, tools=tools_list)}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1])
        except Exception:
            got = {}
        json.dump(got, open(f, "w"))
        return got

    with ThreadPoolExecutor(8) as pool:
        got = dict(zip(sk, pool.map(one, sk)))
    edges = []
    for n, g in got.items():
        for key, rel, ok in (("requires", "REQUIRES", sk), ("uses", "USES", tools), ("guides", "GUIDED_BY", tools)):
            for d in g.get(key) or []:
                if isinstance(d, dict) and d.get("name") in ok and d["name"] != n:
                    a, b = (d["name"], n) if rel == "GUIDED_BY" else (n, d["name"])  # every edge points from what needs to what is needed
                    edges.append({"rel": rel, "a": a, "b": b, "required": d.get("required") is not False, "reason": d.get("reason") or ""})
    return edges


def named_links(sk, tools):
    """Keyless USES edges: the tools a SKILL.md names (server.tool, or the bare name when it has an underscore or is in
    backticks and no other server has a tool of that name), numbered (i) in the order the skill first names them, each
    with the line that names it as its reason."""
    import re
    from collections import Counter
    bare = Counter(t.split(".", 1)[-1] for t in tools)
    edges = []
    for n, s in sk.items():
        text, found = s["body"], []
        for t in tools:
            b = t.split(".", 1)[-1]
            pats = [rf"(?<![\w.]){re.escape(t)}(?!\w)"] + ([rf"(?<![\w.]){re.escape(b)}(?!\w)" if "_" in b else rf"`{re.escape(b)}`"]
                                                         if bare[b] == 1 and b != t else [])
            hits = [m.start() for m in (re.search(p, text) for p in pats) if m]
            if hits:
                line = text[text.rfind("\n", 0, min(hits)) + 1:].split("\n", 1)[0]
                found.append((min(hits), t, " ".join(line.replace("*", "").split())[:200]))
        edges += [{"rel": "USES", "a": n, "b": t, "required": True, "i": i, "reason": f"the skill names it: {line}"}
                  for i, (_, t, line) in enumerate(sorted(found), 1)]
    return edges


def write_links(db, edges):
    for rel, la, lb in (("REQUIRES", "Skill", "Skill"), ("USES", "Skill", "Tool"), ("GUIDED_BY", "Tool", "Skill")):
        db.execute(f"UNWIND $e AS e MATCH (a:{la} {{name: e.a}}), (b:{lb} {{name: e.b}}) "
                   f"CREATE (a)-[:{rel} {{required: e.required, reason: e.reason, i: e.i}}]->(b)",
                   {"e": [{"i": None, **e} for e in edges if e["rel"] == rel]})


def mcp_skills(servers_path):
    """({skill name: skill}, servers reached): the skills each server of a servers.json serves over MCP (SEP-2640),
    by skills/list, then skills/get and resources/read of each SKILL.md, checked against its sha256 digest."""
    import mcp_tools
    sk, reached = {}, []
    for server, spec in json.load(open(servers_path))["mcpServers"].items():
        try:
            s = mcp_tools.Session(server, spec, skills=True)
            for e in s.skills():
                entry, text = s.read_skill(e["uri"])
                res = entry["resources"]
                sk[f"skill.{server}.{entry['uri'].split('://', 1)[1].rsplit('/SKILL.md', 1)[0]}"] = {
                    "description": entry["frontmatter"].get("description", ""), "body": frontmatter(text)[1], "path": entry["uri"],
                    "server": server, "frontmatter": json.dumps(entry["frontmatter"], sort_keys=True),
                    "digest": next((r["digest"] for r in res if r["uri"] == entry["uri"]), "") if isinstance(res, list) else "dynamic",
                    "resources": json.dumps(res, sort_keys=True)}
            s.close()
            reached.append(server)
        except Exception as e:
            print(f"{server}: failed ({e})", file=sys.stderr)
    return sk, reached


def mcp_import(servers_path, store):
    """Skills served over MCP into a store that holds the tools: (:Skill {name: skill.<server>.<path>, server, path (the
    SKILL.md uri), frontmatter, digest, resources}) linked to the tools with reasons (an LLM with a key, else the tools
    each SKILL.md names). Re-importing replaces a skill's edges (clearing stale) and deletes the skills a reached server
    no longer serves."""
    import hashlib
    import os
    import memory
    sk, reached = mcp_skills(servers_path)
    db = relate.connect(str(store))
    tools = {r["n"]: r["d"] for r in db.execute("MATCH (t:Tool) RETURN t.name AS n, t.description AS d")}
    dims = [len(r["e"]) for r in db.execute("MATCH (t:Tool) WHERE t.emb IS NOT NULL RETURN t.emb AS e LIMIT 1")]
    keyed = bool(os.environ.get("OPENAI_API_KEY"))
    edges = (llm_links(sk, tools, "mcp-skills", lambda n: hashlib.sha1((n + sk[n]["resources"]).encode()).hexdigest()[:16])
             if keyed else named_links(sk, tools))
    emb = {n: decompose.embed_one(f"{n} | {s['description']} | {s['body'][:8000]}") for n, s in sk.items()} if keyed and dims else {}

    def write(db):
        db.execute("MATCH (s:Skill) WHERE s.server IN $r AND NOT s.name IN $n DETACH DELETE s", {"r": reached, "n": list(sk)})
        db.execute("MATCH (s:Skill)-[r:USES|REQUIRES]->() WHERE s.name IN $n DELETE r", {"n": list(sk)})
        db.execute("MATCH ()-[r:GUIDED_BY]->(s:Skill) WHERE s.name IN $n DELETE r", {"n": list(sk)})
        db.execute("UNWIND $s AS s MERGE (x:Skill {name: s.name}) SET x.description = s.d, x.body = s.body, x.path = s.path, "
                   "x.server = s.server, x.frontmatter = s.fm, x.digest = s.digest, x.resources = s.res, x.emb = s.emb, "
                   "x.words = replace(replace(replace(replace(s.name, '.', ' '), '-', ' '), '_', ' '), '/', ' ')",
                   {"s": [{"name": n, "d": s["description"], "body": s["body"][:4000], "path": s["path"], "server": s["server"],
                           "fm": s["frontmatter"], "digest": s["digest"], "res": s["resources"], "emb": emb.get(n)} for n, s in sk.items()]})
        write_links(db, edges)

    memory.atomic(db, write)  # one transaction: a failure halfway leaves the store as it was
    db.execute("CREATE FULLTEXT INDEX skill_text IF NOT EXISTS FOR (s:Skill) ON EACH [s.words, s.description]")
    if dims:  # a store with tool vectors also searches skills by vector (with a key); skills imported keyless have none
        db.execute("CREATE VECTOR INDEX skill_emb IF NOT EXISTS FOR (s:Skill) ON s.emb OPTIONS {indexConfig: "
                   f"{{`vector.dimensions`: {dims[0]}, `vector.similarity_function`: 'cosine'}}}}")
    db.close()
    print(f"{store}: {len(sk)} skills from {', '.join(reached) or 'no server'} "
          f"({'linked by the LLM' if keyed else 'keyless: linked to the tools each SKILL.md names'}), {len(edges)} edges"
          + "".join(f"\n  {e['a']} -{e['rel']}-> {e['b']}: {e['reason']}" for e in edges))
    return sk, edges


def combined():
    """skills/demo-skills.rl: the demo store's 43 tools and their graph, plus the 18 Apache-2.0 skills of anthropics/skills."""
    import shutil
    COMBINED_STORE.parent.mkdir(exist_ok=True)
    shutil.copy(tg.ROOT / "stores/demo.rl", COMBINED_STORE)
    add_skills(COMBINED_STORE, local_skills(), "demo-skills")


MAIN_ANY = tg.MAIN.replace("Which ONE of these tools performs", "Which ONE of these tools or skills performs").replace(
    "Tools (name: description)", "Tools and skills (name: description)")
NEEDS = """MATCH p = (s {name: $n})-[:DEPENDS_ON|USES|REQUIRES]->()(()-[r:DEPENDS_ON|USES|REQUIRES WHERE r.required]->()){0,1}(d)
WHERE (s:Tool OR s:Skill) AND d <> s
RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC, d"""
# ponytail: GUIDED_BY (a skill explains a tool) is shown, not followed: on the demo graph the LLM linked write_file to
# mcp-builder, canvas-design and algorithmic-art, which no write_file call needs


def has_skills(db):
    return bool(list(db.execute("MATCH (s:Skill) RETURN s.name LIMIT 1")))


def search_any(db, task, n=20):
    """Tools and skills by vector similarity, merged by score (full-text when there is no key)."""
    import os
    rows = []
    if os.environ.get("OPENAI_API_KEY"):
        q = decompose.embed_one(task)
        for idx in ("tool_emb", "skill_emb"):
            rows += db.execute(f"MATCH (node) SEARCH node IN (VECTOR INDEX {idx} FOR $q LIMIT $k) SCORE AS score "
                               "RETURN node.name AS n, node.description AS d, score", {"q": q, "k": n})
    else:
        import re
        words = " ".join(re.findall(r"\w+", task)) or "tool"
        for idx in ("tool_text", "skill_text"):
            rows += db.execute(f"MATCH (node) SEARCH node IN (FULLTEXT INDEX {idx} FOR $q LIMIT $k) SCORE AS score "
                               "RETURN node.name AS n, node.description AS d, score", {"q": words, "k": n})
    rows = sorted(rows, key=lambda r: -r["score"])[:n]
    return {r["n"]: r["d"] or "" for r in rows}


def pick_any(task, hits):
    def make():
        text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": MAIN_ANY.format(
            task=task, tools="\n".join(f"- {h}: {hits[h][:150]}" for h in hits))}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("tool")
        except Exception:
            got = None
        return got if got in hits else next(iter(hits))
    return decompose._cached("pickany", f"{tg.LLM}|{task}|{'|'.join(hits)}", make)


def find_all(db, task, k=15, mode="graph", fill=True):
    """The main tool or skill, then everything it needs through DEPENDS_ON / USES / REQUIRES (graph+actions: the same
    for each action of the request), then the rest of the search hits."""
    import os
    hits = search_any(db, task)
    if not hits:
        return []
    seeds = [pick_any(task, hits) if os.environ.get("OPENAI_API_KEY") else next(iter(hits))]
    if mode == "graph+actions":
        for st in decompose.steps(task):
            p = pick_any(st, search_any(db, st))
            if p not in seeds:
                seeds.append(p)
    out = []
    for n in seeds + (list(hits) if fill else []):  # fill: the rest of the search hits, with what they need, up to k
        for x in [n] + [r["d"] for r in db.execute(NEEDS, {"n": n})]:
            if x not in out:
                out.append(x)
            if len(out) >= k:
                return out
    return out


def evaluate_combined(k=10):
    """The 24 hand-written requests (data/skills/combined.json, labelled before the graph was built); no tuning."""
    qs = json.load(open(tg.ROOT / "data/skills/combined.json"))
    tg.V = "v5"
    arms = {
        "embedding (tools + skills)": lambda db, q: list(search_any(db, q))[:k],
        "Toolgraph, tools only (demo.rl find)": lambda db, q: (lambda f: f + [x for x in search_any(db, q) if x not in f])(
            tg.find(db, q, k, mode="graph", cfg={"closure": "required_tail", "hops": 2, "fill": False}))[:k],
        "Toolgraph, one graph": lambda db, q: find_all(db, q, k),
        "Toolgraph, one graph + actions": lambda db, q: find_all(db, q, k, "graph+actions"),
    }
    db = relate.connect(str(COMBINED_STORE), read_only=True)
    print(f"skills + tools, {len(qs)} requests, {k} returned")
    out = {}
    for name, f in arms.items():
        got = [f(db, q["user_query"]) for q in qs]
        comp = sum(set(q["golden_function_names"]) <= set(g) for q, g in zip(qs, got)) / len(qs)
        rec = sum(len(set(q["golden_function_names"]) & set(g)) / len(q["golden_function_names"]) for q, g in zip(qs, got)) / len(qs)
        sk = sum({x for x in q["golden_function_names"] if x.startswith("skill.")} <= set(g) for q, g in zip(qs, got)) / len(qs)
        print(f"  {name:38} complete@{k} {comp:.3f}  recall@{k} {rec:.3f}  all skills found {sk:.3f}")
        out[name] = got
    db.close()
    return out


PICK = """Which ONE of these agent skills does the user's request need most (the skill for its main task)?

Skills (name: description):
{skills}

User request: {task}

Reply with JSON only: {{"skill": "name"}}"""


def pick(task, hits, nm, sk):
    """LLM main pick among the top 20 skills (cached); falls back to the top hit."""
    def make():
        text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": PICK.format(
            task=task[:4000], skills="\n".join(f"- {nm[h]}: {sk[h]['description'][:150]}" for h in hits))}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("skill")
        except Exception:
            got = None
        by = {nm[h]: h for h in hits}
        return by.get(got, hits[0])
    return decompose._cached("skillpick", f"{tg.LLM}|{task}|{'|'.join(hits)}", make)


def requires(db, i, hops=2, required=False):
    req = " AND all(r IN relationships(p) WHERE r.required)" if required else ""
    return [r["d"] for r in db.execute(
        f"MATCH p = (s:Skill {{id: $i}})-[:REQUIRES*1..{hops}]->(d:Skill) WHERE d <> s{req} "
        "RETURN d.id AS d, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC, d", {"i": i})]


def arms(qs, sk, rk, store, threads=16):
    """{arm: {query id: ranked skill ids}} for the embedding, pick, graph, actions and graph + actions arms."""
    nm = names(sk)
    sids, svec = skill_vectors(sk)

    def near(text):
        v = np.array(decompose.embed_one(INSTRUCT + text))
        return [sids[j] for j in np.argsort(-(svec @ (v / np.linalg.norm(v))))[:20]]

    def one(q):
        r = rk[q["id"]]
        main = pick(q["query"], r[:20], nm, sk)
        seeds = [main]
        for st in decompose.steps(q["query"][:4000]):
            p = pick(st, near(st), nm, sk)
            if p not in seeds:
                seeds.append(p)
        return main, seeds

    with ThreadPoolExecutor(threads) as pool:
        got = dict(zip([q["id"] for q in qs], pool.map(one, qs)))
    db = store.exists() and relate.connect(str(store), read_only=True)
    req = (lambda n: requires(db, n)) if db else (lambda n: [])
    out = {"embedding": {}, "pick": {}, "graph": {}, "actions": {}, "graph+actions": {}, "actions+req1": {}, "actions+agree": {}}
    for q in qs:
        r, (main, seeds) = rk[q["id"]], got[q["id"]]
        out["embedding"][q["id"]] = r[:10]
        out["pick"][q["id"]] = decompose.rank([main], lambda n: [], r, 10)
        out["graph"][q["id"]] = decompose.rank_main_first([main], lambda n: [req(n)], r, 10)
        out["actions"][q["id"]] = decompose.rank(seeds, lambda n: [], r, 10)
        out["graph+actions"][q["id"]] = decompose.rank_main_first(seeds, lambda n: [req(n)], r, 10)
        if db:  # dev variants (PREREG "Two dev variants")
            out["actions+req1"][q["id"]] = decompose.rank(seeds, lambda n: [requires(db, n, 1, True)], r, 10)
            top = set(r[:20])
            out["actions+agree"][q["id"]] = decompose.rank(seeds, lambda n: [[x for x in requires(db, n) if x in top]], r, 10)
    if db:
        db.close()
    else:
        for a in ("graph", "graph+actions", "actions+req1", "actions+agree"):
            del out[a]
    return out


SB_STORE = tg.ROOT / "skills/skillsbench-v5.rl"


def skillsbench_corpus():
    sb, tasks = skillsbench()
    return {**data()[0], **sb}, tasks


def evaluate_sb(part="dev"):
    """SkillsBench tasks against its 195 skills plus SkillRet's 6,006 as distractors."""
    sk, qs = skillsbench_corpus()
    rk = rankings(sk, qs, qname="skillsbench-queries-p")
    qs = split(qs)[0 if part == "dev" else 1]
    print(f"SkillsBench {part}: {len(qs)} tasks, {sum(len(q['gold']) for q in qs)} gold skills, {len(sk)} skills")
    for arm, got in arms(qs, sk, rk, SB_STORE).items():
        report(arm, [metrics(got[q["id"]], q["gold"]) for q in qs])


def warm(part="test", n=600):
    """Fill the LLM caches (picks, decompositions) for a part without scoring anything."""
    from pathlib import Path
    sk, qs = data()
    rk = rankings(sk, qs)
    qs = random.Random(11).sample(split(qs)[0 if part == "dev" else 1], int(n))
    arms(qs, sk, rk, Path("/nonexistent.rl"), threads=4)
    print(f"warmed {len(qs)} {part} queries (no scores computed)")


def evaluate(part="dev", n=None):
    sk, qs = data()
    rk = rankings(sk, qs)
    qs = split(qs)[0 if part == "dev" else 1]
    if n:
        qs = random.Random(11).sample(qs, int(n))
    print(f"SkillRet {part}: {len(qs)} queries, {len(sk)} skills" + ("" if STORE.exists() else " (no skill graph yet)"))
    for arm, got in arms(qs, sk, rk, STORE).items():
        report(arm, [metrics(got[q["id"]], q["gold"]) for q in qs])


def patient(api, tries=8):
    """tg.api with more retries, for this script's long runs (the shared API drops connections under load)."""
    def call(path, body):
        import time
        for a in range(tries):
            try:
                return api(path, body)
            except Exception:
                if a == tries - 1:
                    raise
                time.sleep(30)
    return call


if __name__ == "__main__":
    tg.api = patient(tg.api)
    sys.argv[2:] = map(tg.locate, sys.argv[2:])  # bare store and catalog names: stores/, catalogs/
    assert frontmatter("---\nname: a\ndescription: >\n  two\n  lines\nlicense: x\n---\nbody") == ({"name": "a", "description": "two lines"}, "body")
    assert metrics(["a", "x", "b"], ["a", "b"]) == ((1 + 1 / 2) / (1 + 1 / math.log2(3)), 1.0, 1.0)
    {"fetch": fetch, "build": build, "combined": combined, "mcp-import": lambda: mcp_import(*sys.argv[2:4]), "combined-eval": evaluate_combined, "warm": lambda: warm(*sys.argv[2:4]), "sb-eval": lambda: evaluate_sb(*sys.argv[2:3]),
     "sb-build": lambda: build(skillsbench_corpus()[0], SB_STORE), "eval": lambda: evaluate(*sys.argv[2:4])}[sys.argv[1]]()
