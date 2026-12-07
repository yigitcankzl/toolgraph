"""The context-window line (TOOLGRAPH_CONTEXT_NOTE: on unless off) over stdio, keyless.

One fake stdio server stands in for sqlite, filesystem and git; serve.py runs on a copy of large.rl, which describes 15
servers. Only the 3 this host runs are counted.
  1. The first find_tools answer ends with the line: the running servers' tools and their schemas' tokens (name,
     description, input schema as JSON, chars/4) vs Toolgraph's listed tools and the answer itself; the numbers match a
     direct computation from the store and tools/list.
  2. The second answer has no line; toolgraph://session/context (listed, read) has both answers, cumulatively.
  TOOLGRAPH_CONTEXT_NOTE=off: no line, no resource.
.venv/bin/python tests/test_context_note.py"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]
import json
import os
import shutil
import subprocess
import tempfile

FAKE = r'''
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" in m:
        r = ({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "0"}}
             if m["method"] == "initialize" else {"content": [{"type": "text", "text": "ok"}]})
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''
RUNNING = ("sqlite", "filesystem", "git")


def session(d, steps, note="on"):
    """One serve.py session: [(method, params)] -> [result or error]."""
    p = subprocess.Popen([sys.executable, str(_root / "serve.py"), str(d / "servers.json"), str(d / "g.rl")], text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         env={**os.environ, "OPENAI_API_KEY": "", "TOOLGRAPH_MEMORY": "off", "TOOLGRAPH_ENV": "off",
                              "TOOLGRAPH_CONTEXT_NOTE": note})
    out = []
    for i, (method, params) in enumerate([("initialize", {"protocolVersion": "2025-06-18"})] + steps):
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n")
        p.stdin.flush()
        while (r := json.loads(p.stdout.readline())).get("id") != i:
            pass
        out.append(r.get("result", r.get("error")))
    p.stdin.close()
    p.wait()
    return out[1:]


def find(task):
    return "tools/call", {"name": "find_tools", "arguments": {"task": task}}


def main():
    import relate
    import serve
    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        d = Path(d)
        shutil.copy(_root / "stores/large.rl", d / "g.rl")
        (d / "fake.py").write_text(FAKE)
        json.dump({"mcpServers": {s: {"command": sys.executable, "args": [str(d / "fake.py")]} for s in RUNNING}},
                  open(d / "servers.json", "w"))
        db = relate.connect(str(d / "g.rl"), read_only=True)
        rows = list(db.execute("MATCH (t:Tool) RETURN t.name AS n, t.server AS s, t.description AS d, t.schema AS j", {}))
        db.close()
        assert len({r["s"] for r in rows}) > len(RUNNING)  # the store lists more servers than run here
        # direct computation: what loading the running servers' tools directly would put in the context
        full = {r["n"]: len(json.dumps({"name": r["n"].split(".", 1)[1], "description": r["d"] or "",
                                        "inputSchema": json.loads(r["j"] or "{}")})) // 4 for r in rows if r["s"] in RUNNING}
        listed, first, second, resources, read = session(d, [
            ("tools/list", {}), find("commit my changes"), find("how many items are in the shop database"),
            ("resources/list", {}), ("resources/read", {"uri": "toolgraph://session/context"})])
        meta = [len(json.dumps({"name": t["name"], "description": t.get("description") or "", "inputSchema": t["inputSchema"]})) // 4
                for t in listed["tools"]]
        texts = lambda r: [c["text"] for c in r["content"]]
        names = lambda r: {t["name"] for t in json.loads(next(x for x in texts(r) if x.startswith("[")))}
        one, two = texts(first), texts(second)
        # 1. the first answer: the line, last, once
        assert sum("Toolgraph context:" in x for x in one) == 1 and one[-1].startswith("Toolgraph context:"), one[-1][:300]
        want = serve.context_line(full, len(RUNNING), meta, 1, len(names(first)), sum(map(len, one[:-1])))
        assert one[-1] == want, (one[-1], want)
        assert f"{len(full)} tools on 3 running servers" in want and len(meta) == 2, want  # find_tools and call_tool
        print(f"  {one[-1]}")
        # 2. the second answer has none; the resource, both answers
        assert not any("Toolgraph context:" in x for x in two), two[-1][:300]
        want = serve.context_line(full, len(RUNNING), meta, 2, len(names(first) | names(second)), sum(map(len, one[:-1] + two)))
        assert "toolgraph://session/context" in {r["uri"] for r in resources["resources"]}, resources
        assert read["contents"][0]["text"] == want, (read, want)
        print(f"  {want}")
        # off: no line, no resource
        first, resources, read = session(d, [find("commit my changes"), ("resources/list", {}),
                                             ("resources/read", {"uri": "toolgraph://session/context"})], note="off")
        assert not any("Toolgraph context:" in x for x in texts(first)), texts(first)[-1][:300]
        assert "toolgraph://session/context" not in {r["uri"] for r in resources["resources"]} and "contents" not in read, (resources, read)
    print("context-note: ok")


if __name__ == "__main__":
    main()
