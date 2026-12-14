# Portfolio monitor findings — 2026-12-13 (Central)

## DAILY SUMMARY — Sun 12-13 (Central), written Mon 12-14 2:00 AM CST by the daily learning review
Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-14 watch reading (07:34:02Z), its
saved `live_all.json`, and the 48 watch readings dated 12-13 CST (none missing). Settlement: **0
started-and-unsettled at the latest reading** (late 0); 12-13 is fully graded. (No summary was written for 12-12 by
the 12-13 run; a catch-up is in `findings_2026-12-12_portfolio_monitor.md`.)

**Performance.**
- **12-13: 1 graded bet / 1 game, ROI -100.82%** (lost; breakeven 53.4%). Fees 0.82% of stake. One order, a Kalshi
  NBA alt-spread maker-pilot post, filled. Third day under BC-126 (live maker-only pause, in-play entries off).
- **7 d (12-07..12-13): 53 bets / 24 games, -17.28% [-45.8, +11.2]**; inside noise (won 60.4% vs 62.6% breakeven).
- **30 d (11-14..12-13): 807 bets / 431 games, -3.90% [-11.2, +3.4]**: inside noise, 13th day. r30 by day: 12-08
  -0.04, 12-09 -0.20, 12-10 -1.29, 12-11 -2.07, 12-12 -4.19, **12-13 -3.90** (rollup recomputation). The drift down
  is window turnover: since 12-11 only 3 bets were added while about 25 days' worth of mid-November bets age out.
  All-time: 2,617 bets / 1,426 games, -10.04% [-16.5, -3.5].
- **Fee-net CLV:** 30 d -0.82 pp (341 bets / 232 games, gross +0.86, beat close 59.5%); 7 d -0.14 pp (21 / 8, gross
  +0.67, beat close 71.4%).
- **Fees: 3.02% of stake over 30 d**, three quarters of the whole 30 d loss (-3.90%).
- **Gate: 3 of 800 games** since BC-126 (04:40:50Z 12-11 = 10:40 PM CST 12-10; newest load on origin/main): 12-11 0,
  12-12 2, 12-13 1. The dashboard still shows clock BC-085 (36 of 800), which is STALE: it reads the primary tree's
  ledger (4c96e2201, 715 commits behind origin/main).

**30-day slices beyond noise (95% range excludes 0):**
- **stake Q2 (11.8% of $) -17.79% [-29.9, -5.66]** (201 bets / 157 games), 15th day. Q1 (6.8%) -6.92%, Q3 (16.0%)
  -2.78%, Q4 (65.4% of $) -1.36% [-11.4, +8.7]: inside noise.
- **NHL GOALS props -41.45% [-76.2, -6.71]** (18 bets / 14 games; won 50.0% vs 71.1% breakeven), 5th day.
- Tracked, inside noise: EV 2-5 -4.93% [-13.9, +4.1] vs +4.13% predicted (568 / 310); EV 5-10 -6.95% vs +5.12%
  (137 / 102); totals_alt -17.22% (109 / 63); Receptions -18.14% (43 / 25); totals -7.88% (121 / 98); NFL -11.14%
  (102 / 40); Polymarket -7.85% [-20.3, +4.6] (295 / 192), Kalshi -3.14% (512 / 345); NBA -4.14%, NHL -0.97%,
  NCAAB -2.70%; model_edge path -5.08% [-13.2, +3.0] (699 / 368), in-play -0.84% (102 / 101).

**Operations (48 of 48 readings).**
- Anomalies: 14 lines in 11 readings: ENDPOINT slow 9 (live_today 3, live_all 3, rail 2, books 1; all 9 over 3 s,
  worst books 13.03 s at 5:34 PM CST and live_today 10.48 s at 6:34 AM CST), ENDPOINT settings
  connection reset 1, gunicorn WORKER TIMEOUT kill 1, WORKER STATE / BALANCES stale 1 each (1,003 s at 4:34 AM CST),
  BANNER not ok 1. Live reads over 2 s: 4; over 3 s: 3. Slow reads cluster 6-8 AM CST on both 12-12 and 12-13.
- Plan at the last 12-13 reading (11:34 PM CST): present, age 3.7 min; 2 rows in, 2 sized, 1 position; ceiling 1.1%.
  At 1:34 AM CST 12-14: 41 Suggested rows in, 25 sized, 18 positions; ceiling 44.1%; venue live ticks placed 0.
- Orders 12-13: 1 (Kalshi maker-pilot, filled). Unknown submits 0, unreconciled 0, grade conflicts 0.

**Studies and window reads (this run).** None due. S5 (NO-GO 11-27), S6 (NO-GO), S8 (PASS, finished), F27 (+7 d done
12-01) and the CHANGE N / CHANGE P tallies (ended 12-07) need nothing.

### What the data teaches (12-13)
- **Under the pause the book is a maker-pilot trickle: 3 graded bets on 3 games in 3 days (all lost)**, all Kalshi NBA
  alt lines. Three games say nothing about the pilot; every window move now is window turnover, not new evidence.
- **r30 still inside noise (13th day) but lower: -3.90% on 431 games [-11.2, +3.4]**, from -1.29% on 12-10. Before
  fees about -0.9%; fees (3.02 pp) remain three quarters of the loss.
- **Q2 holds beyond noise for the 15th day (-17.79% on 157 games, 11.8% of dollars)**; Q4 (65% of dollars) slipped
  from +2.55% (12-11) to -1.36%, still inside noise. The concentrated loss band is unchanged.
- **NHL GOALS props: -34.38 -> -35.49 -> -41.45% (12-10, 12-11, 12-13), now on 14 games**, won 50.0% vs 71.1%
  breakeven. The fair price on these props stays about 21 pp too generous; the sample shrinks as old bets age out,
  so it is a re-pricing question for that line family, nothing more.
- **EV 2-5 misses by 9.06 pp** (-4.93% realised vs +4.13% claimed, 310 games; 8.80 pp on 12-11). Direction unchanged
  in 9 runs. EV 5-10 now misses by 12.07 pp on 102 games (was 4.73 pp on 12-11), inside noise.
- Persistent-list check (11-20 signals): totals -7.88% inside noise; Kalshi -3.14% inside noise; large-stake quartile
  -1.36% (no longer the loss); EV 2-5 overstatement and fees still hold.

**One optimization lead (unchanged; the 12-04 registration stands, nothing new is registered today).**
- *Hypothesis:* on pregame `model_edge` bets the claimed EV is overstated where the EV-only Kelly fraction is low;
  the bottom half by `stake_fraction_ev_only` realises lower net ROI than the top half at equal or higher claimed EV.
- *Data/rule:* as registered in the 12-04 section (hold-out 12-05..12-31, median split, game-clustered 2,000
  resamples, seed 1204; INSUFFICIENT < 120 bottom-half games; GO iff difference upper 95% < 0 AND bottom mean
  `ev_pct` >= top). Accrued: 56 graded pregame bets / 23 games through 12-10, plus at most 3 maker-pilot bets / 3
  games since. Under the pause the 12-31 read will return INSUFFICIENT unless taker plan orders resume; that is a
  coverage failure, not evidence either way.
