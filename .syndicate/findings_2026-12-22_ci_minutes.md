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
| PR runs (182) | 4,845 | ~1,330 (skip 104 x 1.5; targeted ~51 x 6; full ~27 x 27.5; plan 182 x 0.7) |
| push-to-main (472) | 13,335 | 708 (test job only) + 392 (14 daily full runs) |
| **total** | **~19,200 (41k/mo)** | **~2,400 (~5,200/mo), -87%** |
Dropping the push-to-main `test` job too gives ~1,700 (~3,700/mo). Other workflows are not counted: `daily-update` is `windows-latest` (billed at 2x) and `fotmob-join-coverage` runs daily (20 min cap).
Targeted/full split for PRs is an estimate (35% of code PRs on betting paths); the real mix shows after a week.

## How much later a break is caught
- Betting/money paths and anything unmapped: **no change** (full baseline before merge).
- Other code: related tests still run before merge; a break in an unrelated test is caught by the next daily run, **up to 24 h after merge (average ~12 h)** instead of ~28 min after. Mitigation: the daily alert names the commits, and `workflow_dispatch` runs it on demand.
- Ledger/docs: nothing lost (the ledger checks still run).

## Self-hosted runner (cost only; AFTER the repo is private; never the laptop)
- A public repo can run a stranger's PR code on a self-hosted runner, so no runner before it is private.
- Hosted minutes then fall to ~0 for CI, but the suite peaks near 13-15 GB and 4 cores on this PC, which already runs the live fleet and the owner sessions (the 12-03 capacity limit: 32 GB committed at 63 GB). A full run would compete with live betting, so it should run only in a daily off-hours slot, in one runner process, nice 19, never during games. Cost: setup of one runner service (~1 hour), no AI, plus capacity risk.
- Recommendation: do the change above first (hosted minutes fall to ~3,700 to 5,200 a month); decide the private move and the runner only after that number is real.

## Open for Amyn
1. Yes to the 4-piece change? 2. Keep or drop the push-to-main `test` job (1,500 min/month)? 3. Anything to add to the always-full list?
