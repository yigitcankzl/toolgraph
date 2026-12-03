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

## 2. Variants on dev (`tldev.py trials`, `tldev.py d2`; PREREG "Ranking settings")

Every arm is `rank_tools` with the config shown; 705 dev requests; complete@10 / @15. Margin rule (PREREG, fixed
before the trials): +1.5 points at one K, no more than -1.0 at the other.

| Store | closure | hops | @10 | @15 | note |
|---|---|---|---|---|---|
| o5v4 | tier3 (baseline) | 4 | 0.687 | 0.773 | 484 / 545 |
| o5v4 | tier3+ask (A3 lexical) | 4 | 0.569 | 0.773 | |
| o5v4 | tier3+askdrop | 4 | 0.143 | 0.163 | |
| o5v4 | tier3+hits (A3 top-20 hits) | 4 | 0.594 | 0.773 | |
| o5v4 | tier3+hitsdrop | 4 | 0.116 | 0.128 | |
| o5v4 | tier3+conv (A1, nearest labelled tool) | 4 | 0.687 | 0.769 | 261 CONVENTION edges |
| o5v4 | tier3+conv (A1-3, 2 of 3 nearest) | 4 | 0.687 | 0.767 | 324 edges |
| o5v4 | **tier3 (D1)** | **5** | **0.702** | **0.835** | 495 / 589: +1.6 / +6.2, candidate |
| o5v4 | tier3+ask | 5 | 0.582 | 0.835 | |
| o5v4 | tier3+askdrop | 5 | 0.140 | 0.163 | |
| o5v4 | tier3+hits | 5 | 0.610 | 0.835 | |
| o5v4 | tier3+hitsdrop | 5 | 0.116 | 0.128 | |
| o5v4 | tier3+conv (A1) | 5 | 0.702 | 0.834 | candidate, lower sum |
| o5v4 | tier3+conv (A1-3) | 5 | 0.702 | 0.834 | candidate, lower sum |
| o5v4 | tier3 (D1) | 6 | 0.702 | 0.830 | candidate, lower sum |
| o5v4 | tier3min2 (D2, no 1-vote edges) | 4 | 0.689 | 0.742 | fails @15 |
| o5v4 | tier3min2 (D2) | 5 | 0.689 | 0.742 | fails @15 |
| o5e | plain (baseline) | 4 | 0.661 | 0.773 | 466 / 545 |
| o5e | plain+ask | 4 | 0.573 | 0.772 | |
| o5e | plain+askdrop | 4 | 0.143 | 0.160 | |
| o5e | plain+hits | 4 | 0.579 | 0.772 | |
| o5e | plain+hitsdrop | 4 | 0.116 | 0.126 | |
| o5e | plain+conv (A1) | 4 | 0.661 | 0.769 | 253 edges |
| o5e | plain+conv (A1-3) | 4 | 0.661 | 0.769 | 336 edges |
| o5e | plain (D1) | 5 | 0.658 | 0.779 | |
| o5e | **plain (D1)** | **6** | **0.674** | **0.835** | 475 / 589: +1.3 / +6.2, candidate |
| o5e | plain+ask | 6 | 0.584 | 0.833 | |
| o5e | plain+askdrop | 6 | 0.142 | 0.163 | |
| o5e | plain+hits | 6 | 0.589 | 0.834 | |
| o5e | plain+hitsdrop | 6 | 0.116 | 0.126 | |
| o5e | plain+conv (A1) | 6 | 0.674 | 0.835 | candidate, tie: more mechanism |
| o5e | plain+conv (A1-3) | 6 | 0.674 | 0.835 | candidate, tie: more mechanism |

Why A1 and A3 fail:

- **A3** (request-conditional optional edges) loses 9-12 points at 10 in every form. Moving unmatched optional
  edges to the back pushes needed tools out, because the dataset counts optional prerequisites as needed whatever the
  wording (see section 1), and fix tools (get_wifi_status -> set_wifi_status) are optional edges in the graph that the
  labels always want. Dropping them ("drop") is a collapse: the required-only closure of the right main tool holds
  the whole needed set in only 54 of 705 dev requests.
- **A1** (conventions appended last) never changes @10 (the chain fills 10 before the conventions are reached) and
  costs 0.1-0.6 at 15: the nearest labelled tool's conventions are mostly ones the chain already has (wifi, email,
  location) and the rest (screen brightness, system language, user profile) are as often wrong as right.
- **D2** (no single-builder edges in tier3's second walk) removes airplane mode but also needed tools: -3.1 at 15.
- **D1** (hop limit 5 for o5v4, 6 for o5e) is the only gain, and it comes from the failure analysis: the fix tool at
  the end of a long convention chain (get_cellular_service_status -> set_cellular_service_status) sits one hop past
  the limit.

## 3. Test look and adoption

Fourteenth test look (`tldev.py test`, 786 requests): o5v4 tier3 5 hops 0.664 / 0.800 (was 0.668 / 0.768 at 4),
o5e plain 6 hops 0.630 / 0.800 (was 0.637 / 0.776). Both meet the rule; both stores got `(:Meta {closure, hops})`.
`reproduce.py` now prints 63.0 / 80.0 (plain, 6 hops) and 66.4 / 80.0 (tier3, 5 hops); every other row unchanged.

## Proposed README text (adopted settings)

Results table, replace the two rows:

    | **Toolgraph**, same 20 labels, Claude Opus 5.5 added as a third builder | **63.0%** | **80.0%** |
    | **Toolgraph**, four builder graphs, edges most builders agree on first | **66.4%** | **80.0%** |

and after the table: "The hop limit (5 for the vote-ordered graph, 6 for o5e) was chosen on the dev split from a
failure analysis (a fix tool one hop past the old 4-hop limit) and is stored in each graph's (:Meta) node; at 4 hops
the two rows were 66.8 / 76.8 and 63.7 / 77.6." The intro sentence "Toolgraph does it 66.8% of the time" becomes 66.4%
(or "80% of the time with 15 tools", the number find_tools returns).

## Merge notes

- `toolgraph.py`: `prereqs` gains `task`, `hits` (default unused) and closure suffixes `+ask`, `+askdrop`, `+hits`,
  `+hitsdrop`, `+conv`, and base `min2` / `tier3min2`; the walk moved into a new `walk()`; `STOP`, `words()` added.
  `rank_tools` gains `task=None` and passes `ranking[:20]` as hits; `find` passes the task. Existing closure values
  (plain, required_tail, tier3) give the same lists as before (reproduce.py rows for stores without changed Meta are
  identical). serve.py is not touched (runtime-fix works there); it calls `rank_tools` positionally, still valid.
- Stores: `stores/toollinkos-o5v4.rl` and `stores/toollinkos-o5e.rl` now hold one (:Meta) node each (binary change).
  Nothing else in them changed. demo.rl untouched.
- `reproduce.py`: a comment on the print line only (docstring kept as on main to avoid a conflict with main's
  "about 10 seconds"); its output for o5e / o5v4 changes because of the Meta nodes. `git merge-tree main tl-dev`
  is clean as of main 359b0f7. main's README was rewritten after the branch point: apply the proposal to that text.
- `RESULTS.md`: Current numbers rows for o5e / o5v4 and a new section at the end; `PREREG.md`: a new section at the
  end. README is not edited (proposal above); its table and the "66.8%" in the intro go stale until it is.
- `tokens.py` and `fair_eval.py` use the older `graph_rank` (4 hops) path, not `config`; their printed numbers are
  unchanged.
