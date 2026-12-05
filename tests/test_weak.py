"""Keyless answer quality (judge panel 10): the weak flag on a tool of the same server, the per-server choices of a write
request, and a weak answer without numbered steps. No key, large.rl and demo.rl as committed.

  .venv/bin/python tests/test_weak.py      # -> weak: ok
"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]  # the modules at the repo root; run from there: .venv/bin/python tests/test_weak.py
import json
import os

import relate

import serve
import toolgraph as tg

os.environ["OPENAI_API_KEY"] = ""  # after the import (toolgraph reads .env): full-text search, as on the page
large = serve.served(relate.connect(str(_root / "stores/large.rl"), read_only=True))
demo = serve.served(relate.connect(str(_root / "stores/demo.rl"), read_only=True))
main_of = lambda found: next(t for t in found if t.get("role") == "main")
HERO = ["Reply to the latest message in a Slack thread", "Show the files changed in a pull request", "Merge my branch into main",
        "Fill in a form on a website"]  # frontend/src/sections/Hero.jsx EXAMPLES


def test_action():
    assert tg.action("Commit my staged changes") == "commit" and tg.action("show commit abc123") == "show"
    assert tg.action("what did I commit yesterday?") is None and tg.action("git add .") == "add" and tg.action("the weather") is None
    assert tg.named("Add the Graph Mug to the shop") == {"graph", "mug"} and tg.named("add 'blue cup' to it") == {"blue", "cup"}
    assert tg.named("pull dev's commits into the branch I'm on") == set()  # an apostrophe is not a quote


def test_rival():
    """1. A main tool whose name lacks the request's write verb, while a tool of its own server has it, is flagged."""
    hits = ["git.git_diff_staged", "git.git_reset", "git.git_commit", "github.push_files"]
    assert tg.rivals("Commit my staged changes", hits[0], hits) == ["git.git_commit"]
    assert tg.rivals("show my staged changes", hits[0], hits) == []  # a read verb names no single act
    assert tg.rivals("commit it", "git.git_commit", hits) == [] and tg.rivals("push it", hits[0], hits) == []  # other server: not a rival
    for task in ("Commit my staged changes", "Commit my staged changes with the message fix typo"):
        m = main_of(serve.find_tools(large, task))
        assert m["name"] == "git.git_commit" or ("git.git_commit" in m.get("close_matches", []) and m.get("weak_match")), (task, m)
        assert "git.git_commit" in m["by_server"]["git"], m["by_server"]
    m = main_of(serve.find_tools(large, "Commit my changes"))
    assert m["name"] == "git.git_commit" and "weak_match" not in m


def test_by_server():
    """2. A write request's per-server choices lead with that server's write tools; the short Graph Mug wording is flagged."""
    hits = ["sqlite.create_table", "sqlite.read_query", "sqlite.append_insight", "sqlite.list_tables", "sqlite.write_query", "memory.add_x"]
    assert tg.by_server(hits) == {"sqlite": hits[:3], "memory": ["memory.add_x"]}  # no task: search order
    assert tg.by_server(hits, task="Add a row")["sqlite"] == ["sqlite.create_table", "sqlite.append_insight", "sqlite.write_query"]
    assert tg.by_server(hits, task="list the rows")["sqlite"] == hits[:3]  # a read request keeps the search order
    m = main_of(serve.find_tools(large, "Add a product called 'Graph Mug' that costs 12.5 to the shop database."))
    assert m.get("weak_match") and "sqlite.write_query" in m["by_server"]["sqlite"], m["by_server"]
    m = main_of(serve.find_tools(large, "Add the Graph Mug to the shop"))
    assert m.get("weak_match", "").startswith("this tool matches the request's verb but none of the words for what it acts on (shop)"), m


def test_weak_steps():
    """3. A weak answer hands no numbered steps over MCP: steps left out, unconfirmed said, and plan_code writes no program."""
    for task in ("Commit my staged changes", "Add the Graph Mug to the shop", "Book a flight to Berlin for next Monday",
                 "Save the rows of the orders table to a CSV file"):
        found = serve.find_tools(large, task)
        m = main_of(found)
        assert m.get("weak_match") and m.get("unconfirmed") == serve.UNCONFIRMED, task
        assert all(t["step"] is None for t in found if t.get("role") in ("main", "prerequisite")), (task, found)
        code = serve.plan_code(large, task)
        assert code.startswith("# No plan yet") and "call(" not in code, code
    found = serve.find_tools(large, "Commit my staged changes", "git.git_commit")  # the tool chosen: its steps are back
    assert "weak_match" not in main_of(found) and main_of(found)["step"] == 2


def test_hero_and_counts():
    """The hero's four examples stay confident with numbered steps; the weak flag's counts on the demo.rl request sets."""
    for task in HERO:
        found = serve.find_tools(large, task)
        assert "weak_match" not in main_of(found) and main_of(found)["step"] >= 2, task
    k = json.load(open(_root / "data/keyless-requests.demo.json"))
    got = [(q, main_of(serve.find_tools(demo, q["request"]))) for q in k]
    right = [bool(m.get("weak_match")) for q, m in got if m["name"] in q["main"]]
    wrong = [bool(m.get("weak_match")) for q, m in got if m["name"] not in q["main"]]
    near = [bool(main_of(serve.find_tools(demo, q["request"])).get("weak_match")) for q in json.load(open(_root / "data/near-off-requests.demo.json"))]
    assert (sum(right), len(right), sum(wrong), len(wrong), sum(near), len(near)) == (14, 52, 21, 28, 27, 30), (sum(right), sum(wrong), sum(near))


if __name__ == "__main__":
    for f in (test_action, test_rival, test_by_server, test_weak_steps, test_hero_and_counts):
        f()
    print("weak: ok")
