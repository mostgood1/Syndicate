# Portfolio monitor findings — 2026-12-10 (Central)

## DAILY SUMMARY — Thu 12-10 (Central), written Fri 12-11 3:50 AM CST by the daily learning review
Sources: `daily_rollup.json` and `performance.json` built from the 3:34 AM CST 12-11 watch reading (09:34:03Z), its
saved `live_all.json`, and the 48 watch readings dated 12-10 CST (none missing). Settlement: **0
started-and-unsettled at the latest reading** (late 0); 12-10 is fully graded.

**Performance.**
- **12-10: 22 graded bets / 11 games, ROI -11.63% [-50.8, +27.5]**; won 63.6% against a 61.5% breakeven. Fees 2.24%
  of stake (before fees -9.39%). Fee-net CLV -2.23 pp on 5 measurable bets.
- **7 d: 79 bets / 37 games, -4.43% [-25.9, +17.0]**; inside noise (won 60.8% vs 63.1% breakeven).
- **30 d: 989 bets / 497 games, -1.35% [-7.86, +5.17]**: inside noise, 10th day. r30: 12-05 -1.77, 12-06 -1.93,
  12-07 +0.15, 12-08 -0.09, 12-09 -0.25, **12-10 -1.35**. All-time: 2,613 bets / 1,422 games, -9.82% [-16.3, -3.31].
- **Fee-net CLV:** 30 d -0.73 pp (422 bets / 280 games, gross +0.96, beat close 60.0%); 7 d +0.14 pp (30 / 13, gross
  +0.88, beat close 76.7%).
- **Fees: 3.16% of stake over 30 d.** Before fees the 30 d book is +1.81%.
- **Gate: the dashboard still shows clock BC-085 (32 of 800 games), but that is STALE.** Its clock is read from the
  primary tree's ledger (4c96e2201, 671 commits behind origin/main). origin/main's ledger has the 12-08 window batch
  (BC-087..BC-125, loaded 08:41Z 12-08) and **BC-126, loaded 04:40:50Z 12-11 (10:40 PM CST 12-10)**: the outside-window
  revert of S+AN plus risk reductions (live maker-only pause, PR 272 kickoff fallback, PR 276 NFL prop model hold;
  in-play entry line removed, in-play order dollars 5 -> 3). **The gate count restarts at 0 from 04:40:50Z 12-11.**

**30-day slices beyond noise (95% range excludes 0):**
- stake Q2 (12.5% of $) **-19.12% [-30.3, -7.99]** (247 bets / 184 games), 12th day. Q1 (7.6% of $) -7.79%
  [-18.8, +3.2] inside noise; Q3 -2.12%; Q4 (64.1% of $) +3.06% [-5.9, +12.0].
- **NHL GOALS props -34.38% [-63.2, -5.52]** (24 bets / 20 games; won 54.2% vs 70.7% breakeven): 2nd day beyond
  noise, deeper than 12-09's -25.83% (upper bound moved from -0.16 to -5.52).
- WNCAAB +22.49% [+13.5, +31.5] on 10 bets / 8 games: narrow only because of 8 clusters; not a signal.
- Not beyond noise but tracked: EV 2-5 -4.56% [-12.5, +3.4] vs predicted +4.15% (706 / 367); EV 5-10 +2.23% vs
  +5.12% (172 / 124); Receptions -15.18% (51 / 29); totals -7.63%, totals_alt -9.16%; NFL -10.57% (118 / 44); NCAAB
  -9.29% (126 / 94); Kalshi 0.00% (627 / 406), Polymarket -7.80% [-18.8, +3.2] (362 / 234); NBA +1.39%, NHL +2.95%.

**Operations (48 of 48 readings).**
- Anomalies: 9 lines in 5 readings: BANNER not ok (source) 2, WORKER STATE stale 2 (931 s and 936 s vs 900 s, at
  8:34 AM and 2:04 PM CST), BALANCES stale 2 (same readings), ENDPOINT rail slow 2 (8.80 s at 7:34 PM, 10.56 s at
  8:34 PM CST), ENDPOINT live_today slow 1 (3.84 s, 10:34 PM CST). Live reads over 2 s: 1; over 3 s: 1. The Thursday
  WSL compact (3:45 AM CST) and the 10:40 PM CST drained down/up left no missing reading.
- Plan at the last reading (after the maker-only pause loaded): present, age 4.9 min; 19 Suggested rows in, 18 sized,
  7 positions; refusals below_min_stake 11, below fair-noise EV 1; ceiling 12.2% (was 46.4% on 12-09).
- Orders 12-10: 23, 22 filled, 1 rejected. Pregame 17: plan (`model_edge`) 14 (Kalshi NBA 6, Polymarket NBA 7,
  Polymarket NFL 1), maker-pilot 2 (Kalshi NBA), market_fair 1 (Polymarket soccer). In-play 6 (Kalshi NBA; 5 filled,
  1 rejected).

**Studies and window reads (this run).** None due. S5 (NO-GO 11-27), S6 (NO-GO), S8 (PASS, finished), F27 (+7 d done
12-01) and the CHANGE N / CHANGE P tallies (ended 12-07) need nothing.

### What the data teaches (12-10)
- **r30 stays inside noise for the 10th day: -1.35% on 497 games [-7.86, +5.17]**, between -1.93 and +0.15 for 7 days.
  Before fees +1.81%; fees (3.16 pp) are still the whole gap between flat-to-positive and negative.
- **Q2 holds beyond noise for the 12th day (-19.12% on 184 games, 12.5% of dollars)**; Q1 -7.79% and Q4 +3.06% (64% of
  dollars) stay inside noise. The 30 d loss still sits in one middle-small stake band.
- **NHL GOALS props deepened: -25.83 -> -34.38% on 20 games**, won 54.2% vs 70.7% breakeven: the fair price on these
  high-probability goal props is about 16 pp too generous on this sample. 20 clusters: one line family to re-price,
  not a market to pause.
- **EV 2-5 misses by 8.71 pp** (-4.56% realised vs +4.15% claimed, 367 games; it was 7.95 pp on 12-09); EV 5-10 misses
  by 2.89 pp. Unchanged in direction for 7 runs.
- **Fee-net CLV: 7 d positive for the 3rd day (+0.14 pp, 13 games), 30 d -0.73 pp** (280 games, gross +0.96).
- **Regime change from 12-11:** BC-126 (maker-only pause, in-play entries off) loaded 10:40 PM CST 12-10, so from 12-11
  volume and the bet mix will differ; compare 12-11 onward only against itself. Persistent-list check (11-20 signals):
  totals -7.63% inside noise, Kalshi 0.00% (gone), large-stake quartile +3.06% (reversed); EV 2-5 and fees still hold.

**One optimization lead (unchanged; the 12-04 registration stands, nothing new is registered today).**
- *Hypothesis:* on pregame `model_edge` bets the claimed EV is overstated where the EV-only Kelly fraction is low;
  the bottom half by `stake_fraction_ev_only` realises lower net ROI than the top half at equal or higher claimed EV.
- *Data/rule:* as registered in the 12-04 section (hold-out 12-05..12-31, median split, game-clustered 2,000
  resamples, seed 1204; INSUFFICIENT < 120 bottom-half games; GO iff difference upper 95% < 0 AND bottom mean
  `ev_pct` >= top). Accrued: 56 graded pregame bets / 23 games (was 45 / 18). The maker-only pause from 12-11 will
  slow accrual further; the 12-31 read is expected to return INSUFFICIENT unless taker plan orders resume.
