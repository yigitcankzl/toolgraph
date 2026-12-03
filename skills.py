"""Skills in the graph (PREREG "Skills"): SkillRet (arXiv 2605.05726, Apache-2.0) as the skill benchmark, with the
same pipeline as tools: embedding search, LLM main pick, a skill graph built by an LLM from plain SKILL.md files
(REQUIRES edges, never from the labels), per-action decomposition; dev/test split of the corrected test queries.

  .venv/bin/python skills.py fetch            # data/skills/raw/ (SkillRet test split, ~125 MB, git-ignored)
  .venv/bin/python skills.py build            # LLM -> skill graph, skills/skillret-v5.rl (needs a key; cached)
  .venv/bin/python skills.py eval dev [n]     # NDCG@10, Recall@10, Completeness@10 per arm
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
INSTRUCT = "Instruct: Given a user request to an AI agent, retrieve the agent skills needed to complete it\nQuery: "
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
    one = lambda i: [d["embedding"] for d in tg.api("/embeddings", {"model": tg.EMBEDDER, "input": texts[i:i + 32]})["data"]]
    with ThreadPoolExecutor(8) as pool:
        out = np.array([v for part in pool.map(one, range(0, len(texts), 32)) for v in part], dtype=np.float32)
    np.save(f, out)
    return out


def vectors(sk, qs):
    """Skill text as in the paper's protocol (name | description | SKILL.md, cut at 8000 characters); queries with a
    skill-retrieval instruction, as the paper does for Qwen3-Embedding."""
    ids = list(sk)
    se = np.array(embed([f"{sk[i]['name']} | {sk[i]['description']} | {sk[i]['skill_md'][:8000]}" for i in ids], "skillret-skills"))
    qe = np.array(embed([INSTRUCT + q["query"] for q in qs], "skillret-queries"))
    assert len(qe) == len(qs), "stale query embedding cache"
    return ids, se / np.linalg.norm(se, axis=1, keepdims=True), qe / np.linalg.norm(qe, axis=1, keepdims=True)


def rankings(sk, qs, n=100):
    ids, se, qe = vectors(sk, qs)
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


def build(near=40, prefix="skillret-v5"):
    """One LLM call per skill: its 40 nearest skills (embedding) as candidates. No labels are shown."""
    sk, qs = data()
    ids, se, _ = vectors(sk, qs)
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
        text = tg.api("/chat/completions", {"model": tg.LLM, "temperature": 0, "messages": [{"role": "user", "content": BUILD.format(
            skill=f"name: {nm[i]}\ndescription: {s['description'][:600]}\nSKILL.md (start):\n{s['skill_md'][:2000]}",
            catalog="\n".join(line(ids[x]) for x in nb[j]))}]})["choices"][0]["message"]["content"] or ""
        try:
            got = json.loads(text[text.index("{"):text.rindex("}") + 1]).get("requires", [])
        except Exception:
            got = []
        cands = {nm[ids[x]] for x in nb[j]}
        got = [{"to": by_name[d["skill"]], "kind": d.get("kind"), "required": d.get("required") is not False, "reason": d.get("reason") or ""}
               for d in got if isinstance(d, dict) and d.get("skill") in cands]
        json.dump(got, open(f, "w"))
        return got

    with ThreadPoolExecutor(16) as pool:
        edges = {(ids[j], d["to"]): d for j, ds in enumerate(pool.map(one, range(len(ids)))) for d in ds}
    load(sk, nm, edges, STORE)
    print(f"skill graph: {len(sk)} skills, {len(edges)} REQUIRES edges ({sum(d['required'] for d in edges.values())} required)")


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


def frontmatter(text):
    """(fields, body) of a Markdown file with a YAML-ish front matter (name: / description: lines only)."""
    if not text.startswith("---"):
        return {}, text
    head, _, body = text[3:].partition("\n---")
    meta = {}
    for line in head.splitlines():
        k, _, v = line.partition(":")
        if k.strip() in ("name", "description") and v.strip():
            meta[k.strip()] = v.strip().strip('"').strip("'")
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


def evaluate(part="dev", n=None):
    sk, qs = data()
    rk = rankings(sk, qs)
    qs = split(qs)[0 if part == "dev" else 1]
    if n:
        qs = random.Random(11).sample(qs, int(n))
    print(f"SkillRet {part}: {len(qs)} queries, {len(sk)} skills")
    report("embedding (qwen3-emb-8b)", [metrics(rk[q["id"]], q["gold"]) for q in qs])


if __name__ == "__main__":
    assert metrics(["a", "x", "b"], ["a", "b"]) == ((1 + 1 / 2) / (1 + 1 / math.log2(3)), 1.0, 1.0)
    {"fetch": fetch, "build": build, "eval": lambda: evaluate(*sys.argv[2:4])}[sys.argv[1]]()
