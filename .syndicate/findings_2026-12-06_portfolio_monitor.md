# Portfolio monitor findings, 2026-12-06 (lane `portfolio-monitor`)

## DAILY SUMMARY — Sun 12-06 (Central), written Mon 12-07 2:00 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-07 watch reading (ledger saved
07:34:01Z), and the 48 watch readings dated 12-06 CST (none missing). Settlement: **0 started-and-unsettled at the
latest reading** (late_settlements 0); 12-06 is fully graded (2 Kalshi NFL rejected orders carry no outcome, as expected).

**Performance.**
- **12-06: 19 graded bets / 9 games, ROI +1.09% [-42.3, +44.4]**; won 63.2% against a 63.0% breakeven. Polymarket
  pregame 12 (8 won; NBA props 7 of 8 won, alt spreads 1 of 3), Kalshi pregame 5 (3 won), Kalshi in-play 2 (1 won).
- **7 d: 69 bets / 50 games, -4.30% [-26.7, +18.0]**; inside noise (won 50.7% vs 61.3% breakeven).
- **30 d: 1,246 bets / 608 games, -1.93% [-8.05, +4.19]**: inside noise, 6th day. r30: 12-01 -4.68, 12-02 -2.80,
  12-03 -2.71, 12-04 -1.57, 12-05 -1.77, **12-06 -1.93**. All-time: 2,564 bets / 1,402 games, -9.92% [-16.5, -3.34].
- **Fee-net CLV:** 30 d -0.69 pp (gross +1.06); 7 d -0.08 pp. 12-06 +1.14 pp on 5 measurable bets.
- **Fees: 3.37% of stake on 12-06, 3.41% over 30 d.** The 30 d loss (-1.93%) is still smaller than the fee load.
- **Gate: 12 of 800 games, clock BC-085** (from 20:51Z 12-05 = 2:51 PM CST). Not pending.

**30-day slices beyond noise (95% range excludes 0):**
- stake Q1 (8.5% of $) **-14.36% [-24.0, -4.73]** (311 bets / 247 games); Q2 (12.5% of $) **-15.88% [-26.0, -5.78]**
  (311 / 223). 8th day for both.
- WNCAAB +18.41% on 10 bets / 9 games: narrow only because of 9 clusters; not a signal.
- Inside noise: Q3 -0.31%, Q4 (63.0% of $) +2.10%; EV 2-5 -4.12% [-10.8, +2.59] (871 / 453; predicted +4.15%);
  EV 5-10 +5.01% [-6.0, +16.0] (predicted +5.12%); totals -7.26%; Receptions -15.25% [-34.1, +3.6] (70 / 37);
  NCAAF -12.07% [-27.8, +3.7]; Kalshi -1.50%, Polymarket -4.25%; NHL +5.19%.

**Operations (48 readings).**
- Anomalies: ENDPOINT slow 2 (live_today 3.03 s at 9:04 AM CST, 4.20 s at 3:34 PM CST). No PLAN, GATE, SETTLEMENT,
  WORKER, BALANCES, BANNER or TOKEN flags.
- Endpoint reads over 2 s: 3 (the two above + live_all 2.11 s at 12:04 PM); over 3 s: 2.
- Plan cadence: 52 plan commits in the evening window, max gap 16.5 min; plan age never > 20 min in 48 readings.
- Orders 12-06: 21; 19 filled, 2 rejected (Kalshi NFL props). Pregame 19 (Polymarket 12: NBA 11, NFL 1; Kalshi 7:
  NBA 3, NFL 4 of which 2 rejected); in-play 2 (Kalshi NBA 1, NFL 1). Busiest order day since 11-28.

**Studies and window reads (this run).**
- **CHANGE N, Polymarket stale cancel SHADOW, 12-06:** 0 would-cancel, `cancel_stale=0 cancel_sent=0`, covered;
  untouched >= 15 min 0 of 13. Line in its Log. 12-08 decision summary below in the report (written early: the
  next run lands inside the window).
- **CHANGE P, live EV floor OFF, 12-06:** kit `C:\tmp\w1124_floor\kit_after_up_floor.sh` still missing, floor-on count
  NOT taken. Ledger: pregame 19 (Kalshi 7, Polymarket 12; plan vs maker-pilot not split: the saved live_all.json
  carries no execution_style/sizing_basis; Kalshi NFL props 4 are the maker-pilot candidates), in-play 2. Under the
  20 a day mention threshold. Line in its Log.
- S5 (NO-GO 11-27), S6 (NO-GO), S8 (PASS, finished) and F27 (+7 d done 12-01) need nothing.

### What the data teaches (12-06)
- **The 30 d book holds near zero for the 6th day** (-1.93% on 608 games, range [-8.05, +4.19]); r30 has moved
  -1.57 → -1.93% over 3 days as the window lost 42 games. Fee-net CLV is flat at -0.69/-0.73 pp for 5 days
  (gross +1.06 pp): the book still prices about 1 pp better than close before fees and gives it back in fees.
- **Q1/Q2 persist for the 8th day and Q2 deepened:** Q1 -16.54 → -14.36%, Q2 -12.88 → -15.88%; Q3 -0.31%,
  Q4 +2.10%. Still in-sample; the 12-03 hold-out (12-04..12-24) has 34 graded bets / 20 games so far.
- **EV 5-10 realises its prediction (+5.01% vs +5.12%, 201 bets / 150 games); EV 2-5 does not (-4.12% vs +4.15%,
  871 / 453).** That 8 pp gap on the 2-5 band is the largest calibration miss still on the page, and it is 70% of bets.
- **12-06 was the first double-digit volume day in a week (19 bets / 9 games)** and broke even (+1.09%), with 7 of 8
  Polymarket NBA player props winning. One day, 9 clusters: not evidence for props, just volume returning on a
  football+NBA Sunday.
- **Persistent-list check (11-20 signals):** totals (-7.26%), price 0.30-0.45 (-7.12% on 46 games), EV 2-5, Kalshi
  and the large-stake quartile all stay inside noise; only the fee point (fees 3.41% > 30 d loss 1.93%) holds.

**One optimization lead (unchanged; the 12-04 registration stands, nothing new is registered today).**
- *Hypothesis:* on pregame `model_edge` bets the claimed EV is overstated where the EV-only Kelly fraction is low (near-
  even prices); the bottom half by `stake_fraction_ev_only` realises lower net ROI than the top half at equal or higher
  claimed EV.
- *Data/rule:* as registered in the 12-04 section (hold-out 12-05..12-31, median split, game-clustered 2,000 resamples,
  seed 1204; INSUFFICIENT < 120 bottom-half games; GO iff difference upper 95% < 0 AND bottom mean `ev_pct` >= top).
  Accrued so far: 23 graded pregame bets / 12 games (all carry `stake_fraction_ev_only`); at this pace the 120
  bottom-half games are not reachable by 12-31, so the read will most likely return INSUFFICIENT.
