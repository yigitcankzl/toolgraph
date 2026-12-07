"""Self-check for serve.steps:  .venv/bin/python tests/test_steps.py"""
import sys
from pathlib import Path
_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_root)]  # the modules at the repo root; run from there: .venv/bin/python tests/test_steps.py
from serve import steps

# commit: status and log are independent, add needs status, commit needs all three
step, checks = steps("commit", {"commit": [("add", "precondition"), ("status", "precondition"), ("log", "state_read")],
                                "add": [("status", "parameter")], "status": [], "log": []})
assert step == {"status": 1, "log": 1, "add": 2, "commit": 3} and checks == {}, step

# a fix edge doesn't order anything: "turn wifi on" rides with its check instead of running first
step, checks = steps("price", {"price": [("ticker", "parameter"), ("wifi", "precondition")], "ticker": [],
                               "wifi": [("wifi_on", "fix")], "wifi_on": []})
assert step == {"ticker": 1, "wifi": 1, "wifi_on": 1, "price": 2} and checks == {"wifi_on": ["wifi"]}, step

# a tool that is also a real prerequisite is not conditional
step, checks = steps("m", {"m": [("a", "precondition"), ("b", "parameter")], "a": [("b", "fix")], "b": []})
assert step == {"b": 1, "a": 1, "m": 2} and checks == {}, step

# the main tool is last even when another tool is unconnected to it
step, _ = steps("m", {"m": [], "x": [("y", "parameter")], "y": []})
assert step == {"y": 1, "x": 2, "m": 3}, step

# cycle: one tool per step, main tool last
step, _ = steps("m", {"m": [("a", "parameter")], "a": [("b", "parameter")], "b": [("a", "parameter")]})
assert step == {"b": 1, "a": 2, "m": 3}, step
# a cycle closed by an optional edge: the required edges set the order (large1k.rl: git_set_working_dir needs git_init)
step, _ = steps("m", {"m": [("wd", "precondition"), ("init", "precondition")], "wd": [("init", "precondition")],
                      "init": [("wd", "precondition")]}, None, {("m", "wd"), ("m", "init"), ("wd", "init")})
assert step == {"init": 1, "wd": 2, "m": 3}, step
# two tools that read the same state before changing it don't share a step
step, _ = steps("m", {"m": [("set_wifi", "precondition"), ("set_airplane", "precondition")],
                      "set_wifi": [("get_wifi", "state_read")], "set_airplane": [("get_wifi", "state_read")], "get_wifi": []})
assert step == {"get_wifi": 1, "set_airplane": 2, "set_wifi": 3, "m": 4}, step

# a host that runs only some servers: the walk never passes through a tool it can't call (demo.rl: git_log -> time)
import relate, toolgraph as tg
db = relate.connect(str(tg.ROOT / "stores/demo.rl"), read_only=True)
assert "time.get_time_ago" in tg.prereqs(db, "git.git_log", "plain", 4)
tg.HOST_SERVERS = ["git"]
assert tg.prereqs(db, "git.git_log", "plain", 4) == [], tg.prereqs(db, "git.git_log", "plain", 4)
tg.HOST_SERVERS = None

# no statement find_tools runs gets a deprecation notice from EXPLAIN (the db.index.*.queryNodes procedures are
# deprecated in Relate, 01N01: search goes through the Cypher 25 SEARCH clause). Optional keys a store never set
# (stale, mode) still get 01N52 notes.
import os, serve
class Explained:
    def __init__(self, db):
        self.db, self.notes = db, []
    def execute(self, q, p=None):
        self.notes += self.db.execute("EXPLAIN " + q, p or {}).consume().notifications or []
        return self.db.execute(q, p or {})
key, os.environ["OPENAI_API_KEY"] = os.environ.get("OPENAI_API_KEY", ""), ""
ex = Explained(db)
assert serve.find_tools(ex, "commit my changes to git") and ex.notes
assert not [n for n in ex.notes if n["category"] == "DEPRECATION"], ex.notes
# the run order Relate computes (the level column of serve.ENTRIES, a quantified path pattern) is graphlib's
for task in ("commit my changes to git", "merge a branch", "move a file into a new folder", "save text to a file",
             "create a branch and switch to it", "add an observation to an entity", "what time is it in Tokyo"):
    found = serve.find_tools(db, task)
    chain = [t for t in found if t.get("step")]
    if not chain:  # a weak main pick ("move a file into a new folder": copy_file, move_file close by) has no steps
        assert next(t for t in found if t["role"] == "main").get("weak_match"), task
        continue
    names = {t["name"] for t in chain}
    main = next(t["name"] for t in chain if t["role"] == "main")
    needs = {t["name"]: [(x["tool"], x["kind"]) for x in t["needs"] if x["tool"] in names] for t in chain}
    assert {t["name"]: t["step"] for t in chain} == serve.steps(main, {main: needs[main], **needs})[0], task
# main: the caller overrides the search's pick (keyless, the headline request goes to memory.add_observations on
# large.rl); the chosen tool gets its chain (the keyed run got create_table as step 2 before optional state changes left
# the run order: now it is only_if_needed), and an unknown name gets nothing
big = serve.served(relate.connect("stores/large.rl", read_only=True))
mug = "Add a product called 'Graph Mug' that costs 12.5 to the shop database."
found = serve.find_tools(big, mug, "sqlite.write_query")
got = {t["name"]: t["step"] for t in found if t["step"]}
assert got == {"sqlite.list_tables": 1, "sqlite.write_query": 2}, got  # read_query: "Optionally fetch current rows" (serve.HEDGED)
opt = next(t for t in found if t["name"] == "sqlite.read_query")
assert opt["step"] is None and opt["how"] == serve.OPTIONAL_READ and opt["only_if_needed"] == [
    "before sqlite.write_query: Optionally fetch current rows to decide how to modify them"], opt
# a date relative to today (serve.NEEDS): today's date first, with its reason; none without one
first = serve.find_tools(big, "Report total sales for last month from the shop database")[0]
assert (first["name"], first["need"]) == ("time.get_current_time", "today's date") and "(last month)" in first["reason"], first
dated = serve.find_tools(db, "what did I commit yesterday")
assert dated[0]["name"] == "time.get_current_time" and dated[0]["step"] == 1 and [t["step"] for t in dated[1:] if t["step"]] == sorted(
    t["step"] for t in dated[1:] if t["step"]) and min(t["step"] for t in dated[1:] if t["step"]) == 2, dated
assert not any(t.get("need") for t in serve.find_tools(big, "Report total sales from the shop database"))
held = next(t for t in found if t["name"] == "sqlite.create_table")
assert held["step"] is None and "before sqlite.write_query: The target table must exist before an INSERT/UPDATE/DELETE can succeed" in held["only_if_needed"], held
try:
    serve.find_tools(big, mug, "no.such_tool")
    raise AssertionError("an unknown main tool must be an error")
except ValueError as e:
    assert "no.such_tool" in str(e)
tg.HOST_SERVERS = ["git"]  # keyless, a request of two actions (tg.keyless_actions): both tools are main tools, in request order
found = serve.find_tools(big, "Create a branch and switch to it")
tg.HOST_SERVERS = None
got = {t["name"]: (t["role"], t["step"]) for t in found if t["step"]}
assert got == {"git.git_status": ("prerequisite", 1), "git.git_branch": ("prerequisite", 1), "git.git_create_branch": ("main", 2),
               "git.git_checkout": ("main", 3)}, got
assert [t["name"] for t in found][:4] == ["git.git_status", "git.git_branch", "git.git_create_branch", "git.git_checkout"], found
# keyless, the main tool lists the next search hits to choose from (demo.rl's store returns the chain only)
undo = next(t for t in serve.find_tools(db, "undo the staging of my files") if t["role"] == "main")
assert "git.git_reset" in [undo["name"]] + undo["other_matches"], undo  # the main tool since keyless_main (panel 12)
big.close()
# contracts.py enrich writes as one transaction (memory.atomic): a failure on its last statement (PRODUCES) leaves the old ones
import shutil, tempfile, contracts
class FailsOn:  # a connection whose PRODUCES write fails
    def __init__(self, c):
        object.__setattr__(self, "c", c)
    def __getattr__(self, k):
        return getattr(self.c, k)
    def __setattr__(self, k, v):
        setattr(self.c, k, v)
    def execute(self, q, p=None):
        if "[:PRODUCES {via" in q:
            raise RuntimeError("halfway")
        return self.c.execute(q, p or {})
with tempfile.TemporaryDirectory() as d:
    shutil.copy("stores/demo.rl", f"{d}/c.rl")
    count = lambda: list(relate.connect(f"{d}/c.rl", read_only=True).execute("MATCH ()-[r:PRODUCES]->() RETURN count(r) AS n"))[0]["n"]
    before, real, supplies = count(), contracts.relate.connect, contracts.supplies
    contracts.relate.connect = lambda path, **kw: FailsOn(real(path, **kw))
    contracts.supplies = lambda a, b, why: []  # no model call (cache/ is not committed): the PRODUCES write fails anyway
    try:
        contracts.enrich(f"{d}/c.rl")
        raise AssertionError("enrich should have failed")
    except RuntimeError:
        pass
    finally:
        contracts.relate.connect, contracts.supplies = real, supplies
    assert count() == before > 0, (count(), before)
os.environ["OPENAI_API_KEY"] = key
db.close()
print("steps: ok")
