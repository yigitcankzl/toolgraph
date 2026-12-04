"""catalog.1k.json: the 126 tools of catalog.large.json plus whole third-party MCP servers, about 1,000 tools in all.

Sources (pinned; downloads are data only, parsed here, nothing in them is run):
  automatelab/mcp-servers-tool-catalog (CC-BY-4.0), Hugging Face rev bd2ded9d155a38bf104a0b49949df68af32900af
  LiveMCPTool from LiveMCPBench (Apache-2.0), GitHub commit 36a51a1065dda49c1e503b87edf33a1e0b331a74

  .venv/bin/pip install pyarrow
  .venv/bin/python -I build_catalog_1k.py [source dir]   # default data/sources-1k/ (gitignored; downloaded if missing)

Deterministic: the same downloads give the same catalog (sha256 checked). Writes catalog.1k.json and prints the
counts that data/catalog-1k-sources.md reports.
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import collections
import hashlib
import json
import random
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AL_REV = "bd2ded9d155a38bf104a0b49949df68af32900af"
LM_REV = "36a51a1065dda49c1e503b87edf33a1e0b331a74"
FILES = {  # name: (url, sha256)
    "tools.parquet": (f"https://huggingface.co/datasets/automatelab/mcp-servers-tool-catalog/resolve/{AL_REV}/data/tools.parquet",
                      "218c31077110ea4ae26d766f783a56808fd7e14eba96d49cce8b31dc730fb83c"),
    "servers.parquet": (f"https://huggingface.co/datasets/automatelab/mcp-servers-tool-catalog/resolve/{AL_REV}/data/servers.parquet",
                        "2b721acdfafb41ba051f9635473e52a906bbad44c02568a985bb6202eb85400a"),
    "livemcptool.json": (f"https://raw.githubusercontent.com/icip-cas/LiveMCPBench/{LM_REV}/tools/LiveMCPTool/tools.json",
                         "55068b6009d4933a41fe227d982d404328b9837dc405645578a88f62a128809c"),
}
SEED = 20261204
TARGET = 1000  # servers are added whole, in seeded order, until the catalog has at least this many tools
MIN_TOOLS, MAX_TOOLS = 2, 30
FN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")  # the API's function name, server.tool written server__tool
# the 15 official servers already in catalog.large.json, by package (npm scope or PyPI name)
OFFICIAL_PKGS = {"mcp-server-git", "mcp-server-time", "mcp-server-fetch", "mcp-server-sqlite"}


def fetch(src):
    src.mkdir(parents=True, exist_ok=True)
    for name, (url, sha) in FILES.items():
        f = src / name
        if not f.exists():
            print(f"downloading {url}", file=sys.stderr)
            f.write_bytes(urllib.request.urlopen(url, timeout=120).read())
        got = hashlib.sha256(f.read_bytes()).hexdigest()
        assert got == sha, f"{f}: sha256 {got}, expected {sha} (not the pinned revision)"


def slugify(s):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")


def valid_schema(s):
    """A JSON object schema whose properties are objects (what an OpenAI-style function definition takes)."""
    if not isinstance(s, dict) or s.get("type", "object") != "object":
        return False
    props = s.get("properties", {})
    return isinstance(props, dict) and all(isinstance(v, dict) for v in props.values()) and \
        isinstance(s.get("required", []), list)


def official(pkg):
    base = re.sub(r"(?<=.)@[^/]*$", "", pkg)  # drop a version suffix: name@1.2.3
    return base.startswith("@modelcontextprotocol/") or base in OFFICIAL_PKGS


def automatelab(src):
    import pyarrow.parquet as pq
    rows = pq.read_table(src / "tools.parquet").to_pylist()
    by = collections.defaultdict(list)
    for r in rows:
        by[r["package"]].append(r)
    out = []
    for pkg in sorted(by):
        tools, ok = [], True
        for r in by[pkg]:
            try:
                schema = json.loads(r["input_schema"]) if r["input_schema"] else {"type": "object", "properties": {}}
            except Exception:
                schema = None
            ok &= r["schema_validation_status"] == "valid"
            tools.append({"name": r["tool_name"], "description": (r["tool_description"] or "").strip(), "input_schema": schema})
        out.append({"source": "automatelab", "package": pkg, "server_name": by[pkg][0]["server_name"], "tools": tools,
                    "recorded_invalid": not ok,
                    "cite": f"automatelab/mcp-servers-tool-catalog@{AL_REV[:7]} (CC-BY-4.0), package {pkg}"})
    return out


def livemcptool(src):
    out = []
    for entry in json.load(open(src / "livemcptool.json")):
        cfg = entry.get("config", {}).get("mcpServers", {})
        for key, srv in sorted(entry.get("tools", {}).items()):
            args = (cfg.get(key) or {}).get("args", [])
            pkgs = [a for a in args if isinstance(a, str) and not a.startswith("-")]
            tools = [{"name": t.get("name", ""), "description": (t.get("description") or "").strip(),
                      "input_schema": t.get("inputSchema") if t.get("inputSchema") is not None else {"type": "object", "properties": {}}}
                     for t in srv.get("tools", [])]
            out.append({"source": "livemcptool", "package": " ".join(pkgs), "pkgs": pkgs, "server_name": key, "tools": tools,
                        "recorded_invalid": False,
                        "cite": f"LiveMCPTool (LiveMCPBench@{LM_REV[:7]}, Apache-2.0), server {entry.get('name')!r} ({entry.get('web', '')})"})
    return out


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data/sources-1k"
    fetch(src)
    base = json.load(open(ROOT / "catalogs/catalog.large.json"))
    assert len(base) == 126
    base_sets = {}
    for t in base:
        base_sets.setdefault(t["server"], set()).add(t["name"])
    base_slugs = set(base_sets)
    drops = collections.Counter()

    cands = automatelab(src) + livemcptool(src)  # automatelab first: on a duplicate across sources, it is kept
    n_al = sum(c["source"] == "automatelab" for c in cands)
    print(f"sources: automatelab {n_al} servers / {sum(len(c['tools']) for c in cands if c['source'] == 'automatelab')} tools, "
          f"LiveMCPTool {len(cands) - n_al} servers / {sum(len(c['tools']) for c in cands if c['source'] == 'livemcptool')} tools")
    name_count = collections.Counter(slugify(c["server_name"]) for c in cands if c["source"] == "automatelab")
    kept = []
    for c in cands:
        pkgs = c.get("pkgs") or [c["package"]]
        if any(official(p) for p in pkgs):
            drops["official package (@modelcontextprotocol/*, mcp-server-git/time/fetch/sqlite)"] += 1
            continue
        tools = c["tools"]
        names = [t["name"] for t in tools]
        if c["recorded_invalid"] or not all(valid_schema(t["input_schema"]) for t in tools):
            drops["a tool with an invalid input schema"] += 1
            continue
        if not all(t["description"] for t in tools):
            drops["a tool with an empty description"] += 1
            continue
        if len(set(names)) < len(names) or not all(re.fullmatch(r"[a-zA-Z0-9_-]+", n) for n in names):
            drops["repeated or unusable tool names"] += 1
            continue
        if not MIN_TOOLS <= len(tools) <= MAX_TOOLS:
            drops[f"fewer than {MIN_TOOLS} or more than {MAX_TOOLS} tools"] += 1
            continue
        generic = c["source"] == "automatelab" and name_count[slugify(c["server_name"])] > 1
        slug = slugify(c["package"].lstrip("@") if generic else c["server_name"])
        longest = max(map(len, names))
        room = 64 - 2 - longest
        if room < 6:
            drops["a tool name too long for any server prefix"] += 1
            continue
        if len(slug) > room:  # shorten deterministically: cut, then 4 hex of the package so cuts stay distinct
            slug = slug[:room - 5].rstrip("-") + "-" + hashlib.sha1(c["package"].encode()).hexdigest()[:4]
        if slug in base_slugs or any(set(names) == s for s in base_sets.values()):
            drops["duplicates an official server (same server name or same tool names)"] += 1
            continue
        clash = next((k for k in kept if k["slug"] == slug or set(k["names"]) == set(names)), None)
        if clash:
            drops["duplicates a kept server (same server name or same tool names: a fork or the other source)"] += 1
            continue
        kept.append({**c, "slug": slug, "names": names})
    for k, v in drops.items():
        print(f"dropped {v:4} servers: {k}")
    print(f"eligible: {len(kept)} servers, {sum(len(k['tools']) for k in kept)} tools")

    order = sorted(kept, key=lambda k: k["slug"])
    random.Random(SEED).shuffle(order)
    picked, total = [], len(base)
    for k in order:
        if total >= TARGET:
            break
        picked.append(k)
        total += len(k["tools"])
    out = list(base)
    for k in picked:
        for t in k["tools"]:
            s = t["input_schema"]
            out.append({"server": k["slug"], "name": t["name"], "description": t["description"],
                        "parameters": [{"name": p, "type": v.get("type"), "description": v.get("description", "")}
                                       for p, v in s.get("properties", {}).items()],
                        "input_schema": s, "source": k["cite"]})
    full = [f"{t['server']}.{t['name']}" for t in out]
    assert len(set(full)) == len(full), "names not unique"
    assert all(FN.match(n.replace(".", "__")) for n in full), [n for n in full if not FN.match(n.replace(".", "__"))]
    json.dump(out, open(ROOT / "catalogs/catalog.1k.json", "w"), indent=1, ensure_ascii=False)
    by_src = collections.Counter(k["source"] for k in picked)
    print(f"picked {len(picked)} servers ({dict(by_src)}), {total - len(base)} tools; catalog.1k.json: {len(out)} tools, "
          f"{len({t['server'] for t in out})} servers")
    print("tools per added server: " + ", ".join(f"{k['slug']} {len(k['tools'])}" for k in picked))

    try:  # what the all arm sends: demo_agent.fn's function definitions, as one JSON list
        import tiktoken
        enc = tiktoken.get_encoding("o200k_base")
        fns = [{"type": "function", "function": {"name": f"{t['server']}__{t['name']}", "description": t["description"][:1000],
                                                 "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}}
               for t in out]
        n = len(enc.encode(json.dumps(fns)))
        n126 = len(enc.encode(json.dumps(fns[:126])))
        print(f"tool definitions as the all arm sends them (tiktoken o200k_base, JSON): {n} tokens for {len(out)} tools; "
              f"{n126} for the first 126")
    except ImportError:
        print("tiktoken not installed: token size not measured")


if __name__ == "__main__":
    main()
