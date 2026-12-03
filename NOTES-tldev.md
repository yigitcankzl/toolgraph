# Notes, branch tl-dev: ranking settings on dev (conventions, request-conditional optional edges)

Working notes for merging. Dev only unless stated: 705 dev requests without the 20 labelled tools, saved embedding
rankings and LLM main picks, every arm through `toolgraph.rank_tools`. Script: `tldev.py`.

## 1. Failure analysis (dev; `tldev.py why`)

Baselines reproduce the recorded dev numbers: o5v4 tier3 484 / 545 complete (0.687 / 0.773), o5e plain 466 / 545
(0.661 / 0.773) at 10 / 15 tools.

Failed requests by cause (counts of 705). "Edge missing": the main pick is right but a needed tool is not in its
closure at all. "Budget": every needed tool is in the closure, but some rank past k.

| Store, k | complete | edge missing | budget | wrong main pick |
|---|---|---|---|---|
| o5v4 tier3, 10 | 484 | 117 | 57 | 47 |
| o5v4 tier3, 15 | 545 | 112 | 9 | 39 |
| o5e plain, 10 | 466 | 117 | 77 | 45 |
| o5e plain, 15 | 545 | 113 | 9 | 38 |

What the missing tools are (dataset labels, diagnosis only):

- **Almost all are the catalog's core tools (conventions), not other regular tools.** o5v4 at 10: 329 missing tool
  slots, 309 of them core tools; at 15, 180 of 189. The rest are regular tools reached through another tool.
- **Mostly optional edges in the dataset.** Not in the closure, o5v4 at 15: 119 TOOL_INDIRECTLY (optional), 33
  TOOL_DIRECTLY, 7 parameter edges. Past k at 10: 76 TOOL_DIRECTLY, 42 TOOL_INDIRECTLY, 24 parameter.
- **The single biggest hole is a hop limit, not a missing edge.** `set_cellular_service_status` is missing in 54-55
  failures; in 54 of them the graph has the chain (e.g. update_application_by_name -> ... -> get_cellular_service_status at 4 hops ->
  set_cellular_service_status at 5), but the closure stops at 4 hops. Edge-missing failures at 15 whose missing tools
  are all 5-6 hops away: 50 for each store (17 distinct main tools: update_application_by_name, launch_chrome,
  add_google_calendar_reminder, population and app-launch tools...).
- Other conventions absent from the closure: get_current_storage_space 19, get_installed_applications 19,
  get/set_do_not_disturb_status 12 + 12 (o5e also get_cellular_service_status 41).
- **Budget is spent on optional edges.** In the budget failures at 10, the unneeded tools in the list arrive through
  an optional (required=false) edge 235 times vs 30 through required edges (o5e 277 vs 47). The top ones are
  get/set_airplane_mode_status (146 / 132), get_system_language 58, get_cellular_service_status 47: the graph links
  get_wifi_status and get_cellular_service_status to airplane mode, so every online tool drags it in.
- Wrong main pick: 47 (o5v4) / 45 (o5e) at 10; with an oracle pick o5v4 reaches 0.732 / 0.811, o5e 0.702 / 0.810.
  Main-pick work was done in work group 4 (W2, W4, W4b, all rejected); not repeated.

Ceilings for "append at the lowest tier" (oracle: right main tool, then exactly the needed tools the chain lacks,
appended after the chain): o5v4 0.762 / 0.923, o5e 0.736 / 0.932. So conventions appended last can matter at 15 tools
(+11 points over the oracle pick) but hardly at 10 (+3): the chain alone usually fills 10.

**Consequence for A3 (request-conditional optional edges).** In ToolLinkOS the needed set is a function of the main
tool only: the 705 dev requests have 235 main tools, and no main tool has two different needed sets. The dataset keeps
the optional (INDIRECTLY) prerequisites of the main tool in 96% (parameter) and 74% (tool) of requests regardless of
wording. So nothing in a request's words decides whether "weather" or "date" is needed here; A3 can only help where
its matches happen to coincide with the main tool's optional edges. It is still tried below, as asked, but the
benchmark cannot reward it by design.
