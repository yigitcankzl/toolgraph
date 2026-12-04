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
         "       collect(CASE WHEN x IS NULL THEN NULL ELSE {tool: x.name, kind: d.kind, reason: d.reason, source: d.source} END) AS needs",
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

export function find(ex, task, stop = new Set(), chosen = null) {
  const ran = [];
  const run = (name, params) => {
    const t = performance.now(), rows = ex(QUERIES[name], params);
    ran.push({name, cypher: QUERIES[name], params, rows, ms: performance.now() - t});
    return rows;
  };
  const words = (task.toLowerCase().match(/[\p{L}\p{N}]+/gu) || ["tool"]).join(" ");  // AND/OR/NOT are not operators; _ splits words
  const hits = run("search", {q: words});
  if (!hits.length) return {tools: [], ran};
  const main = chosen || hits[0].tool;
  const chain = [main, ...run("prerequisites", {main}).map(r => r.tool)];
  const rows = Object.fromEntries(run("steps", {chain}).map(r => [r.tool, {...r, needs: r.needs.filter(Boolean)}]));

  // A tool reached only through "fix" edges runs only if its check reports a problem: it takes its check's step.
  const edges = chain.flatMap(n => rows[n].needs.map(x => ({from: n, to: x.tool, kind: x.kind})));
  const fixOnly = new Set(edges.filter(e => e.kind === "fix").map(e => e.to)
    .filter(p => p !== main && !edges.some(e => e.to === p && e.kind !== "fix")));
  const step = {}, checks = {};
  for (const n of chain) if (!fixOnly.has(n) && n !== main) step[n] = rows[n].step;
  step[main] = Math.max(0, ...Object.values(step)) + 1;  // the main tool is always the last step
  for (const f of fixOnly) {
    checks[f] = edges.filter(e => e.to === f && e.kind === "fix" && !fixOnly.has(e.from)).map(e => e.from);
    step[f] = Math.max(1, ...checks[f].map(c => step[c] || 1));
  }
  const weak = weakMatch(task, `${main} ${rows[main].description || ""}`, stop);
  const key = n => [n === main ? 1 : 0, step[n], fixOnly.has(n) ? 1 : 0];
  const order = [...chain].sort((a, b) => { const x = key(a), y = key(b); return x[0] - y[0] || x[1] - y[1] || x[2] - y[2]; });
  return {ran, tools: order.map(n => ({name: n, role: n === main ? "main" : "prerequisite", step: step[n],
    ...(fixOnly.has(n) ? {only_if: checks[n].map(c => `${c} reports a problem`)} : {}),
    ...(n === main && !chosen && weak ? {weak_match: true} : {}),
    ...(n === main && !chosen && !weak && rows[n].destructive ? {confirm: true} : {}),  // deletes or overwrites: ask first
    ...(n === main ? {other_matches: hits.map(h => h.tool).filter(h => !chain.includes(h)).slice(0, 4)} : {}),
    description: rows[n].description, needs: rows[n].needs}))};
}
