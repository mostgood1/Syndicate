# CI minutes and speed: the smallest change (DRAFT, needs Amyn's yes)

Author: ledger-owner (tooling), 2026-12-22, for the coordinator. Not merged: it changes the safety net.

## Measured (ci.yml runs, 12-09 to 12-22 = 14 days; GitHub Actions API)
- 655 CI runs. **472 were push-to-main runs (34 a day), 182 were pull_request runs.** Each ran the full `pytest-baseline`.
- `pytest-baseline` wall time 22 to 35 min (push avg 28.3, PR avg 26.6); the `test` job adds ~1.5 min.
- About **19,200 billed minutes in 14 days = ~41,000 a month** at this period's traffic. The 12-01 to 12-22 window was busier (1,830 runs, ~76,000 a month); fleet ops' 60,000 sits between the two.
- 21% of runs ended red (148 of 655); some of those are runner shutdowns and load-dependent tests, not regressions.
- **57% of commits on main in the period (208 of 364) touched only `.syndicate/`, `docs/` or `*.md`.** They paid for a full 28-minute baseline anyway.
- Step timings (6 recent runs): checkout 0.6 min, install 0.6 min, **pytest 21.7 to 35 min**. The install is not the problem. Runner memory read 13 to 15 GB of 16 GB, which is where the run-to-run spread and the "runner received a shutdown signal" failure come from.

## Why the baseline is slow
33,000+ tests on a 4-vCPU runner, `-n auto --dist=loadscope`. `loadscope` keeps each FILE on one worker, so the biggest files set the tail. I do not have per-test timings: the job runs `-q` with no durations, and a sandbox run is not comparable (its network is blocked). **This PR adds `--durations=40` to the full runs so the next run prints the slowest tests**; fixing the top few is the speed work, and it is separate from the minutes work below. Private repos get 2-vCPU standard runners, so the same suite would take roughly 2x as long (50+ min) and could pass the 60 min timeout.

## The change (4 pieces, all in ci.yml + two scripts)
1. **`plan` job + `scripts/ci_select_tests.py`** classifies each PR: `skip` (ledger/docs only: the cheap `test` job keeps the ledger checks), `targeted` (code outside the betting paths: only test files that import or name the changed modules, plus changed tests), `full` (everything else). **Fail-safe:** a file it cannot map to a test, a non-Python file, a shared test helper, or >60 related files is `full`.
2. **Always full baseline before merge:** `pipeline/`, `syndicate/features/shared/{live_,execution_,kalshi_,polymarket_,venue_,portfolio_,clv_,inplay_}*`, `cell_calibration.py`, `portfolio_summary.py`, `bankroll_manager.py`, `simulation_engine.py`, `blueprints/portfolio*`, `scripts/{execute_,local_production,fleet_,deploy_,betting_change,pytest_baseline,ci_select_tests}*`, `.github/`, `.claude/hooks/`, `tests/conftest.py`, `tests/pytest_baseline.json`, `requirements*`, `pyproject/pytest/setup.cfg`, `syndicate/app.py`. (Edit the list in `FULL_PREFIXES`.)
3. **`pytest_baseline.py --subset`** for targeted runs: gate on NEW failures only; a baselined failure that was not run no longer reads as "fixed" (tested).
4. **Full baseline once a day on main (09:00Z = 03:00 CT)**, only if main moved since the last green daily run (also `workflow_dispatch`). A red run opens a GitHub issue listing the commits since the last green run (the likely PRs). Push-to-main keeps only the 1.5-min `test` job. Plus a `concurrency` group that cancels a superseded PR run (never main).

## Minutes, before and after (same 14-day traffic)
| | before | after |
|---|---|---|
| PR runs (182) | 4,845 | ~2,040 (skip 104 x 1.5; full 60 x 27.5; targeted 17 x 6; plan 182 x 0.7) |
| push-to-main (472) | 13,335 | 708 (test job only) + 392 (14 daily full runs) |
| **total** | **~19,200 (41k/mo)** | **~3,150 (~6,700/mo), -84%** |
Dropping the push-to-main `test` job too gives ~2,430 (~5,200/mo). Other workflows are not counted: `daily-update` is `windows-latest` (billed at 2x) and `fotmob-join-coverage` runs daily (20 min cap).
**Measured mix (replaying the selector on the 363 commits to main, 12-09 to 12-22): 208 skip (57%), 121 full (33%), 34 targeted (9%, median 2 test files).** So 78% of code changes still get the full baseline, because the always-full list (betting, money, board, shared grade, odds, CI) covers most of what changes. An earlier draft of this table assumed 35%; this is the measured number.

## How much later a break is caught
- Betting/money paths and anything unmapped: **no change** (full baseline before merge).
- Other code: related tests still run before merge; a break in an unrelated test is caught by the next daily run, **up to 24 h after merge (average ~12 h)** instead of ~28 min after. Mitigation: the daily alert names the commits, and `workflow_dispatch` runs it on demand.
- Ledger/docs: nothing lost (the ledger checks still run).

## Added after the coordinator's review (12-22 23:44Z)
**1. Production-load gate.** `deploy_preflight.py` now returns `NO_FULL_BASELINE` (exit 9) for a `--target-commit` with no green FULL baseline job (`full-baseline`, or `pytest-baseline` while push runs still carry it) on that exact SHA. A PR's own run does not count (squash merges make a new SHA). It fails closed (unreadable CI is a refusal); `--no-full-baseline "<reason>"` waives it for a revert and is recorded on the receipt. The on-demand run is `gh workflow run ci.yml --ref main` (it runs on main's head and always runs the full suite; only the 09:00Z schedule skips when main has not moved). Tests: `tests/test_ci_select_tests.py::test_full_baseline_gate_for_deploys`; the 3 existing preflight test files patch the new CI read.

**2. Replay on history** (12-09 to 12-22; the newest 70 of 148 red runs). Because a red main fails every later run, only the run that INTRODUCED each failing test file counts: **11 introductions**.
- 8 caught by the rule: 7 were `full` (betting/CI path, unmapped file, or non-Python file such as a template or shell script) and 1 `targeted` run hit the failing test.
- 1 real miss: PR changed `scripts/portfolio_monitor_probe.py`; the failing test was `test_surface_consistency_linux_port.py`, which tests a script that IMPORTS the probe and never names it. **Fixed:** the selector now takes one reverse-import hop (importers of the changed module, then their tests); it now selects that test.
- 1 ledger-only push (a lanes trim) that failed `test_intelligence_state_persist_budget`: a ledger edit cannot break it, so it is a flaky/time-dependent test, not a selector gap.
- 1 at the edge of the window (a ledger-only push failing `test_probability_differential`, already red before the window): inherited, not attributable.
Result: **0 missed after the fix**, on a small sample (9 attributable code failures; 7 of them were `full` anyway, so the proof for the `targeted` rule is 2 cases). Honest limit: the baseline also has 6 known failures; a regression in one of those is invisible to both old and new CI.

**3. Always-full paths added:** the shared grade (`cell_grade*`, `graded_outcomes`), the Bet slip and decision engine (`bet_slip*`, `decision_*`), the board and Suggested code (`game_chip_*`, `layer2_*`, `response_*`, `game_board_contract`, `rank_board`, `opportunity_board`, `rail_watch`, `grade_suggested_set`, `inplay_suggested`, `run_suggested_set`), and the odds feed (`shared/odds*`, `segment_odds_fetch`, `venue_daily_odds`, `refresh_odds_sources`, the `refresh_*_oddsapi` and `fetch_*` scripts). The selector's share of full runs will rise with these; the real mix shows after a week.

## Decided 2026-12-23
- **Repo stays public** `[2026-12-23 02:15Z, user Amyn, fleet ops thread: "keep repo public for now"]`: a public repo gets free
  4-vCPU `ubuntu-latest` minutes, so there is no overage to pay and no self-hosted runner to run. The private-repo cost
  and self-hosted-runner analysis that was here is dropped; the minutes numbers above are the public-repo numbers.
- **Merge** `[2026-12-23 01:31Z, user Amyn in the ledger thread: "ok to merge"]`: the 4-piece change plus the deploy gate
  (`NO_FULL_BASELINE`, exit 9). The push-to-main `test` job is KEPT (it is cheap, about 1,500 minutes a month, and the
  change did not touch it); dropping it stays an option.
