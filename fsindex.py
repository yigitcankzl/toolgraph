"""File contents as graph data (TOOLGRAPH_FSINDEX=on; PREREG "File contents in the graph"): the text files a file server
can reach, line by line, in a small Relate store per session, so one call finds every file and line that mentions
something and counts them exactly; a file server's own search usually matches file names only.

  (:Dir {server, path})-[:CONTAINS]->(:Dir|:File {server, path, name, lines})-[:HAS_LINE]->(:Line {n, text})
  a full-text index on Line.text; (:Session)-[:READ]->(:File) for the files this session has read

Relate ships the same shape as its first-party `fs-to-graph` extension ("one (:File) per file, [:CONTAINS] the tree,
fulltext over names and contents"); it is a `relate run` CLI extension installed from Relate's signed channel, not part of
the relate-db Python package, so this module builds the same graph through the file server's own tools.

A file server is one whose tools list the allowed directories, list a directory and read a file as text (found from the
tools' names and input schemas, never from a task). On first use (a find_tools answer with a tool of that server, or the
first grep_files call) its allowed directories are walked through those tools: every file up to 1 MB that reads as text
(no NUL character; known binary extensions are not read) becomes lines; .git and node_modules folders are skipped. A
write through that server (ledger.Ledger.effects: write / edit / move / create ...) re-reads the paths it wrote and drops
the ones it moved away. Shown: one tool, grep_files (pattern, words or regex; every matching file with its count of
matching lines and occurrences, the lines themselves up to a cap, and which of those files this session has read), one
short line in find_tools' answer once per server, and after a read, one coverage line about the last search ("matches in
23 files; you have read 4 of them; not read yet: ..."). No agent turn, no LLM call; the index's own reads are not agent
calls (counted in `calls`).
"""
import json
import os
import re
import shutil
import tempfile
import threading
import time

import relate

import facts
import memory

MAX_BYTES = 1_000_000  # files over 1 MB are listed, not read
SKIP_DIRS = {".git", "node_modules"}
BINARY = {"png", "jpg", "jpeg", "gif", "bmp", "ico", "webp", "tif", "tiff", "pdf", "zip", "gz", "tgz", "bz2", "xz", "7z", "rar",
          "tar", "so", "dll", "dylib", "exe", "bin", "o", "a", "class", "jar", "pyc", "whl", "pt", "pth", "ckpt", "safetensors",
          "npy", "npz", "pkl", "pickle", "h5", "hdf5", "onnx", "mp3", "mp4", "wav", "ogg", "flac", "avi", "mov", "mkv", "webm",
          "woff", "woff2", "ttf", "otf", "eot", "sqlite", "db", "ply", "glb", "obj", "stl", "docx", "xlsx", "pptx", "doc", "xls"}
SHOW_LINES, SHOW_FILES, LINE_CHARS, BUDGET = 200, 100, 200, 16000  # what one grep_files answer shows (the counts are always whole)
SIZE = re.compile(r"^\[FILE\]\s+(.+?)\s+(\d+(?:\.\d+)?)\s*(B|KB|MB|GB|TB)\s*$")
UNIT = {"B": 1, "KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3, "TB": 1024 ** 4}

GREP = {"name": "grep_files", "description": (
    "Search the contents of every text file the file server can reach (Toolgraph's index, kept current after writes). "
    "Returns every matching file with its exact count of matching lines and occurrences, then the matching lines "
    "(path, line number, text; the first 200 are shown, the counts always cover all of them), and which of those files "
    "you have read. Use it to find every file that mentions something, or to count exactly, instead of reading files "
    "one by one: the file server's search_files matches file names only."),
    "inputSchema": {"type": "object", "properties": {
        "pattern": {"type": "string", "description": "Text to find in lines (exact text, or a regular expression with regex: true)"},
        "words": {"type": "array", "items": {"type": "string"},
                  "description": "Instead of pattern: lines containing any of these whole words, in any case (full-text index)"},
        "path": {"type": "string", "description": "Optional: only files under this folder (or this one file)"},
        "regex": {"type": "boolean", "description": "pattern is a regular expression"},
        "ignore_case": {"type": "boolean", "description": "match pattern in any case"}}}}


def providers(tools_of):
    """{server: (roots tool, listing tool, read tool)} for servers whose tools list the allowed directories, list a
    directory (by path) and read one file as text (by path)."""
    by = {}
    for name, (desc, schema) in tools_of.items():
        server, _, tool = name.partition(".")
        by.setdefault(server, []).append((tool.lower(), name, set((schema or {}).get("properties") or {})))
    out = {}
    for server, tools in by.items():
        roots = [n for t, n, p in tools if "allowed" in t and "director" in t]
        lists = sorted([(("size" not in t), n) for t, n, p in tools if t.startswith("list") and "director" in t and "path" in p
                        and "allowed" not in t])
        reads = sorted([(("text" not in t), n) for t, n, p in tools if t.startswith("read") and "file" in t and "path" in p
                        and not any(w in t for w in ("media", "image", "multiple", "binary"))])
        if roots and lists and reads:
            out[server] = (roots[0], lists[0][1], reads[0][1])
    return out


class FsIndex:
    def __init__(self, call, tools_of, keep=None, servers=None):
        """call(server.tool, args) -> MCP result; tools_of: {server.tool: (description, input schema)}; keep: a store path
        to keep the graph in (else a temp one); servers: the servers this host runs (None: any)."""
        self.call = call
        self.providers = {s: p for s, p in providers(tools_of).items() if servers is None or s in servers}
        self.keep = keep
        self.dir = None if keep else tempfile.mkdtemp(prefix="tg-fsindex-")
        self.db = memory.Owned(lambda: relate.connect(keep or os.path.join(self.dir, "fsindex.rl")))
        self.db.execute("CREATE FULLTEXT INDEX line_text IF NOT EXISTS FOR (l:Line) ON EACH [l.text]")
        self.db.execute("CREATE INDEX file_path IF NOT EXISTS FOR (f:File) ON (f.path)")
        self.db.execute("CREATE INDEX dir_path IF NOT EXISTS FOR (d:Dir) ON (d.path)")
        self.db.execute("MERGE (:Session {id: 1})")
        self.indexed, self.broken, self.noted = set(), set(), set()
        self.roots, self.skipped = {}, {}  # server -> [allowed dirs]; server -> {"large": n, "binary": n} (counted as read)
        self.large, self.binary = [], []  # paths over 1 MB, binary paths (what grep_files says it did not search)
        self.calls, self.seconds, self.greps, self.coverage_lines, self.i = 0, 0.0, 0, 0, 0
        self.last = None  # the last search: (label, [file paths])
        self.lock = threading.RLock()

    def close(self):
        self.db.close()
        if self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)

    # ---------------------------------------------------------------- building the index
    def _ask(self, tool, args):
        self.calls += 1
        try:
            out = self.call(tool, args)
        except Exception:
            return None
        text = facts.text_of(out)
        return None if facts.is_error(out, text) else text

    def ensure(self, server=None):
        """Index the server (every file server, if None) unless done; True if at least one index is there."""
        with self.lock:
            for s in ([server] if server else list(self.providers)):
                if s in self.providers and s not in self.indexed and s not in self.broken:
                    t = time.time()
                    ok = self._index(s)
                    self.seconds += time.time() - t
                    (self.indexed if ok else self.broken).add(s)
            return bool(self.indexed)

    def _index(self, server):
        roots_tool = self.providers[server][0]
        text = self._ask(roots_tool, {})
        roots = [os.path.normpath(x.strip()) for x in (text or "").splitlines() if x.strip().startswith("/")]
        if not roots:
            return False
        self.roots[server], self.skipped[server] = roots, {"large": 0, "binary": 0}
        for root in roots:
            self.db.execute("MERGE (d:Dir {server: $s, path: $p}) SET d.root = true", {"s": server, "p": root})
            self._walk(server, root)
        return True

    def _listing(self, server, path):
        """[(name, is_dir, bytes or None)] of a folder, or None if it is not one."""
        tool = self.providers[server][1]
        text = self._ask(tool, {"path": path})
        if text is None:
            return None
        out = []
        for line in text.splitlines():
            if m := SIZE.match(line.rstrip()):
                out.append((m.group(1), False, float(m.group(2)) * UNIT[m.group(3)]))
            elif line.startswith("[DIR]"):
                out.append((line[5:].strip(), True, None))
            elif line.startswith("[FILE]"):
                out.append((line[6:].strip(), False, None))
        return out

    def _walk(self, server, top):
        """Every folder under top through the listing tool, every file through the read tool, stored in a few batches."""
        todo, dirs, files = [top], [], []
        while todo:
            d = todo.pop()
            for name, is_dir, size in self._listing(server, d) or []:
                p = os.path.join(d, name)
                if is_dir and name not in SKIP_DIRS:
                    dirs.append({"d": d, "p": p})
                    todo.append(p)
                elif not is_dir and (f := self._file(server, p, size)):
                    files.append(f)
        self._store(server, dirs, files)

    def _file(self, server, path, size=None):
        """One file as a record {p, d, n, t (text or None)}: read unless it is over 1 MB or binary; None if it can't be read."""
        name = os.path.basename(path)
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        sk = self.skipped.setdefault(server, {"large": 0, "binary": 0})
        text = None
        if size is not None and size > MAX_BYTES:
            sk["large"] += 1
            self.large.append(path)
        elif ext in BINARY:
            sk["binary"] += 1
            self.binary.append(path)
        else:
            text = self._ask(self.providers[server][2], {"path": path})
            if text is None:  # gone, or not readable: not in the index
                return None
            if "\x00" in text:
                sk["binary"], text = sk["binary"] + 1, None
                self.binary.append(path)
            elif len(text.encode(errors="replace")) > MAX_BYTES:
                sk["large"], text = sk["large"] + 1, None
                self.large.append(path)
        return {"p": path, "d": os.path.dirname(path), "n": name, "t": text}

    def _store(self, server, dirs, files):
        """Folders and files into the graph (a file's old node and lines replaced), lines in batches of 5,000."""
        self.db.execute("UNWIND $x AS x MERGE (a:Dir {server: $s, path: x.d}) MERGE (b:Dir {server: $s, path: x.p}) MERGE (a)-[:CONTAINS]->(b)",
                        {"s": server, "x": dirs})
        self.db.execute("UNWIND $p AS p MATCH (f:File {server: $s, path: p}) OPTIONAL MATCH (f)-[:HAS_LINE]->(l:Line) DETACH DELETE l, f",
                        {"s": server, "p": [f["p"] for f in files]})
        lines = []
        for f in files:
            ls = f["t"].replace("\r\n", "\n").split("\n") if f["t"] is not None else []
            if ls and ls[-1] == "" and f["t"].endswith("\n"):
                ls.pop()
            f["k"] = len(ls)
            lines += [{"p": f["p"], "n": i, "t": t} for i, t in enumerate(ls, 1)]
        self.db.execute("UNWIND $x AS x MERGE (d:Dir {server: $s, path: x.d}) CREATE (d)-[:CONTAINS]->(:File {server: $s, path: x.p, "
                        "name: x.n, lines: x.k, text: x.t IS NOT NULL})", {"s": server, "x": files})
        for k in range(0, len(lines), 5000):
            self.db.execute("UNWIND $l AS x MATCH (f:File {server: $s, path: x.p}) CREATE (f)-[:HAS_LINE]->(:Line {n: x.n, text: x.t})",
                            {"s": server, "l": lines[k:k + 5000]})

    def _refresh(self, server, path, gone=False):
        """After a write: drop what the graph had at or under path, then read it again (a file, or a folder walked)
        unless it was moved away or deleted."""
        self.db.execute("MATCH (n {server: $s}) WHERE (n:File OR n:Dir) AND (n.path = $p OR n.path STARTS WITH $q) AND n.root IS NULL "
                        "OPTIONAL MATCH (n)-[:HAS_LINE]->(l:Line) DETACH DELETE l, n", {"s": server, "p": path, "q": path.rstrip("/") + "/"})
        inside = lambda x: x == path or x.startswith(path.rstrip("/") + "/")
        self.large, self.binary = [x for x in self.large if not inside(x)], [x for x in self.binary if not inside(x)]
        if gone:
            return
        items = self._listing(server, path)
        if items is not None:
            self.db.execute("MERGE (a:Dir {server: $s, path: $d}) MERGE (b:Dir {server: $s, path: $p}) MERGE (a)-[:CONTAINS]->(b)",
                            {"s": server, "d": os.path.dirname(path), "p": path})
            self._walk(server, path)
        elif f := self._file(server, path):
            self._store(server, [], [f])

    def _abs(self, server, p):
        p = os.path.normpath(str(p))
        if os.path.isabs(p):
            return p
        for r in self.roots.get(server, []):
            return os.path.normpath(os.path.join(r, p))
        return p

    # ---------------------------------------------------------------- what the agent sees
    def for_answer(self, found, task=""):
        """One short line, once per file server, when find_tools' answer has a tool of that server; else None."""
        servers = [s for s in dict.fromkeys(t["name"].split(".", 1)[0] for t in found if "." in t.get("name", ""))
                   if s in self.providers and s not in self.noted]
        parts = []
        for s in servers:
            if self.ensure(s) and s in self.indexed:
                self.noted.add(s)
                n = self._count(s)
                parts.append(f"{n} text files under {', '.join(self.roots[s])}")
        if not parts:
            return None
        return ("Toolgraph: to find every file that mentions or imports something, or to count, call grep_files(pattern) (one of "
                "your tools): it searches the contents of all " + "; ".join(parts) + " and returns every matching file and line "
                "with exact counts. The file server's search_files matches file names only.")

    def _count(self, server):
        return next(iter(self.db.execute("MATCH (f:File {server: $s, text: true}) RETURN count(f) AS n", {"s": server})))["n"]

    def grep(self, args):
        """grep_files: an MCP result (text) with every match, counted."""
        if isinstance(args, str):  # call_tool's arguments sent as JSON text
            try:
                args = json.loads(args)
            except ValueError:
                args = {"pattern": args}
        args = args if isinstance(args, dict) else {}
        pattern, words = args.get("pattern"), args.get("words")
        if isinstance(words, str):
            words = [w for w in re.split(r"[,\s]+", words) if w]
        regex, icase = bool(args.get("regex")), bool(args.get("ignore_case"))
        if not (isinstance(pattern, str) and pattern) and not words:
            return {"isError": True, "content": [{"type": "text", "text": "grep_files needs a pattern (text to find) or words (a list)."}]}
        with self.lock:
            if not self.ensure():
                return {"isError": True, "content": [{"type": "text", "text": "grep_files: no file server could be indexed on this host."}]}
            self.greps += 1
            path = args.get("path")
            scope = [self._abs(s, path) for s in self.indexed] if path else []
            where = "f.text = true" + (" AND any(p IN $scope WHERE f.path = p OR f.path STARTS WITH p + '/')" if scope else "")
            prm = {"scope": scope}
            if words:
                rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(str(w)) for w in words) + r")(?!\w)", re.I)
                rows = None
                if all(re.fullmatch(r"\w+", str(w)) and str(w) not in ("AND", "OR", "NOT", "TO") for w in words):  # one token each: the index answers
                    try:
                        rows = self.db.execute("CALL db.index.fulltext.queryNodes('line_text', $q) YIELD node "
                                               f"MATCH (f:File)-[:HAS_LINE]->(node) WHERE {where} "
                                               "RETURN f.path AS p, node.n AS n, node.text AS t", {**prm, "q": " OR ".join(map(str, words))})
                    except Exception:
                        rows = None
                if rows is None:  # a word the analyzer splits (4.16, e-mail): the same whole-word match over every line
                    rows = [r for r in self.db.execute(f"MATCH (f:File)-[:HAS_LINE]->(l:Line) WHERE {where} RETURN f.path AS p, l.n AS n, l.text AS t", prm)
                            if rx.search(r["t"])]
                label = "words " + ", ".join(repr(str(w)) for w in words)
            elif regex:
                try:
                    rx = re.compile(pattern, re.I if icase else 0)
                except re.error as e:
                    return {"isError": True, "content": [{"type": "text", "text": f"grep_files: not a valid regular expression ({e})."}]}
                try:
                    rows = self.db.execute(f"MATCH (f:File)-[:HAS_LINE]->(l:Line) WHERE {where} AND l.text =~ $rx "
                                           "RETURN f.path AS p, l.n AS n, l.text AS t", {**prm, "rx": ("(?i)" if icase else "") + "(?s).*(?:" + pattern + ").*"})
                except Exception:  # a pattern Relate's regex engine doesn't take: the same lines, matched here
                    rows = [r for r in self.db.execute(f"MATCH (f:File)-[:HAS_LINE]->(l:Line) WHERE {where} RETURN f.path AS p, l.n AS n, l.text AS t", prm)
                            if rx.search(r["t"])]
                label = f"regex {pattern!r}"
            else:
                cond = "toLower(l.text) CONTAINS toLower($pat)" if icase else "l.text CONTAINS $pat"
                rows = self.db.execute(f"MATCH (f:File)-[:HAS_LINE]->(l:Line) WHERE {where} AND {cond} "
                                       "RETURN f.path AS p, l.n AS n, l.text AS t", {**prm, "pat": pattern})
                rx = re.compile(re.escape(pattern), re.I if icase else 0)
                label = repr(pattern) + (" (any case)" if icase else "")
            rows = sorted(rows, key=lambda r: (r["p"], r["n"]))
            total = sum(self._count(s) for s in self.indexed)
            per = {}
            for r in rows:
                k = per.setdefault(r["p"], [0, 0])
                k[0] += 1
                k[1] += max(1, len(rx.findall(r["t"])))
            files = list(per)
            self.last = (label, files)
            read = self._read_set()
            head = (f"grep_files {label}" + (f" under {path}" if path else "") + f": {sum(v[0] for v in per.values())} matching lines "
                    f"({sum(v[1] for v in per.values())} occurrences) in {len(files)} of {total} indexed text files.")
            big = [p for p in dict.fromkeys(self.large) if not scope or any(p == q or p.startswith(q + "/") for q in scope)]
            binary = [p for p in dict.fromkeys(self.binary) if not scope or any(p == q or p.startswith(q + "/") for q in scope)]
            sk = [f"{len(big)} over 1 MB ({', '.join(big[:5])}{', ...' if len(big) > 5 else ''})"] * bool(big) + \
                 [f"{len(binary)} binary"] * bool(binary)
            out = [head + (f" Not indexed: {', '.join(sk)} files." if sk else "")]
            if files:
                out.append("Per file (matching lines / occurrences):")
                out += [f"{p} {per[p][0]}/{per[p][1]}" for p in files[:SHOW_FILES]]
                if len(files) > SHOW_FILES:
                    rest = files[SHOW_FILES:]
                    out.append(f"... and {len(rest)} more files with {sum(per[p][0] for p in rest)} matching lines")
                out.append(f"Matching lines (first {min(SHOW_LINES, len(rows))} of {len(rows)}):")
                size, cur, shown = 0, None, 0
                for r in rows[:SHOW_LINES]:
                    t = r["t"].strip()
                    if len(t) > LINE_CHARS:
                        m = rx.search(t)
                        a = max(0, (m.start() if m else 0) - LINE_CHARS // 3)
                        t = ("..." if a else "") + t[a:a + LINE_CHARS] + "..."
                    line = (f"{r['p']}\n" if r["p"] != cur else "") + f"  {r['n']}: {t}"
                    if size + len(line) > BUDGET:
                        break
                    out.append(line)
                    size, cur, shown = size + len(line), r["p"], shown + 1
                if shown < len(rows):
                    out.append(f"({len(rows) - shown} more matching lines not shown; narrow with path, or see the per-file counts above)")
                out.append(self._coverage(files, read, short=False))
            elif not words and not regex and re.search(r"[\\^$|()\[\]*+?]", pattern):  # said why a literal search found nothing
                out.append("The pattern was matched as exact text (backslashes and brackets included); for a regular expression "
                           "call grep_files again with regex: true.")
            return {"content": [{"type": "text", "text": "\n".join(out)}]}

    def _read_set(self):
        return {r["p"] for r in self.db.execute("MATCH (:Session {id: 1})-[:READ]->(f:File) RETURN f.path AS p")}

    def _coverage(self, files, read, short=True):
        have = [p for p in files if p in read]
        todo = [p for p in files if p not in read]
        if not todo:
            return f"You have read all {len(files)} of these files." if not short else \
                f"Toolgraph index: you have now read all {len(files)} files grep_files {self.last[0]} matched."
        names = ", ".join(todo[:8]) + (f", +{len(todo) - 8} more" if len(todo) > 8 else "")
        if not short:
            return f"You have read {len(have)} of these {len(files)} files; not read yet: {names}."
        return (f"Toolgraph index: grep_files {self.last[0]} matched {len(files)} files; you have read {len(have)} of them; "
                f"not read yet: {names}.")

    def after(self, name, args, out):
        """A file server call's result: reads recorded (plus the coverage line about the last search), writes re-indexed."""
        server = name.partition(".")[0]
        if server not in self.providers:
            return out
        import ledger  # the same effect rules as the session's ledger
        text = facts.text_of(out)
        if facts.is_error(out, text):
            return out
        kind, eff = ledger.Ledger.effects(name, args)
        with self.lock:
            if kind == "write" and server in self.indexed:
                t = time.time()
                for rel, label, p, op in eff:
                    if rel == "WROTE":
                        self._refresh(server, self._abs(server, p), gone=op in ("moved_away", "delete", "remove"))
                self.seconds += time.time() - t
                return out
            if kind != "read":
                return out
            got = [self._abs(server, p) for rel, label, p, op in eff if rel == "READ" and label == "File"]
            if got:
                self.i += 1
                self.db.execute("MATCH (s:Session {id: 1}) UNWIND $p AS p MATCH (f:File {server: $srv, path: p}) MERGE (s)-[:READ]->(f)",
                                {"p": got, "srv": server})
            if not got or not self.last or len(self.last[1]) < 2 or not set(got) & set(self.last[1]):
                return out
            self.coverage_lines += 1
            line = self._coverage(self.last[1], self._read_set())
            return {**out, "content": list(out.get("content") or []) + [{"type": "text", "text": line}]}

    def stats(self):
        n = next(iter(self.db.execute("MATCH (f:File) WITH count(f) AS f MATCH (l:Line) RETURN f, count(l) AS l")), {"f": 0, "l": 0})
        return {"files": n["f"], "lines": n["l"], "seconds": round(self.seconds, 1), "greps": self.greps, "coverage_lines": self.coverage_lines,
                "skipped": {k: dict(v) for k, v in self.skipped.items()}, "servers": sorted(self.indexed)}


if __name__ == "__main__":  # keyless self-check on a temp folder, with a stand-in file server
    root = tempfile.mkdtemp(prefix="tg-fsindex-check-")
    os.makedirs(f"{root}/src/deep")
    os.makedirs(f"{root}/.git")
    files = {"src/a.py": "import numpy as np\nimport cv2\nx = 1\n", "src/deep/b.py": "from networkx import Graph\nimport numpy\n",
             "notes.txt": "chair chair\ntable\nChair\n", "img.png": "\x89PNG", "raw.dat": "a\x00b", ".git/HEAD": "ref: chair\n",
             "big.txt": "x" * (MAX_BYTES + 10)}
    for p, t in files.items():
        open(f"{root}/{p}", "w").write(t)

    def fake(name, args):  # the filesystem server's replies, as @modelcontextprotocol/server-filesystem formats them
        tool, p = name.split(".", 1)[1], args.get("path")
        ok = lambda s: {"content": [{"type": "text", "text": s}]}
        try:
            if tool == "list_allowed_directories":
                return ok(f"Allowed directories:\n{root}")
            if tool == "list_directory_with_sizes":
                return ok("\n".join(f"[DIR] {n}" if os.path.isdir(f"{p}/{n}") else f"[FILE] {n:30} {os.path.getsize(f'{p}/{n}')} B"
                                    for n in sorted(os.listdir(p))) + "\n\nTotal: x")
            if tool == "read_text_file":
                return ok(open(p).read())
            if tool == "write_file":
                open(p, "w").write(args["content"])
                return ok(f"Successfully wrote to {p}")
        except OSError as e:
            return {"isError": True, "content": [{"type": "text", "text": str(e)}]}
        return {"isError": True, "content": [{"type": "text", "text": "unknown"}]}
    tools = ("list_allowed_directories", "list_directory_with_sizes", "list_directory", "read_text_file", "read_media_file",
                     "read_multiple_files", "write_file", "search_files")
    cat = {f"fs.{t}": ("", {"type": "object", "properties": {} if t == "list_allowed_directories" else {"path": {}}}) for t in tools}
    cat["fs.read_multiple_files"] = ("", {"type": "object", "properties": {"paths": {}}})
    assert providers(cat) == {"fs": ("fs.list_allowed_directories", "fs.list_directory_with_sizes", "fs.read_text_file")}, providers(cat)
    ix = FsIndex(fake, cat)
    note = ix.for_answer([{"name": "fs.search_files"}], "find imports")
    assert note and "contents of all 3 text files under " + root + " and returns" in note, note
    assert ix.for_answer([{"name": "fs.search_files"}], "again") is None  # once per server
    g = facts.text_of(ix.grep({"pattern": "import"}))
    assert g.startswith("grep_files 'import': 4 matching lines (4 occurrences) in 2 of 3 indexed text files.") and \
        f"Not indexed: 1 over 1 MB ({root}/big.txt), 2 binary files." in g and f"{root}/src/a.py 2/2" in g, g
    assert "You have read 0 of these 2 files" in g, g
    g = facts.text_of(ix.grep({"pattern": "chair", "ignore_case": True}))
    assert "3 occurrences) in 1 of" in g and "HEAD" not in g, g  # .git is skipped
    g = facts.text_of(ix.grep({"words": ["numpy", "networkx"]}))
    assert "3 matching lines (3 occurrences) in 2 of 3" in g, g
    g = facts.text_of(ix.grep({"pattern": r"^(import|from)\s+(\w+)", "regex": True, "path": f"{root}/src/deep"}))
    assert "2 matching lines" in g and "in 1 of 3" in g and "a.py" not in g, g
    assert "for a regular expression" in facts.text_of(ix.grep({"pattern": r"^import\s"}))
    ix.grep({"pattern": "import"})
    r = ix.after("fs.read_text_file", {"path": f"{root}/src/a.py"}, {"content": [{"type": "text", "text": "..."}]})
    assert r["content"][-1]["text"] == f"Toolgraph index: grep_files 'import' matched 2 files; you have read 1 of them; not read yet: {root}/src/deep/b.py.", r
    ix.after("fs.write_file", {"path": f"{root}/src/c.py", "content": "import os\n"},
             fake("fs.write_file", {"path": f"{root}/src/c.py", "content": "import os\n"}))
    g = facts.text_of(ix.grep({"pattern": "import"}))
    assert "5 matching lines (5 occurrences) in 3 of 4" in g and "You have read 1 of these 3 files" in g, g
    os.rename(f"{root}/src/c.py", f"{root}/c2.py")
    ix.after("fs.move_file", {"source": f"{root}/src/c.py", "destination": f"{root}/c2.py"}, {"content": [{"type": "text", "text": "ok"}]})
    g = facts.text_of(ix.grep({"pattern": "import os"}))
    assert f"{root}/c2.py 1/1" in g and "src/c.py" not in g, g
    r = ix.after("fs.read_text_file", {"path": f"{root}/notes.txt"}, {"content": [{"type": "text", "text": "..."}]})
    assert len(r["content"]) == 1  # a read outside the last search's files: no line
    s = ix.stats()
    assert s["files"] == 7 and s["greps"] == 8 and s["coverage_lines"] == 1, s
    ix.close()
    shutil.rmtree(root)
    print(json.dumps(s["skipped"]) and "fsindex: ok")
