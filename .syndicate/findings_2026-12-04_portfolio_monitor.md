# Portfolio monitor findings, 2026-12-04 (lane `portfolio-monitor`)

## DAILY SUMMARY — Fri 12-04 (Central), written Sat 12-05 2:00 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-05 watch reading (ledger saved
07:34:02Z), and the 48 watch readings dated 12-04 CST (none missing, all measured). Settlement: **0 started-and-unsettled
at the latest reading** (lag 8.0 h); 12-04 is fully graded.

**Performance.**
- **12-04: 4 graded bets / 4 games, ROI -3.76% [-83.5, +76.0]**; won 50.0% against a 62.2% breakeven. Too few games to
  read (the lowest daily volume since the floor came off).
- **7 d: 74 bets / 62 games, -0.46% [-20.8, +19.9]**; inside noise (won 58.1% vs 61.1% breakeven).
- **30 d: 1,338 bets / 647 games, -1.58% [-7.37, +4.21]**: inside noise, 4th day. r30: 11-29 -6.91, 11-30 -5.54,
  12-01 -4.65, 12-02 -2.78, 12-03 -2.66, **12-04 -1.58**. All-time: 2,535 bets / 1,387 games, -9.91% [-16.5, -3.29].
- **Fee-net CLV:** 30 d -0.73 pp (gross +1.03); 7 d -1.92 pp.
- **Fees: 2.67% of stake on 12-04, 3.49% over 30 d.** The 30 d loss (-1.58%) is less than half the fee load.
- **Gate: 2 of 800 games, clock BC-084 from 01:54:17Z 12-05 (7:54 PM CST 12-04**; NCAAF neutral-site symmetrisation,
  outside window as risk reduction). The BC-081 clock had reached 30 of 800 before the reset. Not pending, unclassified 0.

**30-day slices beyond noise (95% range excludes 0):**
- stake Q1 (8.6% of $) **-17.20% [-26.6, -7.78]** (334 bets / 269 games); Q2 (12.5% of $) -11.58% [-21.5, -1.66]
  (334 / 240). 6th day for both; Q1 has worsened each day (-11.2, -12.5, -14.1, -17.2 on 12-01..12-04).
- WNCAAB +18.41% on 10 bets / 9 games: narrow only because of 9 clusters; not a signal.
- Inside noise: Q3 +1.42%, Q4 (62.9% of $) +1.78%; EV 2-5 -4.29% [-10.8, +2.24] (931 / 489; predicted +4.14%);
  totals -10.29% [-26.6, +6.03]; price 0.30-0.45 -8.62%; NCAAF -11.95% [-26.8, +2.9]; Kalshi -1.44%, Polymarket
  -2.36%; NHL +8.73% [-3.9, +21.4] stays the best sport.

**Operations (48 readings).**
- Anomalies: GATE "1 deploys.md load unclassified" 5 readings (6:34-8:34 PM CST, the BC-084 load before its register
  line; cleared at 9:04 PM); ENDPOINT slow 1 (live_today 14.14 s at 10:05 AM CST). No SETTLEMENT, WORKER, BALANCES,
  BANNER or TOKEN flags.
- Endpoint reads over 2 s: 4 (live_today 14.14 s and live_all 4.33 s at 10:05 AM; live_all 2.77 s at 2:04 AM;
  live_today 2.22 s at 2:34 PM); over 3 s: 2, both the 10:05 AM reading.
- Plan cadence: 44 plan commits in the evening window, max gap 15.1 min; plan age > 20 min on 1 of 48 (42.6 min at
  12:04 AM, overnight).
- Orders 12-04: 5, all filled. Kalshi in-play 3 (NHL 2, NCAAF 1); pregame 2 (Polymarket plan 1, Kalshi maker-pilot 1;
  both soccer).

**Studies and window reads (this run).**
- **CHANGE N, Polymarket stale cancel SHADOW:** the reader `C:\tmp\w1208_pmstale\` is back (rebuilt since the 12-04
  run; `kit_env_pmstale.sh` present too). 12-03 tally taken late plus the 12-04 tally: both 0 would-cancel,
  `cancel_stale=0 cancel_sent=0`, covered; untouched >= 15 min 0 of 4 (12-03) and 0 of 3 (12-04). Lines in its Log.
- **CHANGE P, live EV floor OFF, 12-04:** `C:\tmp\w1124_floor\kit_after_up_floor.sh` is still missing, so the
  floor-on line count was NOT taken. Ledger: pregame plan 1 (Polymarket), maker-pilot 1 (Kalshi), in-play 3 (Kalshi).
  `execution_style`/`sizing_basis` are now in the saved `live_all.json`, so the split is stated again. Line in its Log.
- Due next: daily N tallies until 12-08 and the PM-stale 12-08 summary on the first run after 12-07 5:00 AM CST (put
  first in that report); the P floor-on check needs the kit rebuilt by an interactive session. The 12-03 Kalshi stake-half
  hold-out reads weekly to 12-24.

### What the data teaches (12-04)
- **The 30 d book is near zero and positive before fees.** r30 -2.66 → -1.58% as the set went 665 → 647 games; fee-net
  30 d CLV is flat at -0.73 pp (gross +1.03). The book buys about 1 pp better than the close and the 3.5% fee takes it.
- **7 d fee-net CLV is negative for the 12th straight reading** (-1.92 pp); volume keeps falling (9, 8, 4 graded games
  on 12-02..12-04; 62 in the 7 d), so daily reads carry nothing and only the 30 d slices can move a conclusion.
- **The small-stake loss holds WITHIN Kalshi and WITHIN pregame (in-sample, 30 d, game-clustered 95%, seed 1204):**
  Kalshi Q1 -16.6% [-26.6, -7.1] (209 bets / 189 games), Kalshi Q2 -14.0% [-25.5, -3.7] (163 / 126) vs Kalshi Q4
  +1.7% (329 / 252); pregame Q1 -13.4% [-22.4, -3.8] (297 / 238), pregame Q2 -10.3% [-20.3, -0.5] (310 / 217) vs
  pregame Q3 +1.0% and Q4 +1.9%. So it is neither Polymarket mix nor in-play mix. (This is corroboration in the
  in-sample window only; the 12-03 lead's registered hold-out is 12-04..12-24 and is not read by this.)
- **Small stakes are not low-EV bets:** model_edge Q1/Q2 claim a mean EV of 4.58% / 4.68% vs 3.73% for Q3, but carry a
  lower EV-only Kelly fraction (0.0019 / 0.0018 vs 0.0030 / 0.0064 for Q3 / Q4) because they sit at near-even prices
  (mean fill price 0.52 vs 0.66). The sizer's fraction ranks realised ROI; the claimed EV does not.
- **Persistent-list check (11-20 signals):** totals, price 0.30-0.45, EV 2-5, Kalshi and the large-stake quartile are all
  inside noise (Q4 is now +1.8%); fees (3.49%) still exceed the 30 d loss. Only Q1/Q2 persist.

**One optimization lead (pre-registrable, offline, changes nothing live).**
- *Hypothesis:* on pregame `model_edge` bets the claimed EV is overstated where the EV-only Kelly fraction is low (near-
  even prices): the bottom half by `stake_fraction_ev_only` realises a lower net ROI than the top half although it claims
  at least the same EV, so a fraction-conditional EV shrink would correct the sizer.
- *Data:* graded live pregame `sizing_basis=model_edge` bets selected 12-05..12-31 in the newest `live_all.json`, split
  at the hold-out's own median `stake_fraction_ev_only`. Estimator: bottom-minus-top ROI net of fees, game-clustered
  bootstrap 95% range, 2,000 resamples, seed 1204; also each half's mean `ev_pct`.
- *Decision rule:* INSUFFICIENT if the bottom half has < 120 games at 12-31 (extend once, to 01-15). GO iff the
  difference's upper 95% < 0 AND the bottom half's mean `ev_pct` >= the top half's: then fit a fraction-conditional EV
  shrink in-sample and pre-register it for a later hold-out (a betting change only after a window and the user's yes).
  KILL otherwise. One run; split, window and seed frozen as written.
