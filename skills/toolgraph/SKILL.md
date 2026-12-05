---
name: toolgraph
description: Use the Toolgraph MCP server to run a task with the right tools in the right order. Call find_tools first, then run its steps in order with call_tool.
---

# Toolgraph

Toolgraph stands in for every tool of the servers behind it. It knows which tools a task needs, which must run
first, and why.

1. **Call `find_tools` first**, with the task in plain words. Do not guess tool names.
2. **Read the answer.** Each tool has a `role` (`main`, `prerequisite`, `candidate`), a `step` and `needs`: the tools
   that must run before it, each with a `reason`. Candidates have no step and are not part of the chain.
3. **Run the steps in order** with `call_tool` (the tool's arguments next to `name`, as each entry's `call` shows) or by
   the tool's own name, lowest `step` first; tools with the same step
   don't depend on each other. The main tool runs last; fill its arguments from the earlier results. A tool with
   `only_if` runs only when the check it names reports a problem.
4. **Wrong main tool?** Call `find_tools` again with `main` set to a tool from `other_matches` or the candidates.
   With `weak_match` or `confirm` on the main tool, ask the user before calling it. If the answer is "No tool in
   this catalog can do this task", tell the user instead of improvising with another tool.
5. **When a call fails**, read the note `call_tool` adds: it names what should have run first. Run that, then retry.
6. A need marked `stale` comes from a tool or skill that changed after the graph was built: follow it, but check
   the result.

On a server started with `TOOLGRAPH_CODE=on`, `plan_code` returns the same steps as a Python program; fill in its
`ARG(...)` placeholders and run it with `run_code`.
