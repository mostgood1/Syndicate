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

## Timing and memory (measured 2026-12-31 18:30-18:50Z, one game, own copy, nothing on the fleet)
One finished game's persisted engine inputs (12-30 CHI@BOS `engine_inputs/*.pkl`, 62 KB, read over the read-only route; its pickle globals were listed first with a
non-executing scan: only builtins.slice, numpy, pandas and three engine classes). The engine's own `simulate_pbp_game_boxscore`, exact-target setting on, called n times
in one process at `nice -n 19`, single thread, with an in-process 900 MB watchdog (`scripts/basketball_hunt/nba_engine_timing.py`). Laptop had 11 GB available.

| runs | wall for the set | per simulated game | peak memory | seeds | spread of OUR number across seeds (margin / total / home win) |
|---|---|---|---|---|---|
| 100 | 10.5 s | 105 ms | 110 MB | 20 | 1.66 / 2.20 / 4.6 pp |
| 400 | 42 s | 105 ms | 110 MB | 6 | 0.62 / 1.17 / 2.5 pp |
| 1,000 | 105 s | 105 ms | 110 MB | 3 | 0.48 / 0.66 / 1.3 pp |
| 2,500 | 258 s | 103 ms | 110 MB | 2 | 0.29 / 0.30 / 0.1 pp (2 seeds, read as small) |

- Time is linear in runs; memory does not grow with runs (110 MB flat, 108 MB right after loading).
- The seed spread at 100 runs (1.66 margin, 2.20 total, 4.6 pp) agrees with the bootstrap above (1.8 / 1.95 / 4.8 pp) on this game, so the bootstrap table stands.
- Not included: the smart-sim wrapper around the engine (box score aggregation, prop frames, writing the file) and the fleet's worker pool and load. So this is the
  engine's cost floor, one game on one core: 400 runs is about 42 s of engine time per game, a 10-game slate about 7 core-minutes per refresh; 100 runs is a quarter of that.
- The fleet's memory problem (94-105% of its 8.96 GB cap) is not made worse by the run count itself in this measurement; it is made worse only by how many games run at once.

## Jan 5 entry: raise the NBA pregame sim from 100 to 400 runs (a betting change; needs Amyn's own yes, in the 01-05 window 2-7 AM CST)
**The setting.** `REFRESH_PREDICT_PROPS_SMART_SIM_N_SIMS` on the refresh-worker role, now 100 (`scripts/fleet_role_spec.json`; the code default is 500). Env is built only at `up`,
so the change is a line `REFRESH_WORKER__REFRESH_PREDICT_PROPS_SMART_SIM_N_SIMS=400` in `~/syndicate-prod/local_production.env` (the layer that wins over spec and fleet_env; I cannot read that file,
so the current layer that holds the 100 is unconfirmed) and a drained full `down` + `Start-ScheduledTask SyndicateLocalProduction`. No code change. A role TERM or a reload does not pick it up.

**How many games run at once today: one.** `REFRESH_PREDICT_PROPS_SMART_SIM_WORKERS` is not in the role spec and the code default is 1, and the file times agree: games in one pass land 16-19 s apart
(12-29 23:13:18 / :37 / :55; 12-30 02:51:27 / :46 / 02:52:05; 12-31 15:19:27 / :46). So about 18.5 s per game at 100 runs, sequential.

**What a full slate takes.** 18.5 s per game at 100 runs is 0.185 s per run per game, of which the engine is 0.105 s (measured above); the rest is the wrapper around it. At 400 runs one game takes
50 s if the wrapper's 7.5 s is fixed, 74 s if it scales with runs (I have only one n for the wrapper, so I give both):

| slate | now (100) | 400, wrapper fixed | 400, wrapper scales |
|---|---|---|---|
| 9 games (12-31) | 2.8 min | 7.5 min | 11 min |
| 13 games (largest nights) | 4.0 min | 11 min | 16 min |

A pass re-sims games one by one when something changes (lineup, injury), not the whole slate every cycle, so the usual cost is a few games per refresh.
The file is 1.1 MB at 100 runs and 1.45 MB at 500 (IND_ORL), so size is not a concern.

**What to watch after the restart.**
1. First new `smart_sim_*.json`: `n_sims` reads 400 and `score.dist.n` 400 (the load check; NOT_REACHED until a game is re-simmed).
2. Gap between files written in one pass: about 50-75 s, not 18 s. A gap over 2 min means the engine is contended.
3. refresh-worker memory and the container line `ALL_PROCESS_MEMORY ... container_memory_pct_of_max` (already 94-105% at times); measured engine memory is flat at 110 MB, so a rise is concurrency, not runs.
4. Other refresh-worker jobs (odds, props, board) starting on time while a sim pass runs; the props refresh finishing before tip.
5. The served margin for a game moving less between two re-sims on a quiet day (expected SD of change 1.8 -> 0.9 points of margin).
6. The `exact-target` check still holds: realized total minus target within +-2 (it has read -0.3 since 12-08).

**Turn it back.** Delete the line (or set it to 100) and run the same drained down/up; the next re-sim writes `n_sims: 100`. No data to restore.

**Register.** `betting_change.py add --kind yes --loaded-at <UTC the role picked it up>`; it restarts the scale-up gate's count. Not before the timing is read on the fleet at 400 for one pass if Amyn wants it.
