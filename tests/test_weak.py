"""Keyless answer quality (judge panels 10 and 12): the weak flag on a tool of the same server, the per-server choices of
a write request, a weak answer without numbered steps, optional state changes outside the run order; the main pick by
the request's words a hit holds, the same operation on several servers ("one of"), a main tool that only produces the
change's input (run_by), no tool fits when no tool holds a request word, and an "after creation" edge out of the steps;
(panel 13) a read order kept off a tool that changes state, the one tool that runs a generated input as the main tool, and
the store's measured facts (toolgraph.instead) in place of a pick. No key; demo.rl, large.rl, large1k.rl and neo4j3.rl as committed.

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
neo4j = serve.served(relate.connect(str(_root / "stores/neo4j3.rl"), read_only=True))
large1k = serve.served(relate.connect(str(_root / "stores/large1k.rl"), read_only=True))
main_of = lambda found: next(t for t in found if t.get("role") == "main")
NO_FIT = {"name": None, "weak_match": "no tool fits"}  # an empty answer (tg.no_fit) counts as flagged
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


def test_optional_writes():
    """4. An optional step that changes state is not a numbered run-order step: only_if_needed with its reason."""
    found = serve.find_tools(large, "Merge my branch into main")
    by = {t["name"]: t for t in found}
    assert by["git.git_reset"]["step"] is None and by["git.git_reset"]["only_if_needed"][0].startswith("before git.git_merge: ")
    assert by["git.git_diff_staged"]["step"] is None  # reached only through git_reset
    assert by["git.git_reset"]["how"] == serve.ONLY_IF_NEEDED and by["git.git_diff_staged"]["how"] == serve.ONLY_FOR_WRITE  # a read: not "it changes state"
    assert by["git.git_merge"]["step"] == 1 + max(t["step"] for t in found if t["role"] == "prerequisite" and t["step"])
    code = serve.plan_code(large, "Merge my branch into main")
    assert 'call("git.git_reset"' not in code and "# only if needed (not run here, it changes state): git_reset: " in code
    assert "# only if needed (not run here, only for a step that changes state): git_diff_staged: " in code
    assert "git.git_reset" not in serve.steps_not_run(found, "git.git_merge", {"git.git_merge"})
    found = serve.find_tools(large, "Save the rows of the orders table to a CSV file", "sqlite.describe_table")
    by = {t["name"]: t for t in found}
    assert by["sqlite.write_query"]["step"] is None and by["sqlite.create_table"]["step"] is None, found
    assert by["sqlite.write_query"]["only_if_needed"] and "only_if" not in by["sqlite.write_query"]
    numbered = [t for t in found if t.get("step") is not None]
    assert all(t["role"] == "main" or not serve.contracts.mutates_by_name(t["name"]) or "only_if" in t for t in numbered), numbered
    # required state changes stay numbered: commit needs git_add first
    by = {t["name"]: t for t in serve.find_tools(large, "Commit my changes")}
    assert by["git.git_add"]["step"] == 1 and "only_if_needed" not in by["git.git_add"]


def test_hero_and_counts():
    """The hero's four examples stay confident with numbered steps; the weak flag's counts on the demo.rl request sets."""
    for task in HERO:
        found = serve.find_tools(large, task)
        assert "weak_match" not in main_of(found) and main_of(found)["step"] >= 2, task
    k = json.load(open(_root / "data/keyless-requests.demo.json"))
    got = [(q, next((t for t in serve.find_tools(demo, q["request"]) if t.get("role") == "main"), NO_FIT)) for q in k]
    right = [bool(m.get("weak_match")) for q, m in got if m["name"] in q["main"]]
    wrong = [bool(m.get("weak_match")) for q, m in got if m["name"] not in q["main"]]
    near = [bool(next((t for t in serve.find_tools(demo, q["request"]) if t.get("role") == "main"), NO_FIT).get("weak_match"))
            for q in json.load(open(_root / "data/near-off-requests.demo.json"))]
    # panel 12 (keyless_main, no_fit): right picks 52 -> 54 (flagged 14), wrong 28 -> 26 (flagged 21 -> 20, the 2
    # requests no tool's words fit among them), near-catalog flagged 27 -> 28 of 30 (one no-fit)
    assert (sum(right), len(right), sum(wrong), len(wrong), sum(near), len(near)) == (14, 54, 20, 26, 28, 30), (sum(right), sum(wrong), sum(near))


def test_keyless_main():
    """5. The main tool is the hit that holds every request word the top hit holds and more (the rarest such words first);
    full-text scores alone favour a tool that repeats two of the words. Neo4j's tab, judge panel 12."""
    found = serve.find_tools(neo4j, "Show me the schema of my Neo4j database")
    m = main_of(found)
    # word match picks get_neo4j_schema (was export_to_neo4j_graphrag_pkg_schema before panel 12); the store's fact on its fix
    # edge (no APOC on Relate, measured) puts relate.get_schema in its place (panel 13)
    assert m["name"] == "relate.get_schema" and m["step"] == 1 and "weak_match" not in m, m
    assert m["instead_of"]["tool"] == "neo4j-cypher.get_neo4j_schema" and "APOC" in m["instead_of"]["why"], m
    assert "neo4j-data-modeling.export_to_neo4j_graphrag_pkg_schema" == next(iter(tg.search(neo4j, "Show me the schema of my Neo4j database")))
    assert main_of(serve.find_tools(neo4j, "Run a Cypher query to count the nodes"))["name"] == "relate.read_cypher"  # was get_node_cypher_ingest_query
    assert main_of(serve.find_tools(large, "Merge my branch into main"))["name"] == "git.git_merge"  # names the action: kept
    assert tg.keyless_main(large, "anything", {}) is None
    # a read order stays on a hit that changes nothing (panel 13): create_table holds schema and database, describe_table schema
    found = serve.find_tools(large, "Show me the schema of my database")
    m, by = main_of(found), {t["name"]: t for t in found}
    assert m["name"] == "sqlite.describe_table" and m["step"] == 2 and "weak_match" not in m, m  # was create_table, step 2
    assert by["sqlite.list_tables"]["step"] == 1 and by["sqlite.create_table"]["step"] is None, by["sqlite.create_table"]
    assert main_of(serve.find_tools(large, "Create a table for the orders"))["name"] == "sqlite.create_table"  # a write order: as before


def test_same_operation():
    """6. The same operation on several servers, no server named: "one of" them, flagged weak, no steps."""
    hits = ["gitlab.create_branch", "github.create_branch", "git.git_create_branch", "github.create_pull_request"]
    assert tg.same_operation("Create a new branch called feature-x", hits[0], hits) == hits[:3]
    assert tg.same_operation("Create a branch on GitHub", hits[0], hits) == []  # a server named
    assert tg.same_operation("Create a pull request", hits[3], hits) == []
    m = main_of(serve.find_tools(large, "Create a new branch called feature-x"))
    assert m["weak_match"].startswith("tools of other servers do the same operation (") and m["step"] is None, m
    assert set(m["one_of"]) == {"gitlab.create_branch", "github.create_branch", "git.git_create_branch"} and m["one_of"][0] == m["name"], m
    code = serve.plan_code(large, "Create a new branch called feature-x")
    assert code.startswith("# No plan yet") and "git.git_create_branch" in code, code
    m = main_of(serve.find_tools(large, "Create a branch on GitHub"))
    assert m["name"] == "github.create_branch" and "weak_match" not in m, m


def test_generator():
    """7. A write order whose main tool only produces the change's input (a generator another tool runs): flagged, with
    the tools that make the change; the chosen one gets its steps (Neo4j constraint request, judge panel 12)."""
    task = "Create a uniqueness constraint on Customer email in the Neo4j database"
    gen, hits = "neo4j-data-modeling.get_constraints_cypher_queries", list(tg.search(neo4j, task))
    assert tg.keyless_main(neo4j, task, tg.search(neo4j, task, scores=True)) == gen
    # write_neo4j_cypher and relate.write_cypher take its result; the store's fact (it refuses schema statements, measured)
    # leaves one (panel 13; panel 12 flagged both as run_by), and that one is the main tool
    assert tg.generator(neo4j, task, gen, hits) == ["relate.write_cypher"]
    for t in (task, "Create a uniqueness constraint on Person.name"):
        found = serve.find_tools(neo4j, t)
        m, by = main_of(found), {x["name"]: x for x in found}
        # routed by the measured statements (tg.route, panel 14): the fact names the tool that refused it
        assert m["name"] == "relate.write_cypher" and m["instead_of"]["tool"] == "neo4j-cypher.write_neo4j_cypher" and m["ran_here"], m
        assert "weak_match" not in m, m
        assert by["relate.get_schema"]["step"] == 1 and m["step"] > 1, by
        assert by["neo4j-cypher.write_neo4j_cypher"]["step"] is None  # the other server's write: only if relate.write_cypher refuses
        assert by["neo4j-cypher.get_neo4j_schema"]["step"] is None and by["neo4j-cypher.get_neo4j_schema"]["how"] == serve.FAILS_HERE
        assert not any(x["name"].startswith("neo4j-data-modeling.") and x["step"] for x in found)  # the 5 loaders: no steps
    assert tg.generator(large, "last 5 commits", "git.git_log", []) == []  # not an order: "commits" is a noun here


def test_route():
    """8. Neighbouring Neo4j wordings (judge panel 14): a schema statement leads with the tool measured running it
    (results/schema-probe.json), and a step a '*' fact says fails here (get_neo4j_schema) is not numbered: the tool that
    does it here takes its place."""
    # both read tools ran SHOW and the count; the one whose prerequisite runs here leads (read_neo4j_cypher needs
    # get_neo4j_schema, which needs APOC), and the other is the fallback only if it reports a problem
    for t, want in [("Create an index on Person name", "relate.write_cypher"),
                    ("Show me the constraints in my database", "relate.read_cypher"),
                    ("Show me the indexes", "relate.read_cypher"),
                    ("Count the Person nodes in the Neo4j database", "relate.read_cypher")]:
        found = serve.find_tools(neo4j, t)
        m, by = main_of(found), {x["name"]: x for x in found}
        assert m["name"] == want and m["ran_here"] and "weak_match" not in m, (t, m)
        assert not any(x["name"].startswith("neo4j-data-modeling.") and x["step"] for x in found), t
    assert set(tg.route(neo4j, "Count the Person nodes")) == {"relate.read_cypher", "neo4j-cypher.read_neo4j_cypher"}
    assert set(tg.route(neo4j, "How many Person nodes are in the graph?")) == {"relate.read_cypher", "neo4j-cypher.read_neo4j_cypher"}
    assert tg.route(neo4j, "what are the constraints?") == [] and tg.route(neo4j, "Count the files in my folder") == []
    found = serve.find_tools(neo4j, "Count the nodes in my Neo4j database")
    by = {x["name"]: x for x in found}
    assert by["neo4j-cypher.get_neo4j_schema"]["step"] is None and by["neo4j-cypher.get_neo4j_schema"]["how"] == serve.FAILS_HERE
    assert by["relate.get_schema"]["step"] == 1 and main_of(found)["step"] == 2, by


def test_instead():
    """10. A store fact on a fix edge (eval/neo4j3_agent.py facts: measured on Relate) puts its target in place of a picked main
    tool for the requests it names (judge panel 13); none where the target's server isn't run, or the words don't match."""
    w = "neo4j-cypher.write_neo4j_cypher"
    assert tg.instead(neo4j, "Create an index on Person.name", w)[0] == "relate.write_cypher"
    assert tg.instead(neo4j, "Drop the old constraints", w)[0] == "relate.write_cypher"
    assert tg.instead(neo4j, "Set the price of every album to 10", w) is None  # a data write: write_neo4j_cypher runs it
    assert tg.instead(neo4j, "anything", "neo4j-cypher.get_neo4j_schema")[0] == "relate.get_schema"  # '*': no APOC on Relate
    assert tg.instead(large, "Create an index", "sqlite.write_query") is None  # no fact on the other stores
    tg.HOST_SERVERS = ["neo4j-cypher"]  # relate not run by this host: no swap
    try:
        assert tg.instead(neo4j, "Create an index on Person.name", w) is None
    finally:
        tg.HOST_SERVERS = None
    reasons = [r["r"] for r in neo4j.execute("MATCH ()-[d:DEPENDS_ON {source: 'alternatives'}]->(b:Tool) WHERE b.name IN "
                                               "['relate.write_cypher', 'neo4j-cypher.write_neo4j_cypher'] RETURN d.reason AS r")]
    assert len(reasons) == 2 and all("refuses schema statements" in r and "same kinds" not in r for r in reasons), reasons
    # with the caller's choice, no swap: the refusal is then answered after the call (tests/test_refuse.py)
    assert main_of(serve.find_tools(neo4j, "Create an index on Person.name", w))["name"] == w


def test_no_fit():
    """8. No tool's words hold any of the request's words (names left out): keyless find_tools answers nothing (no tool
    fits) and says it matched words only; one shared word keeps the weak answer."""
    assert tg.no_fit(large, "Book a flight to Berlin") == ["book", "flight"] and tg.no_fit(large, "Commit my changes") == []
    assert serve.find_tools(large, "Book a flight to Berlin") == []
    assert serve.no_match(large, "Book a flight to Berlin").startswith("No tool in this catalog holds any of the request's words (book, flight)")
    assert main_of(serve.find_tools(large, "Book a flight to Berlin for next Monday")).get("weak_match")  # "next" is a tool word
    assert main_of(serve.find_tools(large, "Book a flight to Berlin", "time.get_current_time"))["name"] == "time.get_current_time"


def test_reads_after():
    """9. An edge whose reason says the prerequisite runs after its tool created something is left out of the steps
    (large1k "Open a pull request": get_pull_request "after creation" was step 2)."""
    assert ("github.create_pull_request", "github.get_pull_request") in {(r["tool"], r["needs"]) for r in large1k.execute(serve.FLAGGED)}
    by = {t["name"]: t for t in serve.find_tools(large1k, "Open a pull request on GitHub")}
    assert by["github.get_pull_request"]["role"] == "candidate" and by["github.get_pull_request"]["step"] is None, by["github.get_pull_request"]
    assert by["github.create_pull_request"]["step"] == 2 and all(x["tool"] != "github.get_pull_request" for x in by["github.create_pull_request"]["needs"])


if __name__ == "__main__":
    for f in (test_action, test_rival, test_by_server, test_weak_steps, test_optional_writes, test_hero_and_counts, test_keyless_main,
              test_same_operation, test_generator, test_route, test_no_fit, test_reads_after, test_instead):
        f()
    print("weak: ok")
