# 2026-12-30: pooled sim-stake refit (#727) and the 12-28 weekly paper read (#738)

Owner lane: bet scoring (decision engine). Read-only on the fleet. No betting setting changed. No stakes in this file.

## 1. Sim-stake refit, run as registered (`scripts/fit_staked_probability_cells.py fit --grain pooled_venue --diagnostic`)

Pass mark (findings 2026-10-22 s1/s9): a cell is written with beta > 0 only when the held-out Brier gain
`Brier(beta0) - Brier(fit)` has an event-bootstrap 95% lower bound above 0, and the cell has at least 200 held-out rows and
30 held-out events. A cell whose train fit picks beta 0 and whose held-out beta0 beats beta1 is `market_only`.

**Result: 0 cells reach beta > 0. The pass mark is not met anywhere.** 29 cells fitted, 15 reach the floor.
- 6 `market_only`: ncaab h2h, ncaaf h2h, ncaaf spreads, ncaaf totals, nhl assists, nhl points (all full-game, regular season).
- 7 refused, beta 0 beats the fit on the hold-out: nba spreads_alt (518 held-out rows), nba totals_alt, nba assists, nba rebounds,
  nba threes, nfl receptions (326 rows / 40 events), ncaab spreads.
- 2 refused, point gain positive but the 95% interval includes 0: nba player_points (+0.0006, [-0.0006, +0.0018]) and nhl sog
  (+0.0002, [-0.0011, +0.0014]).
- 14 below the floor.

Against the 12-09 candidate (`candidate_pooled_2026-12-09.json`): same shape. The market_only set changed by three cells (nba rebounds and nhl sog left;
ncaab h2h joined). The live profile stays `staked_probability_pooled_v1@2026-10-22T21:45:48Z`.

**What it means for real bets:** nothing changes. The sim's own probability still earns no weight over the market in any cell we can
measure, which is why the sizer already stakes on the market's number (`...UNFITTED=market`). The candidate would change no stake
(a market_only cell prices like the unfitted default).

**Source limit (state it, do not hide it):** the live ledger document is in Redis and not readable under this lane's rules, so
this fit reads the disk archive alone (`execution_ledger_archive/orders_2026-10,11,12.jsonl`, through 2026-12-29 settled rows;
127,203 won/lost/push rows, 23,705 usable after the portfolio-book and model-view filters, 3,426 events). It misses the newest
live-document orders, mostly unsettled, so the missing rows are the least likely to change a held-out fit. The `fit` harness's
own guard refuses an archive-only run, so I passed the archive as `--rows-jsonl`. Treat as a read, not a replacement for the
fleet-side refit if one is wanted for the record.

Files (not in the repo): `~/refit/fit_pooled_2026-12-30.json`, `candidate_pooled_2026-12-30.json`. Recommend: keep the profile, do not publish.

## 2. The 12-28 weekly paper read (#738), read from `reads/2026-12-28.json` (and 12-30 beside it)

Gate verdict `NOT_YET`, `passed_by=[]`.
- **P1 `ev_lb`** sharp-close CLV (the gate's number): 12-28 n 510 / 343 games, mean -0.196% [-0.664, +0.250];
  12-30 n 518 / 350, -0.189% [-0.671, +0.290]. L1 was taken 12-15 (n 404 / 274 games, z -0.08 against 3.935): FAIL.
  Next look L2 needs n 800 and 200 games. The rate is about 7.5 sharp-graded bets a day, so n reaches about 760 by 2027-01-31
  (the plan's final read): **L2 will probably not be reached before the kill-rule date.** That is a projection.
- Consensus-close CLV (soft books included, not the gate): +0.23% to +0.25% on about 1,230-1,260 bets, 95% interval [+0.04, +0.45].
  Bets with no sharp close: +0.51% on 741-764. These are real but they are not the registered test.
- Flat ROI on 375 settled bets: +7.0% [-0.7%, +14.5%] (12-28: 358 bets, +8.6% [+0.8%, +16.4%]); a CI that straddles zero.
- **P2 `net_floor_719`**: closed 2026-12-17, final look not passed (z -9.44, mean -1.70% on 1,215 bets). Stays closed.
- `ev_lb` minus Suggested (CLV, same games): +3.96 points [+2.52, +5.49] on 190 bets (12-28: +3.98 on 186). `ev_lb` picks beat Suggested's,
  which says Suggested is worse, not that `ev_lb` has an edge.

**What it means for real bets:** nothing is proven. Live capital stays at canary. No setting change.
**Amyn has to decide nothing now.** The decision is the plan §9 kill rule on 2027-01-31, which this read says will most likely read
"not passed". If it does, the call is whether to stop the paper track or extend it.

## Caution for the 01-31 stop/extend read (added 12-30)
Paper evidence in this read includes orders placed after the game started (13% to 29% of each sport; see `findings_2026-12-30_paper_started_orders.md`, PR 579). Until paper is read by class (pregame / live / mixed), do not quote men's college basketball or soccer paper profit as evidence for the decision.
