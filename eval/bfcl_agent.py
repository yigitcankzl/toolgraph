"""BFCL multi-turn base, an external benchmark: its tasks, its simulators and its own checker, with the three arms of the
large-catalog runs (PREREG "BFCL multi-turn base: an external benchmark, its simulators and its checker").

BFCL (github.com/ShishirPatil/gorilla, berkeley-function-call-leaderboard, Apache-2.0, pinned commit below) ships 200
multi-turn base tasks (2-7 user turns each) over 8 simulated services, plain Python classes with 128 functions. A task
passes when, after every user turn, BFCL's own multi_turn_checker (unmodified) finds the simulator state equal to the
ground-truth execution's and the ground-truth call results among the model's. BFCL gives a model only the tools of the
services a task involves; here all 128 are pooled into one catalog (catalogs/catalog.bfcl.json, the functions as BFCL
sends them to an OpenAI-style FC model, without the `response` field) and the arms choose from it:
  flat       the 10 tools nearest each user turn's text (embedding search over stores/bfcl.rl), bare BFCL names
  toolgraph  find_tools + call_tool on stores/bfcl.rl (built by `toolgraph.py index`, no hand edges), as large_agent.py
  all        all 128 tools in the prompt, bare BFCL names
  official   calibration only (dev, one model): the involved services' tools, no system prompt, as BFCL's FC mode
A call to a function of a service the task does not involve returns an error (that service is not instantiated).

The benchmark is not copied into this repo: it is read from $BFCL_HOME (default ../extbench/bfcl: the sparse clone in
g/ at the pinned commit and mpmath, BFCL's one dependency the checker needs, in deps/). Its code runs only through this
script, started with `python -I`. data/bfcl-split.json holds the seeded dev/test split (task IDs); the logs hold IDs,
the calls each run made on the simulators (the checker's input), tokens and the checker's verdict, no task texts.

  .venv/bin/python -I eval/bfcl_agent.py catalog            # the pooled catalog -> catalogs/catalog.bfcl.json (needs the clone)
  .venv/bin/python -I eval/bfcl_agent.py split              # the seeded 50 dev / 150 test split -> data/bfcl-split.json
  .venv/bin/python -I eval/bfcl_agent.py selftest           # the ground truth passes the checker, an empty run fails (keyless)
  .venv/bin/python -I eval/bfcl_agent.py dev ID ARM MODEL   # one unscored run on a dev task -> results/bfcl-dev-<model>.jsonl
  .venv/bin/python -I eval/bfcl_agent.py calib W N MODEL    # calibration: worker W of N, the official arm on dev -> results/bfcl-calib-<model>.jsonl
  .venv/bin/python -I eval/bfcl_agent.py run W N            # worker W of N over the test cells -> results/bfcl-<model>.jsonl
  .venv/bin/python -I eval/bfcl_agent.py rescore            # BFCL's checker again on every logged run (needs the clone)
  .venv/bin/python eval/bfcl_agent.py score                 # keyless: counts from the logs
  .venv/bin/python eval/bfcl_agent.py                       # keyless: re-score, compare with the pinned numbers -> "bfcl: ok"
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import copy  # noqa: E402
import fcntl  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import keyword  # noqa: E402
import os  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("BFCL_HOME", ROOT.parent / "extbench/bfcl"))
BENCH, DEPS = HOME / "g/berkeley-function-call-leaderboard", HOME / "deps"  # untrusted: imported only by this script under -I
DATA = BENCH / "bfcl_eval/data"
COMMIT = "6ea57973c7a6097fd7c5915698c54c17c5b1b6c8"  # ShishirPatil/gorilla main, 2026-03-23
CLASSES = {"GorillaFileSystem": "gorilla_file_system.json", "MathAPI": "math_api.json", "MessageAPI": "message_api.json",
           "TwitterAPI": "posting_api.json", "TicketAPI": "ticket_api.json", "TradingBot": "trading_bot.json",
           "TravelAPI": "travel_booking.json", "VehicleControlAPI": "vehicle_control.json"}  # BFCL's MULTI_TURN_FUNC_DOC_FILE_MAPPING
CATALOG_PATH, STORE, SPLIT = ROOT / "catalogs/catalog.bfcl.json", ROOT / "stores/bfcl.rl", ROOT / "data/bfcl-split.json"
SEED, N_DEV = 20261205, 50
MODELS, ARMS = ("gpt-oss-120b", "qwen3.6-35b-a3b"), ("flat", "toolgraph", "all")
CALIB_MODEL = "qwen3.6-35b-a3b"  # nearest to BFCL's published Qwen3-30B-A3B-Instruct-2507 (FC) row: 43.5% multi-turn base
STEPS = 20  # BFCL's MAXIMUM_STEP_LIMIT: more model steps in one user turn force-quits the task (it fails)
CUT = 40000  # a tool result is cut at 40,000 characters (as mcpmark_agent.py)
HINT = " Note that the provided function is in Python 3 syntax."  # BFCL adds it to every Python function description
GORILLA_TO_OPENAPI = {"integer": "integer", "number": "number", "float": "number", "string": "string", "boolean": "boolean",
                      "bool": "boolean", "array": "array", "list": "array", "dict": "object", "object": "object",
                      "tuple": "array", "any": "string"}  # BFCL constants/type_mappings.py (the Python types it uses)


def load_jsonl(path):
    return [json.loads(x) for x in open(path) if x.strip()]


# ---------------------------------------------------------------- the pooled catalog
def _cast(properties):
    """BFCL model_handler/utils.py _cast_to_openai_type with GORILLA_TO_OPENAPI (ported: Apache-2.0, same behaviour)."""
    for key, value in properties.items():
        if "type" not in value:
            value["type"] = "string"
        else:
            t = value["type"]
            if t == "float":
                value["format"] = "float"
                value["description"] += " This is a float type value."
            value["type"] = GORILLA_TO_OPENAPI.get(t, "string")
        if value["type"] in ("array", "object"):
            if "properties" in value:
                value["properties"] = _cast(value["properties"])
            elif "items" in value:
                value["items"]["type"] = GORILLA_TO_OPENAPI[value["items"]["type"]]
                if value["items"]["type"] == "array" and "items" in value["items"]:
                    value["items"]["items"]["type"] = GORILLA_TO_OPENAPI[value["items"]["items"]["type"]]
                elif value["items"]["type"] == "object" and "properties" in value["items"]:
                    value["items"]["properties"] = _cast(value["items"]["properties"])
    return properties


def bfcl_function(doc):
    """A multi_turn_func_doc entry as BFCL sends it to an OpenAI-completions FC model (language hint, convert_to_tool),
    without `response` (BFCL leaves it in the function object; our endpoint gets only name, description, parameters)."""
    doc = copy.deepcopy(doc)
    params = doc["parameters"]
    params["type"] = "object"
    params["properties"] = _cast(params["properties"])
    return {"name": doc["name"], "description": doc["description"] + HINT, "parameters": params}


def build_catalog():
    out = []
    for cls, f in CLASSES.items():
        for doc in load_jsonl(DATA / "multi_turn_func_doc" / f):
            fn_ = bfcl_function(doc)
            out.append({"server": cls, "name": fn_["name"], "description": fn_["description"],
                        "parameters": [{"name": k, "type": v.get("type"), "description": v.get("description", "")}
                                       for k, v in fn_["parameters"]["properties"].items()],
                        "input_schema": fn_["parameters"],
                        "source": f"BFCL multi_turn_func_doc/{f} (gorilla {COMMIT[:7]}, Apache-2.0), as sent to an FC model"})
    assert len(out) == 128 and len({t["name"] for t in out}) == 128, "BFCL's 128 multi-turn functions have unique names"
    CATALOG_PATH.write_text(json.dumps(out, indent=1) + "\n")
    print(f"{len(out)} tools from {len(CLASSES)} services -> {CATALOG_PATH.relative_to(ROOT)}")


CATALOG = {t["name"]: t for t in json.load(open(CATALOG_PATH))} if CATALOG_PATH.exists() else {}  # bare name -> entry
SERVER = {n: t["server"] for n, t in CATALOG.items()}


def fn(name):
    t = CATALOG[name]
    return {"type": "function", "function": {"name": name, "description": t["description"], "parameters": t["input_schema"]}}


# ---------------------------------------------------------------- tasks and split
def tasks():
    """{id: test entry} of BFCL_v4_multi_turn_base with its ground truth (needs the clone)."""
    gt = {g["id"]: g["ground_truth"] for g in load_jsonl(DATA / "possible_answer/BFCL_v4_multi_turn_base.json")}
    return {e["id"]: {**e, "ground_truth": gt[e["id"]]} for e in load_jsonl(DATA / "BFCL_v4_multi_turn_base.json")}


def make_split():
    ids = sorted(tasks(), key=lambda i: int(i.rsplit("_", 1)[1]))
    dev = sorted(random.Random(SEED).sample(ids, N_DEV), key=lambda i: int(i.rsplit("_", 1)[1]))
    test = [i for i in ids if i not in set(dev)]
    ts = tasks()
    info = {i: {"classes": ts[i]["involved_classes"], "turns": len(ts[i]["question"]),
                "setup": sorted({c.split("(", 1)[0] for turn in ts[i]["ground_truth"] for c in turn} & set(SETUP))} for i in ids}
    SPLIT.write_text(json.dumps({"benchmark": "BFCL v4 multi_turn_base", "commit": COMMIT, "seed": SEED,
                                 "rule": f"random.Random({SEED}).sample(the 200 IDs in file order, {N_DEV}) is dev, the rest test",
                                 "dev": dev, "test": test,
                                 "tasks_note": "per task: involved services, user turns, and which setup functions its ground truth calls",
                                 "tasks": info}) + "\n")
    print(f"dev {len(dev)}, test {len(test)} -> {SPLIT.relative_to(ROOT)}")


SPLIT_IDS = json.load(open(SPLIT)) if SPLIT.exists() else {"dev": [], "test": []}


# ---------------------------------------------------------------- BFCL's executor and checker
_BFCL = None


def bfcl():
    """BFCL's multi_turn_utils and multi_turn_checker, imported from the clone (appended to sys.path, so nothing of ours
    or of the standard library is shadowed). Run this script with python -I."""
    global _BFCL
    if _BFCL is None:
        assert sys.flags.isolated, "BFCL's code runs only under python -I (eval/bfcl_agent.py)"
        sys.path += [str(BENCH), str(DEPS)]
        from bfcl_eval.eval_checker.multi_turn_eval import multi_turn_checker as mc
        from bfcl_eval.eval_checker.multi_turn_eval import multi_turn_utils as mu
        _BFCL = (mu, mc)
    return _BFCL


def forget(prefix):
    """Drop the simulator instances BFCL's executor keeps in its module globals for one run (memory)."""
    mu, _ = bfcl()
    p = re.sub(r"[-./:]", "_", prefix)
    for k in [k for k in vars(mu) if k.startswith(p)]:
        del vars(mu)[k]


def call_string(name, args):
    """BFCL's convert_to_function_call for one FC call: name(k=repr(v),...)."""
    return f"{name}({','.join(f'{k}={v!r}' for k, v in args.items())})"


def check(entry, steps, name):
    """BFCL's eval_runner._evaluate_single_multi_turn_entry on our logged steps: fewer turns than the ground truth is a
    force-quit (fails), empty steps are skipped, then multi_turn_checker unmodified. -> (passed, error_type, message)."""
    gt = entry["ground_truth"]
    if len(steps) != len(gt):
        return False, "multi_turn:force_terminated", f"{len(steps)} of {len(gt)} turns"
    _, mc = bfcl()
    decoded = [[s for s in turn if s] for turn in steps]
    try:
        with redirect_stdout(io.StringIO()):
            r = mc.multi_turn_checker(decoded, gt, copy.deepcopy({k: entry[k] for k in ("id", "initial_config", "involved_classes")}),
                                      "multi_turn_base", name)
    except Exception as e:  # BFCL's runner would stop here; we count the task as failed
        r = {"valid": False, "error_type": "checker_exception", "error_message": f"{type(e).__name__}: {e}"[:300]}
    finally:
        forget(name)
    return bool(r["valid"]), r.get("error_type"), str(r.get("error_message", ""))[:300]


# ---------------------------------------------------------------- one run
class ContextRejected(Exception):
    pass


def agent_api(body):
    import toolgraph as tg
    try:
        return tg.api("/chat/completions", body)
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace") if e.code == 400 else ""
        if e.code == 400 and any(w in text.lower() for w in ("context", "maximum", "too long", "token")):
            tg.API_REFUSED = None
            raise ContextRejected(text[:300])
        raise


RUN_N = 0
VERBOSE = os.environ.get("BFCL_VERBOSE") == "1"  # dev runs: each model step on stderr


def run_one(model, arm, entry, db):
    """BFCL's inference_multi_turn_FC with an arm's tools: each user turn appended in order, up to STEPS model steps per
    turn, a reply without tool calls (or with arguments that are not a JSON object) ends the turn; each step's calls on
    BFCL's own executor, so the state carries across turns; then BFCL's checker on the calls."""
    import demo_agent as d
    import serve
    import toolgraph as tg
    tg.TRIES, tg.TIMEOUT, tg.LIVE = 5, 180, False  # importing serve.py set the live-request values (2 tries, 30 s)
    global RUN_N
    mu, _ = bfcl()
    RUN_N += 1
    name = f"tgbfcl_{os.getpid()}_{RUN_N}_{model}_{arm}"  # BFCL keys simulator instances by model name and task ID
    tid, cfg, classes = entry["id"], entry["initial_config"], entry["involved_classes"]
    _, inst = mu.execute_multi_turn_func_call([], cfg, classes, name, tid)
    methods = {m for i in inst.values() for m in dir(i) if not m.startswith("_") and callable(getattr(i, m))}
    known = serve.catalog(db) if arm == "toolgraph" else {}
    if arm == "toolgraph":
        tools, msgs = d.META, [{"role": "system", "content": d.SYSTEM.format(extra="To find tools, " + d.TG_NOTE).strip()}]
    elif arm == "official":
        tools, msgs = [fn(n) for n in CATALOG if SERVER[n] in classes], []
    else:
        tools, msgs = ([fn(n) for n in CATALOG] if arm == "all" else []), [{"role": "system", "content": d.SYSTEM.format(extra="").strip()}]
    steps, log, ptok, ctok, nsteps, quit_, error, m = [], [], 0, 0, 0, False, None, {}
    started = time.time()

    def execute(strings):
        """Calls on the simulators, in order; a function of a service the task does not involve is not executed."""
        out, run = [], [s for s, b in strings if b in methods]
        res = iter(mu.execute_multi_turn_func_call(run, cfg, classes, name, tid)[0] if run else [])
        for s, b in strings:
            out.append(next(res) if b in methods else
                       f"Error during execution: {b} belongs to {SERVER[b]}, which is not part of this session.")
        return out

    try:
        for turn in entry["question"]:
            msgs.extend(turn)
            if arm == "flat":
                text = " ".join(x["content"] for x in turn if x["role"] == "user")
                tools = [fn(n.split(".", 1)[1]) for n in list(tg.search(db, text))[:10]]
                log.append({"turn_tools": [t["function"]["name"] for t in tools]})
            turn_steps, count = [], 0
            while True:
                try:
                    r = agent_api({"model": model, "temperature": 0, "messages": msgs, **({"tools": tools} if tools else {})})
                except ContextRejected as e:
                    error, m = "context", {"content": f"[context rejected] {e}"}
                    raise
                u = r.get("usage") or {}
                ptok, ctok, nsteps = ptok + u.get("prompt_tokens", 0), ctok + u.get("completion_tokens", 0), nsteps + 1
                m = r["choices"][0]["message"]
                msgs.append({k: v for k, v in m.items() if k in ("role", "content", "tool_calls") and v is not None})
                calls = m.get("tool_calls") or []
                if VERBOSE:
                    print(f"  turn {len(steps)} step {count}: {[(c['function']['name'], (c['function'].get('arguments') or '')[:120]) for c in calls] or (m.get('content') or '')[:200]}",
                          file=sys.stderr, flush=True)
                if not calls:
                    break
                parsed = []
                for c in calls:
                    try:
                        a = json.loads(c["function"].get("arguments") or "{}")
                    except ValueError:
                        a = None
                    parsed.append((c, a if isinstance(a, dict) else None))
                if any(a is None for _, a in parsed):  # BFCL: the step does not decode, nothing runs, the turn ends
                    for c, a in parsed:
                        msgs.append({"role": "tool", "tool_call_id": c["id"], "content": "Error: the arguments are not a JSON object."})
                    log.append({"step": count, "not_json": [(c["function"].get("arguments") or "")[:300] for c, _ in parsed]})
                    break
                replies, strings = {}, []  # strings: (call string, bare name, tool_call id) of the calls BFCL executes
                for c, a in parsed:
                    n, mark = c["function"]["name"], {}
                    if arm == "toolgraph" and n == "find_tools":
                        try:  # serve.py's MCP loop answers an error, not a crash (a main the catalog lacks)
                            found = serve.find_tools(db, a.get("task", ""), a.get("main"))
                        except ValueError as e:
                            found = [{"error": str(e)}]
                        replies[c["id"]] = json.dumps(found)
                        log.append({"step": count, "tool": "find_tools", "task": a.get("task", ""), "main": a.get("main"),
                                    "found": [f.get("name") for f in found if isinstance(f, dict)]})
                        continue
                    if arm == "toolgraph":
                        direct = n != "call_tool"  # a found tool called by its own name (tolerated, as large_agent.py v2+)
                        target, args = (n, a) if direct else (a.get("name", ""), a.get("arguments") or {})
                        try:
                            full, args = serve.tolerant(known, target, args)
                            if not isinstance(args, dict):
                                raise ValueError("the arguments are not a JSON object")
                            bare = full.split(".", 1)[1]
                        except ValueError as e:
                            replies[c["id"]] = f"Toolgraph: not called. {e}"
                            log.append({"step": count, "tool": str(target)[:80], "refused": str(e)[:200]})
                            continue
                        mark = {"direct": True} if direct else {}
                    else:
                        bare, args = n, a
                        if bare not in CATALOG:
                            replies[c["id"]] = f"Error during execution: no function named {bare}."
                            log.append({"step": count, "tool": bare[:80], "unknown": True})
                            continue
                    if not all(isinstance(k, str) and k.isidentifier() and not keyword.iskeyword(k) for k in args):
                        replies[c["id"]] = "Error during execution: invalid syntax (an argument name is not a Python identifier)."
                        log.append({"step": count, "tool": bare, "bad_argument_name": [str(k)[:80] for k in args]})
                        continue  # BFCL would eval it and fail with a syntax error; not run, not replayed
                    strings.append((call_string(bare, args), bare, c["id"], mark))
                results = execute([(s, b) for s, b, _, _ in strings])
                for (s, b, cid, mark), res in zip(strings, results):
                    replies[cid] = res
                    log.append({"step": count, "call": s[:2000], "error": failed(res),
                                "result": res[:200], **mark})
                turn_steps.append([s for s, b, _, _ in strings if b in methods])  # what BFCL's checker replays
                for c, _ in parsed:
                    text = replies[c["id"]]
                    msgs.append({"role": "tool", "tool_call_id": c["id"],
                                 "content": text if len(text) <= CUT else text[:CUT] + f"\n[cut: {len(text)} characters]"})
                count += 1
                if count > STEPS:
                    quit_ = True
                    break
            steps.append(turn_steps)
            if quit_:
                error = "steps"
                break
    except ContextRejected:
        pass
    finally:
        forget(name)
    passed, etype, emsg = check(entry, steps, name + "_check")
    return {"model": model, "arm": arm, "scenario": tid, "done": passed, "check_error": etype, "check_message": emsg,
            "error": error, "turns": len(steps), "model_steps": nsteps, "steps": steps,
            "errors": sum(1 for x in log if x.get("error") or x.get("refused") or x.get("unknown") or x.get("bad_argument_name")),
            "prompt_tokens": ptok, "completion_tokens": ctok, "seconds": round(time.time() - started), "log": log,
            "reply": (m.get("content") or "")[:300]}


def failed(result):
    """A simulator's error: BFCL's executor text, or a result object with an "error" key (how the simulators report one)."""
    if result.startswith("Error during execution"):
        return True
    try:
        x = json.loads(result)
        return isinstance(x, dict) and "error" in x
    except (ValueError, TypeError):
        return False


def run_retry(model, arm, entry, db):
    """API timeouts: up to 4 tries from the start, 120 s apart (large_agent.py's rule); then None (incomplete)."""
    import toolgraph as tg
    for attempt in range(4):
        try:
            return run_one(model, arm, entry, db)
        except (OSError, RuntimeError) as e:
            if isinstance(e, RuntimeError) and "endpoint unreachable" not in str(e):
                raise
            tg.API_REFUSED, tg.API_DOWN_UNTIL = None, 0
            if attempt == 3:
                return None
            print(f"API {getattr(e, 'code', type(e).__name__)}, redoing {model} {entry['id']} {arm} in 120s", flush=True)
            time.sleep(120)


def append(path, row):
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(row) + "\n")
        f.flush()
        fcntl.flock(f, fcntl.LOCK_UN)


def out_file(model, tag=""):
    return ROOT / f"results/bfcl{'-' + tag if tag else ''}-{model}.jsonl"


def have(f, key=("scenario", "arm")):
    return {tuple(r[k] for k in key) for r in map(json.loads, open(f))} if f.exists() else set()


def connect():
    import relate
    return relate.connect(str(STORE), read_only=True)


def cells(worker, of):
    """(task, model, arm) of worker `worker` of `of`: the test tasks round robin, each task's 6 cells in a fixed order."""
    return [(t, m, a) for t in SPLIT_IDS["test"][worker::of] for m in MODELS for a in ARMS]


def loop(worker, of):
    db, ts = connect(), tasks()
    for tid, model, arm in cells(worker, of):
        f = out_file(model)
        if (tid, arm) in have(f):
            continue
        t = time.time()
        r = run_retry(model, arm, ts[tid], db)
        if r is None:
            print(f"{model} {tid} {arm}: INCOMPLETE (API timeouts, 4 tries)", flush=True)
            continue
        r.update(rep=0)
        append(f, r)
        print(f"w{worker} {model} {tid} {arm}: done {r['done']} turns {r['turns']} steps {r['model_steps']} errors {r['errors']} "
              f"tokens {r['prompt_tokens']}" + (f" {r['error'].upper()}" if r["error"] else "") + f" ({time.time() - t:.0f}s)", flush=True)


def calib_loop(worker, of, model):
    db, ts = None, tasks()  # the official arm reads no store
    f = out_file(model, "calib")
    for tid in SPLIT_IDS["dev"][worker::of]:
        if (tid, "official") in have(f):
            continue
        r = run_retry(model, "official", ts[tid], db)
        if r is None:
            print(f"{model} {tid} official: INCOMPLETE (API timeouts, 4 tries)", flush=True)
            continue
        append(f, r)
        print(f"c{worker} {model} {tid} official: done {r['done']} turns {r['turns']} steps {r['model_steps']} tokens {r['prompt_tokens']}"
              + (f" {r['error'].upper()}" if r["error"] else ""), flush=True)


def selftest():
    """Keyless, no model: the ground truth's own calls pass BFCL's checker on every task; no calls fail every task."""
    ts, bad = tasks(), []
    for tid, e in ts.items():
        ok, *_ = check(e, [[list(turn)] for turn in e["ground_truth"]], f"selftest_gt_{tid}")
        empty, *_ = check(e, [[] for _ in e["ground_truth"]], f"selftest_empty_{tid}")
        if not ok or empty:
            bad.append(f"{tid} (ground truth {'passes' if ok else 'FAILS'}, no calls {'PASS' if empty else 'fail'})")
    print(f"selftest: {len(ts) - len(bad)} of {len(ts)} ok" + (": " + "; ".join(bad) if bad else ""))


# ---------------------------------------------------------------- scoring (keyless)
def rows(tag=""):
    out, seen = [], set()
    for m in MODELS:
        f = out_file(m, tag)
        for i, line in enumerate(open(f) if f.exists() else []):
            r = dict(json.loads(line), key=f"bfcl{'-' + tag if tag else ''}/{m}/{i}")
            if (r["model"], r["scenario"], r["arm"]) not in seen:  # a cell run twice: the first row written counts
                seen.add((r["model"], r["scenario"], r["arm"]))
                out.append(r)
    return out


def line(label, rs, expected):
    n = len(rs)
    if not n:
        return f"{label:30} -"
    return (f"{label:30} {sum(r['done'] for r in rs):3}/{n:<3}" + (f" ({expected - n} incomplete)" if expected > n else "")
            + f"  errors {sum(r['errors'] for r in rs) / n:5.2f}  model steps {sum(r['model_steps'] for r in rs) / n:5.1f}"
            f"  prompt tokens {sum(r['prompt_tokens'] for r in rs) / n:9,.0f}  completion {sum(r['completion_tokens'] for r in rs) / n:6,.0f}")


SETUP = ("cd", "lockDoors", "pressBrakePedal", "authenticate_twitter", "authenticate_travel", "message_login", "ticket_login",
         "trading_login", "get_user_id", "get_symbol_by_name", "get_nearest_airport_by_city")  # setup calls (bench-fit-research.md)


def score():
    rs = rows()
    test, info = SPLIT_IDS["test"], SPLIT_IDS.get("tasks", {})
    per_arm = len(test) * len(MODELS)
    for m in MODELS + ("all models",):
        for a in ARMS:
            print(line(f"{m} {a}", [r for r in rs if r["arm"] == a and m in (r["model"], "all models")],
                       per_arm if m == "all models" else len(test)))
    setup = {t for t in test if info.get(t, {}).get("setup")}
    print(f"tasks whose ground truth has a setup call ({len(setup)} of {len(test)}): " + "  ".join(
        f"{a} {sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] in setup)}/{sum(r['arm'] == a and r['scenario'] in setup for r in rs)}"
        for a in ARMS) + f"; the other tasks: " + "  ".join(
        f"{a} {sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] not in setup)}/{sum(r['arm'] == a and r['scenario'] not in setup for r in rs)}"
        for a in ARMS))
    for cls in CLASSES:
        mine = {t for t in test if cls in info.get(t, {}).get("classes", [])}
        print(f"  {cls:18} ({len(mine):3} tasks) " + "  ".join(
            f"{a} {sum(r['done'] for r in rs if r['arm'] == a and r['scenario'] in mine):3}/{sum(r['arm'] == a and r['scenario'] in mine for r in rs):<3}"
            for a in ARMS))
    print("checker verdicts: " + "; ".join(f"{a} " + ", ".join(
        f"{k.split(':')[-1]} {n}" for k, n in sorted(count(r["check_error"] or "passed" for r in rs if r["arm"] == a).items())) for a in ARMS))
    print("ended by: " + "; ".join(f"{a} " + ", ".join(f"{k} {sum(r['error'] == k for r in rs if r['arm'] == a)}"
                                                      for k in ("steps", "context")) for a in ARMS))
    called = lambda r: {x["call"].split("(", 1)[0] for x in r["log"] if "call" in x and not x.get("error")}
    print("setup calls (added after the run, descriptive): runs missing a setup function their ground truth calls / runs calling one "
          "it does not: " + "  ".join(f"{a} {sum(bool(set(info[r['scenario']]['setup']) - called(r)) for r in rs if r['arm'] == a)}"
                                      f" / {sum(bool((called(r) & set(SETUP)) - set(info[r['scenario']]['setup'])) for r in rs if r['arm'] == a)}"
                                      for a in ARMS))
    tg_rows = [r for r in rs if r["arm"] == "toolgraph"]
    fts = [x for r in tg_rows for x in r["log"] if x.get("tool") == "find_tools"]
    print(f"toolgraph: find_tools calls per run {len(fts) / max(len(tg_rows), 1):.2f}, calls not through call_tool "
          f"{sum(1 for r in tg_rows for x in r['log'] if x.get('direct'))}, refused {sum(1 for r in tg_rows for x in r['log'] if x.get('refused'))}")
    done = {a: sum(r["done"] for r in rs if r["arm"] == a) for a in ARMS}
    n = {a: sum(r["arm"] == a for r in rs) for a in ARMS}
    tok = {a: sum(r["prompt_tokens"] for r in rs if r["arm"] == a) / max(n[a], 1) for a in ARMS}
    incomplete = {a: per_arm - n[a] for a in ARMS}
    valid = all(v <= 6 for v in incomplete.values())
    print(f"claims: incomplete {sum(incomplete.values())} of {3 * per_arm} ({'ok' if valid else 'over 6 in an arm: no claim'}); "
          f"ahead of 10 nearest (toolgraph >= flat + 15): {'met' if valid and done['toolgraph'] >= done['flat'] + 15 else 'not met'} "
          f"({done['toolgraph']} vs {done['flat']}); matches all tools (toolgraph >= all - 5): "
          f"{'met' if valid and done['toolgraph'] >= done['all'] - 5 else 'not met'} ({done['toolgraph']} vs {done['all']}); "
          f"at a third of the tokens (prompt tokens per run <= all's / 3): {'met' if valid and tok['toolgraph'] * 3 <= tok['all'] else 'not met'} "
          f"({tok['toolgraph']:,.0f} vs {tok['all']:,.0f})")
    cal = rows("calib")
    if cal:
        print(line(f"calibration (dev) {CALIB_MODEL} official", cal, len(SPLIT_IDS["dev"]))
              + f"  = {100 * sum(r['done'] for r in cal) / len(cal):.1f}% (BFCL's Qwen3-30B-A3B-Instruct-2507 FC row: 43.5%)")


def count(xs):
    out = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out


def rescore():
    """BFCL's checker again on every logged run's calls; the verdict must equal the logged one."""
    ts, diff, n = tasks(), [], 0
    for tag in ("", "calib", "dev"):
        for r in rows(tag):
            ok, *_ = check(ts[r["scenario"]], r["steps"], f"rescore_{n}")
            n += 1
            if ok != r["done"]:
                diff.append(f"{r['key']} {r['scenario']} {r['arm']}: logged {r['done']}, now {ok}")
    print(f"rescore: {n} runs, {len(diff)} differ" + ("".join(f"\n  {x}" for x in diff) if diff else ""))


PINNED = [  # lines of `score` pinned after the scored run (RESULTS)
    'all models flat                136/300  errors  1.19  model steps  10.5  prompt tokens    19,805  completion  2,152',
    'all models toolgraph            66/300  errors  0.84  model steps  13.0  prompt tokens    79,823  completion  3,543',
    'all models all                 183/300  errors  0.79  model steps  11.0  prompt tokens   168,877  completion  1,650',
    'checker verdicts: flat empty_turn_model_response 31, execution_response_mismatch 34, force_terminated 1, instance_state_mismatch 98, passed 136; toolgraph empty_turn_model_response 93, execution_response_mismatch 35, force_terminated 5, instance_state_mismatch 101, passed 66; all empty_turn_model_response 11, execution_response_mismatch 26, force_terminated 1, instance_state_mismatch 79, passed 183',
    'setup calls (added after the run, descriptive): runs missing a setup function their ground truth calls / runs calling one it does not: flat 54 / 49  toolgraph 46 / 113  all 21 / 81',
    "claims: incomplete 0 of 900 (ok); ahead of 10 nearest (toolgraph >= flat + 15): not met (66 vs 136); matches all tools (toolgraph >= all - 5): not met (66 vs 183); at a third of the tokens (prompt tokens per run <= all's / 3): not met (79,823 vs 168,877)",
    "calibration (dev) qwen3.6-35b-a3b official  33/50   errors  1.00  model steps  11.8  prompt tokens    53,031  completion  2,889  = 66.0% (BFCL's Qwen3-30B-A3B-Instruct-2507 FC row: 43.5%)",
]


def check_committed():
    buf = io.StringIO()
    with redirect_stdout(buf):
        score()
    miss = [p for p in PINNED if p not in buf.getvalue()]
    print("bfcl: ok" if PINNED and not miss else f"bfcl: MISMATCH {miss or 'nothing pinned'}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "catalog":
        build_catalog()
    elif cmd == "split":
        make_split()
    elif cmd == "selftest":
        selftest()
    elif cmd == "dev":
        tid, arm, model = sys.argv[2:5]
        assert tid in SPLIT_IDS["dev"], "dev runs only on the dev tasks (data/bfcl-split.json)"
        r = run_retry(model, arm, tasks()[tid], connect() if arm in ("flat", "toolgraph") else None)
        append(out_file(model, "dev"), r)
        print(json.dumps({k: r[k] for k in ("scenario", "arm", "done", "check_error", "check_message", "error", "turns",
                                            "model_steps", "errors", "prompt_tokens", "seconds")}))
        for x in r["log"]:
            print("  ", json.dumps(x)[:300])
    elif cmd == "calib":
        calib_loop(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4] if len(sys.argv) > 4 else CALIB_MODEL)
    elif cmd == "run":
        loop(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "rescore":
        rescore()
    elif cmd == "score":
        score()
    else:
        check_committed()
