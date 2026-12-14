# Portfolio monitor findings — 2026-12-09 (Central)

## DAILY SUMMARY — Wed 12-09 (Central), written Thu 12-10 2:10 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-10 watch reading (07:34:02Z), its
saved `live_all.json`, and the 38 watch readings dated 12-09 CST (10 missing: see Operations). Settlement: **0
started-and-unsettled at the latest reading** (late 0); 12-09 is fully graded.

**Performance.**
- **12-09: 2 graded bets / 2 games, ROI -99.56% [-100.2, -99.0]**; won 0 of 2 against a 64.2% breakeven. Both were
  Polymarket pregame NHL props (GOALS 1, POINTS 1). Two clusters: the range means nothing.
- **7 d: 67 bets / 35 games, -5.45% [-27.2, +16.3]**; inside noise (won 55.2% vs 62.9% breakeven).
- **30 d: 1,033 bets / 514 games, -0.25% [-6.54, +6.03]**: inside noise, 9th day. r30: 12-04 -1.57, 12-05 -1.77,
  12-06 -1.93, 12-07 +0.15, 12-08 -0.09, **12-09 -0.25**. All-time: 2,591 bets / 1,411 games, -9.80% [-16.4, -3.25].
- **Fee-net CLV:** 30 d -0.53 pp (452 bets / 299 games, gross +1.17, beat close 61.5%); 7 d +0.29 pp (28 / 11, gross
  +1.04). 12-09: no measurable bets.
- **Fees: 2.16% of stake on 12-09, 3.25% over 30 d.** Before fees the 30 d book is +2.99%.
- **Gate: 21 of 800 games, clock BC-085** (from 20:51Z 12-05 = 2:51 PM CST). Not pending, 0 unclassified.

**30-day slices beyond noise (95% range excludes 0):**
- stake Q2 (12.9% of $) **-20.68% [-32.0, -9.33]** (258 bets / 187 games), 11th day, deepest yet. Q1 (8.1% of $)
  -6.17% [-16.8, +4.5] inside noise (2nd day); Q3 -1.54%; Q4 (62.7% of $) +5.06% [-3.7, +13.8].
- **NHL GOALS props -25.83% [-51.5, -0.16]** (29 bets / 23 games; won 62.1% vs 70.8% breakeven): **new** today; it was
  tracked inside noise at -22.55% (12-07) and -21.60% (12-08). The upper bound sits at -0.16, so one win moves it back.
- WNCAAB +22.34% [+13.6, +31.1] on 11 bets / 9 games: narrow only because of 9 clusters; not a signal.
- Not beyond noise but tracked: EV 2-5 -3.81% [-11.3, +3.7] vs predicted +4.14% (743 / 381, 72% of bets); EV 5-10
  +3.68% vs +5.12% (182 / 132); Receptions -16.23% (51 / 28); totals -5.43%, totals_alt -7.62%; NFL -10.92%
  [-30.0, +8.2] (123 / 43); Kalshi +0.86%, Polymarket -5.45%; NBA +2.99%, NHL +4.19%.

**Operations (38 of 48 readings).**
- **Two host restarts.** Windows Update rebooted the host at 2:35 AM CST (System 1074); no watch reading ran from
  2:04 AM to 7:34 AM CST (the task did not fire, 10 slots), and the fleet stayed down about 5 h (deploys.md 08:29Z-
  13:29Z entry). Keyvalue was restored with a drained full down/up at 8:44 AM CST (deploys.md 14:44Z). A second
  user/system-initiated restart at 1:03 PM CST (1074); the 1:14 PM reading was clean.
- Anomalies: 18 lines in 4 readings, all before 2:05 AM CST: 16 ENDPOINT unreachable lines (8 endpoints x the 1:07 and
  1:34 AM readings: the tail of the 12-08/09 memory outage), 1 ENDPOINT live_today slow 3.27 s (12:11 AM), 1 PLAN
  stale 76.5 min (2:04 AM). None after the reboot recovery. Live reads over 2 s: 3; over 3 s: 1.
- Plan at the last reading: present, age 1.6 min; 66 Suggested rows in, 50 sized, 24 positions; ceiling 46.4%.
- Orders 12-09: 2, both filled, 0 rejected; both pregame Polymarket NHL props; 0 in-play. Lowest order day since 11-26.

**Studies and window reads (this run).** None due. CHANGE N and CHANGE P daily tallies ended with the 12-07 lines;
S5 (NO-GO 11-27), S6 (NO-GO), S8 (PASS, finished) and F27 (+7 d done 12-01) need nothing.

### What the data teaches (12-09)
- **r30 is flat for the 9th day: -0.25% on 514 games [-6.54, +6.03]**, between -1.93 and +0.15 for 6 days. Before
  fees +2.99%; fees 3.25 pp remain the whole gap between flat and winning.
- **Q2 deepened again: -18.24 -> -20.68% on 187 games** (13% of dollars, 11th day beyond noise), while Q1 stays inside
  noise (-6.17%) and Q4 (63% of dollars) holds at +5.06%. The 30 d loss sits in one middle-small stake band.
- **NHL GOALS props crossed into beyond-noise (-25.83% on 23 games, upper -0.16)** after two days at about -22%:
  won 62.1% against a 70.8% breakeven, i.e. the fair price on high-probability goal props is about 9 pp too
  generous. 23 clusters and an upper bound at -0.16: watch, not act; it is one line family, not a market to pause.
- **EV 2-5 still misses by 7.95 pp** (-3.81% realised vs +4.14% claimed, 381 games); EV 5-10 lands within 1.4 pp.
  Unchanged for 6 runs.
- **Fee-net CLV: 7 d positive for the 2nd day (+0.29 pp, 11 games), 30 d -0.53 pp** (299 games, gross +1.17).
- **Persistent-list check (11-20 signals):** totals -5.43% (inside noise), price 0.30-0.45 on 8 games (gone), Kalshi
  +0.86% (gone), large-stake quartile +5.06% (reversed). EV 2-5 and fees still hold.

**One optimization lead (unchanged; the 12-04 registration stands, nothing new is registered today).**
- *Hypothesis:* on pregame `model_edge` bets the claimed EV is overstated where the EV-only Kelly fraction is low;
  the bottom half by `stake_fraction_ev_only` realises lower net ROI than the top half at equal or higher claimed EV.
- *Data/rule:* as registered in the 12-04 section (hold-out 12-05..12-31, median split, game-clustered 2,000
  resamples, seed 1204; INSUFFICIENT < 120 bottom-half games; GO iff difference upper 95% < 0 AND bottom mean
  `ev_pct` >= top). Accrued: 45 graded pregame bets / 18 games (was 42 / 16). At ~2-5 games a day the 12-31 read
  will return INSUFFICIENT unless volume returns.
