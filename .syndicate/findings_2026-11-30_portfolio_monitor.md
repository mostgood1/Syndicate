# Portfolio monitor findings, 2026-11-30 (lane `portfolio-monitor`)

Public repo: counts and percentages only. No dollars, balances, order ids or row-level live trades.

## DAILY SUMMARY — Mon 11-30 (Central), written Tue 12-01 2:05 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-01 watch reading (ledger saved
07:34:02Z), and the 44 watch readings dated 11-30 CST (4 half-hour slots missing; one more, 6:50 AM, measured nothing
because the admin token read failed). Settlement: **1 started-and-unsettled at the latest reading, not late** (lag
8.0 h); 11-30 shows 8 fills and 6 graded bets, so up to 2 of the day's fills may still grade. Summarised anyway.

**Performance.**
- **11-30: 6 graded bets / 6 games, ROI +2.36% [-71.2, +75.9]**; won 66.7% against a 64.7% breakeven. Too few games to
  read.
- **7 d: 108 bets / 70 games, +4.53% [-15.4, +24.5]**; inside noise.
- **30 d: 1,526 bets / 710 games, -5.58% [-11.15, -0.00]**, upper bound at zero (beyond noise only by rounding).
  r30: 11-26 -8.09, 11-27 -9.49, 11-28 -7.74, 11-29 -6.91, **11-30 -5.58**. All-time: 2,501 bets / 1,358 games,
  -10.02% [-16.7, -3.32].
- **Fee-net CLV:** 30 d -0.63 pp (626 bets / 431 games; gross +1.12, beat close 61.0%, se 0.22; wins minus close
  -3.21 pp); 7 d -1.70 pp (27 / 20; gross -0.30, beat close 55.6%, se 0.79; wins minus close +19.81 pp); 11-30: no bet
  with a close.
- **Fees: 2.70% of stake on 11-30, 3.71% over 30 d** (30 d before fees about -1.9%, so fees are ~2/3 of the 30 d loss).
- **Gate: 6 of 800 games, clock BC-081 from 16:33:38Z 11-30 (10:33 AM CST)**, the claimed ff + drained full down/up
  that loaded the college end-game freshness gate (risk reduction, outside the window). Clock pending a load on 17
  readings before it; unclassified loads 0 all day.

**30-day slices beyond noise (95% range excludes 0):**
- EV band 2-5 -9.50% [-16.6, -2.42] (1,029 bets / 548 games; predicted +4.12%).
- price 0.30-0.45 -15.78% [-30.6, -0.97] (146 / 101).
- path model_edge -6.89% [-13.2, -0.56] (1,240 / 627).
- stake Q1 (7.5% of $) -11.23% [-20.4, -2.05] (381 / 302); Q2 (10.9% of $) -9.50% [-18.8, -0.20] (381 / 252).
- **Back inside noise today:** totals -12.91% [-26.3, +0.53] (313 / 243), the first day inside noise after 10+ days
  beyond it; Kalshi -5.06% [-11.1, +0.97] (1,036 / 593). Q4 (64.4% of $) -5.03% [-13.0, +2.93], inside for the 2nd day.

**Operations (44 readings).**
- **Overnight 12:34-9:04 AM CST: WORKER STATE stale on 11 readings (max 6,219 s) with BALANCES stale and BANNER not
  ok on the same 11; PLAN stale > 45 min on 6 (max 88.5).** Same hours as the 11-30 WSL DNS outage (resolver
  10.255.255.254 dead about 10 h, per the session memory note; attribution by timing, not re-measured here); cleared before the 10:32 AM CST down/up and absent all evening.
  Only the 11-26 network-outage day shows the same pattern in the last two weeks.
- Other anomaly kinds: GATE clock pending 17; TOKEN read failed 1 (6:50 AM); ENDPOINT slow 13 flags.
- Endpoint reads over 2 s: 20; over 3 s: 14 (all but one inside 1:04-9:34 AM, the outage hours: limits 23.7 s at 1:04,
  live_all 19.4 s at 3:34, live_today 4.9-7.9 s on 5 readings, rail 6.0 s and 3.7 s). After 10:34 AM: 1 read over 2 s
  (live_all 2.3 s, 8:34 PM), 0 over 3 s.
- Plan cadence: 147 Kalshi and 146 Polymarket live-plan writes in the CST day; plan age > 20 min on 11 of 44 (max 88.5,
  all in the outage hours).
- Orders 11-30: 11, of which 8 filled and 3 did not (Kalshi in-play 8, Polymarket pregame plan 2, Kalshi maker-pilot 1).

**Studies and window reads (this run).**
- **CHANGE N, Polymarket stale cancel SHADOW, 11-30 tally:** 0 would-cancel, 0 untouched >= 15 min of 2 orders,
  `cancel_stale=0 cancel_sent=0`, covered. Line in its Log.
- **CHANGE P, live EV floor OFF, 11-30:** `live_ev_floor_on_lines=0`. Pregame plan 2 (Polymarket 2), maker-pilot 1
  (Kalshi), in-play 8 (Kalshi). Line in its Log.
- Not yet due at this run (2:00 AM CST): F27 +7 d (after 12-01 5:00 AM CST) and the CHANGE P 7-day summary (after
  12-01 12:00 PM CST); both fall to the next run. PM-stale 12-08 summary after 12-07 5:00 AM CST. S5, S6, S8 finished.
- The 11-29 lead (post-BC-071 CLV) stays INSUFFICIENT: the 7 d set with a close is 20 games, far below its 60.

### What the data teaches (11-30)
- **The 30 d improvement is the window rolling, not new edge.** r30 -9.49 → -5.58% over three days while the 30 d set
  shrank from 734 to 710 games; the 7 d book is +4.53% on 70 games (half the 143 of 11-27), and volume fell again on
  11-30 (6 games: outage hours plus a down/up).
- **7 d fee-net CLV is negative for the 8th straight reading** (-1.70 pp on 20 games, gross -0.30, beat close 55.6%);
  wins minus close +19.8 pp, so the positive 7 d ROI is luck against the close, not price.
- **Totals and Kalshi left noise today** (totals -12.9% upper +0.53 on 243 games; Kalshi -5.1% upper +0.97 on 593).
  Both point estimates still negative; neither is persistent-clean any more, so they leave the persistent list until
  they return.
- **Still persistent:** EV 2-5 (-9.5% realised vs +4.1% predicted on 548 games, a 13.6 pp overstatement, was ~14 on
  11-29), price 0.30-0.45 (-15.8% on 101), model_edge path (-6.9% on 627), fees 3.71% of stake (~2/3 of the 30 d loss).
- **Sizing: the loss now sits in the SMALL stakes.** Q1 -11.2% and Q2 -9.5% are beyond noise; Q3 -2.7% and Q4 -5.0%
  (64% of dollars) are inside. The 11-20 "largest quartile" signal has reversed.
- **The EV overstatement is not uniform across claimed EV:** band 5-10 realises +6.10% [-6.4, +18.6] against +5.11%
  predicted on 166 games, while band 2-5 misses by 13.6 pp on 548. The 11-26 uniform-shrink KILL fits this.

**One optimization lead (pre-registrable, offline, changes nothing live).**
- *Hypothesis:* the fair-price overstatement is concentrated in thin claimed edges: on live model_edge bets, realised
  ROI in claimed-EV band 2-5 is below band 5-10 by more than the bands' predicted EV difference, out of sample.
- *Data:* graded live `sizing_basis=model_edge` bets in the newest `live_all.json`, banded by `ev_pct` at submit.
  Development window: selected 10-28..11-17 (state the gap seen there). Hold-out: selected 11-18..11-30, frozen now.
  Per band: event-clustered ROI with 95% range, and the 2-5 minus 5-10 realised difference with a game-clustered
  bootstrap 95% range (2,000 resamples, seed 1130).
- *Decision rule:* GO (name a challenger for a later betting-change window: an EV-band-specific calibration of claimed
  EV, or a sizing rule that sizes band 2-5 from a recalibrated fair price, tested per line) iff on the HOLD-OUT the
  difference's upper 95% < 0 AND band 2-5's upper 95% < 0 AND band 5-10 has >= 60 games. If band 5-10 has < 60 games,
  INSUFFICIENT (re-check weekly). Otherwise KILL. One run; bands, windows and seed frozen as written.
