# Portfolio monitor findings, 2026-12-01 (lane `portfolio-monitor`)

Public repo: counts and percentages only. No dollars, balances, order ids or row-level live trades.

## DAILY SUMMARY — Tue 12-01 (Central), written Wed 12-02 2:05 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-02 watch reading (ledger saved
07:34:02Z), and the 48 watch readings dated 12-01 CST (none missing). Settlement: **0 started-and-unsettled at the
latest reading** (lag 8.0 h); 12-01 is fully graded.

**Performance.**
- **12-01: 8 graded bets / 7 games, ROI -11.76% [-69.1, +45.5]**; won 62.5% against a 66.0% breakeven. Too few games
  to read.
- **7 d: 100 bets / 69 games, +6.09% [-12.5, +24.7]**; inside noise (excess wins +2.6, z +0.53).
- **30 d: 1,475 bets / 688 games, -4.62% [-10.26, +1.01]**: inside noise, the first day since 11-23.
  r30: 11-27 -9.49, 11-28 -7.74, 11-29 -6.91, 11-30 -5.51, **12-01 -4.62**. All-time: 2,510 bets / 1,366 games,
  -10.00% [-16.7, -3.33].
- **Fee-net CLV:** 30 d -0.66 pp (607 bets / 415 games; gross +1.08, beat close 60.6%, se 0.22; wins minus close
  -2.96 pp); 7 d -1.33 pp (20 / 15; gross -0.10, beat close 55.0%, se 0.98; wins minus close +11.8 pp).
- **Fees: 2.42% of stake on 12-01, 3.67% over 30 d** (30 d before fees -0.95%, so fees are ~80% of the 30 d loss).
- **Gate: 14 of 800 games, clock BC-081 from 16:33:38Z 11-30 (10:33 AM CST)**; not pending, unclassified loads 0.

**30-day slices beyond noise (95% range excludes 0):**
- EV band 2-5 -6.90% [-13.5, -0.27] (1,006 bets / 530 games; predicted +4.12%).
- stake Q1 (8.0% of $) -11.15% [-20.4, -1.89] (368 / 295); Q2 (11.7% of $) -11.86% [-21.4, -2.35] (368 / 248).
- **Back inside noise today:** price 0.30-0.45 -12.29% [-27.9, +3.33] (129 / 89); path model_edge -5.37%
  [-11.4, +0.67] (1,214 / 607). Still inside: totals -11.37% [-25.5, +2.79] (3rd day), Kalshi -4.44% [-10.6, +1.69],
  Q3 +2.36%, Q4 (63.7% of $) -4.31% [-12.4, +3.78].

**Operations (48 readings).**
- Anomalies: SETTLEMENT late 20 readings (one WNCAAB bet unsettled > 8 h, 2:04-11:34 AM CST, graded by the evening);
  ENDPOINT slow 2 flags (live_today 3.45 s at 12:34 AM, limits 3.09 s at 4:34 AM). No WORKER/BALANCES/BANNER/GATE flags.
- Endpoint reads over 2 s: 8; over 3 s: 3 (the two above plus live_all 3.55 s at 3:34 AM, inside its 5 s budget). All
  but one before 9:34 AM CST.
- Plan cadence: 147 Kalshi and 147 Polymarket live-plan writes in the CST day; plan age > 20 min on 0 of 48 (max 10.0).
- Orders 12-01: 10, of which 9 filled and 1 did not (Kalshi in-play 7 incl. the 1 rejected, Polymarket pregame plan 2,
  Kalshi maker-pilot 1).

**Studies and window reads (this run).**
- **CHANGE N, Polymarket stale cancel SHADOW, 12-01 tally:** 0 would-cancel, 0 untouched >= 15 min of 3 orders,
  `cancel_stale=0 cancel_sent=0`, covered. Line in its Log.
- **CHANGE P, live EV floor OFF, 12-01:** `live_ev_floor_on_lines=0`. Pregame plan 2 (Polymarket 2), maker-pilot 1
  (Kalshi), in-play 7 (Kalshi). Line in its Log. The 7-day summary was already written 12-01 6:10 AM CST by the owner
  session, and the user decided 12-01 ~9:58 AM CST to keep the floor off; not repeated here.
- **F27 +7 d:** already read 12-01 6:08 AM CST by the owner session (P1 PASS 24,462 rows `differ=0`; replay PASS);
  not repeated.
- Due next: the PM-stale 12-08 summary after 12-07 5:00 AM CST (daily N/P tallies until 12-08). S5, S6, S8 finished.

### What the data teaches (12-01)
- **The 30 d book is inside noise, but on fees, not price.** r30 -9.49 → -4.62% over four days as the 30 d set
  shrank from 734 to 688 games; before fees it is -0.95%, so the 3.67% fee load is ~80% of the loss. Fee-net 30 d CLV
  stays -0.66 pp on 415 games (gross +1.08): the book buys slightly better than the close and the fee eats it.
- **7 d fee-net CLV is negative for the 9th straight reading** (-1.33 pp on 15 games, gross -0.10); wins minus close
  +11.8 pp, so the +6.1% 7 d ROI on 69 games is still luck against the close.
- **Volume stays low since the floor came off:** 7 and 6 graded games on 11-30 and 12-01, 69 in the 7 d (vs 143 on
  11-27). Every daily read is now ~7 games, so only the 30 d slices can move a conclusion.
- **Persistent: EV 2-5 overstatement is narrowing** (-6.9% realised vs +4.1% predicted on 530 games, 11.0 pp; was
  13.6 on 11-30, ~14 on 11-29). The 11-30 band hold-out lead stands as registered.
- **Persistent 3rd day: the loss sits in the SMALL stakes.** Q1 -11.2% (295 games) and Q2 -11.9% (248) beyond noise;
  Q3 +2.4% and Q4 -4.3% (64% of dollars) inside. Price 0.30-0.45, model_edge, totals and Kalshi are all inside noise
  now; their point estimates stay negative.

**One optimization lead (pre-registrable, offline, changes nothing live).**
- *Hypothesis:* the small-stake loss is not just a composition effect (small stakes carrying more thin-EV or in-play
  bets): within the same claimed-EV band and path, bottom-half stakes realise a lower ROI than top-half stakes.
- *Data:* graded live bets in the newest `live_all.json`. Stake halves split at the 30 d median stake as of this
  reading (frozen: compute it once from selected 11-02..12-01 and write it into the study file before any hold-out
  look). Strata: claimed-EV band (2-5, 5-10) × path (`model_edge` pregame, in-play). Hold-out: bets selected
  12-02..12-21. Estimator: stratum-weighted (weights = hold-out games per stratum) bottom-minus-top ROI difference,
  game-clustered bootstrap 95% range, 2,000 resamples, seed 1201.
- *Decision rule:* INSUFFICIENT if the hold-out bottom half has < 150 games (re-check weekly, final read 12-21). GO
  (name a per-line sizing challenger, e.g. a minimum-confidence rule for rows that size below the median, for a later
  betting-change window) iff the difference's upper 95% < 0. Otherwise KILL: the quartile gap is composition, and the
  fix belongs to the EV-band calibration lead, not sizing. One run; split, strata, window and seed frozen as written.
