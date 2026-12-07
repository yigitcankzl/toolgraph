// find_tools in the browser: the same three steps as serve.find_tools, each one Cypher query run by Relate WASM.
// ex(cypher, params) runs one statement and returns its rows.

export const LOAD = [
  // the product stores' graph type (contracts.GRAPH_TYPE), the part this page loads: Relate refuses a malformed graph.json
  "ALTER CURRENT GRAPH TYPE SET {\n" +
  "  (:Tool => {name :: STRING NOT NULL, server :: STRING NOT NULL, description :: STRING NOT NULL, words :: STRING, asks :: STRING, destructive :: BOOLEAN}),\n" +
  "  (:Tool)-[:DEPENDS_ON => {kind :: STRING NOT NULL, required :: BOOLEAN NOT NULL, reason :: STRING NOT NULL, source :: STRING}]->(:Tool),\n" +
  "  CONSTRAINT FOR (t:Tool) REQUIRE t.name IS KEY\n}",
  "UNWIND $tools AS t CREATE (:Tool {name: t.name, server: t.server, description: t.description, words: t.words, asks: t.asks, destructive: t.destructive})",
  "UNWIND $deps AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b})\n" +
  "CREATE (a)-[:DEPENDS_ON {kind: e.kind, required: e.required, reason: e.reason, source: e.source}]->(b)",
  "CREATE FULLTEXT INDEX tool_text IF NOT EXISTS FOR (t:Tool) ON EACH [t.words, t.description, t.asks]",
];

export const QUERIES = {
  // 1. the main tool: best full-text hit (toolgraph.search without an API key)
  search: "MATCH (t:Tool) SEARCH t IN (FULLTEXT INDEX tool_text FOR $q LIMIT 20) SCORE AS score\n" +
          "RETURN t.name AS tool, score ORDER BY score DESC",
  // 2. its prerequisites, two hops deep (the second hop over required edges only), nearest and most-needed first
  prerequisites: "MATCH p = (t:Tool {name: $main})-[:DEPENDS_ON]->(:Tool)(()-[r:DEPENDS_ON WHERE r.required]->()){0,1}(d:Tool)\n" +
                 "WHERE d <> t\n" +
                 "RETURN d.name AS tool, min(length(p)) AS hops, count(p) AS paths\n" +
                 "ORDER BY hops, paths DESC, tool LIMIT 14",
  // 3. run order: a tool's step is 1 + its longest chain of prerequisites inside the result; fix edges order nothing
  steps: "MATCH (t:Tool) WHERE t.name IN $chain\n" +
         "OPTIONAL MATCH p = (t)(()-[r:DEPENDS_ON WHERE NOT r.kind = 'fix']->(n:Tool WHERE n.name IN $chain)){1,9}\n" +
         "WITH t, max(length(p)) AS longest\n" +
         "OPTIONAL MATCH (t)-[d:DEPENDS_ON]->(x:Tool) WHERE x.name IN $chain\n" +
         "RETURN t.name AS tool, t.description AS description, t.destructive AS destructive, coalesce(longest, 0) + 1 AS step,\n" +
         "       collect(CASE WHEN x IS NULL THEN NULL ELSE {tool: x.name, kind: d.kind, reason: d.reason, source: d.source, required: d.required} END) AS needs",
};

// Returns {tools, ran}: tools as serve.find_tools returns them (name, role, step, only_if, needs), ran = [{name, cypher, params, rows, ms}].
// chosen: a main tool the user picked from other_matches (serve.find_tools' main argument).
// toolgraph.words / weak_match: a main tool sharing under a fifth of the request's words may not do it (keyless)
const wordset = (text, stop) => new Set(((text || "").toLowerCase().replaceAll("_", " ").match(/[a-z]{3,}/g) || [])
  .map(w => w.replace(/s+$/, "")).filter(w => !stop.has(w)));
export function weakMatch(task, mainText, stop) {
  const w = wordset(task, stop), m = wordset(mainText, stop);
  return w.size === 0 || [...w].filter(x => m.has(x)).length / w.size < 0.2;  // no content word: nothing matched either
}
// toolgraph.contested: under half of the request's words in the main tool's text, and a tool of another server among
// the top 10 full-text hits scores at least 0.6 of it. scores: [[name, score]], best first
export function contested(task, mainText, main, scores, stop) {
  const w = wordset(task, stop), m = wordset(mainText, stop), top = scores.find(([n]) => n === main);
  if (!w.size || !top || [...w].filter(x => m.has(x)).length / w.size >= 0.5) return false;
  const server = main.split(".")[0];
  return scores.slice(0, 10).some(([n, v]) => n.split(".")[0] !== server && v >= 0.6 * top[1]);
}
// toolgraph.other_server_close: a tool of another server among the top 10 hits scores at least 0.6 of the main tool
const otherServerClose = (main, scores) => {
  const top = scores.find(([n]) => n === main), server = main.split(".")[0];
  return !!top && scores.slice(0, 10).some(([n, v]) => n.split(".")[0] !== server && v >= 0.6 * top[1]);
};
// contracts.READ_VERBS / WRITE_VERBS / words (tests/test_site.py checks the lists against contracts.py)
export const READ_VERBS = new Set(["calculate", "check", "compute", "convert", "count", "describe", "diff", "fetch", "find", "get", "is",
  "list", "log", "lookup", "open", "query", "read", "search", "show", "status", "validate", "verify", "view"]);
export const WRITE_VERBS = new Set(["add", "append", "book", "buy", "cancel", "change", "checkout", "clear", "commit", "copy", "create",
  "delete", "disable", "drop", "edit", "enable", "fork", "insert", "install", "launch", "login", "logout", "make", "merge", "move", "order", "pay",
  "play", "post", "push", "remove", "rename", "reserve", "reset", "save", "schedule", "send", "set", "start", "stop", "store", "submit",
  "transfer", "turn", "uninstall", "update", "upload", "write"]);
const nameWords = (name) => (name.replace(/([a-z0-9])([A-Z])/g, "$1_$2").toLowerCase().match(/[a-z0-9]+/g) || [])
  .map((p) => (p.endsWith("s") && p.length > 3 ? p.slice(0, -1) : p));
const shortName = (name) => name.slice(name.indexOf(".") + 1);  // Python name.split(".", 1)[-1]
// contracts.mutates_by_name: changes something unless its name starts with a read verb and holds no write verb
const mutatesByName = (name) => { const w = nameWords(name.split(".").pop()); return w.length > 0 && !READ_VERBS.has(w[0]) && w.some((x) => WRITE_VERBS.has(x)); };
const QUESTION = new Set(["what", "which", "who", "whom", "whose", "how", "when", "where", "why", "is", "are", "was", "were", "do", "doe", "did"]);
// toolgraph.action: the request's first READ_VERBS / WRITE_VERBS word; null for a question
export function action(task) {
  const w = nameWords(task || "");
  if ((task || "").trim().endsWith("?") || QUESTION.has(w[0])) return null;
  return w.find((x) => READ_VERBS.has(x) || WRITE_VERBS.has(x)) ?? null;
}
// toolgraph.order: the action when it is the request's first word (an order), else null
export function order(task) {
  const a = action(task);
  return a != null && nameWords(task || "")[0] === a ? a : null;
}
// toolgraph.named: capitalized words after the first, and words in quotes, as words() splits them
function named(task, stop) {
  const caps = ((task || "").match(/[A-Za-z]+/g) || []).slice(1).filter((t) => /[A-Z]/.test(t[0]));
  const quoted = [...(task || "").matchAll(/(?<!\w)'([^']+)'(?!\w)|(?<!\w)"([^"]+)"(?!\w)/g)].map((m) => m[1] ?? m[2]);
  return wordset(caps.concat(quoted).join(" "), stop);
}
// toolgraph.rivals: a write action the main tool's name lacks and tools of its server among the top 10 hits have
export function rivals(task, main, scores) {
  const a = action(task);
  if (!WRITE_VERBS.has(a) || nameWords(shortName(main)).includes(a)) return [];
  const server = main.split(".")[0];
  return scores.slice(0, 10).map(([n]) => n).filter((h) => h !== main && h.split(".")[0] === server && nameWords(shortName(h)).includes(a));
}
// toolgraph.off_object: the main tool shares the action but none of the object words (names left out), another server close
export function offObject(task, mainText, main, scores, stop) {
  const a = action(task), m = wordset(mainText, stop), names = named(task, stop);
  const obj = [...wordset(task, stop)].filter((w) => w !== a && w !== (a || "").replace(/s+$/, "") && !names.has(w));
  if (a == null || !obj.length || obj.some((w) => m.has(w)) || !otherServerClose(main, scores)) return [];
  return obj.sort();
}
// toolgraph.by_server: the hits grouped by server, best first, up to 3 tools of each of the first 5 servers; for a
// write action each server's hits by the verb in the name, then a name that changes something, then score
export function byServer(hits, per = 3, servers = 5, task = null) {
  const a = task ? action(task) : null, out = {};
  for (const h of hits) {
    const s = h.split(".")[0];
    if (s in out || Object.keys(out).length < servers) (out[s] ||= []).push(h);
  }
  const rank = (h) => [nameWords(shortName(h)).includes(a) ? 0 : 1, mutatesByName(h) ? 0 : 1];
  for (const s of Object.keys(out)) {
    if (WRITE_VERBS.has(a)) out[s].sort((x, y) => { const p = rank(x), q = rank(y); return p[0] - q[0] || p[1] - q[1]; });
    out[s] = out[s].slice(0, per);
  }
  return out;
}

// toolgraph.TEXTS / tool_words: each tool's words as the full-text index holds them (name words, description, doc2query
// requests), and how many tools hold each word; kept per row list (the static site's settings keep the rows per store)
export const TEXTS = "MATCH (t:Tool) WHERE $s IS NULL OR t.server IN $s RETURN t.name AS n, t.words AS w, t.description AS d, t.asks AS a";
const TEXT_CACHE = new WeakMap();
function toolWords(ex, stop) {
  const rows = ex(TEXTS, {s: null});
  let got = TEXT_CACHE.get(rows);
  if (!got) {
    const texts = new Map(rows.map((r) => [r.n, wordset(`${r.w || ""} ${r.d || ""} ${r.a || ""}`, stop)])), df = new Map();
    for (const ws of texts.values()) for (const w of ws) df.set(w, (df.get(w) || 0) + 1);
    got = {texts, df};
    TEXT_CACHE.set(rows, got);
  }
  return got;
}
// toolgraph.keyless_main: the top hit, unless a top-10 hit holds every request word it holds and more (and names the
// request's order verb if the top hit's name does; a read order never moves to a hit whose name says it changes state when the
// top hit's doesn't): then the one whose request words are rarest in the catalog, then score.
// scores: [[name, score]], best first
export function keylessMain(ex, task, scores, stop) {
  if (!scores.length) return null;
  const {texts, df} = toolWords(ex, stop), w = wordset(task, stop), n = texts.size, a = order(task), first = scores[0][0];
  const have = (h) => new Set([...w].filter((x) => texts.get(h)?.has(x)));
  const says = (h) => nameWords(shortName(h)).includes(a);
  const top = have(first), sup = (x) => x.size > top.size && [...top].every((v) => x.has(v));
  const reads = READ_VERBS.has(a) && !mutatesByName(first);
  const more = scores.slice(0, 10).map(([h]) => h).filter((h) => sup(have(h)) && (!says(first) || says(h)) && !(reads && mutatesByName(h)));
  if (!more.length) return first;
  const rare = (h) => Math.round([...have(h)].sort().reduce((t, x) => t + Math.log((n + 1) / ((df.get(x) || 0) + 1)), 0) * 1e9) / 1e9;
  const score = Object.fromEntries(scores), at = (h) => scores.findIndex(([x]) => x === h);
  return more.sort((x, y) => rare(y) - rare(x) || score[y] - score[x] || at(x) - at(y))[0];
}
// toolgraph.keyless_actions: the request split at "and", "then", commas; each part's keyless pick, kept when it changes state (by
// name), holds at least half of the part's words and is not the main tool or in its chain -> [main and those, in request order] or []
const PARTS = /\s*(?:[,;]|\band then\b|\bthen\b|\band\b)\s+/i;
export function keylessActions(ex, task, main, stop) {
  const parts = (task || "").split(new RegExp(PARTS, "gi")).filter((x) => wordset(x, stop).size);
  if (parts.length < 2) return [];
  const {texts} = toolWords(ex, stop), chain = new Set(rankTools(ex, [main], 50, {...config(ex), fill: false}));
  let seq = [];
  for (const x of parts) {
    const pick = keylessMain(ex, x, search(ex, x, 20, true), stop), w = wordset(x, stop);
    if (pick === main || (pick && !chain.has(pick) && mutatesByName(pick) && 2 * [...w].filter((v) => texts.get(pick)?.has(v)).length >= w.size)) seq.push(pick);
  }
  seq = [...new Set(seq.includes(main) ? seq : [main, ...seq])];
  return seq.length > 1 ? seq : [];
}
// toolgraph.no_fit: the request's words (names left out, as typed) when no tool's words hold any of them, sorted; else []
export function noFit(ex, task, stop) {
  const names = named(task, stop), w = [...wordset(task, stop)].filter((x) => !names.has(x)), {df} = toolWords(ex, stop);
  if (!w.length || w.some((x) => df.get(x))) return [];
  return [...new Set(((task || "").toLowerCase().replaceAll("_", " ").match(/[a-z]{3,}/g) || []).filter((t) => w.includes(t.replace(/s+$/, ""))))].sort();  // as typed
}
// toolgraph.same_operation: tools of other servers among the top 5 hits whose name says the main tool's operation (its
// name words without its server's), when the request names none of those servers: [main, ...them]; else []
export function sameOperation(task, main, hits) {
  const op = (h) => { const s = new Set(nameWords(h.split(".")[0])); return new Set(nameWords(shortName(h)).filter((x) => !s.has(x))); };
  const m = op(main), server = main.split(".")[0], eq = (x) => x.size > 0 && x.size === m.size && [...x].every((v) => m.has(v));
  const same = hits.slice(0, 5).filter((h) => h !== main && h.split(".")[0] !== server && eq(op(h)));
  const servers = new Set([main, ...same].flatMap((h) => nameWords(h.split(".")[0])));
  return same.length && !nameWords(task || "").some((x) => servers.has(x)) ? [main, ...same] : [];
}

// toolgraph.generator: a write order (its first word) whose main tool changes nothing (by name) while tools that change state take its
// result (parameter edges): those tools, search hits first, then by name; else []
const TAKES = "MATCH (t:Tool)-[:DEPENDS_ON {kind: 'parameter'}]->(:Tool {name: $m}) WHERE $s IS NULL OR t.server IN $s " +
  "RETURN DISTINCT t.name AS t ORDER BY t";
export function generator(ex, task, main, hits, stop = new Set()) {
  if (!WRITE_VERBS.has(order(task)) || mutatesByName(main)) return [];
  const at = (t) => (hits.includes(t) ? hits.indexOf(t) : hits.length);
  return ex(TAKES, {m: main, s: null}).map((r) => r.t).filter(mutatesByName).filter((t) => !instead(ex, task, t, stop))  // a store fact says it fails here
    .sort((x, y) => at(x) - at(y) || (x < y ? -1 : x > y ? 1 : 0));
}

// toolgraph.instead: [tool, why] a store fact on a fix edge (instead_for: request words, "*" any; instead_why) puts in place of
// the picked main tool for this request, else null (eval/neo4j3_agent.py facts; unset on the stores this page loads)
const INSTEAD = "MATCH (:Tool {name: $m})-[d:DEPENDS_ON {kind: 'fix'}]->(b:Tool) WHERE d.instead_for IS NOT NULL\n" +
  "AND ($s IS NULL OR b.server IN $s) RETURN b.name AS b, d.instead_for AS w, d.instead_why AS why ORDER BY b";
export function instead(ex, task, main, stop) {
  const w = wordset(task, stop);
  for (const r of ex(INSTEAD, {m: main, s: null})) {
    const f = r.w || [];
    if (f.includes("*") || [...wordset(f.join(" "), stop)].some((x) => w.has(x))) return [r.b, r.why];
  }
  return null;
}
// serve.RUN_BY_ONE: the pick only produces the change's input and one tool here runs it
export const RUN_BY_ONE = (m) => `the request asks for a change; ${m} (the first pick) only produces its input, and this is the one tool here ` +
  "that takes that input and makes the change";

export function find(ex, task, stop = new Set(), chosen = null, swap = null) {  // swap: [the pick it replaced, why] (serve.find_tools)
  const ran = [];
  const run = (name, params) => {
    const t = performance.now(), rows = ex(QUERIES[name], params);
    ran.push({name, cypher: QUERIES[name], params, rows, ms: performance.now() - t});
    return rows;
  };
  const words = (task.toLowerCase().match(/[\p{L}\p{N}]+/gu) || ["tool"]).join(" ");  // AND/OR/NOT are not operators; _ splits words
  const hits = run("search", {q: words});
  if (!hits.length || (!chosen && noFit(ex, task, stop).length)) return {tools: [], ran};
  let main = chosen || keylessMain(ex, task, hits.map((h) => [h.tool, h.score]), stop);
  const put = chosen ? null : instead(ex, task, main, stop);  // toolgraph.instead: a store fact replaces the pick
  if (put) { swap = [main, put[1]]; main = put[0]; }
  const picked = chosen && !swap;  // the caller chose the main tool (a swap keeps the keyless flags and other matches)
  const all = [main, ...run("prerequisites", {main}).map(r => r.tool)];
  const rows = Object.fromEntries(run("steps", {chain: all}).map(r => [r.tool, {...r, needs: r.needs.filter(Boolean)}]));
  // serve.optional_writes: optional steps that change state (by name: graph.json has no mutates) are not numbered
  const held = optionalWrites([main], new Set(all), Object.fromEntries(all.map(n => [n, rows[n].needs])), rows, mutatesByName);
  Object.assign(held, behindFix([main], new Set(all), Object.fromEntries(all.map(n => [n, rows[n].needs])), held));  // serve.behind_fix
  Object.assign(held, oneSource([main], new Set(all), Object.fromEntries(all.map(n => [n, rows[n].needs])), held));  // serve's one-source rule
  Object.assign(held, optionalReads([main], new Set(all), Object.fromEntries(all.map(n => [n, rows[n].needs])), held));  // serve's optional-read rule
  const chain = all.filter(n => !(n in held));
  if (chain.length < all.length) for (const r of run("steps", {chain})) rows[r.tool].step = r.step;  // the run order without them

  // A tool reached only through "fix" edges runs only if its check reports a problem: it takes its check's step.
  const edges = chain.flatMap(n => rows[n].needs.filter(x => !(x.tool in held)).map(x => ({from: n, to: x.tool, kind: x.kind})));
  const fixOnly = new Set(edges.filter(e => e.kind === "fix").map(e => e.to)
    .filter(p => p !== main && !edges.some(e => e.to === p && e.kind !== "fix")));
  const step = {}, checks = {};
  for (const n of chain) if (!fixOnly.has(n) && n !== main) step[n] = rows[n].step;
  step[main] = Math.max(0, ...Object.values(step)) + 1;  // the main tool is always the last step
  for (const f of fixOnly) {
    checks[f] = edges.filter(e => e.to === f && e.kind === "fix" && !fixOnly.has(e.from)).map(e => e.from);
    step[f] = Math.max(1, ...checks[f].map(c => step[c] || 1));
  }
  const scores = hits.map(h => [h.tool, h.score]), judged = put ? swap[0] : main;  // word match is judged on the tool the words picked
  const text = `${judged} ${(put ? ex("MATCH (t:Tool {name: $n}) RETURN t.description AS d", {n: judged})[0]?.d : rows[main].description) || ""}`;
  const close = chosen ? [] : rivals(task, judged, scores), same = chosen ? [] : sameOperation(task, judged, hits.map((h) => h.tool));
  const other = !chosen && (weakMatch(task, text, stop) || same.length > 0 || contested(task, text, judged, scores, stop) || close.length > 0 ||
                            offObject(task, text, judged, scores, stop).length > 0);
  const runBy = chosen || other ? [] : generator(ex, task, judged, hits.map((h) => h.tool), stop);
  const one = chosen || other ? [] : generator(ex, task, main, hits.map((h) => h.tool), stop);
  if (one.length === 1) return find(ex, task, stop, one[0], [main, RUN_BY_ONE(main)]);  // serve.find_tools: the one tool that runs its input
  const weak = other || runBy.length > 0;
  const key = n => [n in held ? 1 : 0, n === main ? 1 : 0, step[n] || 0, fixOnly.has(n) ? 1 : 0];
  const order = [...all].sort((a, b) => { const x = key(a), y = key(b); return x[0] - y[0] || x[1] - y[1] || x[2] - y[2] || x[3] - y[3]; });
  return {ran, tools: withNeeds(ex, task, order.map(n => ({name: n, role: n === main ? "main" : "prerequisite", step: weak || n in held ? null : step[n],
    ...(fixOnly.has(n) ? {only_if: checks[n].map(c => `${c} reports a problem`)} : {}),
    ...(n in held ? {only_if_needed: held[n]} : {}),
    ...(n === main && weak ? {weak_match: true, ...(same.length ? {one_of: same} : close.length ? {close_matches: close} : {})} : {}),
    ...(n === main && swap ? {instead_of: {tool: swap[0], why: swap[1]}} : {}),
    ...(n === main && !picked && !weak && rows[n].destructive ? {confirm: true} : {}),  // deletes or overwrites: ask first
    ...(n === main ? {other_matches: hits.map(h => h.tool).filter(h => !all.includes(h)).slice(0, 4)} : {}),
    description: rows[n].description, needs: rows[n].needs})))};  // serve.with_needs
}

// ---- serve.find_tools, keyless, for any store: the static site (scripts/export_static.py) -----------------------
// The same statements as toolgraph.py / serve.py / skills.py / app.py, run by Relate WASM on a store's export
// (stores/<id>.json: Tool, Skill and Meta nodes, DEPENDS_ON / USES / REQUIRES / GUIDED_BY edges, the full-text
// indexes, the (:Type) nodes contracts.FEEDS reads). tests/test_site.py checks the answers against serve.find_tools on each
// exported store, feeds included. Left out: input_schema (the pages don't show it), the API-key paths (vectors, the LLM's
// main pick) and TOOLGRAPH_VERIFY (off). A store with FEEDS edges (a graph built on this page from a pasted tools/list,
// site/build.js) gets serve.py's TOOLGRAPH_FEEDS=on answer: each argument's best FEEDS source, as a line.

// loadStore(ex, data): builds the store in an empty RelateDb, in the native store's node order (full-text ties)
export function loadStore(ex, d) {
  ex("CREATE CONSTRAINT tool_key IF NOT EXISTS FOR (t:Tool) REQUIRE t.name IS KEY");
  ex("UNWIND $tools AS t CREATE (n:Tool) SET n = t", {tools: d.tools});
  if (d.skills.length) ex("UNWIND $skills AS s CREATE (n:Skill) SET n = s", {skills: d.skills});
  if (d.meta.length) ex("UNWIND $meta AS m CREATE (x:Meta) SET x = m", {meta: d.meta});
  ex("UNWIND $deps AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b}) CREATE (a)-[r:DEPENDS_ON]->(b) SET r = e.p", {deps: d.deps});
  for (const t of ["USES", "REQUIRES", "GUIDED_BY"]) {
    const l = d.links.filter((x) => x.t === t);
    if (l.length) ex(`UNWIND $l AS e MATCH (a {name: e.a}), (b {name: e.b}) CREATE (a)-[r:${t}]->(b) SET r = e.p`, {l});
  }
  if (d.flagged?.length) ex("UNWIND $f AS f CREATE (:Flagged {tool: f[0], needs: f[1]})", {f: d.flagged});
  if (d.types?.length) {  // contracts.py enrich: each tool's inputs and the output types an LLM named, for contracts.FEEDS
    ex("UNWIND $v AS v CREATE (:Type {name: v})", {v: d.types});
    ex("UNWIND $c AS c MATCH (t:Tool {name: c[0]}), (v:Type {name: c[1]}) CREATE (t)-[:CONSUMES {required: c[2]}]->(v)", {c: d.consumes});
    ex("UNWIND $p AS p MATCH (t:Tool {name: p[0]}), (v:Type {name: p[1]}) CREATE (t)-[:PRODUCES]->(v)", {p: d.produces});
    ex("UNWIND $f AS f MATCH (a:Type {name: f[0]}), (b:Type {name: f[1]}) CREATE (a)-[:FITS]->(b)", {f: d.fits});
  }
  for (const f of d.fulltext) ex(`CREATE FULLTEXT INDEX ${f.name} IF NOT EXISTS FOR (t:${f.label}) ON EACH [${f.props.map((p) => "t." + p).join(", ")}]`);
}

const cut = (s, n) => Array.from(s || "").slice(0, n).join("");  // Python's s[:n]
// serve.FLAGGED, precomputed by scripts/export_static.py (the invariants read types this export leaves out)
const FLAGGED = "MATCH (f:Flagged) RETURN f.tool AS tool, f.needs AS needs";
const HAS_FEEDS = "MATCH ()-[f:FEEDS]->() RETURN 1 AS x LIMIT 1";  // serve.py's TOOLGRAPH_FEEDS, here: the store has FEEDS edges
const SETTINGS = ["MATCH (m:Meta)", "MATCH (t:Tool) WHERE t.emb IS NOT NULL", "MATCH (s:Skill) RETURN s.name LIMIT 1",
                  "MATCH ()-[r:DEPENDS_ON]->() WHERE r.votes IS NOT NULL", FLAGGED, HAS_FEEDS, TEXTS];
export const WEAK = "few of the request's words match this tool (no API key: word match only); it may not be able to do this task. " +
  "If one of other_matches fits better, call find_tools again with main set to it";
export const CONTESTED = "under half of the request's words match this tool, and tools of other servers match about as well (no API key: " +
  "word match only); it may be the wrong server. by_server lists the best matches of each server: call find_tools " +
  "again with main set to the one that does the task";
export const CONFIRM = "picked by word search (no key) and it deletes or overwrites data: confirm with the user that this is the tool " +
  "before calling it; other_matches lists the next search hits";
export const RIVAL = (a) => `another tool of this server names the request's action (${a}) and this one does not (no API key: word match ` +
  "only); it may be the wrong tool. close_matches lists them: call find_tools again with main set to the one that " +
  "does the task";
export const OFF_OBJECT = (o) => `this tool matches the request's verb but none of the words for what it acts on (${o}), and tools of other ` +
  "servers match about as well (no API key: word match only); it may be the wrong server. by_server lists the " +
  "best matches of each server: call find_tools again with main set to the one that does the task";
export const UNCONFIRMED = "no steps: the main tool is unconfirmed (weak_match). Call find_tools again with main set to the tool that " +
  "does the task to get its steps in run order";
export const ONLY_IF_NEEDED = "not a run-order step: it changes state and no tool here requires it. Call it only if the reason holds";
export const ONLY_FOR_FIX = "not a run-order step: it only serves a step that runs if a check reports a problem (only_if names the " +
  "check). Call it only if that step runs";
export const ONE_SOURCE = "not a run-order step: one of several tools that can supply the same input (only_if_needed names it); " +
  "call one of them only if you don't have that value yet";
export const OPTIONAL_READ = "not a run-order step: no tool here requires it (its edges say not required, and why: only_if_needed). Call " +
  "it only if the reason holds";
const HEDGED = /\b(?:optional(?:ly)?|not required|not needed|if needed|may|might|could|can be used|useful|helpful)\b/i;  // serve.HEDGED
export const ONLY_FOR_WRITE = "not a run-order step: it only serves an optional step that changes state (only_if_needed names it). Call " +
  "it only if that step runs";
export const GENERATOR = (a) => `this tool changes nothing: it produces an input for tools that do, and the request asks for a change (${a}) (no ` +
  "API key: word match only). run_by lists the tools that take its result and make the change: call find_tools " +
  "again with main set to the one that does the task";
export const SAME_OP = (s) => `tools of other servers do the same operation (${s}) and the request names none of their servers (no API key: word ` +
  "match only); it may be the wrong server. one_of lists them: ask the user which one, or call find_tools again " +
  "with main set to it";
export const FEEDS_NOTE = "where each argument's value comes from; reuse a value you already have (a token, an id) instead of calling its source again";
const SKILL_HOW = "a skill, not a tool: don't call its name; call each of its steps with call_tool, in order";

// serve.Once: one find_tools call runs a statement with the same parameters once; a store's settings once per page
function once(ex, settings) {
  const seen = new Map();
  const run = (q, p = {}) => {
    const key = q + "\u0000" + JSON.stringify(p), m = SETTINGS.some((s) => q.startsWith(s)) ? settings : seen;
    if (!m.has(key)) m.set(key, ex(q, p));
    return m.get(key);
  };
  run.walks = {};  // walkMany's chains already read in this call
  return run;
}

// toolgraph.search without a key: the full-text index, top n names (with descriptions), best first
export function search(ex, task, n = 20, scores = false) {
  const words = (task.toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).join(" ") || "tool";
  return ex("MATCH (node:Tool) SEARCH node IN (FULLTEXT INDEX tool_text FOR $q LIMIT $k) SCORE AS score " +
            "WHERE $s IS NULL OR node.server IN $s RETURN node.name AS n, node.description AS d, score ORDER BY score DESC",
            {q: words, k: n, s: null}).map((r) => (scores ? [r.n, r.score] : r.n));
}

function config(ex) {
  const m = ex("MATCH (m:Meta) RETURN m.closure AS c, m.hops AS h, m.fill AS f LIMIT 1")[0] || {};
  const votes = m.c == null && ex("MATCH ()-[r:DEPENDS_ON]->() WHERE r.votes IS NOT NULL RETURN 1 LIMIT 1").length > 0;
  return {closure: m.c || (votes ? "tier3" : "plain"), hops: m.h || 4, fill: m.f == null ? true : m.f};
}

const ORDER_TIERS = "WITH d, p, $tiered AND all(r IN relationships(p) WHERE r.votes >= 3) AS strong\n" +
  "WITH d, min(CASE WHEN strong THEN length(p) END) AS sh, sum(CASE WHEN strong THEN 1 ELSE 0 END) AS sp,\n" +
  "     min(length(p)) AS h, count(p) AS c\n" +
  "RETURN d.name AS d ORDER BY sh IS NULL, coalesce(sh, h), CASE WHEN sh IS NULL THEN c ELSE sp END DESC, d\n";

// toolgraph.walk_many: each tool's prerequisites up to `hops` edges away, nearest first, in one statement; tools
// already walked in this find_tools call (ex.walks) run no statement
function walkMany(ex, names, closure, hops) {
  const known = ex.walks ? (ex.walks[`${closure}|${hops}`] ||= {}) : {};
  const todo = [...new Set(names)].filter((n) => !(n in known));
  const edge = {plain: "", tier3: " WHERE r.votes >= 3", min2: " WHERE r.votes >= 2", tier3min2: " WHERE r.votes >= 3"};
  const rest = {tier3: "plain", tier3min2: "min2"}[closure];
  const path = closure === "required_tail" ? `-[:DEPENDS_ON]->(:Tool)(()-[r:DEPENDS_ON WHERE r.required]->()){0,${hops - 1}}`
    : `(()-[r:DEPENDS_ON${edge[rest || closure]}]->()){1,${hops}}`;
  const q = "UNWIND $ns AS n MATCH (t:Tool {name: n}) CALL (t) { " +
    `OPTIONAL MATCH p = (t)${path}(d:Tool) WHERE d <> t AND ($s IS NULL OR all(x IN nodes(p) WHERE x.server IN $s)) ` +
    ORDER_TIERS.replace("RETURN d.name AS d", "WITH d").replace(", d\n", ", d.name\n") + " RETURN collect(d.name) AS pre } " +
    "RETURN t.name AS n, pre";
  if (todo.length) {
    const got = Object.fromEntries(ex(q, {ns: todo, s: null, tiered: !!rest}).map((r) => [r.n, r.pre]));
    for (const n of todo) known[n] = n in got ? got[n] : null;  // null: no such tool
  }
  return Object.fromEntries(names.filter((n) => known[n] != null).map((n) => [n, known[n]]));
}

// toolgraph.rank_tools: each candidate main tool followed by its prerequisites until k tools (fill), or the first one's chain
function rankTools(ex, ranking, k = 15, cfg = null) {
  cfg = cfg || config(ex);
  if (cfg.closure.includes("+")) throw new Error(`closure ${cfg.closure} is not in the browser build`);
  const hits = cfg.fill ? ranking : ranking.slice(0, 1), pre = {}, out = [];
  for (let i = 0; i < hits.length; i++) {
    const hit = hits[i];
    if (!(hit in pre)) Object.assign(pre, walkMany(ex, hits.slice(i, i + (i === 0 ? 1 : k - out.length)), cfg.closure, cfg.hops));  // the main tool's chain first
    for (const n of [hit, ...(pre[hit] || [])]) {
      if (!out.includes(n)) out.push(n);
      if (out.length === k) return out;
    }
  }
  return out;
}

// serve.levels / serve.steps: topological levels over non-fix edges; fix-only tools take their check's step
function levels(ordered, needs, after, required = null) {
  const preds = new Map(ordered.map((n) => [n, [...needs[n].filter(([p, k]) => k !== "fix" && p in needs).map(([p]) => p), ...(after[n] || [])]]));
  for (const ps of [...preds.values()]) for (const p of ps) if (!preds.has(p)) preds.set(p, []);
  const left = new Map([...preds].map(([n, ps]) => [n, new Set(ps)])), step = {};
  let level = 0;
  while (left.size) {
    const ready = [...left].filter(([, ps]) => ps.size === 0).map(([n]) => n);
    if (!ready.length) {
      if (required)  // a cycle through an optional edge: the required edges alone set the order
        return levels(ordered, Object.fromEntries(Object.entries(needs).map(([n, ps]) => [n, ps.filter(([p]) => required.has(`${n}>${p}`))])), after);
      return Object.fromEntries([...ordered].reverse().map((n, i) => [n, i + 1]));  // a cycle: one per step
    }
    level++;
    for (const n of ready) { step[n] = level; left.delete(n); }
    for (const ps of left.values()) for (const n of ready) ps.delete(n);
  }
  return step;
}

function steps(main, needs, level, required = null, mains = [], seq = []) {  // serve.steps
  const all = Object.values(needs).flat();
  const fixOnly = new Set(all.filter(([, k]) => k === "fix").map(([p]) => p));
  for (const [p, k] of all) if (k !== "fix") fixOnly.delete(p);
  fixOnly.delete(main);
  for (const m of mains) fixOnly.delete(m);
  const ordered = Object.keys(needs).filter((n) => !fixOnly.has(n));
  const state = Object.fromEntries(ordered.map((n) => [n, new Set(needs[n].filter(([, k]) => k === "state_read").map(([p]) => p))]));
  const after = Object.fromEntries(seq.slice(1).map((b, i) => [b, [seq[i]]])), acyclic = level && ordered.every((n) => level[n]);
  let step;
  for (;;) {
    step = acyclic && !Object.keys(after).length ? Object.fromEntries(ordered.map((n) => [n, level[n]])) : levels(ordered, needs, after, required);
    const same = [];
    for (const a of ordered) for (const b of ordered)
      if (a !== main && b !== main && a < b && [...state[a]].some((x) => state[b].has(x)) && step[a] === step[b]) same.push([a, b]);
    if (!same.length) break;
    for (const [a, b] of same) (after[b] = after[b] || []).push(a);
  }
  const end = seq.length ? seq[seq.length - 1] : main;
  step[end] = Math.max(0, ...Object.entries(step).filter(([n]) => n !== end).map(([, s]) => s)) + 1;
  const checks = {};
  for (const f of fixOnly) {
    checks[f] = ordered.filter((c) => needs[c].some(([p, k]) => p === f && k === "fix"));
    step[f] = Math.max(...(checks[f].length ? checks[f].map((c) => step[c]) : [1]));
  }
  return {step, checks};
}

const ENTRIES = `MATCH (t:Tool) WHERE t.name IN $n
OPTIONAL MATCH p = (t)(()-[r:DEPENDS_ON WHERE coalesce(r.kind, '') <> 'fix']->(m:Tool WHERE m.name IN $c)){1,9}
WITH t, CASE WHEN t.name IN $c THEN coalesce(max(length(p)), 0) + 1 END AS level,
     EXISTS { (t)(()-[e:DEPENDS_ON WHERE coalesce(e.kind, '') <> 'fix']->(x:Tool WHERE x.name IN $c)){1,9}(t) } AS cycle
OPTIONAL MATCH (t)-[d:DEPENDS_ON]->(p:Tool) WHERE p.name IN $n
RETURN t.name AS name, t.description AS description, t.required AS required, t.mutates AS mutates, t.destructive AS destructive, level, cycle,
       collect(CASE WHEN p IS NULL THEN NULL ELSE {tool: p.name, kind: d.kind, reason: d.reason, source: d.source, stale: d.stale, required: d.required} END) AS needs`;
// (serve.ENTRIES returns t.schema; the export keeps only its required list, all that contracts.feeds reads)

// contracts.FEEDS / contracts.feeds without a key: per chain tool, which earlier step's output supplies each required
// argument: a PRODUCES edge for it or a FITS neighbour (how "type"), else the argument's words hold the earlier tool's
// noun (channel_id <- list_channels, how "name"). from_field: the argument's words left after the noun, else the argument
export const FEEDS = `MATCH (a:Tool)-[c:CONSUMES]->(v:Type) WHERE a.name IN $c AND c.required
MATCH (b:Tool)-[:PRODUCES]->(:Type)-[:FITS]-{0,1}(v) WHERE b.name IN $c AND b <> a
RETURN a.name AS a, v.name AS arg, collect(DISTINCT b.name) AS src`;
export const GENERIC = new Set(["name", "id", "value", "type", "key", "text", "data", "query", "target"]);
// contracts.noun: the words of a tool's name that name its objects: slack.slack_list_channels -> {channel}
export function noun(tool) {
  const i = tool.lastIndexOf("."), server = new Set(nameWords(i < 0 ? "" : tool.slice(0, i)));
  return new Set(nameWords(tool.slice(i + 1)).filter((w) => !READ_VERBS.has(w) && !WRITE_VERBS.has(w) && !server.has(w) && !GENERIC.has(w)));
}
function feeds(ex, required, step, needs) {
  const typed = new Map();
  try {
    for (const r of ex(FEEDS, {c: Object.keys(step).sort()})) typed.set(`${r.a}\u0000${r.arg}`, r.src);
  } catch { typed.clear(); }  // a store without (:Type) nodes: names only
  const out = {};
  for (const [a, args] of Object.entries(required))
    for (const arg of args) {
      const key = (b) => [needs[a].has(b) ? 0 : 1, -step[b]];
      const earlier = Object.keys(step).filter((b) => step[b] < step[a])
        .sort((x, y) => { const p = key(x), q = key(y); return p[0] - q[0] || p[1] - q[1] || (x < y ? -1 : x > y ? 1 : 0); });
      const t = typed.get(`${a}\u0000${arg.toLowerCase()}`) || [];
      let src = earlier.filter((b) => t.includes(b));
      const how = src.length ? "type" : "name", w = nameWords(arg);
      if (!src.length) src = earlier.filter((b) => w.some((x) => noun(b).has(x)));
      if (src.length) {
        const nn = noun(src[0]), rest = w.filter((x) => !nn.has(x));
        (out[a] ||= []).push({arg, from_tool: src[0], from_field: rest.length && rest.length < w.length ? rest.join("_") : arg, how});
      }
    }
  return out;
}
// serve.FED / serve.fed_args: {tool: {argument: [[source tool, field, rank]]}} from the FEEDS edges into these tools
const FED = `MATCH (a:Tool)-[f:FEEDS]->(b:Tool) WHERE b.name IN $n
RETURN b.name AS b, f.to_param AS param, a.name AS a, f.from_field AS field, f.rank AS rank ORDER BY b, param, rank`;
function fedArgs(ex, names) {
  const out = {};
  for (const r of ex(FED, {n: names})) ((out[r.b] ||= {})[r.param] ||= []).push([r.a, r.field, r.rank]);
  return out;
}

// serve.optional_writes: chain tools no main tool requires that change state, and the tools reached only through
// them: {tool: ["before <tool>: <reason>"]}
function optionalWrites(mains, chain, needs, rows, mutates = (n) => rows[n].mutates ?? mutatesByName(n)) {
  const need = (n) => needs[n].filter((x) => chain.has(x.tool));
  const req = new Set(mains), todo = [...mains];
  while (todo.length)
    for (const x of need(todo.pop()))
      if (x.required !== false && x.kind !== "fix" && !req.has(x.tool)) { req.add(x.tool); todo.push(x.tool); }
  const writes = new Set([...chain].filter((n) => !req.has(n) && mutates(n)));
  if (!writes.size) return {};
  const reach = new Set(), stack = mains.filter((m) => chain.has(m));
  while (stack.length) {
    const n = stack.pop();
    if (!reach.has(n)) { reach.add(n); for (const x of need(n)) if (!writes.has(x.tool)) stack.push(x.tool); }
  }
  const sorted = [...chain].sort();
  return Object.fromEntries(sorted.filter((n) => !reach.has(n)).map((n) => [n, sorted.flatMap((u) => need(u).filter((x) => x.tool === n)
    .map((x) => `${x.kind === "fix" ? "if " + u + " reports a problem" : "before " + u}: ${x.reason}`))]));
}

// serve.tool_entries: three or more optional sources for one tool's input are choices, not steps (export_to_arrows_json:
// five data-model loaders); a tool reached only through such choices is not a step either. {tool: ["a source for <tool>'s input"]}
function oneSource(mains, chain, needs, held) {
  const closure = (start, nxt) => { const seen = new Set(), todo = [...start]; while (todo.length) { const n = todo.pop(); if (!seen.has(n)) { seen.add(n); todo.push(...nxt(n)); } } return seen; };
  const sure = closure(mains, (n) => needs[n].filter((x) => chain.has(x.tool) && (x.required || x.kind !== "parameter")).map((x) => x.tool));
  const alt = {};
  for (const n of [...chain].sort()) {
    const opt = needs[n].filter((x) => x.kind === "parameter" && !x.required && chain.has(x.tool) && !sure.has(x.tool) && !(x.tool in held)).map((x) => x.tool);
    if (opt.length >= 3) for (const p of opt) if (!(p in alt)) alt[p] = n;
  }
  if (Object.keys(alt).length) {
    const live = closure(mains, (n) => needs[n].filter((x) => chain.has(x.tool) && !(x.tool in alt) && !(x.tool in held)).map((x) => x.tool));
    const first = Object.values(alt)[0];
    for (const n of [...chain].sort()) if (!live.has(n) && !(n in held) && !(n in alt)) alt[n] = first;
  }
  return Object.fromEntries(Object.entries(alt).map(([p, n]) => [p, [`a source for ${n}'s input`]]));
}

// serve.tool_entries: a tool reached only over edges that are not required and whose reason says so itself (HEDGED) is not a step
// either (parameter edges: oneSource; fix edges: their checks). {tool: ["before <tool>: <reason>"]}
function optionalReads(mains, chain, needs, held) {
  const live = new Set(), todo = [...mains];
  while (todo.length) {
    const n = todo.pop();
    if (!live.has(n)) { live.add(n); for (const x of needs[n]) if (chain.has(x.tool) && !(x.tool in held) && (x.required !== false || x.kind === "parameter" || x.kind === "fix" || !HEDGED.test(x.reason || ""))) todo.push(x.tool); }
  }
  const sorted = [...chain].sort();
  return Object.fromEntries(sorted.filter((n) => !live.has(n) && !(n in held))
    .map((n) => [n, sorted.flatMap((u) => needs[u].filter((x) => x.tool === n).map((x) => `before ${u}: ${x.reason}`))]));
}

// serve.behind_fix: chain tools reached only through a step that runs if a check reports a problem (a fix edge's target), past the
// held ones: {tool: ["before <tool>: <reason>"]}
function behindFix(mains, chain, needs, held) {
  const need = (n) => needs[n].filter((x) => chain.has(x.tool) && !(x.tool in held));
  const reach = new Set(), stack = [...mains];
  while (stack.length) {
    const n = stack.pop();
    if (!reach.has(n)) { reach.add(n); for (const x of need(n)) if (x.kind !== "fix") stack.push(x.tool); }
  }
  const branch = new Set([...reach].flatMap((n) => need(n).filter((x) => x.kind === "fix").map((x) => x.tool)));
  const sorted = [...chain].sort();
  return Object.fromEntries(sorted.filter((n) => !reach.has(n) && !branch.has(n) && !(n in held))
    .map((n) => [n, sorted.flatMap((u) => need(u).filter((x) => x.tool === n).map((x) => `before ${u}: ${x.reason}`))]));
}

// serve.tool_entries: the main tool's chain with steps, then the other hits as candidates
function toolEntries(ex, names, acts = []) {  // acts: the request's actions' tools in order (keyless_actions)
  const mains = acts.filter((m) => names.includes(m)).length ? acts.filter((m) => names.includes(m)) : names.slice(0, 1), cfg = {...config(ex), fill: false};
  const seq = mains.length > 1 ? mains : [];
  const chainAll = new Set(mains.flatMap((m) => rankTools(ex, [m], names.length, cfg)).filter((n) => names.includes(n)));
  const rows = Object.fromEntries(ex(ENTRIES, {n: names, c: [...chainAll].sort()}).map((r) => [r.name, r]));
  names = names.filter((n) => n in rows);
  const chain = new Set([...chainAll].filter((n) => n in rows));
  if (!names.length) return [];
  // serve.FLAGGED: edges the store's invariants flag, left out of the steps and needs (fix edges aside)
  const flag = new Set(ex(FLAGGED).map((r) => `${r.tool}>${r.needs}`));
  const keep = (n, x) => x.kind === "fix" || !flag.has(`${n}>${x.tool}`);
  const dropped = [...chain].some((n) => rows[n].needs.some((x) => x && chain.has(x.tool) && !keep(n, x)));
  const needs = Object.fromEntries(names.map((n) => [n, rows[n].needs.filter((x) => x && keep(n, x)).map((x) => {
    const y = {...x};
    if (!y.stale) delete y.stale;  // stale: toolgraph.py drift
    return y;
  })]));
  const feedsOn = ex(HAS_FEEDS).length > 0;
  const fed = feedsOn ? fedArgs(ex, names) : {};
  for (const [n, args] of Object.entries(fed)) {  // a required argument's best source orders the chain like a parameter edge
    const req = rows[n].required || [];
    for (const [p, srcs] of Object.entries(args)) {
      const [a, field, rank] = srcs[0], have = needs[n].find((x) => x.tool === a);
      if (!req.includes(p) || !names.includes(a) || rank !== 0 || (have && have.kind === "fix")) continue;
      if (have) have.required = true;
      else needs[n].push({tool: a, kind: "parameter", reason: `its result's ${field} is the ${p}`, source: "feeds", required: true});
    }
  }
  if (dropped) {  // the chain without the flagged edges: what the main tool still reaches
    const reach = new Set(), todo = mains.filter((m) => chain.has(m));
    if (!todo.length) todo.push(names[0]);
    while (todo.length) {
      const n = todo.pop();
      if (!reach.has(n)) { reach.add(n); for (const x of needs[n]) if (chain.has(x.tool)) todo.push(x.tool); }
    }
    for (const n of [...chain]) if (!reach.has(n)) chain.delete(n);
  }
  const inChain = mains.filter((m) => chain.has(m)).length ? mains.filter((m) => chain.has(m)) : names.slice(0, 1);
  const held = optionalWrites(inChain, chain, needs, rows), behind = behindFix(inChain, chain, needs, held);
  Object.assign(held, behind);
  const alt = oneSource(inChain, chain, needs, held);
  Object.assign(held, alt);
  const optional = optionalReads(inChain, chain, needs, held);
  Object.assign(held, optional);
  const numbered = new Set([...chain].filter((n) => !(n in held)));  // held: only over optional steps that change state
  const required = new Set([...numbered].flatMap((n) => needs[n].filter((x) => x.required).map((x) => `${n}>${x.tool}`)));
  const {step, checks} = steps(names[0], Object.fromEntries(names.filter((n) => numbered.has(n)).map((n) => [n, needs[n].filter((x) => numbered.has(x.tool)).map((x) => [x.tool, x.kind])])),
    dropped || Object.keys(held).length || Object.keys(fed).length || names.some((n) => chain.has(n) && rows[n].cycle) ? null : Object.fromEntries([...chain].map((n) => [n, rows[n].level])), required, mains, seq.filter((m) => numbered.has(m)));
  for (const n of numbered)  // an optional edge that closed a cycle points against the run order: left out
    needs[n] = needs[n].filter((x) => x.kind === "fix" || x.required || !numbered.has(x.tool) || step[x.tool] < step[n]);
  const last = [...seq].reverse().find((m) => numbered.has(m)) || names[0];  // the last action's tool (else the main tool) ends the steps
  const key = (n) => [chain.has(n) ? 0 : 1, n in held ? 1 : 0, n === last ? 1 : 0, step[n] || 0, checks[n]?.length ? 1 : 0];
  const order = [...names].sort((a, b) => { const x = key(a), y = key(b); return x[0] - y[0] || x[1] - y[1] || x[2] - y[2] || x[3] - y[3] || x[4] - y[4]; });
  const role = (n) => (n === names[0] || mains.includes(n) ? "main" : chain.has(n) ? "prerequisite" : "candidate");
  const lines = feedsOn  // TOOLGRAPH_FEEDS=on: the best source of each argument, as a line; else contracts.feeds
    ? Object.fromEntries(Object.entries(fed).map(([n, args]) => [n, Object.entries(args).filter(([, s]) => s[0][2] === 0).map(([p, s]) => `${p}: from ${s[0][0]} -> ${s[0][1]}`)]))
    : feeds(ex, Object.fromEntries([...numbered].map((n) => [n, rows[n].required || []])), Object.fromEntries([...numbered].filter((n) => n in step).map((n) => [n, step[n]])),
            Object.fromEntries([...numbered].map((n) => [n, new Set(needs[n].map((x) => x.tool))])));
  return order.map((n) => ({name: n, role: role(n), step: n in step ? step[n] : null,
    ...(checks[n]?.length ? {only_if: checks[n].map((c) => `${c} reports a problem`)} : {}),
    ...(n in held ? {only_if_needed: held[n], how: n in alt ? ONE_SOURCE : n in optional ? OPTIONAL_READ : (rows[n].mutates ?? mutatesByName(n)) ? ONLY_IF_NEEDED : n in behind ? ONLY_FOR_FIX : ONLY_FOR_WRITE} : {}),
    ...(n in lines ? {feeds: lines[n]} : {}), ...(feedsOn && role(n) === "main" ? {feeds_note: FEEDS_NOTE} : {}),
    ...(rows[n].mutates ? {changes_state: true} : {}), ...(rows[n].destructive ? {destructive: true} : {}),
    description: cut(rows[n].description, 300), needs: needs[n]}));
}

// skills.py: tools and skills by full-text score, merged; a skill's needs through DEPENDS_ON / USES / REQUIRES
function searchAny(ex, task, n = 20) {
  const words = (task.match(/[\p{L}\p{N}_]+/gu) || []).join(" ") || "tool";
  const rows = ["tool_text", "skill_text"].flatMap((idx) => ex(`MATCH (node) SEARCH node IN (FULLTEXT INDEX ${idx} FOR $q LIMIT $k) SCORE AS score ` +
    "RETURN node.name AS n, node.description AS d, score", {q: words, k: n}));
  return [...new Set(rows.sort((a, b) => b.score - a.score).slice(0, n).map((r) => r.n))];
}
const NEEDS = `MATCH p = (s {name: $n})-[:DEPENDS_ON|USES|REQUIRES]->()(()-[r:DEPENDS_ON|USES|REQUIRES WHERE r.required]->()){0,1}(d)
WHERE (s:Tool OR s:Skill) AND d <> s
RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths ORDER BY hops, paths DESC, d`;
function findAll(ex, task, k = 15) {  // skills.find_all, mode graph, fill false, keyless
  const hits = searchAny(ex, task);
  if (!hits.length) return [];
  const out = [];
  for (const x of [hits[0], ...ex(NEEDS, {n: hits[0]}).map((r) => r.d)]) {
    if (!out.includes(x)) out.push(x);
    if (out.length >= k) return out;
  }
  return out;
}
const LEARNED_SKILLS = "MATCH (s:Skill {status: 'accepted'})-[:USES]->(:Tool {name: $m}) WHERE $m IN s.steps " +
  "RETURN s.name AS n ORDER BY last(s.steps) <> $m, n";
const SKILL_WHY = `MATCH (s:Skill) WHERE s.name IN $s
OPTIONAL MATCH (x)-[r:REQUIRES|GUIDED_BY]->(s) WHERE x.name IN $all
OPTIONAL MATCH (s)-[u:USES|REQUIRES]->(y) WHERE y.name IN $all
RETURN s.name AS name, s.description AS description, s.path AS path, s.server AS server, s.body AS body, s.steps AS steps,
       collect(DISTINCT CASE WHEN x IS NULL THEN NULL ELSE x.name + ' needs it: ' + r.reason END) AS needed_by,
       collect(DISTINCT CASE WHEN y IS NULL THEN NULL ELSE y.name + ': ' + u.reason
                             + CASE WHEN u.stale THEN ' [stale: the skill changed since it was linked]' ELSE '' END END) AS uses`;
function skillEntries(ex, skills, found) {
  if (!skills.length) return [];
  const rows = Object.fromEntries(ex(SKILL_WHY, {s: skills, all: [...skills, ...found]}).map((r) => [r.name, r]));
  return skills.filter((n) => n in rows).map((n) => {
    const r = rows[n], dont = (r.body || "").split("\n").filter((l) => l.startsWith("- Don't call `")).map((l) => l.slice(2));
    return {name: n, kind: "skill", path: r.path, ...(r.server ? {server: r.server} : {}), description: cut(r.description, 300),
            needed_by: r.needed_by, uses: r.uses, ...(r.steps ? {steps: r.steps, how: SKILL_HOW} : {}), ...(dont.length ? {avoid: dont} : {})};
  });
}

function findTools0(ex, task, main, stop, swaps = {}) {
  let names, acts = [];
  if (main) {
    if (!ex("MATCH (t:Tool {name: $n}) RETURN t.name", {n: main}).length) throw new Error(`no tool named ${main} in this catalog`);
    names = rankTools(ex, [main, ...search(ex, task).filter((h) => h !== main)], 15, null);
  } else {
    ex("MATCH (m:Meta) RETURN m.mode AS m LIMIT 1");  // toolgraph.store_mode: "graph" without a key
    const hits = search(ex, task);  // keyless: no tool holds a request word -> no fit; else toolgraph.keyless_main
    let top = hits.length && !noFit(ex, task, stop).length ? keylessMain(ex, task, search(ex, task, 20, true), stop) : null;
    const put = top && instead(ex, task, top, stop);  // toolgraph.put_instead: a store fact replaces the pick
    if (put) { swaps[put[0]] = [top, put[1]]; top = put[0]; }
    acts = top ? keylessActions(ex, task, top, stop) : [];  // several actions: each one's tool is a main tool too
    names = top ? rankTools(ex, [top, ...acts.filter((a) => a !== top), ...hits.filter((h) => h !== top && !acts.includes(h))], 15, null) : [];
  }
  if (ex("MATCH (s:Skill) RETURN s.name LIMIT 1").length) {
    const found = findAll(ex, task).filter((n) => n.startsWith("skill."));
    if (names.length) for (const r of ex(LEARNED_SKILLS, {m: names[0]})) if (!found.includes(r.n)) found.push(r.n);
    return [...skillEntries(ex, found, names), ...toolEntries(ex, names, acts)];
  }
  return toolEntries(ex, names, acts);
}

// serve.find_tools without a key. settings: a Map kept per store (serve.SERVED)
export function findTools(ex, task, main = null, stop = new Set(), settings = new Map()) {
  const run = once(ex, settings);
  let swaps = {}, found = findTools0(run, task, main, stop, swaps), m = found.find((t) => t.role === "main");
  const picked = m && m.name in swaps ? {name: swaps[m.name][0], description: run("MATCH (t:Tool {name: $n}) RETURN t.description AS d", {n: swaps[m.name][0]})[0].d || ""} : m;
  let [why, extra] = m && !main ? weakWhy(run, task, picked, stop) : [null, {}];
  const one = m && !main && (!why || "run_by" in extra) ? generator(run, task, m.name, search(run, task), stop) : [];
  if (one.length === 1) {  // serve.find_tools: the pick only produces the change's input, and one tool here runs it
    swaps = {[one[0]]: [m.name, RUN_BY_ONE(m.name)]};
    found = findTools0(run, task, one[0], stop);
    m = found.find((t) => t.role === "main");
    [why, extra] = [null, {}];
  }
  for (const t of found) if (t.role === "main" && t.name in swaps) t.instead_of = {tool: swaps[t.name][0], why: swaps[t.name][1]};
  if (why) {
    m.weak_match = why + (m.changes_state ? "; it changes state: ask the user before calling it" : "");
    Object.assign(m, extra);
    m.by_server = byServer(search(run, task), 3, 5, task);
  } else if (m && !main && m.destructive) m.confirm = CONFIRM;
  if (m) { const have = new Set(found.map((t) => t.name)); m.other_matches = search(run, task).filter((h) => !have.has(h)).slice(0, 4); }
  return withNeeds(run, task, settle(found));
}

// serve.weak_why without a key: [why, {close_matches} of its own server or {one_of} on other servers] or [null, {}]
function weakWhy(run, task, m, stop) {
  const text = `${m.name} ${m.description || ""}`;
  if (weakMatch(task, text, stop)) return [WEAK, {}];
  const scores = search(run, task, 20, true), same = sameOperation(task, m.name, scores.map(([n]) => n));
  if (same.length) return [SAME_OP(same.join(", ")), {one_of: same}];
  if (contested(task, text, m.name, scores, stop)) return [CONTESTED, {}];
  const close = rivals(task, m.name, scores);
  if (close.length) return [RIVAL(action(task)), {close_matches: close}];
  const obj = offObject(task, text, m.name, scores, stop);
  if (obj.length) return [OFF_OBJECT(obj.join(", ")), {}];
  const runBy = generator(run, task, m.name, scores.map(([n]) => n), stop);
  return runBy.length ? [GENERATOR(action(task)), {run_by: runBy}] : [null, {}];
}

// serve.NEEDS / serve.with_needs: a date relative to today needs today's date; the serving tool (by its name words, here
// current + time) goes first as step 1, the others one step later; a candidate entry of it moves up
const REL_DATE = new RegExp("\\b(?:today|tonight|yesterday|tomorrow|(?:this|last|next|past|previous|coming) (?:week|month|year|quarter|" +
  "weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|(?:last|past|next) \\d+ (?:days|weeks|months|years)|" +
  "\\d+ (?:days|weeks|months|years) ago|current (?:date|day|time))\\b", "i");
const REQUEST_NEEDS = [["today's date", REL_DATE, ["current", "time"],
  (d) => `the request gives a date relative to today (${d}): get today's date first instead of assuming it from the data`]];
const SERVES = "MATCH (t:Tool) WHERE $s IS NULL OR t.server IN $s RETURN t.name AS n, t.description AS d, t.schema AS s ORDER BY n";
function withNeeds(ex, task, found) {
  for (const [need, pattern, nameWords_, why] of REQUEST_NEEDS) {
    const hit = (task || "").match(pattern);
    const tool = hit ? ex(SERVES, {s: null}).find((r) => nameWords_.every((w) => nameWords(shortName(r.n)).includes(w))) : null;
    const have = tool ? found.find((t) => t.name === tool.n) : null;
    if (!tool || !found.length || (have && have.role !== "candidate")) continue;
    const numbered = found.some((t) => t.step);
    for (const t of found) if (t.step) t.step += 1;
    found.splice(0, found.length, {name: tool.n, role: "prerequisite", step: numbered ? 1 : null, need, reason: why(hit[0]),
      description: cut(tool.d, 300), needs: []}, ...found.filter((t) => t !== have));
  }
  return found;
}

// serve.settle: a weak main pick's steps left out, an optional state change (only_if_needed) not numbered
function settle(found) {
  const m = found.find((t) => t.role === "main");
  for (const t of found)
    if (t.kind !== "skill" && t.role !== "verify" && ("only_if_needed" in t || (m?.weak_match && (t.role === "main" || t.role === "prerequisite")))) t.step = null;
  if (m?.weak_match) m.unconfirmed = UNCONFIRMED;
  return found;
}

// app.py /api/find: the answer, plain search's picks (flat), the nearest tools when nothing matched (near)
// (plain: the connection near and flat search on, outside the recorded find_tools statements, as in app.py)
export function apiFind(ex, task, main = null, stop = new Set(), settings = new Map(), plain = ex) {
  task = cut(task, 500);
  const tools = task.trim() ? findTools(ex, task, main, stop, settings) : [];
  return {tools, near: task.trim() && !tools.length ? search(plain, task).slice(0, 5) : [], flat: tools.length ? search(plain, task, 10) : []};
}

// contracts.WHY (app.py /api/why) and app.tool (/api/tool): the explorer's statements
export const WHY = `MATCH p = SHORTEST 1 (a:Tool {name: $a})-[:DEPENDS_ON]->+(b:Tool {name: $b})
RETURN [n IN nodes(p) | n.name] AS chain, [r IN relationships(p) | r.reason] AS reasons, [r IN relationships(p) | r.source] AS sources`;
export function apiWhy(ex, a, b) {
  const rows = ex(WHY, {a, b});
  return {query: WHY, path: rows[0] || null};
}
export function apiTool(ex, name) {
  const n = {n: name}, edge = "d.kind AS kind, d.required AS required, d.reason AS reason, d.source AS source, d.stale AS stale ORDER BY tool";
  const t = ex("MATCH (t:Tool {name: $n}) RETURN t.name AS name, t.server AS server, t.description AS description", n);
  return {tool: t[0] || null,
    needs: ex(`MATCH (:Tool {name: $n})-[d:DEPENDS_ON]->(p:Tool) RETURN p.name AS tool, ${edge}`, n),
    needed_by: ex(`MATCH (x:Tool)-[d:DEPENDS_ON]->(:Tool {name: $n}) RETURN x.name AS tool, ${edge}`, n),
    skills: ex("MATCH (s:Skill)-[r:USES]->(:Tool {name: $n}) RETURN s.name AS skill, s.description AS description, " +
               "r.reason AS reason ORDER BY skill", n),
    guided_by: ex("MATCH (:Tool {name: $n})-[r:GUIDED_BY]->(s:Skill) RETURN s.name AS skill, r.reason AS reason ORDER BY skill", n)};
}
