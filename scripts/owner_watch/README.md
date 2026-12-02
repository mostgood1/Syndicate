# Owner Watch

The **Owners** tab of the local dashboard hub (`C:\SyndicateProd\dashboards\index.html#owners`). One panel per
owner area in `.syndicate/owners.md`, so each owner lane sees the data it works from. Deep link to one area with
`#owners/<area>`, for example `#owners/college-basketball`.

It is **read-only and local**. It reads the fleet data root over the WSL share
(`//wsl.localhost/Ubuntu-24.04/home/amyn/syndicate-prod/data`) and `owners.md` / `lanes.md` from the primary checkout,
then writes one self-contained page. Nothing on the fleet reads what it writes, it prices and places nothing, and
installing or changing it is not a fleet deploy (betting change: no).

## What each owner gets

| area | panels |
|---|---|
| every area | owner lane or caretaker, open child lanes, newest dated line of the owner block, its feeds with age (amber = stale for that feed's cadence, red = missing), links to its app routes |
| basketball (NBA, WNBA) | **live edge context** per game: last state (score, clock, % of regulation played), game shape (margin: close / lead / blowout), pace (points so far / share played, against the model's live total and the book's line), the model-vs-line gap on the current main ML / spread / total with the side it favours and why a gap is withheld, distinct MODEL != LINE flags today (and how many were priceable); FG%, fouls / bonus and foul trouble columns (say "not captured" until a play-by-play capture exists); nightly live accuracy (model minus market Brier); MODEL != LINE edge-accuracy cells by market and phase |
| college basketball (NCAAB, WNCAAB) | the same as basketball |
| football (NFL, NCAAF) | live edge context (no basketball columns), nightly accuracy, edge-accuracy cells |
| nhl, soccer | live edge context (goals; spreads are display-only on NHL, soccer is paper-only), nightly accuracy |
| mlb | the off-season ledger age, so a quiet pipeline reads as quiet, not broken |
| live-rail, execution, decision-engine | their feeds, and a link to the hub tab that already serves them (Rail / Portfolio / Engine Watch) |
| board, surfaces, intelligence | board builder heartbeat, suggested set, intelligence state history |
| cheat-sheets | cross-sport tickets: last graded days' record and units |
| evaluation | model scorecard and weekly backtests, plus the last 3 nightly live accuracy rows of every sport |
| fleet-ops | refresh status and odds events freshness |
| ledger | open lanes per area |

A **flag** is the rail's rule (`syndicate/templates/intelligence.html` `liveRowFreshEdge`): the live model at least
3 points off the book's no-vig fair on a quote no older than 120 s, counted once per (segment, market, line, side)
at its first sighting, the same rule as `scripts/live_edge_accuracy.py`.

## Data it reads

- `<sport>_source/data/live_gameline_ledger/live_gameline_ledger_<slate>.jsonl`, the newest file per sport, read
  incrementally: `cache/ledger_<sport>.json` keeps the byte offset and per-game aggregates, so a run parses only new
  rows (first run of a slate ~16 s for all sports, then ~4 s; measured 2026-12-02).
- `<sport>_source/data/live_gameline_accuracy/live_gameline_accuracy_<sport>.jsonl` (the board build's nightly score).
- `cheatsheets_cross/*.graded.json`, and the file globs in `AREA_FEEDS` (mtime only).
- The edge-accuracy tracker's newest output: `inputs/live_edge_accuracy_latest.json` here, else
  `C:\tmp\live_edge_accuracy\out_*.json`.

## Owner panel slots

Each owner area can have **one module of its own**, which the builder imports and appends to that area's section.
The owner edits only that file, so owners never clash with each other or with the builder.

- File: `scripts/owner_watch/<area>_panel.py` (hyphens become underscores, e.g. `live_rail_panel.py`), or
  `panels/<area>.py`. Helper modules beside it (e.g. `mlb_panel_impl.py`) are importable.
- `render(ctx, out_dir, ct_str) -> str` returns an HTML fragment. `ctx` carries `root` (fleet data root), `now`,
  `out_dir`, `repo`, `lanes_md` (origin/main), `scans` (per-sport live ledger aggregates), `acc`, `edge`, `context`,
  `review` and the rest. `render(data_root, now_utc)` is accepted too.
- Optional `FEEDS = [(label, glob, stale_hours_or_None)]` joins the area's feed list and the needs-attention summary;
  optional `NEEDS = "..."` replaces the area's one-line description.
- A module that raises shows one red line in its own section; the page still builds. Each panel's seconds are in
  `build.log` (`"panels": {...}`).
- Install: copy your file into `C:\SyndicateProd\owner_watch\`; it shows at the next hub cycle (5 min). No hook in
  the builder is needed.

Panels 12-02: execution and surfaces (this PR); evaluation and mlb (on main); football #141, fleet-ops #142,
decision-engine #143, live-rail #144, soccer #145, nhl #146, cheat-sheets #147 (each owner's own PR).

## Install / change

```powershell
Copy-Item scripts\owner_watch\build_owner_watch.py C:\SyndicateProd\owner_watch\
Copy-Item scripts\dashboards\build_hub.py C:\SyndicateProd\dashboards\
```

The Windows task `SyndicateDashboardHub` (every 5 min, killed at 2 min) runs `build_hub.py`, which STARTS this
builder detached and embeds the newest finished page, so the tab is at most one cycle old. `build.lock` keeps one
build at a time. Copy only `build_owner_watch.py` when updating the builder: the owners' panel files in that folder are
theirs. Health: `C:\SyndicateProd\owner_watch\build.log` and the `owners:` word on each line of
`C:\SyndicateProd\dashboards\build_hub.log`. Undo: restore `build_hub.py.bak-20261202` in the dashboards folder.
