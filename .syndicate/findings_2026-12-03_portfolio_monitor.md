# Portfolio monitor findings, 2026-12-03 (lane `portfolio-monitor`)

Public repo: counts and percentages only. No dollars, balances, order ids or row-level live trades.

## DAILY SUMMARY — Thu 12-03 (Central), written Fri 12-04 2:05 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-04 watch reading (ledger saved
07:34:02Z), and the 48 watch readings dated 12-03 CST (2 of them measured nothing: TOKEN read failed at 11:21 AM and
12:36 PM CST). Settlement: **0 started-and-unsettled at the latest reading** (lag 8.0 h; the 10:04 PM CST reading had 3,
since graded); 12-03 is fully graded.

**Performance.**
- **12-03: 8 graded bets / 7 games, ROI -36.0% [-90.9, +18.9]**; won 25.0% against a 60.2% breakeven (excess wins
  -2.8, z -2.04). Too few games to read; before fees -33.1%.
- **7 d: 91 bets / 69 games, -1.00% [-21.1, +19.1]**; inside noise (won 56.0% vs 60.4% breakeven, excess wins -3.9).
- **30 d: 1,391 bets / 665 games, -2.72% [-8.40, +2.95]**: inside noise, 3rd day. r30: 11-28 -7.74, 11-29 -6.91,
  11-30 -5.54, 12-01 -4.65, 12-02 -2.75, **12-03 -2.72** (flat). All-time: 2,529 bets / 1,381 games, -9.94% [-16.6, -3.30].
- **Fee-net CLV:** 30 d -0.78 pp (577 bets / 398 games; gross +0.97, beat close 59.1%, se 0.23; wins minus close
  -2.92 pp); 7 d -1.96 pp (18 / 13; gross -0.78, beat close 44.4%, se 0.91; wins minus close +5.4 pp).
- **Fees: 2.89% of stake on 12-03, 2.48% over 7 d, 3.58% over 30 d.** 30 d before fees **+0.85%**; the fee load is
  still larger than the whole 30 d loss.
- **Gate: 29 of 800 games, clock BC-081 from 16:33:38Z 11-30 (10:33 AM CST)**; since then 34 bets, -2.15% (lower
  -32.3); not pending, unclassified loads 0.

**30-day slices beyond noise (95% range excludes 0):**
- stake Q1 (8.5% of $) -14.05% [-23.4, -4.67] (347 bets / 279 games); Q2 (12.4% of $) -11.07% [-20.8, -1.36]
  (347 / 246). 5th day for both.
- WNCAAB +18.41% [+13.9, +22.9] on 10 bets / 9 games: beyond noise only because 9 clusters give a narrow range; not
  a signal.
- Still inside noise: EV band 2-5 -4.11% [-10.4, +2.21] (959 / 505; predicted +4.13%), totals -10.17% [-25.3, +4.95],
  price 0.30-0.45 -14.02% [-32.3, +4.30], Kalshi -2.73%, Polymarket -2.68%, Q3 +0.62%, Q4 (62.9% of $) -0.42%
  [-8.5, +7.7]. NHL +7.42% [-5.3, +20.2] stays the best sport.

**Operations (48 readings, 46 measured).**
- Anomalies: ENDPOINT slow 7 flags (live_today 4: 3.89 s 11:36 AM, 18.12 s 12:07 PM, 4.08 s 3:04 PM, 31.00 s
  4:34 PM; live_all 2: 41.70 s 12:07 PM, 8.70 s 4:34 PM; rail 3.30 s 12:07 PM); TOKEN unreadable 2 (11:21 AM,
  12:36 PM); WEB gunicorn WORKER TIMEOUT 1 (11:36 AM, 1 kill); PLAN stale 1 (61.0 min at 12:04 AM, overnight).
  No SETTLEMENT, BALANCES, BANNER or GATE flags. The midday cluster (11:21 AM-12:36 PM) sits beside the 12-03
  unplanned WSL restarts (disk compaction, deploys.md 3b8edb88f); not investigated further here.
- Endpoint reads over 2 s: 10; over 3 s: 7, all between 10:04 AM and 4:34 PM CST.
- Plan cadence: 34 plan commits on 12-03 (UTC date), max gap 13.4 min; plan age > 20 min on 4 of 46 (max 61.0,
  overnight).
- Orders 12-03: 11, of which 10 filled and 1 rejected (a Kalshi in-play IOC). Kalshi in-play 6 (NHL 5, NBA 1),
  pregame 5 (Kalshi 3, Polymarket 2).

**Studies and window reads (this run).**
- **INSTRUMENTS MISSING:** `C:\tmp\w1208_pmstale\` and `C:\tmp\w1124_floor\` no longer exist (both present for the
  12-02 run; not in git, not in WSL home). So the **CHANGE N** daily tally (`pmstale_shadow_read.sh`) and the
  **CHANGE P** floor-on check (`kit_after_up_floor.sh`) were NOT taken for 12-03. The same folder held the 12-08
  window's load kit `kit_env_pmstale.sh` (cited in `window_2026-12-08_batch.md`), so the 12-08 PM-stale `on` load has
  no kit until an interactive session rebuilds it. From the ledger only: 12-03 Polymarket live orders 2 (both pregame,
  filled); newest live-plan rows_in Kalshi 9, Polymarket 20 (07:33Z 12-04).
- **12-02 lead (Kalshi fee rounding) run once: KILL.** Frozen set reproduced exactly (950 Kalshi bets / 562 games,
  selected 11-03..12-02). Deviation: `fill_contracts` is null on all 950, so contracts = `fill_stake_dollars` /
  `fill_price` (948 of 950 come out whole). Rounding excess (ledger fee minus 0.07·c·p·(1−p), % of stake), game-
  clustered bootstrap, 2,000 resamples, seed 1202: Q1 +0.008 pp, Q2 -0.001, Q3 -0.014, Q4 -0.696 [-0.88, -0.51];
  **Q1+Q2 +0.003 pp [-0.008, +0.009]**, lower bound far below 0.5 → KILL. Excess is 0 on 904 bets, negative on 46,
  positive on 0; only 17 fees are whole cents. Caveat: the ledger stores the formula fee, not the venue's charge, so
  this rules out rounding IN THE LEDGER; any venue-side cent rounding is invisible to it.
- Due next: N/P daily tallies resume once the scripts are rebuilt; the PM-stale 12-08 summary on the first run after
  12-07 5:00 AM CST needs the shadow reader too.

### What the data teaches (12-03)
- **The 30 d improvement stalled:** r30 -2.75 → -2.72% as the set went 670 → 665 games, after five days of
  +1.0..+1.9 pp a day. Before fees it is +0.85%; fees (3.58% of stake) still exceed the loss.
- **7 d fee-net CLV negative for the 11th straight reading** (-1.96 pp on 13 games, beat close 44.4%); only 13 of 69
  7 d games have a close, so the 7 d CLV rests on ~19% of the book.
- **EV 2-5 overstatement holds at ~8 pp:** -4.11% realised vs +4.13% predicted on 505 games (gap 8.2 pp; 8.4 on 12-02,
  11.0 on 12-01). Inside noise for the 2nd day.
- **The small-stake fee gradient is not rounding:** on 950 Kalshi bets the ledger fee equals the taker formula to
  within 0.01 pp for Q1-Q3; Q1's 3.69% fee load is its lower stake-weighted price (0.473 vs 0.588-0.660 for Q2-Q3),
  and Q4 pays 0.70 pp below the taker formula (maker-priced fills). Q1/Q2's loss (-14.1% / -11.1%, 5th day beyond
  noise) is therefore mostly not fees.
- **Persistent-list check (11-20 signals):** totals, price 0.30-0.45, EV 2-5, Kalshi and the large-stake quartile are
  all inside noise (Q4 -0.42%); only Q1/Q2 persist.

**One optimization lead (pre-registrable, offline, changes nothing live).**
- *Hypothesis:* the small-stake loss holds WITHIN a venue: on Kalshi alone (where Q4 lives: 347 of 352 Q4 bets on
  12-02), bottom-half stakes realise a lower ROI than top-half stakes, so the quartile gap is not Polymarket mix.
- *Data:* graded live Kalshi bets in the newest `live_all.json`. Stake halves split at the hold-out's own median
  `fill_stake_dollars` (rank split, so no dollar value goes into this public file). Hold-out: Kalshi bets selected 12-04..12-24. Estimator: bottom-minus-top ROI (net of fees),
  game-clustered bootstrap 95% range, 2,000 resamples, seed 1203.
- *Decision rule:* INSUFFICIENT if the hold-out bottom half has < 120 games (re-check weekly, final read 12-24). GO
  (the 12-01 sizing lead keeps venue-pooled strata) iff the difference's upper 95% < 0. KILL iff not: the quartile
  gap is venue mix, and the next test is Polymarket's fee and price on small stakes. One run; split, window and seed
  frozen as written.
