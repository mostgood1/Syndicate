# Portfolio monitor findings, 2026-12-02 (lane `portfolio-monitor`)

Public repo: counts and percentages only. No dollars, balances, order ids or row-level live trades.

## DAILY SUMMARY — Wed 12-02 (Central), written Thu 12-03 2:00 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-03 watch reading (ledger saved
07:34:01Z), and the 48 watch readings dated 12-02 CST (none missing). Settlement: **0 started-and-unsettled at the
latest reading** (lag 8.0 h; the 11:34 PM CST reading had 2, since graded); 12-02 is fully graded.

**Performance.**
- **12-02: 10 graded bets / 8 games, ROI +24.98% [-34.3, +84.2]**; won 60.0% against a 59.8% breakeven (excess wins
  0.0). Too few games to read.
- **7 d: 89 bets / 67 games, +4.03% [-15.4, +23.4]**; inside noise (won 61.8% vs 60.4% breakeven, excess wins +1.2).
- **30 d: 1,407 bets / 670 games, -2.71% [-8.37, +2.94]**: inside noise, 2nd day. r30: 11-27 -9.49, 11-28 -7.74,
  11-29 -6.91, 11-30 -5.51, 12-01 -4.62, **12-02 -2.71**. All-time: 2,520 bets / 1,374 games, -9.86% [-16.5, -3.20].
- **Fee-net CLV:** 30 d -0.71 pp (589 bets / 405 games; gross +1.05, beat close 59.9%, se 0.23; wins minus close
  -2.71 pp); 7 d -1.35 pp (18 / 13; gross -0.16, beat close 50.0%, se 1.06; wins minus close +8.7 pp).
- **Fees: 2.25% of stake on 12-02, 2.51% over 7 d, 3.57% over 30 d.** 30 d before fees is **+0.86%**: the fee load
  is now larger than the whole 30 d loss.
- **Gate: 22 of 800 games, clock BC-081 from 16:33:38Z 11-30 (10:33 AM CST)**; since then 25 bets, +7.66% (lower
  -26.4); not pending, unclassified loads 0.

**30-day slices beyond noise (95% range excludes 0):**
- stake Q1 (8.5% of $) -12.45% [-21.9, -3.02] (351 bets / 281 games); Q2 (12.4% of $) -11.58% [-21.3, -1.90]
  (351 / 248). 4th day for both.
- **Back inside noise today:** EV band 2-5 -4.32% [-10.6, +1.99] (974 / 512; predicted +4.13%). Still inside:
  totals -10.81% [-25.9, +4.31], price 0.30-0.45 -14.47% [-32.5, +3.57], model_edge -2.54%, Kalshi -2.89%,
  Q3 +1.10%, Q4 (62.7% of $) -0.65% [-8.7, +7.4]. NHL +7.84% [-4.3, +20.0] is the best sport, inside noise.

**Operations (48 readings).**
- Anomalies: ENDPOINT slow 9 flags (live_today 5: 3.20 s 2:04 AM, 9.62 s 2:34 AM, 4.56 s 9:34 AM, 4.83 s 10:13 AM,
  7.08 s 11:42 AM; plan 9.14 s 2:34 AM; live_all 5.62 s 4:04 AM; limits 3.48 s 9:04 AM; page 9.94 s 9:34 AM);
  WEB gunicorn WORKER TIMEOUT 2 readings (10:13 and 10:34 AM CST, 2 kills each window). No SETTLEMENT, BALANCES,
  BANNER or GATE flags.
- Endpoint reads over 2 s: 11; over 3 s: 10, all between 2:04 AM and 11:42 AM CST.
- Plan cadence: 62 Kalshi and 62 Polymarket live-plan writes in the CST day (147 each on 12-01); plan age > 20 min on
  0 of 48 (max 17.7). Fewer writes, not stale plans; noted, not investigated.
- Orders 12-02: 15, of which 12 filled and 3 rejected (all 3 Kalshi in-play IOC unfilled). Kalshi in-play 7 (NBA h2h),
  pregame 8 (Kalshi 7, Polymarket 1).

**Studies and window reads (this run).**
- **CHANGE N, Polymarket stale cancel SHADOW, 12-02 tally:** 0 would-cancel, 0 untouched >= 15 min of 4 orders,
  `cancel_stale=0 cancel_sent=0`, covered. Line in its Log.
- **CHANGE P, live EV floor OFF, 12-02:** `live_ev_floor_on_lines=0`. Pregame 8 (Kalshi 7, Polymarket 1), in-play 7
  (Kalshi 7, 3 rejected). The saved `live_all.json` carries no `execution_style`/`sizing_basis`, so the plan vs
  maker-pilot split of the 8 pregame orders is not stated. Line in its Log.
- Due next: daily N/P tallies until 12-08; the PM-stale 12-08 summary on the first run after 12-07 5:00 AM CST.
  S5, S6, S8 and F27 finished.

### What the data teaches (12-02)
- **The 30 d book is now positive before fees.** r30 went -9.49 → -2.71% over five days as the 30 d set went from 733
  to 670 games; before fees it is +0.86%, and fees (3.57% of stake) are larger than the loss. Fee-net 30 d CLV stays
  -0.71 pp on 405 games (gross +1.05).
- **7 d fee-net CLV is negative for the 10th straight reading** (-1.35 pp on 13 games, beat close 50.0%); wins minus
  close +8.7 pp, so the +4.0% 7 d ROI on 67 games is still luck against the close. Volume stays ~8 games a day.
- **EV 2-5 overstatement keeps narrowing and left noise:** -4.3% realised vs +4.1% predicted on 512 games, an 8.4 pp
  gap (11.0 on 12-01, 13.6 on 11-30). The 11-30 band hold-out lead stands as registered.
- **The small-stake loss is mostly NOT fees, but it is partly venue mix.** Measured this run on the same 1,407 bets:
  fees are 3.69% (Q1) and 4.20% (Q2) of stake vs 2.61% (Q3) and 2.46% (Q4); before fees Q1 is -8.8% and Q2 -7.7%
  vs Q3 +4.2% and Q4 +1.8%. So the fee gradient explains ~1.5 pp of a ~12 pp gap. Q4 is 347 Kalshi of 352 bets,
  while Q1-Q2 hold 308 of the 457 Polymarket bets: stake size and venue are confounded. (Polymarket fees carry
  `fee_is_upper_bound`, so its fee share may be overstated.)
- **Persistent-list check (11-20 signals):** none of totals, price 0.30-0.45, EV 2-5, Kalshi or the large-stake
  quartile is beyond noise today (point estimates still negative except Q4 -0.65%). Only Q1/Q2 persist.

**One optimization lead (pre-registrable, offline, changes nothing live).**
- *Hypothesis:* part of the stake-size fee gradient is per-order fee ROUNDING (Kalshi rounds each order's fee up to
  the cent), which a per-line minimum stake would remove.
- *Data:* graded live Kalshi bets in the newest `live_all.json`, selected 11-03..12-02 (frozen set, 950 bets / 562
  games at this reading). For each, the unrounded fee from the venue formula (0.07 × contracts × price × (1 − price),
  using `fill_contracts` and `fill_price`) vs the ledger's `fees_dollars`; rounding excess = (ledger − unrounded) /
  `fill_stake_dollars`. Report it by stake quartile with a game-clustered bootstrap 95% range (2,000 resamples, seed
  1202).
- *Decision rule:* GO (name a per-line minimum-stake challenger for a later betting-change window) iff the Q1+Q2
  rounding excess has a 95% lower bound > 0.5 pp of stake. Otherwise KILL: the fee gradient is price mix, not
  rounding, and sizing leads stay with the 12-01 within-strata test. One run; set, formula, seed frozen as written.
