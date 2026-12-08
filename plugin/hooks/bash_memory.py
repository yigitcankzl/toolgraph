#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["relate-db==1.5.0"]
# ///
"""Toolgraph's experience memory for Claude Code's Bash tool: what failed in this project, and what fixed it. Warns, never
blocks.

One Relate store per project, ${CLAUDE_PLUGIN_DATA:-~/.toolgraph}/commands-<sha1(project root)[:12]>.rl:

  (:Command {key, last_ok})                       key: the command's head ("npm test", "pytest", "git push", "python -m pytest")
  (:Command)-[:FAILED]->(:Failure {error, exit, at, session})     the last 5 failures of a command, error = one excerpt line
  (:Command)-[:FIXED_BY {count, last_at}]->(:Command)            A failed, B ran ok, then A ran ok, in one session

Hooks (Bash only; the project root is CLAUDE_PROJECT_DIR, else the payload's cwd):
  PostToolUseFailure  a Failure (Claude Code reports a non-zero exit here; the error starts "Exit code N"); is_interrupt
                      and run_in_background calls are skipped
  PostToolUse         A ok after A failed in this session: FIXED_BY from A to the most recent other command that ran ok
                      since that failure (no such command: A.last_ok, the failure is resolved). The store is opened only
                      then, or when PreToolUse warned about A in this session; plain successes touch the session file only
  PreToolUse          one additionalContext line: A's FIXED_BY edges (skipped when the fix is in the same command line),
                      else its latest failure, if it came after A's last success and from another session
  SessionStart        one line naming the learned fixes; session files older than 7 days are removed

Read-only noise (ls, cat, grep, git status, ...) is never a failure or a fix. The session trail (successes, pending
failures, warned keys) is <data>/bash-sessions/<session_id>.json. One flock per project store (<store>.lock): shared to
read, exclusive to write; waits at most LOCK_WAIT s. Any error, a lock timeout included: exit 0, no output.

  python plugin/hooks/bash_memory.py < payload.json     # what Claude Code runs
  python plugin/hooks/bash_memory.py check              # self-test (guard.py check runs it)
"""
import fcntl
import hashlib
import json
import os
import re
import shlex
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

LOCK_WAIT = 6.0  # under the hook's 10 s timeout (hooks.json); 3 s ran out with 12 hooks at once on 2 busy cores
KEEP_FAILURES = 5
NOISE = set("""ls ll la dir cat bat head tail less more pwd echo printf cd pushd popd which whereis type command wc grep egrep fgrep rg
ag ack find fd tree stat file du df date whoami id uname printenv true false sleep clear history man help diff cmp sort uniq
cut tr jq yq awk column xxd hexdump od readlink realpath basename dirname test [ export set unset source . alias wait jobs ps
pgrep top htop free nproc lsof hostname tput uptime""".split())
GIT_READ = set("status log diff show branch remote rev-parse blame ls-files describe shortlog reflog config grep tag stash-list".split())
WRAPPERS = {"sudo", "time", "nohup", "env", "nice", "timeout", "exec", "command", "stdbuf", "ionice"}
SUB = set("""git npm pnpm yarn bun cargo go uv uvx pip poetry pdm hatch rye docker podman kubectl make gradle gradlew mvn dotnet gh
terraform helm brew apt apt-get dnf rustup conda mamba mix bundle rake composer swift flutter dart just nx turbo deno npx pnpx bunx
systemctl tox nox""".split())
SUB2 = {"run", "exec", "x", "dlx", "tool", "compose", "workspace"}  # npm run build, uv run pytest, docker compose up
INTERP = {"python", "node", "bash", "sh", "zsh", "ruby", "perl", "php"}
SEPS = {"&&", "||", ";", "&", ";;", "(", ")", "|", "|&"}
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
TYPED = re.compile(r"\b(?:[A-Z]\w*)?(?:Error|Exception)\b:?\s*.*")  # ModuleNotFoundError: ..., Error: Cannot find module ...
WORDY = re.compile(r"(?i)\b(error|cannot|can't|could not|not found|no such|fatal|failed|denied|missing|unknown|undefined|refused)\b")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def data_dir():
    return Path(os.environ.get("CLAUDE_PLUGIN_DATA") or Path.home() / ".toolgraph")


def project_root(hook):
    return str(Path(os.environ.get("CLAUDE_PROJECT_DIR") or hook.get("cwd") or os.getcwd()).resolve())


def store_path(root):
    return data_dir() / f"commands-{hashlib.sha1(root.encode()).hexdigest()[:12]}.rl"


# ---- the command key

def _tokens(command):
    """Shell tokens of the command, operators apart; a heredoc's body is dropped (only its first line counts)."""
    lines = []
    for line in str(command).splitlines():
        lines.append(line)
        if "<<" in line:
            break
    text = " ; ".join(lines)
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        return list(lex)
    except ValueError:  # an unclosed quote
        return text.split()


def _head(tok):
    name = Path(tok).name
    name = re.sub(r"^(python|pip)3(\.\d+)?$", r"\1", name)
    return name


def segment_key(words):
    """The key of one simple command (its words), or None for read-only noise and empty segments.
    ponytail: a fixed table of wrappers and subcommand tools; an unknown tool keys on its name alone, and
    `bash -c '...'` keys as "bash -c", not as the inner command."""
    words = [w for w in words if not re.fullmatch(r"[A-Za-z_]\w*=.*", w)] if words else []  # FOO=1 npm test
    while words and _head(words[0]) in WRAPPERS:
        words.pop(0)
        while words and (words[0].startswith("-") or re.fullmatch(r"[A-Za-z_]\w*=.*|[\d.]+[smhd]?", words[0])):
            words.pop(0)  # env FOO=1, nice -n 10, timeout 60
    if not words:
        return None
    head = _head(words[0])
    if not re.fullmatch(r"[\w.+-]+", head) or head in NOISE or head.startswith("$"):
        return None
    rest = words[1:]
    if head in SUB:
        parts, i = [head], 0
        while i < len(rest) and len(parts) < 3:
            w = rest[i]
            if head == "git" and w in ("-C", "-c"):
                i += 2
                continue
            if w.startswith(("-", "+")):
                i += 1
                continue
            if not re.fullmatch(r"[A-Za-z][\w:.@-]*", w):
                break
            parts.append(w)
            if parts[-1] not in SUB2:
                break
            i += 1
        if head == "git" and len(parts) > 1 and parts[1] in GIT_READ:
            return None
        return " ".join(parts)
    if head in INTERP:
        for i, w in enumerate(rest):
            if w in ("-m", "-c", "-e"):  # python -m pytest; python -c, node -e, bash -c: the code is not keyed
                return f"{head} -m {Path(rest[i + 1]).name}" if w == "-m" and i + 1 < len(rest) else f"{head} {w}"
            if not w.startswith("-"):
                return f"{head} {Path(w).name}"
        return head
    if head == "sed" and not any(w.startswith("-i") for w in rest):  # sed -i edits: may be a fix
        return None
    return head


def command_keys(command):
    """The keys of each simple command in the line (the first command of each pipeline), noise left out, in order."""
    keys, seg, piped = [], [], False
    for tok in _tokens(command) + [";"]:
        if tok in SEPS:
            if not piped:
                k = segment_key(seg)
                if k:
                    keys.append(k)
            seg, piped = [], tok in ("|", "|&")
        elif not piped:
            seg.append(tok)
    return keys


def command_key(command):
    """ponytail: the last non-noise command of the line is the one the outcome is charged to (`cd web && npm test` ->
    npm test). With `a && b`, a failure of a is charged to b; with `a | b`, the exit code is b's but the key is a's."""
    keys = command_keys(command)
    return keys[-1][:80] if keys else None


def excerpt(error):
    """One line of the error: the last typed error (ModuleNotFoundError: ...), else the first line with an error word,
    else the last line; 'Exit code N' and an 'Error:' prefix dropped."""
    lines = [ANSI.sub("", ln).strip() for ln in str(error or "").splitlines()]
    lines = [ln for ln in lines if ln and not re.fullmatch(r"Exit code -?\d+", ln)]
    typed = [m.group(0) for m in (TYPED.search(ln) for ln in lines) if m]
    line = typed[-1] if typed else next((ln for ln in lines if WORDY.search(ln)), lines[-1] if lines else "")
    line = re.sub(r"^(npm ERR!|ERROR:?|Error:|error:)\s*", "", " ".join(line.split()))
    return line[:140]


def exit_code(error):
    m = re.match(r"\s*Exit code (-?\d+)", str(error or ""))
    return int(m.group(1)) if m else None


# ---- storage

@contextmanager
def locked(store, shared=False):
    store.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(f"{store}.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        end = time.monotonic() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > end:
                    raise TimeoutError(store)
                time.sleep(0.01)
        yield
    finally:
        os.close(fd)  # releases the lock


@contextmanager
def opened(store, read_only=False):
    import relate  # here: a plain success never pays for it
    db = relate.connect(str(store), read_only=read_only)
    try:
        yield db
    finally:
        db.close()


def trail_path(session):
    return data_dir() / "bash-sessions" / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', session)}.json"


def load_trail(session):
    p = trail_path(session)
    try:
        t = json.loads(p.read_text())
    except (OSError, ValueError):
        t = {}
    return {"ok": t.get("ok", []), "pending": t.get("pending", {}), "warned": t.get("warned", [])}


def save_trail(session, trail):
    p = trail_path(session)
    p.parent.mkdir(parents=True, exist_ok=True)
    trail["ok"] = trail["ok"][-40:]
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(trail))
    os.replace(tmp, p)


FAIL = """MERGE (c:Command {key: $k}) CREATE (c)-[:FAILED]->(:Failure {error: $e, exit: $x, at: $at, session: $s})"""
PRUNE = """MATCH (:Command {key: $k})-[:FAILED]->(f:Failure) WITH f ORDER BY f.at DESC SKIP $n DETACH DELETE f"""
FIXED = """MERGE (a:Command {key: $a}) MERGE (b:Command {key: $b}) MERGE (a)-[e:FIXED_BY]->(b)
SET e.count = coalesce(e.count, 0) + 1, e.last_at = $at, a.last_ok = $at"""
RESOLVED = "MATCH (a:Command {key: $a}) SET a.last_ok = $at"
FIXES = """MATCH (a:Command {key: $k})-[e:FIXED_BY]->(b:Command) RETURN b.key AS b, e.count AS n ORDER BY n DESC, e.last_at DESC LIMIT 3"""
LAST = """MATCH (c:Command {key: $k})-[:FAILED]->(f:Failure) RETURN f.error AS e, f.exit AS x, f.at AS at, f.session AS s,
c.last_ok AS ok ORDER BY at DESC LIMIT 1"""
ALL_FIXES = """MATCH (a:Command)-[e:FIXED_BY]->(b:Command) RETURN a.key AS a, b.key AS b, e.count AS n
ORDER BY n DESC, e.last_at DESC LIMIT 5"""


def times(n):
    return "once" if n == 1 else f"{n} times"


# ---- the hooks

def pre(store, session, command):
    """PreToolUse: one line or None."""
    keys = command_keys(command)
    key = keys[-1][:80] if keys else None
    if not key or not store.exists():
        return None
    with locked(store, shared=True), opened(store, read_only=True) as db:
        fixes = [r for r in db.execute(FIXES, {"k": key}) if r["b"] not in keys]
        last = next(iter(db.execute(LAST, {"k": key})), None)
    err = f" ({last['e'] or 'exit ' + str(last['x'])})" if last else ""
    if fixes:
        how = "; ".join(f"`{r['b']}` fixed it ({times(r['n'])})" for r in fixes[:2])
        return f"Toolgraph: `{key}` failed here before{err}; {how}."
    if last and last["s"] != session and (last["ok"] is None or last["at"] > last["ok"]):
        with locked(store):  # so its next success marks the failure resolved
            trail = load_trail(session)
            trail["warned"] = sorted(set(trail["warned"]) | {key})
            save_trail(session, trail)
        return f"Toolgraph: `{key}` failed here last time{err}."
    return None


def failed(store, session, command, error):
    key = command_key(command)
    if not key:
        return
    at = now()
    with locked(store):
        with opened(store) as db:
            db.execute(FAIL, {"k": key, "e": excerpt(error), "x": exit_code(error), "at": at, "s": session})
            db.execute(PRUNE, {"k": key, "n": KEEP_FAILURES})
        trail = load_trail(session)
        trail["pending"][key] = at  # the latest failure: what ran before it fixed nothing
        save_trail(session, trail)


def succeeded(store, session, command):
    key = command_key(command)
    if not key:
        return
    at = now()
    with locked(store):
        trail = load_trail(session)
        since = trail["pending"].pop(key, None)
        warned = key in trail["warned"]
        trail["warned"] = [k for k in trail["warned"] if k != key]
        # ponytail: the fix is the most recent other command that ran ok since the failure, nothing more causal; an
        # Edit between them, or several commands that fixed it together, are invisible, and a command that ran after
        # the real fix (a build before the test) takes the credit.
        fixer = next((k for k, t in reversed(trail["ok"]) if t > since and k != key), None) if since else None
        if since or warned:
            with opened(store) as db:
                db.execute(FIXED if fixer else RESOLVED, {"a": key, "b": fixer, "at": at} if fixer else {"a": key, "at": at})
        trail["ok"].append([key, at])
        save_trail(session, trail)


def session_start(store):
    sessions = data_dir() / "bash-sessions"
    if sessions.exists():
        for p in sessions.glob("*.json"):
            if time.time() - p.stat().st_mtime > 7 * 86400:
                p.unlink(missing_ok=True)
    if not store.exists():
        return None
    with locked(store, shared=True), opened(store, read_only=True) as db:
        rows = list(db.execute(ALL_FIXES))
    if not rows:
        return None
    return "Toolgraph, Bash fixes learned in this project: " + "; ".join(
        f"`{r['a']}` failed, `{r['b']}` fixed it ({times(r['n'])})" for r in rows) + "."


def run(hook):
    """The hook's JSON output for one payload, or None."""
    event, session = hook.get("hook_event_name"), str(hook.get("session_id") or "none")
    store = store_path(project_root(hook))
    if event == "SessionStart":
        text = session_start(store)
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}} if text else None
    if hook.get("tool_name") != "Bash":
        return None
    args = hook.get("tool_input") or {}
    command = str(args.get("command") or "")
    if not command.strip():
        return None
    if event == "PreToolUse":
        line = pre(store, session, command)
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": line}} if line else None
    if args.get("run_in_background"):  # the outcome is not known yet
        return None
    if event == "PostToolUseFailure":
        if not hook.get("is_interrupt"):
            failed(store, session, command, hook.get("error"))
    elif event == "PostToolUse":
        r = hook.get("tool_response")
        if isinstance(r, str) and exit_code(r) not in (None, 0):  # a failure reported to PostToolUse (managed hooks)
            failed(store, session, command, r)
        elif not (isinstance(r, dict) and r.get("interrupted")):
            succeeded(store, session, command)
    return None


# ---- self-test

def check():
    import shutil
    import subprocess
    import tempfile
    from concurrent.futures import ThreadPoolExecutor
    saved = {k: os.environ.get(k) for k in ("CLAUDE_PLUGIN_DATA", "CLAUDE_PROJECT_DIR")}
    tmp = Path(tempfile.mkdtemp(prefix="tg-bash-"))
    os.environ["CLAUDE_PLUGIN_DATA"], os.environ["CLAUDE_PROJECT_DIR"] = str(tmp / "data"), str(tmp / "proj")
    store = store_path(str((tmp / "proj").resolve()))
    ms = {}

    def hook(event, command=None, session="s1", **extra):
        payload = {"hook_event_name": event, "session_id": session, "cwd": str(tmp / "proj"), **extra}
        if command is not None:
            payload |= {"tool_name": "Bash", "tool_input": {"command": command}}
        t0 = time.perf_counter()
        out = run(payload)
        ms.setdefault(event, []).append((time.perf_counter() - t0) * 1000)
        return (out or {}).get("hookSpecificOutput", {}).get("additionalContext")

    def fail(command, session, error):
        return hook("PostToolUseFailure", command, session, error=error, is_interrupt=False)

    def ok(command, session):
        return hook("PostToolUse", command, session, tool_response={"stdout": "", "stderr": "", "interrupted": False, "isImage": False})

    def graph(q):
        with opened(store, read_only=True) as db:
            return [dict(zip(r.keys(), [r[k] for k in r.keys()])) for r in db.execute(q)]

    try:
        # the key: args, paths, env assignments and wrappers dropped; noise is None
        for cmd, key in [("npm test -- --watch=false", "npm test"), ("cd web && CI=1 npm test", "npm test"), ("pytest -x tests/", "pytest"),
                         ("git -C /r push origin main", "git push"), ("npm run build --prod", "npm run build"),
                         ("uv run pytest -q", "uv run pytest"), (".venv/bin/python3 -m pytest", "python -m pytest"),
                         ("python3.11 eval/run.py --n 3", "python run.py"), ("sudo -E timeout 60 cargo +nightly build", "cargo build"),
                         ("./check.sh 2>&1 | tail -5", "check.sh"), ("ls -la", None), ("git status", None), ("grep -r 'a|b' .", None),
                         ("cat <<EOF > f.txt\nnpm test\nEOF", None), ("sed -n 1,5p f", None), ("docker compose up -d", "docker compose up")]:
            assert command_key(cmd) == key, (cmd, command_key(cmd), key)
        assert excerpt("Exit code 1\nTraceback (most recent call last):\n  File \"x.py\", line 1\nModuleNotFoundError: No module named 'relate'") \
            == "ModuleNotFoundError: No module named 'relate'"
        npm_err = "Exit code 1\n\n> app@1.0.0 test\n> vitest\n\nError: Cannot find module 'vitest'\nRequire stack:\n- /p/x.js"
        assert excerpt(npm_err) == "Cannot find module 'vitest'" and exit_code(npm_err) == 1
        # an empty store: nothing, and SessionStart says nothing
        assert hook("PreToolUse", "npm test", "s1") is None and hook("SessionStart", source="startup") is None
        # npm test fails, noise and npm install run ok, then npm test runs ok: FIXED_BY npm test -> npm install
        assert fail("npm test", "s1", npm_err) is None
        for c in ("ls -la", "git status", "npm install", "cat package.json", "git diff"):
            ok(c, "s1")
        ok("npm test", "s1")
        assert graph("MATCH (a:Command)-[e:FIXED_BY]->(b:Command) RETURN a.key AS a, b.key AS b, e.count AS n") == \
            [{"a": "npm test", "b": "npm install", "n": 1}]
        assert {r["k"] for r in graph("MATCH (c:Command) RETURN c.key AS k")} == {"npm test", "npm install"}  # noise ignored
        # a later session: PreToolUse on npm test gets the line
        line = "Toolgraph: `npm test` failed here before (Cannot find module 'vitest'); `npm install` fixed it (once)."
        assert hook("PreToolUse", "npm test -- --run", "s2") == line, hook("PreToolUse", "npm test -- --run", "s2")
        assert hook("PreToolUse", "cd web && npm test", "s2") == line
        assert hook("PreToolUse", "npm install && npm test", "s2") is None  # the fix is already in the command line
        fail("npm test", "s2", npm_err)
        ok("npm install", "s2")
        ok("npm test", "s2")
        assert hook("PreToolUse", "npm test", "s3") == line.replace("(once)", "(2 times)")
        # a command that ran ok before the failure is no fix: make test fails, then passes with nothing between
        ok("make lint", "s3")
        fail("make test", "s3", "Exit code 2\nmake: *** [test] Error 2")
        ok("make test", "s3")
        assert not graph("MATCH (:Command {key: 'make test'})-[e:FIXED_BY]->() RETURN e.count AS n")
        # a failure with no fix: the next session gets "failed here last time"; the same session does not (it saw it)
        fail("pytest -x tests/", "s4", "Exit code 1\nE   ModuleNotFoundError: No module named 'relate'\n1 error in 0.1s")
        assert hook("PreToolUse", "pytest", "s4") is None
        assert hook("PreToolUse", "pytest tests/test_a.py", "s5") == \
            "Toolgraph: `pytest` failed here last time (ModuleNotFoundError: No module named 'relate')."
        ok("pytest", "s5")  # after the warning it passes: resolved, so the next session hears nothing
        assert hook("PreToolUse", "pytest", "s6") is None
        # unrelated commands, noise, interrupts, background runs and other tools: nothing, nothing recorded
        assert hook("PreToolUse", "cargo build", "s6") is None and hook("PreToolUse", "ls", "s6") is None
        fail("grep -q foo bar.txt", "s6", "Exit code 1")
        hook("PostToolUseFailure", "cargo build", "s6", error="Interrupted", is_interrupt=True)
        hook("PostToolUseFailure", "x", "s6", tool_input={"command": "cargo test", "run_in_background": True}, tool_name="Bash", error="Exit code 1")
        assert run({"hook_event_name": "PreToolUse", "session_id": "s6", "tool_name": "Read", "tool_input": {"file_path": "/x"}}) is None
        assert not graph("MATCH (c:Command) WHERE c.key IN ['grep', 'cargo build', 'cargo test'] RETURN c.key AS k")
        # SessionStart names the learned fixes
        assert hook("SessionStart", source="startup") == \
            "Toolgraph, Bash fixes learned in this project: `npm test` failed, `npm install` fixed it (2 times)."
        # concurrency: 6 writers and 6 readers at once, each its own process, all exit 0, every failure recorded
        payloads = [{"hook_event_name": "PostToolUseFailure", "session_id": f"c{i}", "tool_name": "Bash",
                     "tool_input": {"command": f"make t{i}"}, "error": f"Exit code 2\nerror: t{i} broke"} for i in range(6)]
        payloads += [{"hook_event_name": "PreToolUse", "session_id": "c9", "tool_name": "Bash", "tool_input": {"command": "npm test"}}] * 6

        def proc(p):
            t0 = time.perf_counter()
            r = subprocess.run([sys.executable, __file__], input=json.dumps(p), capture_output=True, text=True, timeout=60)
            return r, (time.perf_counter() - t0) * 1000

        with ThreadPoolExecutor(12) as ex:
            got = list(ex.map(proc, payloads))
        assert all(r.returncode == 0 and not r.stderr for r, _ in got), [r.stderr for r, _ in got]
        assert all(line.replace("(once)", "(2 times)") in r.stdout for r, _ in got[6:]), [r.stdout for r, _ in got[6:]]
        n = graph("MATCH (c:Command)-[:FAILED]->(f:Failure) WHERE c.key STARTS WITH 'make t' AND c.key <> 'make test' RETURN count(f) AS n")
        assert n == [{"n": 6}], n
        # a store locked past LOCK_WAIT: the hook gives up (__main__ turns any error into exit 0, no output)
        global LOCK_WAIT
        wait, LOCK_WAIT = LOCK_WAIT, 0.2
        with locked(store):
            try:
                run(payloads[0])
                raise AssertionError("no timeout")
            except TimeoutError:
                pass
        LOCK_WAIT = wait
        # latency: each hook as Claude Code runs it, a fresh process (interpreter, import, lock, store), sequential
        wall = {}
        for p in [{"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "npm test"}},
                  {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "npm run build"},
                   "tool_response": {"stdout": "", "interrupted": False}},
                  {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "tool_input": {"command": "npm run lint"},
                   "error": "Exit code 1\nerror: lint"},
                  {"hook_event_name": "SessionStart", "source": "startup"}] * 3:
            wall.setdefault(p["hook_event_name"], []).append(proc({**p, "session_id": "lat"})[1])
        med = {e: sorted(v)[len(v) // 2] for e, v in wall.items()}
        assert max(med.values()) < 1000, med  # loose: a loaded machine must not fail the check; the numbers are printed
        print("bash memory check: ok, process per hook (median ms): " + ", ".join(f"{e} {v:.0f}" for e, v in med.items())
              + f"; in process {min(min(v) for v in ms.values()):.0f}-{max(max(v) for v in ms.values()):.0f} ms")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        check()
        sys.exit(0)
    try:
        out = run(json.load(sys.stdin))
        if out:
            print(json.dumps(out))
    except Exception:
        pass  # never break the session
    sys.exit(0)
