# Portfolio monitor findings — 2026-12-11 (Central)

## DAILY SUMMARY — Fri 12-11 (Central), written Sat 12-12 2:00 AM CST by the daily learning review
Sources: `performance.json` and `readings.jsonl` from the 1:34 AM CST 12-12 watch reading (07:34:02Z), and the 48
watch readings dated 12-11 CST (none missing). `daily_rollup.json` ends at 12-10 because 12-11 has no graded bets.
Settlement: **0 started-and-unsettled at the latest reading** (late 0).

**Performance.**
- **12-11: 0 bets, 0 orders.** First full day under BC-126 (live maker-only pause, in-play entries off, loaded
  04:40:50Z 12-11 = 10:40 PM CST 12-10). The plan kept sizing (last 12-11 reading: 14 Suggested rows in, 11 sized,
  8 positions), but no order went out, maker-pilot included. So no ROI for the day.
- **7 d (12-05..12-11): 74 bets / 32 games, -5.59% [-28.9, +17.7]**; inside noise (won 60.8% vs 63.3% breakeven).
- **30 d (11-12..12-11): 920 bets / 473 games, -2.13% [-8.92, +4.66]**: inside noise, 11th day. (The 12-10-ending
  rollup row read -1.35% on 497 games; the 30 d window lost 11-11 and gained nothing.) Before fees +0.99%.
  All-time: 2,613 bets / 1,422 games, -9.82% [-16.3, -3.31].
- **Fee-net CLV:** 30 d -0.85 pp (406 bets / 270 games, gross +0.84, beat close 59.4%); 7 d +0.07 pp (28 / 11, gross
  +0.80, beat close 78.6%).
- **Fees: 3.12% of stake over 30 d**, which is more than the whole 30 d loss (-2.13%).
- **Gate:** the dashboard's clock (BC-085, 32 of 800) is still STALE: it reads the primary tree's ledger (4c96e2201,
  701 behind). On origin/main the newest load is **BC-126 at 04:40:50Z 12-11**, nothing after it. Since then the
  count is **0 of 800**, because no bets were placed.

**30-day slices beyond noise (95% range excludes 0):**
- **stake Q2 (12.3% of $) -19.61% [-31.3, -7.88]** (230 bets / 176 games), 13th day. Q1 -8.55% [-20.0, +2.9],
  Q3 -4.60%, Q4 (64.4% of $) +2.55% [-6.8, +11.9]: all inside noise.
- **NHL GOALS props -35.49% [-64.9, -6.09]** (23 bets / 19 games; won 52.2% vs 71.4% breakeven), 3rd day.
- Gone from the list: WNCAAB (+22.49% on 8 games on 12-10) has dropped out of the market and sport slices.
- Tracked, inside noise: EV 2-5 -4.65% [-13.0, +3.7] vs +4.15% predicted (656 / 349); EV 5-10 +0.39% vs +5.12%
  (156 / 113); Receptions -15.18% (51 / 29); totals -7.56%, totals_alt -10.02%; NFL -10.38% (114 / 43); NCAAB -10.76%
  (121 / 90); Polymarket -7.15% [-18.6, +4.3] (331 / 220), Kalshi -1.13% (589 / 385); NBA +0.49%, NHL +2.25%;
  model_edge path -3.48% (806 / 412), in-play +1.50% (108 / 107).

**Operations (48 of 48 readings).**
- Anomalies: 16 lines in 6 readings: BANNER not ok (source) 5, WORKER STATE stale 5 (1,038 to 1,782 s vs 900 s),
  BALANCES stale 5 (same readings), ENDPOINT live_all slow 1 (7.77 s vs 5 s budget, 12:04 PM CST). No live_today
  read over 3 s. Five stale worker-state readings is more than any of the last 4 days (2 on 12-10). The live-odds
  worker writes that state, and with no orders to place it may simply be writing less often. Worth a look if it
  continues while orders are flowing.
- Plan at the last reading (1:34 AM CST 12-12): present, age 0.2 min; 69 Suggested rows in, 25 sized, 20 positions;
  refusals beyond_max_positions 41, below_min_stake 5, below fair-noise EV 2, zero Kelly 1; ceiling 51.6%.
- Orders 12-11: 0 (Kalshi 0, Polymarket 0); unknown submits 0, unreconciled 0, grade conflicts 0.

**Studies and window reads (this run).** None due. S5 (NO-GO 11-27), S6 (NO-GO), S8 (PASS, finished), F27 (+7 d done
12-01) and the CHANGE N / CHANGE P tallies (ended 12-07) need nothing.

### What the data teaches (12-11)
- **The book is paused, so this is a quiet day, not a signal.** 0 orders on 12-11 under BC-126. The 30 d and 7 d
  windows are now aging rather than growing, and every slice will drift only as old days drop out. Until orders
  resume, treat each daily change as window turnover.
- **r30 inside noise for the 11th day: -2.13% on 473 games [-8.92, +4.66]**, and +0.99% before fees. Fees (3.12 pp)
  are still more than the whole gap between flat and negative.
- **Q2 holds beyond noise for the 13th day (-19.61% on 176 games, 12.3% of dollars)**, while Q4 (64% of dollars) is
  +2.55%. The loss is still concentrated in one small-to-middle stake band.
- **NHL GOALS props: -25.83 -> -34.38 -> -35.49% over three days, now on 19 games**, won 52.2% vs 71.4% breakeven.
  It moved because an old bet dropped out of the window, not because of new bets. The fair price on these
  high-probability goal props remains about 19 pp too generous. That is one line family to re-price.
- **EV 2-5 misses by 8.80 pp** (-4.65% realised vs +4.15% claimed, 349 games; 8.71 pp on 12-10). The direction has
  not changed in 8 runs.
- Persistent-list check (11-20 signals): totals -7.56% inside noise; Kalshi -1.13% (gone); large-stake quartile
  +2.55% (reversed); EV 2-5 overstatement and fees still hold.

**One optimization lead (unchanged; the 12-04 registration stands, nothing new is registered today).**
- *Hypothesis:* on pregame `model_edge` bets the claimed EV is overstated where the EV-only Kelly fraction is low;
  the bottom half by `stake_fraction_ev_only` realises lower net ROI than the top half at equal or higher claimed EV.
- *Data/rule:* as registered in the 12-04 section (hold-out 12-05..12-31, median split, game-clustered 2,000
  resamples, seed 1204; INSUFFICIENT < 120 bottom-half games; GO iff difference upper 95% < 0 AND bottom mean
  `ev_pct` >= top). Accrued: unchanged at 56 graded pregame bets / 23 games (12-11 placed no bets). With the pause in
  force, the 12-31 read will return INSUFFICIENT unless taker plan orders resume. That result would be a coverage
  failure, not evidence either way.
