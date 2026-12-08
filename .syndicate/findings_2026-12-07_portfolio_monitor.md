# Portfolio monitor findings, 2026-12-07 (lane `portfolio-monitor`)

## DAILY SUMMARY — Mon 12-07 (Central), written Tue 12-08 2:00 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-08 watch reading (ledger saved
07:34:02Z), and the 48 watch readings dated 12-07 CST (none missing). Settlement: **0 started-and-unsettled at the
latest reading** (late 0); 12-07 is fully graded. One 12-07 Polymarket NCAAF pregame order is on a later game and is
not graded yet (expected).

**Performance.**
- **12-07: 4 graded bets / 2 games, ROI +54.32% [+34.7, +74.0]**; won 4 of 4 against a 65.4% breakeven. Two
  clusters, so the range means nothing. Kalshi in-play NBA h2h 2 (2 won), Polymarket pregame NBA props 2 (2 won).
- **7 d: 65 bets / 45 games, -2.05% [-25.5, +21.4]**; inside noise (won 53.8% vs 61.4% breakeven).
- **30 d: 1,167 bets / 572 games, +0.15% [-5.84, +6.13]**: inside noise, 7th day. **First day with a positive r30 in
  the book's 124-day history.** r30: 12-02 -2.80, 12-03 -2.71, 12-04 -1.57, 12-05 -1.77, 12-06 -1.93, **12-07 +0.15**.
  All-time: 2,568 bets / 1,404 games, -9.85% [-16.4, -3.27].
- **Fee-net CLV:** 30 d -0.56 pp; 7 d -0.15 pp (gross +0.77, 16 bets / 10 games). 12-07 -0.66 pp on 2 measurable bets.
- **Fees: 2.49% of stake on 12-07, 3.36% over 30 d.** Before fees the 30 d book is +3.51%.
- **Gate: 14 of 800 games, clock BC-085** (from 20:51Z 12-05 = 2:51 PM CST). Not pending. The 12-08 betting-change
  window (2-7 AM CST) is open as this is written; a load in it restarts the clock.

**30-day slices beyond noise (95% range excludes 0):**
- stake Q1 (8.4% of $) **-11.75% [-21.4, -2.06]** (291 bets / 235 games); Q2 (12.7% of $) **-16.27% [-27.0, -5.59]**
  (291 / 209). 9th day for both.
- WNCAAB +18.41% on 10 bets / 9 games: narrow only because of 9 clusters; not a signal.
- Inside noise: Q3 -0.52%, Q4 (62.8% of $) +5.24% [-3.1, +13.6]; EV 2-5 -3.45% [-10.4, +3.49] (824 / 430; predicted
  +4.14%); EV 5-10 +4.59% [-6.5, +15.7] (predicted +5.12%); totals +4.82%; Receptions -13.93% [-34.3, +6.5] (62 / 34);
  NHL GOALS props -22.55% [-47.3, +2.2] (30 / 24); Kalshi +0.67%, Polymarket -2.53%; NBA +3.68%.

**Operations (48 readings).**
- Anomalies: none of any kind. Endpoint reads over 2 s: 0 (slowest 1.72 s). Quietest day of the week.
- Plan cadence: 45 plan commits in the evening window, max gap 8.2 min; plan age never > 9.5 min in 48 readings.
- Orders 12-07: 5, all filled, 0 rejected. Pregame 3 (Polymarket: NBA props 2, NCAAF h2h 1; all `model_edge`, 0
  maker-pilot); in-play 2 (Kalshi NBA h2h).

**Studies and window reads (this run).**
- **CHANGE N, Polymarket stale cancel SHADOW, 12-07:** 0 would-cancel, `cancel_stale=0 cancel_sent=0`, covered;
  untouched >= 15 min 0 of 3. Line in its Log. The 12-08 decision summary (in its findings file since 12-07) is
  extended through 12-07: 14 CST days, 135 orders with state lines, 0 untouched >= 15 min, 0 would-cancel; S1 PASS,
  S2/S3 n/a. The `on` load needs the user's final yes.
- **CHANGE P, live EV floor OFF, 12-07:** kit `C:\tmp\w1124_floor\kit_after_up_floor.sh` still missing, floor-on count
  NOT taken (6th day). Ledger: pregame plan 3, maker-pilot 0, in-play 2 (the saved live_all.json now carries
  `sizing_basis`, so the split is direct). Line in its Log. This is the last daily line (reads run until 12-08).
- S5 (NO-GO 11-27), S6 (NO-GO), S8 (PASS, finished) and F27 (+7 d done 12-01) need nothing.

### What the data teaches (12-07)
- **r30 crossed zero (+0.15% on 572 games, [-5.84, +6.13]) on a 4-bet day.** The move from -1.93% is mostly the window
  dropping 36 older games (608 → 572), not 12-07's 4 winning bets on 2 games. It is the first positive r30 in 124 days, but it is
  inside noise and has been inside noise for 7 days; the honest read is "no longer measurably losing", not "winning".
- **Before fees the 30 d book is +3.51%; fees take 3.36 pp.** Fee-net CLV improved -0.69 → -0.56 pp (gross about
  +1 pp). The 11-20 fee point holds in its stronger form: fees are now the whole difference between a winning and a
  flat book.
- **The stake-quartile split sharpened for the 9th day:** Q1 -11.75% and Q2 -16.27% (beyond noise, 21% of dollars)
  vs Q4 +5.24% (63% of dollars). The 11-20 "largest quartile loses" signal has fully reversed; the small stakes
  are where the 30 d book loses, in-sample.
- **EV 2-5 still misses its prediction by 7.6 pp** (-3.45% realised vs +4.14% claimed, 824 bets / 430 games, 70% of
  bets); EV 5-10 lands on it (+4.59% vs +5.12%). Low claimed edge is where the fair price is wrong, and the small
  stakes are mostly low claimed edge: the same finding seen twice, not two findings.
- **Persistent-list check (11-20 signals):** totals now +4.82% (gone), price 0.30-0.45 +1.31% on 27 games (gone),
  Kalshi +0.67% (gone), large-stake quartile +5.24% (reversed). EV 2-5 and fees still hold.
- **Volume stays thin:** 4-19 bets a day this week (65 in 7 d), so the gate sits at 14 of 800 games.

**One optimization lead (unchanged; the 12-04 registration stands, nothing new is registered today).**
- *Hypothesis:* on pregame `model_edge` bets the claimed EV is overstated where the EV-only Kelly fraction is low (near-
  even prices); the bottom half by `stake_fraction_ev_only` realises lower net ROI than the top half at equal or higher
  claimed EV.
- *Data/rule:* as registered in the 12-04 section (hold-out 12-05..12-31, median split, game-clustered 2,000 resamples,
  seed 1204; INSUFFICIENT < 120 bottom-half games; GO iff difference upper 95% < 0 AND bottom mean `ev_pct` >= top).
  Accrued: 22 graded pregame `model_edge` bets / 11 games with `selected_date` >= 12-05 (all carry
  `stake_fraction_ev_only`; filter: submitted before commence. The 12-06 count of 23 / 12 used a looser filter). At
  about 3 games a day the read on 12-31 will return INSUFFICIENT unless volume returns.
