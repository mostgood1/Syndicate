# Dashboard data sources: what feeds `C:\SyndicateProd\dashboards\index.html`, for every lane

`[2026-12-02, user (project thread): "that should be feeding all your work not just the rail work"]`

The local dashboard hub, `C:\SyndicateProd\dashboards\index.html`, has three tabs:
- `#engine` Engine Watch
- `#portfolio` Portfolio Watch
- `#rail` Rail Watch

Each tab is a self-contained page built by its own Windows task. No Claude is involved, so the pages cost no credits. The fleet web app serves the same pages at `http://127.0.0.1:10000/ops/dashboards`, behind the portfolio login.

**The pages are summaries. The data under them is what a lane should read.** Before you analyse anything in a tab's subject, read that tab's sources. That covers accuracy, edges, staking, the rail, the engine, and portfolio performance. They are read-only and on this machine. Several record what production DID (what the rail showed, what was bet, what was settled), which the fleet ledgers alone do not.

The hub builder is `C:\SyndicateProd\dashboards\build_hub.py`. Its task, `SyndicateDashboardHub`, runs every 5 minutes and logs to `build_hub.log`.

## Reading the fleet disk from Windows

The fleet data root is `\\wsl.localhost\Ubuntu-24.04\home\amyn\syndicate-prod\data`. The distro is `Ubuntu-24.04`; a bare `Ubuntu` path fails. In Python, `//wsl.localhost/Ubuntu-24.04/...` survives shell quoting.

## Rail Watch (`#rail`): the Layer 2 games rail, as served

- **Owner:** lane `layer2-rail-monitor` (area live-rail).
- **Task:** `SyndicateRailWatch`, about every 20 minutes, 10 AM to 2 AM CT. Quiet hours are skipped.
- **Builder:** `C:\tmp\railmon\railwatch\tick.py` with `page.py`.
- **Page:** `C:\tmp\railmon\railwatch\index.html`. The fleet copy is `data/reports/rail_watch/index.html`.

| data | path | what it is |
|---|---|---|
| shown flags | `C:\tmp\railmon\readings\flags.jsonl` | Every MODEL != LINE flag the live page SHOWED: `read_at`, `sport`, `chip` (ESPN event id), `market`, `segment`, `side` (`o137.5`, `QUIN -5.5`, `MEM`), `gap_pp`, `model`, `fair`, `ours`, `priced_age_s`, `age_now_s`. About 8,800 sightings from 11-15. |
| readings | `C:\tmp\railmon\readings\readings.jsonl`, plus one folder per reading (`rail.json`, `liverail_*.json`, `chips.json`, `shortlist.json`) | One record per probe reading: live cards, flags shown, false and missed flags, dark rows, quote ages by sport and phase, logs. |
| per-reading rows | `C:\tmp\railmon\dash\rows_<date>.jsonl` | The rows the page's charts plot. |
| extras | `C:\tmp\railmon\railwatch\extra_<date>.jsonl` | Memory-guard counts, parent RSS, and games with no live model (with reasons). |
| daily grades | `C:\tmp\railmon\grade_<date>_out.json` | The shown flags graded on finals by the registered splits (`scripts/layer2_rail_flag_grade.py`). |
| daily findings | `C:\tmp\railmon\railwatch\findings_<date>.md`, `.syndicate\findings_<date>_layer2_rail_monitor.md` | The monitor's close. |

## Portfolio Watch (`#portfolio`): the live book

- **Owner:** lane `portfolio-monitor` (area ledger).
- **Task:** `SyndicatePortfolioWatch`, at :04 and :34.
- **Builder:** `C:\SyndicateProd\portfolio_watch\run.py`. Its code is versioned in `scripts/portfolio_watch/`, and its paths are in `paths.py`.
- **Probe:** `scripts/portfolio_monitor_probe.py`, which makes loopback GETs to the fleet and greps the web log.
- **Page:** `C:\tmp\pfmon\page\dashboard.html`. The fleet copy is `data/reports/portfolio_watch/index.html`.

| data | path | what it is |
|---|---|---|
| readings | `C:\SyndicateProd\portfolio_watch\readings\readings.jsonl` | Never pruned. One record per probe reading. Folders per reading are kept 48 h. |
| daily rollup | `C:\SyndicateProd\portfolio_watch\history\daily_rollup.json` | One row per day from 2026-08-06, durable. Settled bets, ROI and the rest. Read the last COMPLETE day; today's row is partial. |
| page data | `C:\SyndicateProd\portfolio_watch\page\{readings,performance,findings}.json` | `performance.json` holds ROI with 95% ranges, win rate against break-even, and bets and events by window (yesterday, last 7, ...). |
| findings registry | `C:\SyndicateProd\portfolio_watch\findings_registry.json` | Anomalies the page flags. |

## Engine Watch (`#engine`): the decision engine

- **Owner:** lane `syndicate-decision-engine`.
- **Task:** `SyndicateEngineWatch`, hourly at :15.
- **Builder:** `C:\SyndicateProd\engine_watch\build.py`, with the hand-kept `manual.json`. Standard library only.
- **Page:** `C:\tmp\elp\engine_watch\engine_watch.html`. The fleet copy is `data/reports/engine_watch/index.html`.

| data | path | what it is |
|---|---|---|
| gates | `C:\SyndicateProd\engine_watch\out\gates.json` | Each pre-registered engine gate: bar, progress, next read. |
| paper nightly | `out\paper_nightly.json`, from the fleet log `logs/job-decision-policy-paper-nightly.log` (`GATE_READ` lines) | The #738 paper track's nightly read per strategy. |
| policy reads | `out\policy_reads.json`, parsed from `.syndicate/findings_*_decision_policy_*_read.md` on main | The weekly CLV / ROI reads. |
| levers, calendar, history | `out\{levers,calendar,history}.json` | Engine fixes and their windows, scheduled reads, and dated entries under the engine's todo items. |
| re-sim versions, M3 nightly | `out\{resim_versions,nightly}.json` | STOPPED 11-25, by the user. |

Sealed: never feed Engine Watch's M2/M3 sources results before their scheduled reads (the builder enforces this).

## Who uses what

| analysis | read first |
|---|---|
| Live edge accuracy | Rail Watch `flags.jsonl` gives what was shown; the fleet live game-line ledger gives what was priced. `scripts/live_edge_accuracy.py --rail-flags` joins them (lane `live-edge-accuracy`). |
| Staking, ROI, realised performance | Portfolio Watch `daily_rollup.json` and `performance.json`. |
| Engine and pregame paper gates | Engine Watch `out\gates.json`, `paper_nightly.json`, `policy_reads.json`. |
| Board, memory and rail health | Rail Watch readings and `extra_<date>.jsonl`. |

Paths must stay stable, because the hub frames the page paths. A lane that moves a source updates this file in the same change.
