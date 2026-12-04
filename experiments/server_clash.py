"""Keyless weak flag + server clash (PREREG "Keyless weak flag: a request word that names another server's objects").
Flag the main tool also when a request word is in another server's tool names and not in its own server's.

  .venv/bin/python experiments/server_clash.py dev     # test only after the rule passes on dev
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import os

import relate

import serve
import toolgraph as tg

os.environ.pop("OPENAI_API_KEY", None)  # after the imports (toolgraph reads .env): keyless, as on the page


def clash(task, main, names):
    """names: server -> words of its tools' short names."""
    own = names[main.split(".")[0]]
    other = {w for s, n in names.items() if s != main.split(".")[0] for w in n}
    return bool((other - own) & tg.words(task))


def main(part):
    half = slice(0, None, 2) if part == "dev" else slice(1, None, 2)
    db = relate.connect(str(tg.ROOT / "stores/demo.rl"), read_only=True)
    names = {}
    for r in db.execute("MATCH (t:Tool) RETURN t.name AS n"):
        names.setdefault(r["n"].split(".")[0], set()).update(tg.words(r["n"].split(".", 1)[1]))

    def flags(task):
        m = next((t for t in serve.find_tools(db, task) if t.get("role") == "main"), None)
        if not m:
            return None, True, True
        return m["name"], bool(m.get("weak_match")), bool(m.get("weak_match")) or clash(task, m["name"], names)

    near = json.load(open(tg.ROOT / "data/near-off-requests.demo.json"))[half]
    nf = [flags(q["request"]) for q in near]
    print(f"{part} near-off ({len(near)}): flagged old {sum(f[1] for f in nf)}, old or clash {sum(f[2] for f in nf)}")
    for q, (m, o, n) in zip(near, nf):
        print(f"  {'+' if n and not o else ' '} {q['request'][:60]:60} -> {m}")
    kl = json.load(open(tg.ROOT / "data/keyless-requests.demo.json"))[half]
    kf = [(q, *flags(q["request"])) for q in kl]
    right = [k for k in kf if k[1] in k[0]["main"]]
    wrong = [k for k in kf if k[1] not in k[0]["main"]]
    print(f"{part} keyless ({len(kl)}): right {len(right)}, flagged old {sum(k[2] for k in right)}, old or clash "
          f"{sum(k[3] for k in right)}; wrong {len(wrong)}, flagged old {sum(k[2] for k in wrong)}, old or clash "
          f"{sum(k[3] for k in wrong)}")
    for q, m, o, n in kf:
        if n and not o:
            print(f"  + {'right' if m in q['main'] else 'wrong'} {q['request'][:60]:60} -> {m}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dev")
