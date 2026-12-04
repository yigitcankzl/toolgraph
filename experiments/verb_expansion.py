"""Keyless query expansion with a verb table (PREREG "Keyless query expansion with a verb table"). Dev only unless
the rule passes: is the top full-text hit a labelled main tool, with and without the table's verbs appended?

  .venv/bin/python experiments/verb_expansion.py dev
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import os
import re

import relate

os.environ["OPENAI_API_KEY"] = ""
import toolgraph as tg  # noqa: E402

os.environ["OPENAI_API_KEY"] = ""  # toolgraph reads .env on import
# everyday verb -> the words tool names and descriptions use for that action (general English, fixed before the run)
VERBS = {
    "remember": "create add store", "note": "add create", "save": "write create", "store": "write create",
    "forget": "delete remove", "erase": "delete remove", "wipe": "delete remove", "drop": "delete remove",
    "download": "fetch get", "grab": "fetch get", "undo": "reset revert", "unstage": "reset", "revert": "reset",
    "show": "list read get", "display": "list read get", "view": "read get", "see": "list read",
    "rename": "move", "change": "edit update", "modify": "edit update", "replace": "edit update",
    "stage": "add", "look": "search find", "find": "search", "lookup": "search", "make": "create",
}


def expand(task):
    words = re.findall(r"[^\W_]+", task.lower())
    return " ".join(words + [VERBS[w] for w in words if w in VERBS])


def main(part):
    assert part == "dev", "PREREG: test only after the rule passes on dev"
    qs = json.load(open(tg.ROOT / "data/keyless-requests.demo.json"))[0::2]
    db = relate.connect(str(tg.ROOT / "stores/demo.rl"), read_only=True)
    top = lambda q: next(iter(tg.search(db, q)), None)
    base = sum(top(q["request"]) in q["main"] for q in qs)
    exp = sum(top(expand(q["request"])) in q["main"] for q in qs)
    print(f"dev ({len(qs)}): top full-text hit {base}, with the verb table {exp} (rule: >= {base + 3})")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dev")
