"""AppWorld stage 2: agent runs on 60 seeded test_normal tasks, AppWorld's function-calling agent setup against Toolgraph,
scored by AppWorld's evaluator (PREREG "AppWorld stage 2").

Both arms follow AppWorld's simplified function-calling agent (github.com/StonyBrookNLP/appworld,
experiments/code/simplified/function_calling_agent.py and its configs, commit 42b5bcf): its instructions and demo
messages, temperature 0, at most 50 steps (step 1 is its API prediction, so 49 model turns), the line it sends after a
turn without a call, calls run as `print(apis.<app>.<api>(**args))` in the task's world, the run ends when
`supervisor.complete_task` has run. Both arms also get the ApiDocs app's 4 functions (look up any API; our addition).
  predictor  AppWorld's API predictor (api_predictor.txt, its 3 train demos, at most 20 APIs, complete_task first) picks
             the functions; any app__api the model names still runs, as in AppWorld's agent
  toolgraph  find_tools + call_tool from serve.py's own MCP loop (a subprocess, unmodified) on stores/appworld.rl with
             TOOLGRAPH_FEEDS=on, and supervisor__complete_task; every call, by its own name or through call_tool, goes
             through serve.py to the world (eval/appworld_shim.py per app)
Prompts (from that repo's experiments/prompts, in $APPWORLD_HOME/prompts, not copied here), sha256:
  instructions.txt 3b5243b4854989e26890d8e8ba3030f7309df45be8a7b0285d46f6211782e093
  demos.json       bfc9b0dc59c3fd48997eb9a02b47184d1f8bddd20d6100f0f49b63b3904839f6
  api_predictor.txt 53d8e9698bfff783830cbdbe6fec9bf4c51557b9b8673a5367bec6ae7c0beda4
The world runs in AppWorld's venv (eval/appworld_world.py, `python -I`, no API key in its environment). Logs
(results/appworld-<model>.jsonl, git-ignored) hold ids, counts, tool names and the evaluator's verdict, no task text;
results/appworld-stage2.json the scores per task id.

  .venv/bin/python eval/appworld_agent.py dev TASK ARM MODEL   # one unscored run on a dev task (smoke) -> results/appworld-dev-<model>.jsonl
  .venv/bin/python eval/appworld_agent.py run W N              # worker W of N over the 240 test cells
  .venv/bin/python eval/appworld_agent.py score                # counts from the logs -> results/appworld-stage2.json
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import fcntl  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import random  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("APPWORLD_HOME", ROOT.parent / "extbench/appworld"))
STORE = ROOT / "stores/appworld.rl"
SEED, N = 20261206, 60
MODELS, ARMS = ("gpt-oss-120b", "qwen3.6-35b-a3b"), ("predictor", "toolgraph")
TURNS, MAX_APIS, CUT = 49, 20, 40000
TRIAL_ARMS, TRIAL_N, TRIAL_SEED = ("predictor", "direct"), 12, 20261207  # exploratory dev trial, no claim
TG_NOTE_DIRECT = ("\n\nIn this session the apps' functions are not all listed. Toolgraph already ran find_tools on the task: the "
                  "tools it found are listed as functions (its answer gives the run order, step 1 first, and why each is needed); "
                  "call them directly by their own names. Call find_tools(task) again for another part of the request; the tools "
                  "it returns are added to your functions.")
NUDGE = "No function calls available. Please call at least one function."  # AppWorld's agent, after a turn without a call
TG_NOTE = ("\n\nIn this session the apps' functions are not listed. To find tools, call find_tools(task) to get the tools for "
           "a task, in run order (step 1 first) with why each is needed, then run each one with call_tool(name, arguments). "
           "Call find_tools again for another part of the request.")  # demo_agent.TG_NOTE, as in the earlier runs
APPS = ("amazon", "api_docs", "file_system", "gmail", "phone", "simple_note", "splitwise", "spotify", "supervisor", "todoist", "venmo")


def split(name):
    return [x.strip() for x in open(HOME / "data/datasets" / f"{name}.txt") if x.strip()]


def test_ids():
    """The 60 test tasks: ids only (the tasks themselves are opened by AppWorld inside the world, never read here)."""
    return random.Random(SEED).sample(sorted(split("test_normal")), N)


class World:
    def __init__(self, tid, experiment):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENAI")} | {"APPWORLD_ROOT": str(HOME)}
        self.p = subprocess.Popen([str(HOME / "venv/bin/python"), "-I", str(ROOT / "eval/appworld_world.py")], cwd=HOME, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.url = f"http://127.0.0.1:{self.p.stdout.readline().split()[1]}"
        self.post("open", {"task_id": tid, "experiment": experiment})

    def post(self, path, body=None):
        req = urllib.request.Request(f"{self.url}/{path}", json.dumps(body or {}).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            out = json.load(e)
            raise RuntimeError(f"world {path}: {out.get('error')}")

    def close(self):
        try:
            self.post("close")
        except Exception:  # noqa: BLE001
            pass
        self.p.kill()


class ContextRejected(Exception):
    pass


def model_api(body):
    import toolgraph as tg
    try:
        return tg.api("/chat/completions", body)
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace") if e.code == 400 else ""
        if e.code == 400 and any(w in text.lower() for w in ("context", "maximum", "too long", "token")):
            tg.API_REFUSED = None
            raise ContextRejected(text[:300])
        raise


def predicted(content, allowed):
    """AppWorld's predicted_output_to_apis: known names one per line, complete_task first, unique, at most 20, app__api."""
    apis = [x.strip().lower() for x in (content or "").strip().splitlines() if x.strip() and x.strip().lower() in allowed]
    apis = list(dict.fromkeys(["supervisor.complete_task"] + apis))[:MAX_APIS]
    return [a.replace(".", "__") for a in apis]


def toolgraph_session(url, expose=False):
    import mcp_tools
    servers = {a: {"command": "/usr/bin/python3",
                   "args": ["-I", str(ROOT / "eval/appworld_shim.py"), a], "env": {"AW_URL": url}} for a in APPS}
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump({"mcpServers": servers}, f)
    f.close()
    s = mcp_tools.Session("toolgraph", {"command": str(ROOT / ".venv/bin/python"), "args": [str(ROOT / "serve.py"), f.name, str(STORE)],
                                        "env": {"TOOLGRAPH_FEEDS": "on", "TOOLGRAPH_MEMORY": "off",
                                                "TOOLGRAPH_EXPOSE": "on" if expose else "off"}})
    return s, f.name


def text_of(result):
    return "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")


def run_one(model, arm, tid, experiment):
    import toolgraph as tg
    tg.TRIES, tg.TIMEOUT = 5, 180
    started, world, session, cfg = time.time(), World(tid, experiment), None, None
    row = {"task": tid, "model": model, "arm": arm, "turns": 0, "calls": 0, "failed_calls": 0, "find_tools": 0, "nudges": 0,
           "prompt_tokens": 0, "completion_tokens": 0, "completed": False, "error": None, "seq": []}
    try:
        p = world.post("prompt")
        msgs = [dict(m) for m in p["agent"]]
        fc = {d["function"]["name"]: d for d in p["functions"]}
        docs = [fc[n] for n in fc if n.startswith("api_docs__")]

        def ask(body):
            r = model_api({"model": model, "temperature": 0, **body})
            u = r.get("usage") or {}
            row["prompt_tokens"] += u.get("prompt_tokens", 0)
            row["completion_tokens"] += u.get("completion_tokens", 0)
            return r["choices"][0]["message"]

        if arm == "predictor":
            names = predicted(ask({"messages": p["predictor"]}).get("content"), set(p["allowed"]))
            row["predicted"] = len(names)
            tools = [fc[n] for n in names if n in fc] + [d for d in docs if d["function"]["name"] not in names]
        else:
            session, cfg = toolgraph_session(world.url, expose=arm != "toolgraph")
            base = docs + [fc["supervisor__complete_task"]]

            def listed():
                tg_tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["inputSchema"]}}
                            for t in session.tools()]
                have = {t["function"]["name"] for t in tg_tools}  # a found tool's own entry carries the graph's notes
                return tg_tools + [t for t in base if t["function"]["name"] not in have]
            msgs[0] = {**msgs[0], "content": msgs[0]["content"] + (TG_NOTE if arm == "toolgraph" else TG_NOTE_DIRECT)}
            if arm != "toolgraph":  # the host runs find_tools on the task once, as the predictor's step 1; the found tools become functions
                res = session.request("tools/call", {"name": "find_tools", "arguments": {"task": p["instruction"], "whole_request": True}})
                msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": "tg_first", "type": "function", "function": {
                            "name": "find_tools", "arguments": json.dumps({"task": p["instruction"], "whole_request": True})}}]},
                         {"role": "tool", "tool_call_id": "tg_first", "content": text_of(res)[:CUT]}]
                row["find_tools"] += 1
            tools = listed()
        last_called = True
        for turn in range(TURNS):
            if not last_called and turn > 0:
                msgs.append({"role": "user", "content": NUDGE})
                row["nudges"] += 1
            m = ask({"messages": msgs, "tools": tools, "tool_choice": "auto"})
            row["turns"] += 1
            calls = m.get("tool_calls") or []
            msgs.append({"role": "assistant", "content": m.get("content") or "", **({"tool_calls": calls} if calls else {})})
            last_called = bool(calls)
            for c in calls:
                n = c["function"]["name"]
                try:
                    a = json.loads(c["function"].get("arguments") or "{}")
                except ValueError:
                    a = {}  # AppWorld's agent: arguments that are not JSON run as {}
                a = a if isinstance(a, dict) else {}
                row["calls"] += 1
                if arm != "predictor":
                    try:
                        res = session.request("tools/call", {"name": n, "arguments": a})
                        out, bad = text_of(res), bool(res.get("isError"))
                    except RuntimeError as e:  # serve.py's JSON-RPC error, as an MCP host shows it
                        if "server exited" in str(e):
                            raise
                        out, bad = f"Error: {e}", True
                    row["find_tools"] += n == "find_tools"
                    if n == "find_tools" and arm != "toolgraph":
                        tools = listed()  # tools/list_changed: the new answer's tools are functions now
                    row["seq"].append(a.get("name") if n == "call_tool" else n)
                elif n.count("__") != 1:
                    out, bad = f"Error: {n} is not a function name of the form app__api.", True
                    row["seq"].append(n)
                else:
                    app, api = n.split("__")
                    out = world.post("call", {"app": app, "api": api, "args": a})["text"]
                    bad = out.startswith("Execution failed")
                    row["seq"].append(n)
                row["failed_calls"] += bad
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": out if len(out) <= CUT else out[:CUT] + f"\n[cut: {len(out)} characters]"})
            if calls and world.post("completed")["completed"]:
                row["completed"] = True
                break
    except ContextRejected:
        row["error"] = "context"
    finally:
        if session:
            session.close()
            os.unlink(cfg)
    try:
        row.update(world.post("evaluate"))  # AppWorld's evaluator on the world's state, unmodified
    finally:
        world.close()
    row["seconds"] = round(time.time() - started)
    return row


def run_retry(model, arm, tid, experiment):
    """API timeouts: up to 4 tries from the start, 120 s apart; then None (incomplete)."""
    import toolgraph as tg
    for attempt in range(4):
        try:
            return run_one(model, arm, tid, experiment)
        except (OSError, RuntimeError) as e:
            if isinstance(e, RuntimeError) and "endpoint unreachable" not in str(e):
                raise
            tg.API_REFUSED, tg.API_DOWN_UNTIL = None, 0
            if attempt == 3:
                return None
            print(f"API {getattr(e, 'code', type(e).__name__)}, redoing {model} {tid} {arm} in 120s", flush=True)
            time.sleep(120)


def append(path, row):
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(row) + "\n")
        fcntl.flock(f, fcntl.LOCK_UN)


def out_file(model, tag=""):
    return ROOT / f"results/appworld{'-' + tag if tag else ''}-{model}.jsonl"


def rows(tag=""):
    return [json.loads(x) for m in MODELS if out_file(m, tag).exists() for x in open(out_file(m, tag))]


def line(r):
    return (f"{r['model']} {r['task']} {r['arm']}: success {r.get('success')} tests {r.get('pass')}/{r.get('total')} turns {r['turns']} "
            f"calls {r['calls']} failed {r['failed_calls']} find_tools {r['find_tools']} completed {r['completed']} "
            f"tokens {r['prompt_tokens']}" + (f" {r['error'].upper()}" if r["error"] else "") + f" ({r['seconds']}s)")


def loop(worker, of):
    cells = [(t, m, a) for t in test_ids()[worker::of] for m in MODELS for a in ARMS]
    for tid, model, arm in cells:
        f = out_file(model)
        if f.exists() and any((r["task"], r["arm"]) == (tid, arm) for r in map(json.loads, open(f))):
            continue
        r = run_retry(model, arm, tid, f"tg_{model}_{arm}")
        if r is None:
            print(f"w{worker} {model} {tid} {arm}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
            continue
        append(f, r)
        print(f"w{worker} " + line(r), flush=True)
    print(f"w{worker} finished", flush=True)


def score():
    rs = [r for r in rows() if r["task"] in set(test_ids())]
    out = {"tasks": N, "seed": SEED, "runs": len(rs), "per_arm": {}, "per_model": {}, "per_task": {}}
    for a in ARMS:
        x = [r for r in rs if r["arm"] == a]
        out["per_arm"][a] = {"runs": len(x), "tgc": sum(bool(r.get("success")) for r in x), "completed": sum(r["completed"] for r in x),
                             "context": sum(r["error"] == "context" for r in x), "turn_cap": sum(r["turns"] >= TURNS and not r["completed"] for r in x),
                             "mean_prompt_tokens": round(sum(r["prompt_tokens"] for r in x) / max(1, len(x))),
                             "mean_turns": round(sum(r["turns"] for r in x) / max(1, len(x)), 1),
                             "failed_calls": sum(r["failed_calls"] for r in x), "tests_passed": sum(r.get("pass") or 0 for r in x),
                             "tests": sum(r.get("total") or 0 for r in x)}
        for m in MODELS:
            y = [r for r in x if r["model"] == m]
            out["per_model"][f"{a} {m}"] = {"runs": len(y), "tgc": sum(bool(r.get("success")) for r in y)}
        scen = {}
        for r in x:
            scen.setdefault((r["model"], r["task"].split("_")[0]), []).append(bool(r.get("success")))
        out["per_arm"][a]["sgc_scenarios"] = f"{sum(all(v) for v in scen.values())}/{len(scen)}"
    for r in rs:
        out["per_task"].setdefault(r["task"], {})[f"{r['arm']} {r['model']}"] = bool(r.get("success"))
    (ROOT / "results/appworld-stage2.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "per_task"}, indent=1))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "dev":
        tid, arm, model = sys.argv[2:5]
        assert tid in split("dev"), "dev runs use dev tasks only"
        r = run_retry(model, arm, tid, f"tg_dev_{model}_{arm}")
        append(out_file(model, "dev"), r)
        print(line(r))
    elif cmd == "trial":  # exploratory: TRIAL_N seeded dev tasks x models x TRIAL_ARMS, worker W of N
        w, of = int(sys.argv[2]), int(sys.argv[3])
        tids = random.Random(TRIAL_SEED).sample(sorted(split("dev")), TRIAL_N)
        skip = set(os.environ.get("TRIAL_SKIP", "").split(","))  # "task:model:arm" cells to leave for later (a stuck API call)
        for tid, model, arm in [(t, m, a) for t in tids for m in MODELS for a in TRIAL_ARMS][w::of]:
            if f"{tid}:{model}:{arm}" in skip:
                continue
            f = out_file(model, "trial")
            if f.exists() and any((r["task"], r["arm"]) == (tid, arm) for r in map(json.loads, open(f))):
                continue
            r = run_retry(model, arm, tid, f"tg_trial_{model}_{arm}")
            if r is None:
                print(f"w{w} {model} {tid} {arm}: INCOMPLETE", flush=True)
                continue
            append(f, r)
            print(f"w{w} " + line(r), flush=True)
        print(f"w{w} finished", flush=True)
    elif cmd == "trial-score":
        for m in MODELS:
            x = rows("trial")
            print(m, {a: f"{sum(bool(r.get('success')) for r in x if r['model'] == m and r['arm'] == a)}/"
                         f"{sum(r['model'] == m and r['arm'] == a for r in x)}" for a in TRIAL_ARMS})
    elif cmd == "run":
        loop(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "score":
        score()
    else:
        sys.exit(__doc__)
