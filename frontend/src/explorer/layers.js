// The explorer's three layers (app.py /api/layers): the tool graph in the middle, the experience memory above it and
// the environment below, joined on the tool's name. Every node and line here is a row Relate returned: a Skill USES
// a tool, a Run it was DISTILLED_FROM, an AntiPattern it AVOIDS (GROUNDED_IN a run); a Table or a folder LISTED_BY
// the tool that listed it, a folder CONTAINS its entries. Nothing is added when a layer is empty.

export const LAYERS = ["memory", "tools", "env"];
export const LAYER_NAME = { tools: "Tools", env: "Environment", memory: "Memory" };
const base = (p) => String(p).replace(/\/+$/, "").split("/").pop();

// {nodes: Map(id -> node), rows: {mem2, mem1, env1, env2}: [id], cross: [{from, to, rel, layer}], inner: [...]}
// node: {id, layer, kind, label, title, tip, anchors: [tool names], data}
export function layerGraph(data) {
  const nodes = new Map(), cross = [], inner = [], rows = { mem2: [], mem1: [], env1: [], env2: [] };
  if (!data || data.error) return { nodes, rows, cross, inner };
  const add = (row, n) => { if (!nodes.has(n.id)) { nodes.set(n.id, n); rows[row].push(n.id); } return nodes.get(n.id); };
  const m = data.memory || {}, e = data.env || {};

  for (const s of m.skills || []) {
    const uses = (m.uses || []).filter((u) => u.skill === s.name);
    add("mem1", { id: `skill:${s.name}`, layer: "memory", kind: "Skill", label: s.name, title: `Skill ${s.name}`,
      tip: s.description || "", anchors: uses.map((u) => u.tool), data: s });
    for (const u of uses) cross.push({ from: `skill:${s.name}`, to: u.tool, rel: "USES", layer: "memory", i: u.i });
  }
  for (const r of m.runs || []) {
    add("mem2", { id: `run:${r.id}`, layer: "memory", kind: "Run", label: `run ${r.seq}`, title: `Run ${r.seq}${r.done ? ", done" : ""}`,
      tip: r.task || "", anchors: [], data: r });
    inner.push({ from: `skill:${r.skill}`, to: `run:${r.id}`, rel: "DISTILLED_FROM", layer: "memory" });
  }
  for (const a of m.avoids || []) {
    const id = `anti:${a.skill}:${a.tool}`;
    if (!nodes.has(id)) {
      add("mem2", { id, layer: "memory", kind: "AntiPattern", label: `avoid ${a.tool.split(".").pop()}`,
        title: `AntiPattern: ${a.tool}`, tip: a.error || "", anchors: [], data: a });
      inner.push({ from: `skill:${a.skill}`, to: id, rel: "AVOIDS", layer: "memory" });
    }
    if (a.run) inner.push({ from: id, to: `run:${a.run}`, rel: "GROUNDED_IN", layer: "memory", i: a.at });
  }
  for (const f of m.fails || []) {
    add("mem1", { id: `fails:${f.tool}`, layer: "memory", kind: "FailsHere", label: `fails here: ${f.tool.split(".").pop()}`,
      title: `FailsHere: ${f.tool}`, tip: f.error || "", anchors: [f.tool], data: f });
  }

  const listed = e.listed || [];
  for (const t of e.tables || []) {
    const by = listed.filter((l) => l.label === "Table" && l.key === t.name);
    add("env1", { id: `table:${t.server}:${t.name}`, layer: "env", kind: "Table", label: t.name,
      title: `Table ${t.name}${t.stale ? " (stale)" : ""}`, tip: t.columns?.length ? `columns: ${t.columns.join(", ")}` : "",
      anchors: by.map((l) => l.tool), listers: by.filter((l) => l.rel === "LISTED_BY").map((l) => l.tool), data: t });
    for (const l of by) cross.push({ from: `table:${t.server}:${t.name}`, to: l.tool, rel: l.rel, layer: "env" });
  }
  for (const d of e.dirs || []) {
    const by = listed.filter((l) => l.label === "Dir" && l.key === d.path);
    add("env1", { id: `dir:${d.path}`, layer: "env", kind: "Dir", label: `${base(d.path)}/`, title: `Folder ${d.path}${d.stale ? " (stale)" : ""}`,
      tip: `listed ${d.seen_at || ""}`, anchors: by.map((l) => l.tool), listers: by.map((l) => l.tool), data: d });
    for (const l of by) cross.push({ from: `dir:${d.path}`, to: l.tool, rel: "LISTED_BY", layer: "env" });
  }
  for (const f of e.files || []) {
    const parent = `dir:${f.dir}`;
    if (!nodes.has(parent)) continue;
    add("env2", { id: `entry:${f.path}`, layer: "env", kind: f.label, label: f.label === "Dir" ? `${base(f.path)}/` : base(f.path),
      title: `${f.label === "Dir" ? "Folder" : "File"} ${f.path}`, tip: `in ${f.dir}`, anchors: [], data: f });
    inner.push({ from: parent, to: `entry:${f.path}`, rel: "CONTAINS", layer: "env" });
  }
  // a node with no tool of its own sits under the nodes it hangs from
  for (const ed of inner) {
    const a = nodes.get(ed.from), b = nodes.get(ed.to);
    if (a && b && !b.anchors.length) b.parents = [...(b.parents || []), a.id];
  }
  return { nodes, rows, cross, inner };
}

// one line per layer for the toggles and the side panel
export function layerCounts(data, graph) {
  const m = data?.memory || {}, e = data?.env || {};
  const n = (k, one, many = one + "s") => `${k} ${k === 1 ? one : many}`;
  const tools = graph && !graph.error ? graph.nodes.filter((x) => !x.skill).length : 0;
  const mem = [m.skills?.length ? n(m.skills.length, "skill") : "", m.all_runs ? n(m.all_runs, "run") : "",
               m.avoids?.length ? n(new Set(m.avoids.map((a) => a.skill + a.tool)).size, "anti-pattern") : "",
               m.fails?.length ? n(m.fails.length, "tool failing here", "tools failing here") : ""].filter(Boolean).join(", ");
  const env = [e.tables?.length ? n(e.tables.length, "table") : "", e.dirs?.length ? n(e.dirs.length, "folder") : "",
               e.files?.length ? n(e.files.length, "entry", "entries") : ""].filter(Boolean).join(", ");
  return { tools: tools ? n(tools, "tool") : "", env, memory: mem };
}

// the tools a layer node points at, the tools that need those first (for a listing), and the DEPENDS_ON lines among
// them in run order (the canvas's lit shape)
export function litFromLayer(node, LG, graph) {
  if (!node || !graph || graph.error) return null;
  let anchors = node.anchors;
  if (!anchors.length) { // a run, an anti-pattern, a file: the tools of what it hangs from
    const up = (id, seen = new Set()) => {
      const n = LG.nodes.get(id);
      if (!n || seen.has(id)) return [];
      seen.add(id);
      return n.anchors.length ? n.anchors : (n.parents || []).flatMap((p) => up(p, seen));
    };
    anchors = [...new Set((node.parents || []).flatMap((p) => up(p)))];
    if (node.kind === "AntiPattern") anchors = [...new Set([node.data.tool, ...anchors])];
  }
  const deps = graph.edges.filter((e) => !["USES", "REQUIRES", "GUIDED_BY"].includes(e.kind));
  const set = new Set(anchors);
  const listing = node.layer === "env";
  const listers = new Set(node.listers || []);
  const needers = listing ? deps.filter((e) => listers.has(e.target) && !set.has(e.source)).map((e) => e.source) : [];
  const all = new Set([...anchors, ...needers]);
  const order = node.kind === "Skill" ? node.data.steps || [] : [];
  return {
    steps: [...anchors.map((name) => ({ name, main: true, ...(order.includes(name) ? { num: order.indexOf(name) + 1 } : {}) })),
            ...[...new Set(needers)].map((name) => ({ name, side: "out" }))],
    edges: deps.filter((e) => all.has(e.source) && all.has(e.target) && (set.has(e.source) || set.has(e.target)))
      .map((e) => ({ from: e.target, to: e.source, required: e.required, stale: e.stale, side: set.has(e.source) && set.has(e.target) ? undefined : "out" })),
  };
}
