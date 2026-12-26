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
> - **Owner sessions run on the LAPTOP, as the separate `syndicate-dev` user** `[2026-12-23, user Amyn: "if anything they
>   should be running off the laptop" and "the key is for sessions to never fall asleep"; this REPLACES the same-day
>   "no sessions on the PC" line, which still holds for the PC (ClarkAndAddison)]`. Two or three sessions work at once.
>   `syndicate-dev` has no access to the live app's files or keys; full test runs happen in CI only. The lane stays OPEN
>   and the next session adopts it with a dated `adopted by <session>` line. Production is still operated through
>   fleet-ops runbooks.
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
> - **`session_worktree.py land` lands through a pull request** `[2026-12-23, main is protected by the ruleset "Protect
>   Main": PR only, no force push, no bypass]`. Against a GitHub origin `land` pushes a branch, opens a PR, waits for its
>   checks and squash-merges it; a ledger-only PR runs only the cheap `plan` + `test` jobs. It still REFUSES paths outside
>   `.syndicate/`, `docs/` and `reports/` unless `--allow-code "<reason>"` (recorded in `.syndicate/land_allow_code.md`);
>   code PRs run the full checks. Nothing pushes straight to main any more. Recorded by `ledger-owner`.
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
| mlb-games | `/mlb`; `/api/mlb` | `syndicate/features/mlb/*`; `syndicate/blueprints/mlb.py`; `syndicate/features/shared/*mlb*` | - | evaluation | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| mlb-props | - | `syndicate/features/mlb/prop_outcomes.py`; `syndicate/features/mlb/top_props.py`; `syndicate/features/mlb/player_game_log.py`; `syndicate/features/mlb/live_player_exits.py`; `syndicate/features/shared/mlb_prop_*`; `syndicate/features/shared/mlb_live_prop_*`; `scripts/backtest_*mlb*prop*`; `scripts/fit_*mlb*prop*`; `scripts/build_*mlb*prop*`; `scripts/grade_*mlb*prop*`; `scripts/diagnose_*mlb*prop*` | - | evaluation | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| nba-games | `/nba`; `/api/nba`; `/wnba`; `/api/wnba` | `syndicate/features/basketball_engine/*`; `syndicate/features/nba/*`; `syndicate/features/wnba/*`; `syndicate/blueprints/nba.py`; `syndicate/blueprints/wnba.py`; `syndicate/features/shared/nba_*`; `syndicate/features/shared/wnba_*`; `syndicate/features/shared/basketball_*` | basketball-owner | - | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| nba-props | - | `syndicate/features/nba/props.py`; `syndicate/features/nba/live_prop_*`; `syndicate/features/nba/live_player_box.py`; `syndicate/features/wnba/props.py`; `syndicate/features/wnba/live_prop_*`; `syndicate/features/basketball_engine/props_models/*`; `syndicate/features/shared/basketball_props_*`; `syndicate/features/shared/nba_prop_*`; `syndicate/features/shared/wnba_prop_*`; `syndicate/features/shared/wnba_live_prop_*`; `scripts/backtest_*nba*prop*`; `scripts/fit_*nba*prop*`; `scripts/build_*nba*prop*`; `scripts/grade_*nba*prop*`; `scripts/diagnose_*nba*prop*`; `scripts/backtest_*wnba*prop*`; `scripts/fit_*wnba*prop*`; `scripts/build_*wnba*prop*`; `scripts/grade_*wnba*prop*`; `scripts/diagnose_*wnba*prop*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| ncaab-games | `/ncaab`; `/api/ncaab` | `syndicate/features/ncaab/*`; `syndicate/features/college_basketball/*`; `syndicate/blueprints/ncaab.py`; `syndicate/features/shared/ncaab_*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| ncaab-props | - | `syndicate/features/ncaab/*prop*`; `syndicate/features/college_basketball/*prop*`; `syndicate/features/shared/ncaab_prop*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| wncaab-games | `/wncaab`; `/api/wncaab` | `syndicate/blueprints/wncaab.py`; `syndicate/features/shared/wncaab_*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| wncaab-props | - | `syndicate/features/shared/wncaab_prop*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| nfl-games | `/nfl`; `/api/nfl` | `syndicate/features/football/*`; `syndicate/features/nfl/*`; `syndicate/blueprints/nfl.py`; `syndicate/features/shared/nfl_*`; `syndicate/features/shared/football_*` | football-owner | - | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| nfl-props | - | `syndicate/features/nfl/props.py`; `syndicate/features/nfl/live_prop_*`; `syndicate/features/nfl/live_player_box.py`; `syndicate/features/nfl/player_stats.py`; `syndicate/features/nfl/fantasy_players.py`; `syndicate/features/football/player_prop_lift_analysis.py`; `syndicate/features/shared/nfl_prop_*`; `scripts/backtest_*nfl*prop*`; `scripts/fit_*nfl*prop*`; `scripts/build_*nfl*prop*`; `scripts/grade_*nfl*prop*`; `scripts/diagnose_*nfl*prop*` | - | nfl-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| ncaaf-games | `/ncaaf`; `/api/ncaaf` | `syndicate/features/ncaaf/*`; `syndicate/blueprints/ncaaf.py`; `syndicate/features/shared/ncaaf_*` | - | nfl-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| ncaaf-props | - | `syndicate/features/ncaaf/prop_*`; `syndicate/features/ncaaf/props.py`; `syndicate/features/ncaaf/player_*`; `syndicate/features/shared/ncaaf_prop*`; `scripts/backtest_*ncaaf*prop*`; `scripts/fit_*ncaaf*prop*`; `scripts/build_*ncaaf*prop*`; `scripts/grade_*ncaaf*prop*`; `scripts/diagnose_*ncaaf*prop*` | - | nfl-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| nhl-games | `/nhl`; `/api/nhl` | `syndicate/features/nhl/*`; `syndicate/blueprints/nhl.py`; `syndicate/local_nhl_odds.py`; `syndicate/features/shared/*_nhl.py` | nhl-owner | - | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| nhl-props | - | `syndicate/features/nhl/prop_*`; `syndicate/features/nhl/props_lines.py`; `syndicate/features/nhl/player_props_reconciliation.py`; `syndicate/features/nhl/inplay_props_lane.py`; `syndicate/features/nhl/skater_vs_goalie.py`; `scripts/backtest_*nhl*prop*`; `scripts/fit_*nhl*prop*`; `scripts/build_*nhl*prop*`; `scripts/grade_*nhl*prop*`; `scripts/diagnose_*nhl*prop*` | - | nhl-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| soccer-engine | `/soccer`; `/api/soccer` | `syndicate/features/soccer/*`; `syndicate/blueprints/soccer.py`; `syndicate/features/shared/soccer_*`; `scripts/*soccer*` | soccer-owner | - | 2026-12-23 (user Amyn, decision card: four soccer groups) |
| soccer-top5 | - | `data/soccer_source/epl/*`; `data/soccer_source/la_liga/*`; `data/soccer_source/bundesliga/*`; `data/soccer_source/serie_a/*`; `data/soccer_source/ligue_1/*` | - | soccer-engine | 2026-12-23 (user Amyn, decision card: four soccer groups) |
| soccer-tier2 | - | `data/soccer_source/championship/*`; `data/soccer_source/eredivisie/*`; `data/soccer_source/primeira_liga/*`; `data/soccer_source/belgian_pro_league/*` | - | soccer-engine | 2026-12-23 (user Amyn, decision card: four soccer groups) |
| soccer-cups | - | `syndicate/features/soccer/uefa_*`; `scripts/*uefa*`; `data/soccer_source/ucl/*`; `data/soccer_source/uel/*`; `data/soccer_source/uecl/*` | - | soccer-engine | 2026-12-23 (user Amyn, decision card: four soccer groups) |
| soccer-mls | - | `data/soccer_source/mls/*` | - | soccer-engine | 2026-12-23 (user Amyn, decision card: four soccer groups) |
| board | `/api/board` | `pipeline/board_build_process.py`; `pipeline/intelligence_state.py`; `pipeline/layer2_shortlist.py`; `syndicate/features/shared/layer2_*`; `syndicate/features/shared/game_chip_*`; `syndicate/features/shared/response_*`; `syndicate/features/shared/worker_recycle.py`; `syndicate/features/shared/memory_observability.py`; `syndicate/web_worker.py`; `syndicate/features/shared/game_board_contract.py`; `syndicate/features/shared/artifact_manifests.py`; `syndicate/features/shared/manifest.py`; `syndicate/features/shared/rank_board.py` | board-memory-owner | - | 2026-11-29 |
| live-rail | `/rail-watch` | `syndicate/blueprints/rail_watch.py`; `syndicate/features/shared/live_*`; `syndicate/features/shared/cell_calibration.py`; `syndicate/features/shared/inplay_*` | layer2-rail-monitor | - | 2026-11-29 |
| execution | `/portfolio`; `/api/portfolio` | `pipeline/execute_portfolio.py`; `pipeline/portfolio_commit.py`; `pipeline/kalshi_*`; `pipeline/polymarket_*`; `pipeline/novig_*`; `pipeline/venue_odds_loop.py`; `syndicate/blueprints/portfolio_books.py`; `syndicate/features/shared/execution_*`; `syndicate/features/shared/kalshi_*`; `syndicate/features/shared/polymarket_*`; `syndicate/features/shared/venue_*`; `syndicate/features/shared/portfolio_*`; `syndicate/features/shared/clv_*`; `syndicate/features/portfolio_summary.py`; `syndicate/features/bankroll_manager.py` | portfolio-monitor | - | 2026-11-29 |
| decision-engine | - | `syndicate/features/simulation_engine.py`; `syndicate/features/shared/decision_*`; `syndicate/features/shared/engine_*`; `syndicate/features/shared/syndicate_fair*`; `syndicate/features/shared/staked_probability_profile.py`; `syndicate/features/shared/probability_*` | syndicate-decision-engine | - | 2026-11-29 |
| intelligence | `/intelligence`; `/api/intelligence`; `/syndicate`; `/api/syndicate` | `syndicate/blueprints/intelligence.py`; `syndicate/blueprints/ask_the_syndicate*`; `syndicate/features/intelligence*`; `pipeline/intelligence_entrypoint.py`; `pipeline/intelligence_pipeline.py`; `pipeline/intelligence_models.py`; `pipeline/evidence_builder.py`; `pipeline/formatter.py` | intelligence-owner | - | 2026-12-03 |
| cheat-sheets | `/cheatsheets`; `/api/cheatsheets` | `syndicate/blueprints/cheat_sheets.py`; `syndicate/features/shared/cheat_sheet*`; `syndicate/features/shared/play_card*` | - | intelligence | 2026-11-29 ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| evaluation | `/model-scorecard`; `/api/model-scorecard`; `/intelligence/opportunity-board` | `syndicate/blueprints/model_scorecard.py`; `syndicate/blueprints/opportunity_board.py`; `syndicate/features/shared/model_scorecard.py`; `syndicate/features/shared/daily_optimizer.py`; `syndicate/features/shared/intelligence_evaluation.py`; `pipeline/performance_aggregator.py` | product-optimization-program | - | 2026-11-29 |
| surfaces | `/`; `/api/home`; `/market-board` | `syndicate/blueprints/home.py`; `syndicate/blueprints/layer1_page.py`; `syndicate/blueprints/sports.py`; `syndicate/templates/*`; `syndicate/static/*` | - | intelligence | 2026-11-29 ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| fleet-ops | `/api/ops`; `/ops` | `syndicate/blueprints/ops.py`; `syndicate/blueprints/ops_*`; `scripts/local_production.py`; `scripts/fleet_*`; `scripts/deploy_*`; `scripts/betting_change.py`; `scripts/refresh_odds_sources.py`; `syndicate/app.py`; `syndicate/features/shared/refresh_state_store.py`; `syndicate/features/shared/service_identity.py` | fleet-ops-owner | - | 2026-11-29 |
| odds-feed | - | `syndicate/features/shared/oddsapi_quota.py`; `syndicate/features/shared/odds_control_plane.py`; `syndicate/features/shared/odds_framework.py`; `syndicate/features/shared/odds_lifecycle.py`; `syndicate/features/shared/odds_refresh_tracking.py`; `syndicate/features/shared/odds_regions.py`; `syndicate/features/shared/odds_book_quotes.py`; `syndicate/features/shared/segment_odds_fetch.py`; `scripts/refresh_*_oddsapi*.py`; `scripts/fetch_*_oddsapi*.py`; `scripts/fetch_alt_ladders.py` | odds-feed-owner | - | 2026-12-22 |
| ledger | - | `.syndicate/owners.md`; `.claude/hooks/*`; `scripts/lane_*`; `scripts/check_lane_*`; `scripts/check_area_owners.py`; `scripts/state_key_check.py`; `scripts/session_*` | ledger-owner | - | 2026-11-29 |

## Games and props split

`[2026-12-23, user Amyn, decision card "How far should I split the owners?": "Split games and props too"]`.
Every league has a **games** area and a **props** area; the six league areas `mlb`, `basketball`,
`college-basketball`, `football`, `nhl` and `soccer` no longer exist. Slugs: `<league>-games` and
`<league>-props` for `nfl`, `ncaaf`, `nba`, `nhl`, `ncaab`, `wncaab` and `mlb`. **Soccer is split by league group instead** `[2026-12-23, user Amyn, decision card]`: `soccer-top5` (Premier League, La Liga, Bundesliga, Serie A, Ligue 1), `soccer-tier2`
(Championship, Eredivisie, Primeira Liga, Belgian Pro League), `soccer-cups` (Champions, Europa and Conference
League) and `soccer-mls`, each covering its leagues' games AND props. `soccer-engine` (owner lane `soccer-owner`) keeps the
shared engine, live sims, settler and grading and covers any group whose owner has not started. Group paths are the
league data dirs (`data/soccer_source/<league>/*`) plus the `uefa_*` code for cups: a group owner decides its
leagues' rates, feeds and fixes and sends engine changes to `soccer-engine`.
WNBA stays inside `nba-games` and `nba-props` until its owners start before its season.

- **Games owner holds the league's sim engine.** The props owner holds props code, props grading and
  props feeds, and changes the sim only on a loan or a review from the games owner. A props row's globs are
  carved out of the games row's wider glob; `check_area_owners` accepts a lane from either area on a path
  both match, so the rule is a convention, not a check: **the more specific (props) row is the holder.**
- **Owner lane `-` on a row means the owner has not started.** Its caretaker (the current games owner) covers
  it until the owner opens its lane, then the owner sends `area:ledger` a lead and the ledger owner fills in
  the `owner lane` cell. This is a bridge, not a standing caretaker: Amyn's rule is a dedicated owner per area.
- **Which side an existing lane kept** (coordinator, 2026-12-23): `football-owner` holds `nfl-games` and covers
  `ncaaf-games`/`ncaaf-props` until those start; `nhl-owner`, `soccer-owner` (as `soccer-engine`), `basketball-owner`, `mlb-owner`
  and `college-basketball-owner` each keep the games row (`ncaab-games` for the last one) and cover their
  props rows. Both women's college rows (`wncaab-*`) are covered by `college-basketball-owner` until started.
- **Open lanes and leads** keep working: every open lane's `- Area:` line was moved from the old league slug to
  the matching `<league>-games` slug (football lanes to `nfl-games`). Each new owner re-files the lanes and
  `area:` leads that are really its own, with the ledger owner, as it starts. Old lead tags map as
  `mlb`→`mlb-games`, `basketball`→`nba-games`, `college-basketball`→`ncaab-games`, `football`→`nfl-games`,
  `nhl`→`nhl-games`, `soccer`→`soccer-engine`; route new leads to the new slug.
- **Shared files, one holder each:**
  - `shared/live_prop_grading.py`: **`evaluation`**, a grader that NBA, WNBA, NFL and NCAAF share. Each league's
    props owner reviews the changes to its own league's part (`LeagueSpec` rows and thresholds).
  - Other cross-sport props infrastructure (`shared/prop_projections.py`, `prop_fair_side.py`, `prop_grade_notes.py`,
    `top_props_board.py`, `live_prop_evidence.py`, `shared/prop_evidence/common.py`, `contract.py`,
    `track_record.py`): **`nfl-props`**, the first props owner to start. These are named here, not in any row's
    `paths`, so no lane needs a cross-area line for them. Other props owners change them on a lead to it. Each
    league's evidence file is held by that league's props owner: `prop_evidence/football.py` by `nfl-props`,
    `basketball.py` by `nba-props`, `nhl.py` by `nhl-props`, `soccer.py` by `soccer-engine`.
  - `syndicate/features/football/*` (the directory, not `prop_evidence/football.py`) and `shared/football_*`:
    `nfl-games` (shared by NFL and NCAAF; NCAAF changes go on a lead to it). `syndicate/features/college_basketball/*`: `ncaab-games` (shared with `wncaab-*`).
  - `shared/board_enrichment.py`: the NFL branch is `nfl-games`; the rest stays with `board`. The odds fetch and
    `oddsapi_lines.py`: `odds-feed`.
  - `.syndicate/state_football.md` and the football dashboard panel: `nfl-games` holds them, one section per
    football owner. The dashboard panels stay keyed by the old league slug (see `## Dashboards`).

## Eleven owners

`[2026-12-26, user Amyn, decision card "How far should I consolidate the owners?": "11 owners, one per sport"; proposal by the coordinator in the project chat 04:25Z; assessment by the ledger owner 04:25Z]`.
Work in progress finishes first; any owner can be split out again if its work grows. Games and props share an owner,
and so do NBA with college basketball and NFL with college football. **The area rows above keep their slugs** (lanes, leads and
path claims name them), but only the owners below hold them. A row whose `owner lane` is `-` is covered by its caretaker's owner.

| owner | owner lane (driving) | areas held | takes in (threads/lanes folded) |
|---|---|---|---|
| Ask and pages | intelligence-owner | intelligence, cheat-sheets, surfaces | question engine (scenario-engine), question bank, Ask fixes, cheat sheets, missing-data display, surface consistency |
| Bet scoring | syndicate-decision-engine | decision-engine | parlay/SGP builder, most-likely page, both strategy hunts, Bet slip, signal scoring |
| Live | layer2-rail-monitor | live-rail | live swings, live game reader, game-clock quote stamp, freshness and state-age lanes, exit gate |
| Sports data | odds-feed-owner | odds-feed | missing sports data, price-history purchases, OddsAPI budget |
| Grading | product-optimization-program | evaluation, mlb-games, mlb-props | shared per-cell grades; Baseball has no session until spring and its dated reads (02-20, 03-25) sit here |
| Basketball | basketball-owner | nba-games, nba-props, ncaab-games, ncaab-props, wncaab-games, wncaab-props | NBA, WNBA, men's and women's college, games and props |
| Football | football-owner | nfl-games, nfl-props, ncaaf-games, ncaaf-props | NFL and college football, games and props |
| Hockey | nhl-owner | nhl-games, nhl-props | NHL games and props |
| Soccer | soccer-owner | soccer-engine, soccer-top5, soccer-tier2, soccer-cups, soccer-mls | all leagues |
| Betting accounts | portfolio-monitor | execution | hold-value-exits, live-paper-first-gate, clv-fair-close |
| Platform | ledger-owner, fleet-ops-owner, board-memory-owner | ledger, fleet-ops, board | tooling, ops, board build and latency |

- Handover rule: a lane is folded or closed only after its owner's handover (what it holds, dated reads, open PRs) is
  written in the receiving owner's block. Every dated read has a named owner in
  `/mnt/project-files/ledger/dated_reads_2026-12-26.md`; `lanes.md` blocks fold one by one as handovers arrive.
- Props rows keep the "props owner is the holder of props files" convention in the section above; the games owner now holds both.

## Dashboards

Each owner lane works from its area's panel in the local dashboard hub, the Owners tab
(`scripts/owner_watch/`, rebuilt every 5 minutes by the `SyndicateDashboardHub` task). The panel
shows the owner lane, open child lanes, each feed's age (amber = stale, red = missing) and the
area's live readings. **Read it at the start of every owner turn and before any reading, close
or lead, and quote the figure you used.** What each number is read from:
`.syndicate/dashboard_data_sources.md`. This section is not parsed by `check_area_owners.py`.

The panels are still built per league (`mlb`, `basketball`, `college-basketball`, `football`, `nhl`, `soccer`); a games and a
props area of one league read the same panel until `scripts/owner_watch/` splits it (a fleet-ops lead).

| area | panel |
|---|---|
| mlb-games | `/mlb`; `/api/mlb` | `syndicate/features/mlb/*`; `syndicate/blueprints/mlb.py`; `syndicate/features/shared/*mlb*` | - | evaluation | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| mlb-props | - | `syndicate/features/mlb/prop_outcomes.py`; `syndicate/features/mlb/top_props.py`; `syndicate/features/mlb/player_game_log.py`; `syndicate/features/mlb/live_player_exits.py`; `syndicate/features/shared/mlb_prop_*`; `syndicate/features/shared/mlb_live_prop_*`; `scripts/backtest_*mlb*prop*`; `scripts/fit_*mlb*prop*`; `scripts/build_*mlb*prop*`; `scripts/grade_*mlb*prop*`; `scripts/diagnose_*mlb*prop*` | - | evaluation | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| nba-games | `/nba`; `/api/nba`; `/wnba`; `/api/wnba` | `syndicate/features/basketball_engine/*`; `syndicate/features/nba/*`; `syndicate/features/wnba/*`; `syndicate/blueprints/nba.py`; `syndicate/blueprints/wnba.py`; `syndicate/features/shared/nba_*`; `syndicate/features/shared/wnba_*`; `syndicate/features/shared/basketball_*` | basketball-owner | - | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| nba-props | - | `syndicate/features/nba/props.py`; `syndicate/features/nba/live_prop_*`; `syndicate/features/nba/live_player_box.py`; `syndicate/features/wnba/props.py`; `syndicate/features/wnba/live_prop_*`; `syndicate/features/basketball_engine/props_models/*`; `syndicate/features/shared/basketball_props_*`; `syndicate/features/shared/nba_prop_*`; `syndicate/features/shared/wnba_prop_*`; `syndicate/features/shared/wnba_live_prop_*`; `scripts/backtest_*nba*prop*`; `scripts/fit_*nba*prop*`; `scripts/build_*nba*prop*`; `scripts/grade_*nba*prop*`; `scripts/diagnose_*nba*prop*`; `scripts/backtest_*wnba*prop*`; `scripts/fit_*wnba*prop*`; `scripts/build_*wnba*prop*`; `scripts/grade_*wnba*prop*`; `scripts/diagnose_*wnba*prop*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| ncaab-games | `/ncaab`; `/api/ncaab` | `syndicate/features/ncaab/*`; `syndicate/features/college_basketball/*`; `syndicate/blueprints/ncaab.py`; `syndicate/features/shared/ncaab_*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| ncaab-props | - | `syndicate/features/ncaab/*prop*`; `syndicate/features/college_basketball/*prop*`; `syndicate/features/shared/ncaab_prop*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| wncaab-games | `/wncaab`; `/api/wncaab` | `syndicate/blueprints/wncaab.py`; `syndicate/features/shared/wncaab_*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| wncaab-props | - | `syndicate/features/shared/wncaab_prop*` | - | nba-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") ; 2026-12-26 (user Amyn, card "11 owners, one per sport": rows now covered by the surviving owner, see ## Eleven owners) |
| nfl-games | `/nfl`; `/api/nfl` | `syndicate/features/football/*`; `syndicate/features/nfl/*`; `syndicate/blueprints/nfl.py`; `syndicate/features/shared/nfl_*`; `syndicate/features/shared/football_*` | football-owner | - | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| nfl-props | - | `syndicate/features/nfl/props.py`; `syndicate/features/nfl/live_prop_*`; `syndicate/features/nfl/live_player_box.py`; `syndicate/features/nfl/player_stats.py`; `syndicate/features/nfl/fantasy_players.py`; `syndicate/features/football/player_prop_lift_analysis.py`; `syndicate/features/shared/nfl_prop_*`; `scripts/backtest_*nfl*prop*`; `scripts/fit_*nfl*prop*`; `scripts/build_*nfl*prop*`; `scripts/grade_*nfl*prop*`; `scripts/diagnose_*nfl*prop*` | - | nfl-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| ncaaf-games | `/ncaaf`; `/api/ncaaf` | `syndicate/features/ncaaf/*`; `syndicate/blueprints/ncaaf.py`; `syndicate/features/shared/ncaaf_*` | - | nfl-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| ncaaf-props | - | `syndicate/features/ncaaf/prop_*`; `syndicate/features/ncaaf/props.py`; `syndicate/features/ncaaf/player_*`; `syndicate/features/shared/ncaaf_prop*`; `scripts/backtest_*ncaaf*prop*`; `scripts/fit_*ncaaf*prop*`; `scripts/build_*ncaaf*prop*`; `scripts/grade_*ncaaf*prop*`; `scripts/diagnose_*ncaaf*prop*` | - | nfl-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| nhl-games | `/nhl`; `/api/nhl` | `syndicate/features/nhl/*`; `syndicate/blueprints/nhl.py`; `syndicate/local_nhl_odds.py`; `syndicate/features/shared/*_nhl.py` | nhl-owner | - | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| nhl-props | - | `syndicate/features/nhl/prop_*`; `syndicate/features/nhl/props_lines.py`; `syndicate/features/nhl/player_props_reconciliation.py`; `syndicate/features/nhl/inplay_props_lane.py`; `syndicate/features/nhl/skater_vs_goalie.py`; `scripts/backtest_*nhl*prop*`; `scripts/fit_*nhl*prop*`; `scripts/build_*nhl*prop*`; `scripts/grade_*nhl*prop*`; `scripts/diagnose_*nhl*prop*` | - | nhl-games | 2026-12-23 (user Amyn, project thread: "Split games and props too") |
| soccer-engine | `/soccer`; `/api/soccer` | `syndicate/features/soccer/*`; `syndicate/blueprints/soccer.py`; `syndicate/features/shared/soccer_*`; `scripts/*soccer*` | soccer-owner | - | 2026-12-23 (user Amyn, decision card: four soccer groups) |
| soccer-top5 | - | `data/soccer_source/epl/*`; `data/soccer_source/la_liga/*`; `data/soccer_source/bundesliga/*`; `data/soccer_source/serie_a/*`; `data/soccer_source/ligue_1/*` | - | soccer-engine | 2026-12-23 (user Amyn, decision card: four soccer groups) |
| soccer-tier2 | - | `data/soccer_source/championship/*`; `data/soccer_source/eredivisie/*`; `data/soccer_source/primeira_liga/*`; `data/soccer_source/belgian_pro_league/*` | - | soccer-engine | 2026-12-23 (user Amyn, decision card: four soccer groups) |
| soccer-cups | - | `syndicate/features/soccer/uefa_*`; `scripts/*uefa*`; `data/soccer_source/ucl/*`; `data/soccer_source/uel/*`; `data/soccer_source/uecl/*` | - | soccer-engine | 2026-12-23 (user Amyn, decision card: four soccer groups) |
| soccer-mls | - | `data/soccer_source/mls/*` | - | soccer-engine | 2026-12-23 (user Amyn, decision card: four soccer groups) |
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
