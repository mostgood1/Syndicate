# NBA pregame sim at 100 runs: how noisy is our number? (read-only, nba owner, 2026-12-31)

**Answer: yes, it is noisy enough to matter for the margin, total and win chance, and it is the same 100 runs behind the props.**

## What runs today
- `REFRESH_PREDICT_PROPS_SMART_SIM_N_SIMS=100` in `scripts/fleet_role_spec.json` (code default 500). 8 of the 9 smart_sim files on 12-31 carry `n_sims: 100`;
  IND_ORL carries 500 (written 05:43, a run without the env), and its numbers are the steadiest on the page.
- The same smart-sim file is the source of `game_cards` `pred_margin` / `pred_total` (CHA_SAS -6.95 / 208.73 is the file's `score`), of the
  rail's and board's projection, and of the player means the props use (`sim_mu`, `players[].pts_mean`). So props rest on the same 100 draws.
- Files are rewritten through the day (CHA_SAS 17:21Z, CLE_LAC and SAC_BKN 18:17Z), each time with fresh draws.
- Colleges: men's and women's pregame sim 200 (`college_basketball/pregame_sim.DEFAULT_SIMS`, 12-31 files say 200); college live re-sim 200.
  WNBA pregame (last season's files) 500.

## Measurement (bootstrap of the 100 recorded draws of each of today's 9 games, 1,500 repeats per size)
Standard error of OUR number from run-count alone (`scripts/basketball_hunt/sim_noise_bootstrap.py`):

| runs | margin (pts) | total (pts) | home win chance |
|---|---|---|---|
| 100 | 1.8 | 1.95 | 4.8 pp |
| 400 | 0.9 | 1.0 | 2.3 pp |
| 1,000 | 0.56 | 0.63 | 1.5 pp |
| 2,500 | 0.36 | 0.39 | 0.9 pp |

Per game, one draw of margin has SD 16.3-20.0, total 16.8-21.6 (so error at 100 is 1.7-2.0).
Two independent 100-run reads of one game therefore differ by an SD of about 2.5 points of margin and 7 pp of win chance.
SAS@CHA moving from -9.4 to -7.1 (2.3 pts) is inside that, with no news needed.

Cross-check against 562 smart_sim files (10-09 to 12-31): realized margin minus the engine's own target margin has SD 2.59
(sampling alone would give about 1.8; the rest is engine drift). Realized total runs 3.74 above target on average (a separate, systematic gap).
Win chance is printed in whole percent in 540 of 562 files, as 100 runs implies.

## Not measured
Time and memory per game at 400 / 1,000 / 2,500: the engine needs the fleet's `nba_source/data/raw` tree (7.6 GB; my cap is 1 GB and
access is read-only), and the logs record no per-game sim time. Container memory on the fleet already sits at 94-105% of its 8.96 GB
cap through the day (refresh-worker log ALL_PROCESS_MEMORY), so the cost needs a measurement on the fleet before any change.
The cost of N runs should be about linear in N; that is an expectation, not a reading.

## What it would take
No code PR is needed: the knob already exists (`REFRESH_PREDICT_PROPS_SMART_SIM_N_SIMS`). Raising it is an env change on refresh-worker
(`local_production.env`, drained full down/up). It changes the numbers bets are built from, so it is a betting change: 01-05 window, Amyn's yes,
after a fleet timing run. Suggested size: 400 (halves the error; 4x cost) then read the cost; 1,000 if cost allows.
