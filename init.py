"""One command from the MCP servers you already use to one `toolgraph` entry.

  toolgraph init [--config PATH] [--store PATH] [--write | --undo]     (in a clone: .venv/bin/python init.py ...)
  .venv/bin/python init.py check                                         # self-check on temp files, keyless

Finds your MCP config (Claude Code .mcp.json and ~/.claude.json, Claude Desktop, Cursor ~/.cursor/mcp.json, VS Code
.vscode/mcp.json, Codex ~/.codex/config.toml; the first with servers, or --config), asks each stdio server for its tools, and builds a store from
the committed graph (large.rl): a tool whose definition matches one there (def_hash, as drift compares) keeps its
edges, no key needed, and so does one that changed only in its arguments' descriptions (contract()). A tool whose
definition changed more: with OPENAI_API_KEY reindex rebuilds it and its edges; without, its edges stay, marked stale.
Other tools: with OPENAI_API_KEY the LLM builds their edges (as reindex does); without, they are added without edges
and found by words. Writes ~/.toolgraph/<name>.rl and servers.<name>.json (or --store PATH).
Dry run by default: prints the config change. --write backs the file up, then replaces the servers it wrapped with one
toolgraph entry (other keys untouched); --undo restores the latest backup.
"""
import argparse
import copy
import datetime
import json
import os
import shlex
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

import relate

import mcp_tools
import toolgraph as tg

BASE = tg.ROOT / "stores/large.rl"  # the committed graph: 126 tools of 15 official MCP servers, with their edges


def candidates():
    """(name, path) of the configs to look at, in order."""
    home, cwd = Path.home(), Path.cwd()
    desktop = home / ("Library/Application Support/Claude" if sys.platform == "darwin" else ".config/Claude")
    return [("claude-code", cwd / ".mcp.json"), ("claude-code-user", home / ".claude.json"),
            ("claude-desktop", desktop / "claude_desktop_config.json"), ("cursor", home / ".cursor/mcp.json"),
            ("vscode", cwd / ".vscode/mcp.json"), ("codex", home / ".codex/config.toml")]


def load(path, raw):
    return tomllib.loads(raw) if path.suffix == ".toml" else json.loads(raw)


def toml_text(raw, remove, entry):
    """Codex's config.toml as text: the wrapped servers' [mcp_servers.<name>] tables (and subtables, such as .env)
    dropped, toolgraph's appended; comments and every other line kept. The caller checks that it parses as intended."""
    out, drop = [], False
    for line in raw.splitlines(keepends=True):
        if line.lstrip().startswith("["):
            head = line.strip().strip("[]").strip()
            drop = any(head in (f"mcp_servers.{n}", f'mcp_servers."{n}"') or head.startswith((f"mcp_servers.{n}.", f'mcp_servers."{n}".'))
                       for n in remove)
        if not drop:
            out.append(line)
    return "".join(out).rstrip("\n") + f"\n\n[mcp_servers.toolgraph]\ncommand = {json.dumps(entry['command'])}\nargs = {json.dumps(entry['args'])}\n"


def blocks(data):
    """[(key path, {server: spec})] of every server block: this project's in ~/.claude.json first, then mcpServers,
    servers (VS Code), then other projects' (listed, not used)."""
    here = str(Path.cwd())
    projects = [(("projects", p, "mcpServers"), v.get("mcpServers")) for p, v in (data.get("projects") or {}).items() if isinstance(v, dict)]
    out = [b for b in projects if b[0][1] == here] + [(("mcpServers",), data.get("mcpServers")), (("servers",), data.get("servers")),
                                                     (("mcp_servers",), data.get("mcp_servers"))]
    return [(k, v) for k, v in out + [b for b in projects if b[0][1] != here] if isinstance(v, dict) and v]


def usable(path, keypath):
    return keypath[0] != "projects" or keypath[1] == str(Path.cwd()) or path.name != ".claude.json"


def get(data, keypath):
    for k in keypath:
        data = data[k]
    return data


def server_command():
    """How the host starts serve.py: this Python; under uvx (an env in uv's cache, which uv may clean) uvx again,
    pinned to the same source (PEP 610 direct_url.json)."""
    if not any(p.startswith("archive-v") for p in Path(sys.prefix).parts):
        return sys.executable, [str(tg.ROOT / "serve.py")]
    import importlib.metadata
    import urllib.parse
    u = json.loads(importlib.metadata.distribution("toolgraph").read_text("direct_url.json") or "{}")
    src = (f"git+{u['url']}@{u['vcs_info']['commit_id']}" if "vcs_info" in u
           else urllib.parse.urlparse(u["url"]).path if "url" in u else "toolgraph")
    return shutil.which("uvx") or "uvx", ["--from", src, "toolgraph", "serve"]


def write_atomic(path, text, mode):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def backups(path):
    return sorted(path.parent.glob(f"{path.name}.toolgraph-*.bak"))


def contract(description, schema):
    """A tool definition without its argument docs: the description, argument names, types and the required list,
    with every schema node's description and title left out (the keys of properties are argument names, kept). Two
    definitions with one contract differ only in the docs of their arguments."""
    def strip(x, names=False):
        if isinstance(x, dict):
            return {k: strip(v, k == "properties" and not names) for k, v in x.items() if names or k not in ("description", "title")}
        return [strip(v) for v in x] if isinstance(x, list) else x
    return json.dumps([description, strip(schema or {})], sort_keys=True)


def build(got, specs, store, servers_file):
    """Store from a copy of large.rl: user servers whose tools match a graph server by def_hash (else by tool name) take
    its name (so the tools keep their edges), every other graph tool is deleted, the rest are built (key) or added
    without edges. Keyless, a tool whose definition changed upstream since the graph was built keeps its edges, marked
    stale as toolgraph.py drift marks them (a key rebuilds it instead)."""
    shutil.copyfile(BASE, store)
    db = relate.connect(str(store))
    had = {r["n"]: (r["h"], r["s"], contract(r["d"], json.loads(r["j"] or "{}"))) for r in db.execute(
        "MATCH (t:Tool) RETURN t.name AS n, t.def_hash AS h, t.server AS s, t.description AS d, t.schema AS j", {})}
    same = lambda s, t: had.get(f"{s}.{t['name']}", ("",))[0] == tg.def_hash({**t, "name": f"{s}.{t['name']}"})
    rename = {}
    for u in specs:
        score = {s: (sum(same(s, t) for t in got if t["server"] == u), sum(f"{s}.{t['name']}" in had for t in got if t["server"] == u))
                 for s in sorted({s for _, s, _ in had.values()})}
        best = max(score, key=score.get)
        rename[u] = best if any(score[best]) and best not in rename.values() and (best == u or best not in specs) else u
    bare = [{**t, "server": rename[t["server"]]} for t in got]
    ts = [{**t, "name": f"{t['server']}.{t['name']}"} for t in bare]
    reused = [t["name"] for t in ts if had.get(t["name"], ("",))[0] == tg.def_hash(t)]
    changed = [t for t in ts if t["name"] in had and t["name"] not in reused]
    # changed upstream only in their arguments' docs (mcp-server-git added a description to every argument): the
    # edges still hold, the definition is updated
    docs = [t for t in changed if had[t["name"]][2] == contract(t["description"], t.get("input_schema"))]
    changed = [t for t in changed if t not in docs]
    rest = [t for t in ts if t["name"] not in reused and t not in changed + docs]
    key = bool(os.environ.get("OPENAI_API_KEY"))
    db.execute("UNWIND $n AS n MATCH (t:Tool {name: n}) DETACH DELETE t", {"n": [n for n in had if n not in reused + [t["name"] for t in changed + docs]]})
    stale = 0
    if changed:  # the edges built on the old definition stay, marked stale; keyless, the live definition replaces the old one
        names = [t["name"] for t in changed]
        stale = next(iter(db.execute(tg.TOUCHING + "RETURN count(d) AS c", {"n": names})))["c"]
        db.execute(tg.TOUCHING + "SET d.stale = true, d.stale_since = $s", {"n": names, "s": datetime.date.today().isoformat()})
    update = docs + (changed if not key else [])  # with a key reindex sees a changed tool's old def_hash, rebuilds it and its edges
    if update:
        db.execute("UNWIND $t AS t MATCH (n:Tool {name: t.name}) SET n.description = t.d, n.parameters = t.p, n.schema = t.schema, "
                   "n.def_hash = t.h", {"t": [{"name": t["name"], "d": t["description"], "p": json.dumps(t["parameters"]),
                                               "schema": json.dumps(t.get("input_schema") or {}), "h": tg.def_hash(t)} for t in update]})
    edges = next(iter(db.execute("MATCH (:Tool)-[d:DEPENDS_ON]->(:Tool) RETURN count(d) AS c", {})))["c"]
    keyed = bool((rest or changed) and key)
    if rest and not keyed:  # found by words (name, description) in the full-text index; no vector, no edges
        db.execute("UNWIND $t AS t CREATE (:Tool {name: t.name, description: t.d, parameters: t.p, server: t.server, "
                   "schema: t.schema, def_hash: t.h})", {"t": [
                       {"name": t["name"], "d": t["description"], "p": json.dumps(t["parameters"]), "server": t["server"],
                        "schema": json.dumps(t.get("input_schema") or {}), "h": tg.def_hash(t)} for t in rest]})
        db.execute(tg.WORDS, {})
    db.close()
    if keyed:  # reindex: the changed and new tools' vectors, requests and edges (a changed tool's own edges replaced,
        # fresh; edges into it from unchanged tools stay stale: those tools were not asked again)
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            json.dump(bare, f)
            f.flush()
            tg.reindex(f.name, str(store))
        db = relate.connect(str(store), read_only=True)
        stale = next(iter(db.execute("MATCH (:Tool)-[d:DEPENDS_ON]->(:Tool) WHERE d.stale RETURN count(d) AS c", {})))["c"]
        db.close()
    fd = os.open(servers_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # it holds your config's env values
    with os.fdopen(fd, "w") as f:
        json.dump({"mcpServers": {rename[u]: specs[u] for u in specs}}, f, indent=1)
    return {"reused": len(reused), "docs": len(docs), "changed": len(changed), "stale": stale, "edges": edges, "built": len(rest + changed) * keyed, "no_edges": [t["name"] for t in rest] * (not keyed),
            "renamed": {u: s for u, s in rename.items() if u != s}}


def undo(path):
    if not backups(path):
        sys.exit(f"{path}: no toolgraph backup to restore")
    bak = backups(path)[-1]
    old, cur = load(path, bak.read_text()), load(path, path.read_text())
    keypath = next((k for k, v in blocks(cur) if "toolgraph" in v), None)
    if not keypath:
        sys.exit(f"{path}: no toolgraph entry; the backup before --write is {bak}")
    get(cur, keypath[:-1])[keypath[-1]] = get(old, keypath)
    if cur == old:
        write_atomic(path, bak.read_text(), path.stat().st_mode)
        print(f"{path}: restored {bak.name} (kept: the backup, and the store in ~/.toolgraph/ or --store)")
    elif path.suffix == ".toml":
        sys.exit(f"{path}: changed since --write; the backup before it is {bak} (copy its [mcp_servers] tables back by hand)")
    else:  # the host changed other keys since --write: keep those, put back the servers only
        write_atomic(path, json.dumps(cur, indent=2) + "\n", path.stat().st_mode)
        print(f"{path}: changed since --write; restored its {'.'.join(keypath)} from {bak.name}, other keys as they are now")


def main(argv):
    ap = argparse.ArgumentParser(prog="toolgraph init", description=__doc__.split("\n\n")[0])
    ap.add_argument("--config", type=Path, help="the MCP config file to use (default: the first found)")
    ap.add_argument("--store", type=Path, help="where to write the store (default: ~/.toolgraph/<config name>.rl)")
    ap.add_argument("--write", action="store_true", help="back the config up, then replace its servers with toolgraph")
    ap.add_argument("--undo", action="store_true", help="restore the latest backup of the config")
    a = ap.parse_args(argv)
    found = [(a.config.stem, a.config)] if a.config else [(n, p) for n, p in candidates() if p.is_file()]
    if a.undo:
        path = next((p for _, p in found if backups(p)), None)
        return undo(path) if path else sys.exit("no config with a toolgraph backup found")
    print("MCP configs found:" + ("" if found else " none (pass --config PATH)"))
    use = None
    for name, path in found:
        try:
            data = load(path, raw := path.read_text())
        except (OSError, ValueError) as e:
            print(f"  {path}: not read ({e.__class__.__name__})")
            continue
        bs = blocks(data)  # server names and env key names only: values may hold secrets
        print(f"  {path}" + "".join(f"\n    {'.'.join(k)}: " + ", ".join(
            n + (f" (env: {', '.join(s['env'])})" if isinstance(s, dict) and s.get("env") else "") for n, s in v.items())
            for k, v in bs) + ("" if bs else ": no servers"))
        use = use or next(((name, path, raw, data, k, v) for k, v in bs if usable(path, k)), None)
    if not use:
        sys.exit("No MCP servers to wrap.")
    name, path, raw, data, keypath, servers = use
    specs = {n: s for n, s in servers.items() if n != "toolgraph" and isinstance(s, dict) and s.get("command")}
    print(f"\nUsing {path} ({'.'.join(keypath)}). Asking {len(specs)} stdio servers for their tools:")
    for n in servers:
        if n != "toolgraph" and n not in specs:
            print(f"{n}: not a stdio server (no command), left in the config as it is", file=sys.stderr)
    sys.stdout.flush()  # the per-server lines go to stderr
    got, ok = mcp_tools.fetch(specs)
    if not ok:
        sys.exit("No server answered: nothing to wrap" + (" (toolgraph is already set up; --undo restores the backup)" if "toolgraph" in servers else ""))
    store = (a.store or Path.home() / ".toolgraph" / f"{name.lstrip('.')}.rl").expanduser().resolve()
    store.parent.mkdir(parents=True, exist_ok=True)
    servers_file = store.with_name(f"servers.{store.stem}.json")
    c = build(got, {n: specs[n] for n in ok}, store, servers_file)
    print(f"\nStore {store}:\n  {c['reused'] + c['docs'] + c['changed']} tools reused from the committed graph, with its {c['edges']} edges between them"
          + (f"\n  of them {c['docs']} changed upstream only in their arguments' descriptions: definitions updated, edges kept"
             f" (no argument, type, required argument or tool description changed)" if c["docs"] else "")
          + (f"\n  {c['changed']} changed upstream since the graph was built: rebuilt by the LLM, their own edges"
             f" replaced; {c['stale']} edges into them from unchanged tools stay marked stale" if c["changed"] and c["built"] else
             f"\n  {c['changed']} changed upstream since the graph was built: their {c['stale']} edges are kept, marked stale"
             f" (shown as stale; with OPENAI_API_KEY, init rebuilds them)" if c["changed"] else "")
          + "".join(f" ({u} matched as {s})" for u, s in c["renamed"].items())
          + f"\n  {c['built']} tools built by the LLM (OPENAI_API_KEY: changed and new tools)\n  {len(c['no_edges'])} tools without edges"
          + (f" (no key: found by words, not ordered; set OPENAI_API_KEY and run init again to build them): "
             f"{', '.join(c['no_edges'])}" if c["no_edges"] else "")
          + f"\nServers file {servers_file} (mode 600: it holds the env values of your config)")
    command, args = server_command()
    entry = {**({"type": "stdio"} if keypath == ("servers",) else {}), "command": command, "args": [*args, str(servers_file), str(store)]}
    new = copy.deepcopy(data)
    block = get(new, keypath)
    for n in ok:
        del block[n]
    block["toolgraph"] = entry
    print(f"\nConfig change{'' if a.write else ' (dry run: the config is not changed; the store above is written)'}: {path}, {'.'.join(keypath)}:\n"
          f"  remove {', '.join(ok)}\n  keep {', '.join(n for n in block if n != 'toolgraph') or 'nothing else'}\n"
          f"  add \"toolgraph\": {json.dumps(entry)}\n"
          f"Claude Code instead: claude mcp add toolgraph -- {shlex.join([command, *entry['args']])}\n"
          f"Codex instead: codex mcp add toolgraph -- {shlex.join([command, *entry['args']])}")
    text = json.dumps(new, indent=2) + "\n"
    if path.suffix == ".toml":
        text = toml_text(raw, ok, entry)
        if tomllib.loads(text) != new:
            sys.exit(f"{path}: its servers are not written as [mcp_servers.<name>] tables; not written. Use the codex mcp add line above.")
    if not a.write:
        print("Run again with --write to apply it (a backup is made first; --undo restores it).")
        return c
    if path.read_text() != raw:
        sys.exit(f"{path} changed while init ran: not written. Run init again.")
    bak = path.with_name(f"{path.name}.toolgraph-{datetime.datetime.now():%Y%m%d-%H%M%S-%f}.bak")
    shutil.copy2(path, bak)
    write_atomic(path, text, path.stat().st_mode)
    print(f"Written. Backup: {bak}. Restart your MCP host; toolgraph init --undo puts the servers back.")
    return c


def cli():
    """The `toolgraph` console script: init, serve <servers.json> <store.rl>, data add <file-or-dir>, or a toolgraph.py command (plan, index, drift...)."""
    import runpy
    cmd, rest = (sys.argv[1:2] or ["-h"])[0], sys.argv[2:]
    if cmd == "init":
        main(rest)
    elif cmd == "serve":
        sys.argv = [str(tg.ROOT / "serve.py"), *rest]
        runpy.run_module("serve", run_name="__main__")
    elif cmd == "memory":  # toolgraph memory review|accept|accept-skill|accept-fact <store.rl> ...: what the runs taught
        sys.argv = [str(tg.ROOT / "memory.py"), *rest]
        runpy.run_module("memory", run_name="__main__")
    elif cmd == "data":  # toolgraph data add <file-or-dir>: files into a data graph, no MCP server needed
        import datagraph
        datagraph.cli(rest)
    elif cmd in ("plan", "index", "drift", "reindex", "impact", "find"):
        sys.argv = [str(tg.ROOT / "toolgraph.py"), cmd, *rest]
        runpy.run_module("toolgraph", run_name="__main__")
    else:
        sys.exit("usage: toolgraph init [--config PATH] [--store PATH] [--write | --undo]\n"
                 "       toolgraph serve <servers.json> <store.rl>\n"
                 "       toolgraph data add <file-or-dir> ... [--store PATH]\n"
                 "       toolgraph memory review <store.rl> | accept-fact <store.rl> <tool> [instead] | accept-skill <store.rl> <name>\n" + tg.__doc__.replace(".venv/bin/python toolgraph.py", "toolgraph"))


def check():
    """Keyless, on temp files only: detection order, a Claude Desktop and a VS Code config through dry run, write, undo."""
    import contextlib
    import io
    os.environ["OPENAI_API_KEY"] = ""
    d = Path(tempfile.mkdtemp(prefix="tg-init-check-"))
    home, cwd0 = os.environ.get("HOME"), os.getcwd()
    db = relate.connect(str(BASE), read_only=True)
    tools = [{"name": r["n"].split(".", 1)[1], "description": r["d"], "inputSchema": json.loads(r["s"])} for r in db.execute(
        "MATCH (t:Tool) WHERE t.name IN ['git.git_status', 'git.git_add', 'git.git_commit'] RETURN t.name AS n, t.description AS d, "
        "t.schema AS s ORDER BY n", {})]
    db.close()
    tools[0]["description"] += " Changed upstream."  # git_add: the same tool, its definition changed since the graph was built
    tools[1]["inputSchema"]["properties"]["message"]["description"] = "The commit message"  # git_commit: only an argument's docs
    assert contract("d", tools[1]["inputSchema"]) == contract("d", {**tools[1]["inputSchema"], "title": "x"}) != contract("d", {"properties": {"description": {}}})
    (d / "tools.json").write_text(json.dumps(tools + [{"name": "frobnicate_widget", "description": "Frobnicate a widget.", "inputSchema": {}}]))
    (d / "fake.py").write_text(  # a stdio MCP server that lists tools.json and answers every call with "ok"
        "import json, sys\nfor line in sys.stdin:\n    m = json.loads(line)\n    if 'id' in m:\n"
        "        r = {'tools': json.load(open(sys.argv[1]))} if m['method'] == 'tools/list' else {'content': [{'type': 'text', 'text': 'ok'}]}\n"
        "        print(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': r}), flush=True)\n")
    fake = {"command": sys.executable, "args": [str(d / "fake.py"), str(d / "tools.json")], "env": {"TOKEN": "s3cret-value"}}
    desktop = d / ".config/Claude/claude_desktop_config.json"
    vscode = d / "proj/.vscode/mcp.json"
    desktop.parent.mkdir(parents=True)
    vscode.parent.mkdir(parents=True)
    desktop.write_text(json.dumps({"globalShortcut": "Ctrl+Space", "mcpServers": {
        "my-git": fake, "broken": {"command": "false"}, "remote": {"url": "https://example.com/mcp"}}}, indent=2))
    vscode.write_text(json.dumps({"inputs": [], "servers": {"git": {"type": "stdio", **fake}}}, indent=4))
    codex = d / ".codex/config.toml"
    codex.parent.mkdir(parents=True)
    codex.write_text(f'model = "gpt-5"  # kept\n\n[mcp_servers.git]\ncommand = {json.dumps(fake["command"])}\nargs = {json.dumps(fake["args"])}\n\n'
                     '[mcp_servers.git.env]\nTOKEN = "s3cret-value"\n\n[mcp_servers.docs]\nurl = "https://example.com/mcp"\n\n[tui]\ntheme = "dark"\n')
    out = io.StringIO()
    try:
        os.environ["HOME"] = str(d)
        os.chdir(d / "proj")
        assert [p for _, p in candidates() if p.is_file()] == [desktop, vscode, codex]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            orig = desktop.read_bytes()
            c = main(["--config", str(desktop), "--store", str(d / "s.rl")])  # dry run
            assert desktop.read_bytes() == orig and not backups(desktop)
            assert c["reused"] == 1 and c["docs"] == 1 and c["changed"] == 1 and c["stale"] > 0 and c["edges"] > 0 and c["built"] == 0 and c["no_edges"] == ["git.frobnicate_widget"], c
            assert c["renamed"] == {"my-git": "git"}, c
            db = relate.connect(str(d / "s.rl"), read_only=True)
            assert sorted(r["n"] for r in db.execute("MATCH (t:Tool) RETURN t.name AS n", {})) == [
                "git.frobnicate_widget", "git.git_add", "git.git_commit", "git.git_status"]
            assert "git.frobnicate_widget" in tg.search(db, "frobnicate a widget")  # keyless: full-text
            assert next(iter(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE 'git.git_add' IN [a.name, b.name] "
                                        "RETURN count(d) AS n, count(d.stale) AS s", {}))) == {"n": c["stale"], "s": c["stale"]}
            assert next(iter(db.execute("MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) WHERE 'git.git_commit' IN [a.name, b.name] AND NOT "
                                        "'git.git_add' IN [a.name, b.name] RETURN count(d) AS n, count(d.stale) AS s", {}))) == {"n": 1, "s": 0}  # docs only: kept
            assert next(iter(db.execute("MATCH (t:Tool {name: 'git.git_commit'}) RETURN t.def_hash AS h", {})))["h"] == tg.def_hash(
                {"name": "git.git_commit", "description": tools[1]["description"], "input_schema": tools[1]["inputSchema"]})
            db.close()
            assert json.load(open(d / "servers.s.json")) == {"mcpServers": {"git": fake}}
            assert oct((d / "servers.s.json").stat().st_mode & 0o777) == "0o600"
            main(["--config", str(desktop), "--store", str(d / "s.rl"), "--write"])
            new = json.loads(desktop.read_text())
            assert new["globalShortcut"] == "Ctrl+Space" and list(new["mcpServers"]) == ["broken", "remote", "toolgraph"], new
            assert new["mcpServers"]["toolgraph"]["args"] == [str(tg.ROOT / "serve.py"), str(d / "servers.s.json"), str(d / "s.rl")]
            assert [b.read_bytes() for b in backups(desktop)] == [orig]
            main(["--config", str(desktop), "--undo"])
            assert desktop.read_bytes() == orig
            main(["--config", str(desktop), "--store", str(d / "s.rl"), "--write"])  # the host edits another key, then undo
            desktop.write_text(desktop.read_text().replace("Ctrl+Space", "Alt+Space"))
            main(["--config", str(desktop), "--undo"])
            assert json.loads(desktop.read_text()) == {**json.loads(orig), "globalShortcut": "Alt+Space"}
            real = mcp_tools.fetch  # the file changes while the servers answer: nothing written
            mcp_tools.fetch = lambda specs: (desktop.write_text(desktop.read_text() + " "), real(specs))[1]
            try:
                main(["--config", str(desktop), "--store", str(d / "s.rl"), "--write"])
                raise AssertionError("wrote a changed file")
            except SystemExit as e:
                assert "changed while init ran" in str(e)
            finally:
                mcp_tools.fetch = real
            assert len(backups(desktop)) == 2 and "toolgraph" not in json.loads(desktop.read_text())["mcpServers"]
            orig = vscode.read_bytes()
            main(["--config", str(vscode), "--store", str(d / "v.rl"), "--write"])
            got = json.loads(vscode.read_text())
            assert got["inputs"] == [] and list(got["servers"]) == ["toolgraph"] and got["servers"]["toolgraph"]["type"] == "stdio"
            main(["--config", str(vscode), "--undo"])
            assert vscode.read_bytes() == orig
            orig = codex.read_bytes()
            main(["--config", str(codex), "--store", str(d / "c.rl"), "--write"])
            got = tomllib.loads(codex.read_text())
            assert got["model"] == "gpt-5" and got["tui"] == {"theme": "dark"} and list(got["mcp_servers"]) == ["docs", "toolgraph"], got
            assert "# kept" in codex.read_text() and got["mcp_servers"]["toolgraph"]["args"][-1] == str(d / "c.rl")
            main(["--config", str(codex), "--undo"])
            assert codex.read_bytes() == orig
    except BaseException:
        print(out.getvalue(), file=sys.stderr)
        raise
    finally:
        os.environ["HOME"] = home
        os.chdir(cwd0)
    assert "s3cret-value" not in out.getvalue(), "an env value was printed"
    assert "TOKEN" in out.getvalue()  # its name is
    shutil.rmtree(d)
    print("init: ok")


if __name__ == "__main__":
    check() if sys.argv[1:] == ["check"] else main(sys.argv[1:])
