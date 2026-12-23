# Syndicate — Area owners

> **One area, one owner lane.** Every OPEN lane in `lanes.md` carries an
> `- Area: <slug>` line naming one row below. Decided by the user 2026-11-29
> ("Yes, as drawn" on the project thread "Assign one owner per sport, endpoint
> and feature"); plan: https://claude.ai/artifact/7UvQc69ctVegHJfFjrHKYW
>
> - The owner is a **LANE**, not a session. A session drives it and can be
>   archived; the lane stays OPEN and the next session adopts it with a dated
>   `adopted by <session>` line. (Why: the coordinator role died on 2026-08-18
>   because ownership sat on one session.)
> - Every other OPEN lane is a **child** of one area: it keeps its own files,
>   hypothesis and readings, and its area's owner block carries one pointer line
>   to it (`scripts/lane_open.py --area` writes that line). At most 4 open
>   children per area; one session drives at most 2 owner lanes.
> - Work outside your area goes to its owner as a lead
>   (`/lead area:<slug> ...`). A lane that edits another area's files carries
>   `- Cross-area: <slug>` and a pointer line in that owner's block.
> - The owner sequences its area's readings and fleet events in its own block.
>   Deploy claims and preflight are unchanged; ownership adds no deploy path.
> - A caretaker area has no owner lane yet (`-`): the caretaker area's owner
>   answers for it until work arrives, then opens the owner lane.
> - A new area, a scope change or a change of owner needs the user's yes,
>   recorded on the row's `since` with the date.
>
> - **Your area's dashboard panel is a primary input** `[2026-12-02, user: "that should be
>   feeding all your work not just the rail work"]`. Read it before you plan or close
>   anything, and cite its reading in your lane (see `## Dashboards` below).
> - **Owner lanes never close, and an idle owner ideates** `[2026-12-03, user: "we need lanes
>   to all remain open - if idle they should ideate on optimization or new helpful items"]`.
>   When nothing is owed (no red on the panel, no due reading, no lead to act on), the owner
>   proposes optimizations or new helpful items for its area: write each as a dated
>   `IDEA <date>:` line in the owner block, or as an `area:<slug>` lead. A change that needs
>   a yes, a load or a betting window still waits for it; an idea is not a deploy. The dated
>   line is also the activity that keeps the lane off `OWNER_QUIET`.
> - **Idle work stays inside your own area. Shared-ledger hygiene is the `ledger` owner's alone**
>   `[2026-12-03, coordinator after two owners archived lanes.md within a minute of each other]`.
>   Archiving or trimming lanes (`archive_released_lanes.py`, moves to `lanes_closed.md` /
>   `lanes_history.md`), restructuring `leads.md` / `todo.md`, and editing this file are done
>   only by lane `ledger-owner`. Any other owner who sees ledger hygiene owed sends it a lead
>   (`area:ledger`). Each owner still writes its OWN block, its own children's lines and its
>   own area's leads and todo items.
> - **Idle work lands default-off, or with a claimed ff and a deploys entry**
>   `[2026-12-03, fleet-ops via coordinator]`. A default-ON runtime commit on main with no
>   `deploys.md` entry saying `- betting change: no` makes the 12-08 batch cut its TARGET at that
>   commit's parent, which holds back everything landed after it. So code from idle ideation goes
>   behind a switch whose ABSENT value is off (check the code's default: absent is not always
>   off), or ships with its own claimed ff and a `deploys.md` entry. Ledger, docs, tests and
>   local-only tools are not runtime and need neither.
>
> - **Owners merge their own safe PRs once checks are green** `[2026-12-14 12:50 PM CT, user
>   Amyn, message cmsg_01JycxHQqWUEqfm81EsgUmRTR6wbr7dotWMQ1sekVE9aDo: "standing yes on
>   merges"; confirmed 12:57 PM CT in the ledger thread, message cmsg_01JycxHQqWUEqfm81EsgUmRTLJeb757PbRtowB7XMb3Ruf: "yes, record
>   the standing merge rule in owners.md and CLAUDE.md"]`. Every owner (and a lane driving for one) may merge its OWN test, ledger,
>   docs, display-only and default-off PRs when every required check on the PR's current
>   head is green and it has no conflict, without asking again. Not covered: loading any
>   betting change (still Amyn's LOAD YES, in a betting-change window), any fleet event
>   (ff, `reload-web`, role TERM, `down`/`up`), and a PR the owner did not open or whose
>   change is not display-only or default-off. A failure that is red on main gets one PR
>   comment, then the merge follows the same rule. Recorded by `ledger-owner`.
>
> Checked by `scripts/check_area_owners.py` at session start (WARN-ONLY until
> the date in its `ENFORCE_FROM`, then it flags the ledger INCOHERENT).
> Columns are parsed: keep the table shape, separate globs/routes with `;`,
> wrap each in backticks.
> - **Most economical model that fits** `[2026-12-15, Amyn: "we should use the most economical model to build and
>   execute the plan. - this should be a standard expectation moving forward - all work adapts to the best model fit"]`.
>   Every build and every run, by every owner: Haiku is the default for lookups, readings, scripts and routine steps;
>   Sonnet for coding; Opus only for hard modeling or debugging. Scheduled tasks run on Haiku. Keep subagent fan-out
>   small, and prefer a plain script or Windows task (0 AI credits) for anything that repeats. Recorded by fleet ops.

## Areas

| area | routes | paths | owner lane | caretaker | since |
|---|---|---|---|---|---|
| mlb | `/mlb`; `/api/mlb` | `syndicate/features/mlb/*`; `syndicate/blueprints/mlb.py`; `syndicate/features/shared/*mlb*` | mlb-owner | - | 2026-12-22 (user Amyn, project thread: "MLB should have one") |
| basketball | `/nba`; `/api/nba`; `/wnba`; `/api/wnba` | `syndicate/features/basketball_engine/*`; `syndicate/features/nba/*`; `syndicate/features/wnba/*`; `syndicate/blueprints/nba.py`; `syndicate/blueprints/wnba.py`; `syndicate/features/shared/nba_*`; `syndicate/features/shared/wnba_*`; `syndicate/features/shared/basketball_*` | basketball-owner | - | 2026-11-29 |
| college-basketball | `/ncaab`; `/api/ncaab`; `/wncaab`; `/api/wncaab` | `syndicate/features/ncaab/*`; `syndicate/features/college_basketball/*`; `syndicate/blueprints/ncaab.py`; `syndicate/blueprints/wncaab.py`; `syndicate/features/shared/ncaab_*`; `syndicate/features/shared/wncaab_*` | college-basketball-owner | - | 2026-11-29 |
| football | `/nfl`; `/api/nfl`; `/ncaaf`; `/api/ncaaf` | `syndicate/features/football/*`; `syndicate/features/nfl/*`; `syndicate/features/ncaaf/*`; `syndicate/blueprints/nfl.py`; `syndicate/blueprints/ncaaf.py`; `syndicate/features/shared/nfl_*`; `syndicate/features/shared/ncaaf_*`; `syndicate/features/shared/football_*` | football-owner | - | 2026-11-29 |
| nhl | `/nhl`; `/api/nhl` | `syndicate/features/nhl/*`; `syndicate/blueprints/nhl.py`; `syndicate/local_nhl_odds.py`; `syndicate/features/shared/*_nhl.py` | nhl-owner | - | 2026-11-29 |
| soccer | `/soccer`; `/api/soccer` | `syndicate/features/soccer/*`; `syndicate/blueprints/soccer.py`; `syndicate/features/shared/soccer_*` | soccer-owner | - | 2026-11-29 |
| board | `/api/board` | `pipeline/board_build_process.py`; `pipeline/intelligence_state.py`; `pipeline/layer2_shortlist.py`; `syndicate/features/shared/layer2_*`; `syndicate/features/shared/game_chip_*`; `syndicate/features/shared/response_*`; `syndicate/features/shared/worker_recycle.py`; `syndicate/features/shared/memory_observability.py`; `syndicate/web_worker.py`; `syndicate/features/shared/game_board_contract.py`; `syndicate/features/shared/artifact_manifests.py`; `syndicate/features/shared/manifest.py`; `syndicate/features/shared/rank_board.py` | board-memory-owner | - | 2026-11-29 |
| live-rail | `/rail-watch` | `syndicate/blueprints/rail_watch.py`; `syndicate/features/shared/live_*`; `syndicate/features/shared/cell_calibration.py`; `syndicate/features/shared/inplay_*` | layer2-rail-monitor | - | 2026-11-29 |
| execution | `/portfolio`; `/api/portfolio` | `pipeline/execute_portfolio.py`; `pipeline/portfolio_commit.py`; `pipeline/kalshi_*`; `pipeline/polymarket_*`; `pipeline/novig_*`; `pipeline/venue_odds_loop.py`; `syndicate/blueprints/portfolio_books.py`; `syndicate/features/shared/execution_*`; `syndicate/features/shared/kalshi_*`; `syndicate/features/shared/polymarket_*`; `syndicate/features/shared/venue_*`; `syndicate/features/shared/portfolio_*`; `syndicate/features/shared/clv_*`; `syndicate/features/portfolio_summary.py`; `syndicate/features/bankroll_manager.py` | portfolio-monitor | - | 2026-11-29 |
| decision-engine | - | `syndicate/features/simulation_engine.py`; `syndicate/features/shared/decision_*`; `syndicate/features/shared/engine_*`; `syndicate/features/shared/syndicate_fair*`; `syndicate/features/shared/staked_probability_profile.py`; `syndicate/features/shared/probability_*` | syndicate-decision-engine | - | 2026-11-29 |
| intelligence | `/intelligence`; `/api/intelligence`; `/syndicate`; `/api/syndicate` | `syndicate/blueprints/intelligence.py`; `syndicate/blueprints/ask_the_syndicate*`; `syndicate/features/intelligence*`; `pipeline/intelligence_entrypoint.py`; `pipeline/intelligence_pipeline.py`; `pipeline/intelligence_models.py`; `pipeline/evidence_builder.py`; `pipeline/formatter.py` | intelligence-owner | - | 2026-12-03 |
| cheat-sheets | `/cheatsheets`; `/api/cheatsheets` | `syndicate/blueprints/cheat_sheets.py`; `syndicate/features/shared/cheat_sheet*`; `syndicate/features/shared/play_card*` | cheat-sheets | - | 2026-11-29 |
| evaluation | `/model-scorecard`; `/api/model-scorecard`; `/intelligence/opportunity-board` | `syndicate/blueprints/model_scorecard.py`; `syndicate/blueprints/opportunity_board.py`; `syndicate/features/shared/model_scorecard.py`; `syndicate/features/shared/daily_optimizer.py`; `syndicate/features/shared/intelligence_evaluation.py`; `pipeline/performance_aggregator.py` | product-optimization-program | - | 2026-11-29 |
| surfaces | `/`; `/api/home`; `/market-board` | `syndicate/blueprints/home.py`; `syndicate/blueprints/layer1_page.py`; `syndicate/blueprints/sports.py`; `syndicate/templates/*`; `syndicate/static/*` | surface-consistency-oversight | - | 2026-11-29 |
| fleet-ops | `/api/ops`; `/ops` | `syndicate/blueprints/ops.py`; `syndicate/blueprints/ops_*`; `scripts/local_production.py`; `scripts/fleet_*`; `scripts/deploy_*`; `scripts/betting_change.py`; `scripts/refresh_odds_sources.py`; `syndicate/app.py`; `syndicate/features/shared/refresh_state_store.py`; `syndicate/features/shared/service_identity.py` | fleet-ops-owner | - | 2026-11-29 |
| odds-feed | - | `syndicate/features/shared/oddsapi_quota.py`; `syndicate/features/shared/odds_control_plane.py`; `syndicate/features/shared/odds_framework.py`; `syndicate/features/shared/odds_lifecycle.py`; `syndicate/features/shared/odds_refresh_tracking.py`; `syndicate/features/shared/odds_regions.py`; `syndicate/features/shared/odds_book_quotes.py`; `syndicate/features/shared/segment_odds_fetch.py`; `scripts/refresh_*_oddsapi*.py`; `scripts/fetch_*_oddsapi*.py`; `scripts/fetch_alt_ladders.py` | odds-feed-owner | - | 2026-12-22 |
| ledger | - | `.syndicate/owners.md`; `.claude/hooks/*`; `scripts/lane_*`; `scripts/check_lane_*`; `scripts/check_area_owners.py`; `scripts/state_key_check.py`; `scripts/session_*` | ledger-owner | - | 2026-11-29 |

## Dashboards

Each owner lane works from its area's panel in the local dashboard hub, the Owners tab
(`scripts/owner_watch/`, rebuilt every 5 minutes by the `SyndicateDashboardHub` task). The panel
shows the owner lane, open child lanes, each feed's age (amber = stale, red = missing) and the
area's live readings. **Read it at the start of every owner turn and before any reading, close
or lead, and quote the figure you used.** What each number is read from:
`.syndicate/dashboard_data_sources.md`. This section is not parsed by `check_area_owners.py`.

| area | panel |
|---|---|
| mlb | `C:\SyndicateProd\dashboards\index.html#owners/mlb` |
| basketball | `C:\SyndicateProd\dashboards\index.html#owners/basketball` |
| college-basketball | `C:\SyndicateProd\dashboards\index.html#owners/college-basketball` |
| football | `C:\SyndicateProd\dashboards\index.html#owners/football` |
| nhl | `C:\SyndicateProd\dashboards\index.html#owners/nhl` |
| soccer | `C:\SyndicateProd\dashboards\index.html#owners/soccer` |
| board | `C:\SyndicateProd\dashboards\index.html#owners/board` |
| live-rail | `C:\SyndicateProd\dashboards\index.html#owners/live-rail` |
| execution | `C:\SyndicateProd\dashboards\index.html#owners/execution` |
| decision-engine | `C:\SyndicateProd\dashboards\index.html#owners/decision-engine` |
| intelligence | `C:\SyndicateProd\dashboards\index.html#owners/intelligence` |
| cheat-sheets | `C:\SyndicateProd\dashboards\index.html#owners/cheat-sheets` |
| evaluation | `C:\SyndicateProd\dashboards\index.html#owners/evaluation` |
| surfaces | `C:\SyndicateProd\dashboards\index.html#owners/surfaces` |
| fleet-ops | `C:\SyndicateProd\dashboards\index.html#owners/fleet-ops` |
| ledger | `C:\SyndicateProd\dashboards\index.html#owners/ledger` |
