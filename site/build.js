// A keyless graph from a pasted MCP tools/list, built in the browser on Relate WASM (the Hero's "Your tools").
//
// What it builds, without an API key:
//   (:Tool) nodes with the words of the name and the description, and the full-text index keyless search reads;
//   (:Tool)-[:FEEDS {from_field, to_param, rank}]->(:Tool) when one tool's result field fills another's argument, matched
//     by name as gaps.py feeds picks its candidates: a field of the declared result (MCP outputSchema) named like the
//     argument, or <noun>_id <- an `id` field of a tool whose name holds the noun. A tool that declares no result: the
//     argument's words hold the name noun of a tool that lists or reads (channel_id <- slack_list_channels), as
//     contracts.feeds does. Up to 3 sources per argument, best first: fewer inputs, then the name. gaps.py feeds asks
//     a model to choose among such candidates; here the first one is kept, so it can be wrong;
//   (:Tool)-[:DEPENDS_ON {kind: 'parameter'}]->(:Tool) along each argument's best source, so find_tools (site/find.js)
//     walks it and sets the run order.
// What it does not build: the reasoned DEPENDS_ON edges an LLM writes (checks, preconditions, state reads: "git_status
// before git_commit"), the asks and vectors search uses with a key. Those need `toolgraph.py index` with a key.
import { GENERIC, READ_VERBS, WRITE_VERBS, noun } from "./find.js";

// toolgraph.STOP (tests/test_site.py checks the list against toolgraph.py)
export const STOP = ["about", "all", "also", "and", "any", "are", "but", "can", "check", "could", "current", "find", "for", "from",
  "get", "has", "have", "help", "how", "into", "its", "just", "know", "like", "make", "need", "not", "now", "out", "please",
  "set", "show", "some", "status", "sure", "tell", "than", "that", "the", "their", "them", "then", "there", "they", "this",
  "tool", "use", "user", "want", "was", "what", "when", "will", "with", "would", "you", "your"];

export const MAX_TOOLS = 400;

// contracts.words: entityNames -> [entity, name]; repo_path -> [repo, path]; paths -> [path]
const words = (name) => (String(name).replace(/([a-z0-9])([A-Z])/g, "$1_$2").toLowerCase().match(/[a-z0-9]+/g) || [])
  .map((p) => (p.endsWith("s") && p.length > 3 ? p.slice(0, -1) : p));
// gaps.fields: the leaf paths of a JSON Schema ({"type": "array", "items": {"properties": {"id": ...}}} -> ["[].id"])
export function fields(s, at = "") {
  if (!s || typeof s !== "object" || Array.isArray(s)) return [];
  if (s.type === "array") { const f = fields(s.items, at + "[]"); return f.length ? f : [at + "[]"]; }
  const out = Object.entries(s.properties || {}).flatMap(([k, v]) => fields(v, at ? `${at}.${k}` : k));
  return out.length ? out : at ? [at] : [];
}
const ID_WORDS = new Set(["id", "number", "name", "key", "token", "ts", "uuid", "sha", "slug", "email", "handle", "ref"]);
const leaf = (path) => path.replaceAll("[]", "").split(".").pop();
// reads or lists by its name: the first word after the server's own words a read verb, no write verb
// (slack.slack_list_channels; contracts.mutates_by_name turned around)
const reads = (name) => {
  const i = name.indexOf("."), server = new Set(words(name.slice(0, i))), w = words(name.slice(i + 1)).filter((x) => !server.has(x));
  return w.length > 0 && READ_VERBS.has(w[0]) && !w.some((x) => WRITE_VERBS.has(x));
};

// the tools of a tools/list reply: {"tools": [...]}, a JSON-RPC response {"result": {"tools": [...]}}, or a bare list
export function parseTools(text) {
  let j;
  try { j = JSON.parse(text); } catch (e) { throw new Error(`Not JSON: ${e.message}`); }
  const list = Array.isArray(j) ? j : Array.isArray(j?.tools) ? j.tools : Array.isArray(j?.result?.tools) ? j.result.tools : null;
  if (!list) throw new Error('Expected a tools/list reply: {"tools": [...]}, {"result": {"tools": [...]}} or a list of tools.');
  const tools = list.filter((t) => t && typeof t.name === "string" && t.name.trim());
  if (!tools.length) throw new Error("No tool with a name in it.");
  if (tools.length > MAX_TOOLS) throw new Error(`${tools.length} tools: this page builds up to ${MAX_TOOLS}. The CLI has no limit.`);
  return tools;
}

// {data, feeds, stats}: data in the store export's shape (site/find.js loadStore), feeds the FEEDS edges to create
export function buildStore(tools, server = "mine") {
  server = (server || "mine").trim().replace(/[\s.]+/g, "-") || "mine";
  const seen = new Set(), ts = [];
  for (const t of tools) {
    const name = `${server}.${t.name.trim()}`;
    if (seen.has(name)) continue;
    seen.add(name);
    const input = t.inputSchema || t.input_schema || {}, output = t.outputSchema || t.output_schema || null;
    ts.push({name, server, description: String(t.description || "").trim() || t.name,
             args: Object.keys(input.properties || {}), required: (input.required || []).filter((a) => typeof a === "string"),
             outputs: output ? fields(output) : null});
  }
  const byLeaf = new Map();
  for (const t of ts) for (const p of t.outputs || []) { const k = leaf(p); byLeaf.set(k, [...(byLeaf.get(k) || []), [t.name, p]]); }
  const tool = new Map(ts.map((t) => [t.name, t]));
  const feeds = [];
  for (const b of ts) {
    const mine = new Set((b.outputs || []).map(leaf));  // a tool that takes what this one returns runs after it
    for (const a of b.args) {
      const req = b.required.includes(a);
      // a source must not need the value itself, nor what this tool returns
      const ok = (m) => m !== b.name && !tool.get(m).required.includes(a) && !tool.get(m).required.some((x) => mine.has(x));
      const aw = words(a);
      let cands = GENERIC.has(a.toLowerCase()) ? [] : (byLeaf.get(a) || []).map(([m, p]) => [m, p, "a field of its result is named like the argument"]);
      if (!cands.length && a.endsWith("_id"))
        cands = (byLeaf.get("id") || []).filter(([m]) => { const nw = new Set(words(m.split(".").pop())); return words(a.slice(0, -3)).every((w) => nw.has(w)); })
          .map(([m, p]) => [m, p, `its result has an id and its name holds "${a.slice(0, -3)}"`]);
      // no declared result: an id-like argument (channel_id, issue_number, table_name) whose other words name the
      // object of a tool that lists or reads (gaps.py's prompt: an id, a token, a name the agent must not guess)
      if (!cands.length && req && aw.length > 1 && ID_WORDS.has(aw[aw.length - 1]))
        cands = ts.filter((m) => !m.outputs && reads(m.name) && aw.some((w) => noun(m.name).has(w) && !GENERIC.has(w)))
          .map((m) => { const nn = noun(m.name), rest = aw.filter((x) => !nn.has(x));
                        return [m.name, rest.length && rest.length < aw.length ? rest.join("_") : a, `it lists or reads ${[...nn].filter((w) => aw.includes(w)).join(", ")}; no declared result, so the field is a guess`]; });
      const ranked = cands.filter(([m]) => ok(m)).sort(([x], [y]) => tool.get(x).required.length - tool.get(y).required.length
        || tool.get(x).args.length - tool.get(y).args.length || (x < y ? -1 : x > y ? 1 : 0));
      const used = new Set();
      for (const [m, p, why] of ranked) {
        if (used.has(m) || used.size === 3) continue;
        used.add(m);
        feeds.push({a: m, b: b.name, f: p, p: a, i: used.size - 1, w: why, req});
      }
    }
  }
  // one DEPENDS_ON per pair along the best sources; required if a required argument takes the value
  const deps = new Map();
  for (const e of feeds.filter((e) => e.i === 0)) {
    const k = `${e.b}>${e.a}`, d = deps.get(k) || {a: e.b, b: e.a, p: {kind: "parameter", required: false, reason: "", source: "feeds, name match (no key)"}, parts: []};
    d.p.required ||= e.req;
    d.parts.push(`its result's \`${e.f}\` is the \`${e.p}\``);
    deps.set(k, d);
  }
  const data = {
    tools: ts.map((t) => ({name: t.name, server: t.server, description: t.description,
                           words: `${t.name.replaceAll(".", " ").replaceAll("_", " ").replaceAll("-", " ")} ${words(t.name.split(".").pop()).join(" ")}`,
                           ...(t.required.length ? {required: t.required} : {})})),
    skills: [], meta: [], links: [], flagged: [], stop: STOP,
    deps: [...deps.values()].map((d) => ({a: d.a, b: d.b, p: {...d.p, reason: d.parts.join("; ")}})),
    fulltext: [{name: "tool_text", label: "Tool", props: ["words", "description"]}],
  };
  const stats = {tools: ts.length, declared: ts.filter((t) => t.outputs).length, feeds: feeds.length, best: feeds.filter((e) => e.i === 0).length,
                 deps: data.deps.length, required: data.deps.filter((d) => d.p.required).length,
                 unfed: ts.flatMap((t) => t.required.filter((a) => !feeds.some((e) => e.b === t.name && e.p === a)).map((a) => [t.name, a]))};
  return {data, feeds, stats};
}

export const CREATE_FEEDS = "UNWIND $e AS e MATCH (a:Tool {name: e.a}), (b:Tool {name: e.b})\n" +
  "CREATE (a)-[:FEEDS {from_field: e.f, to_param: e.p, why: e.w, rank: e.i, source: 'name'}]->(b)";
export const GRAPH = ["MATCH (t:Tool) RETURN t.name AS id, t.server AS server, t.description AS description ORDER BY id",
  "MATCH (a:Tool)-[d:DEPENDS_ON]->(b:Tool) RETURN a.name AS source, b.name AS target, d.kind AS kind, d.required AS required, d.reason AS reason, d.source AS provenance"];

// the built store in an empty RelateDb (ex: one statement -> rows), and the graph the page draws (app.py graph_of)
export function loadBuilt(ex, built, loadStore) {
  loadStore(ex, built.data);
  if (built.feeds.length) ex(CREATE_FEEDS, {e: built.feeds.map(({a, b, f, p, i, w}) => ({a, b, f, p, i, w}))});
  return {nodes: ex(GRAPH[0]), edges: ex(GRAPH[1])};
}
