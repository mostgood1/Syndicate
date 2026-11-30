# Portfolio monitor findings, 2026-11-29 (lane `portfolio-monitor`)

Public repo: counts and percentages only. No dollars, balances, order ids or row-level live trades.

## DAILY SUMMARY — Sun 11-29 (Central), written Mon 11-30 1:55 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:37 AM CST 11-30 watch reading (ledger saved
07:37:54Z), and the 48 watch readings dated 11-29 CST. Settlement: **0 started-and-unsettled** at the latest reading
(one bet ran late through most of the day, 35 of 48 readings, and is now graded). Every 11-29 bet is graded.

**Performance.**
- **11-29: 15 graded bets / 14 games, ROI -12.20% [-57.6, +33.2]**; won 66.7% against a 64.7% breakeven (excess wins
  +0.3). Flat ROI +7.30%. Too few games to read.
- **7 d: 150 bets / 84 games, +3.95% [-13.5, +21.4]**; excess wins -0.7; flat (equal-stake) ROI -2.20%.
- **30 d: 1,574 bets / 729 games, -6.91% [-12.6, -1.20]**, beyond noise; flat -6.52%; excess wins -37.3.
  r30: 11-25 -7.50, 11-26 -8.09, 11-27 -9.49, 11-28 -7.74, **11-29 -6.91**. All-time: 2,495 bets / 1,352 games,
  -10.05% [-16.8, -3.34].
- **Fee-net CLV:** 30 d -0.62 pp (633 bets / 434 games; gross +1.12, beat close 61.1%, se 0.22; wins minus close
  -3.19 pp, z -1.55); 7 d -2.06 pp (45 / 29; gross -0.52, beat close 51.1%, se 0.61; wins minus close +13.07 pp,
  z +1.56); 11-29 alone -3.66 pp on 4.
- **Fees: 2.30% of stake on 11-29, 3.80% over 30 d** (11-29 before fees -9.90%; 30 d before fees about -3.1%, so fees
  are ~55% of the 30 d loss).
- **Gate: 0 of 800, clock PENDING a load.** A new betting change, BC-081 (college end-game freshness gate `75ff08ce2`:
  NCAAB/WNCAAB late h2h + spreads not priced on a state > 60 s old, OT spreads never), registered with a start of
  05:34:04Z 11-30 (11:34 PM CST 11-29); the count restarts at its load. Until then BC-071's count (44 games on 11-28)
  is superseded. Unclassified loads: 0 at the latest reading (5 on 26 readings, 1 on 5 during the day).

**30-day slices beyond noise (95% range excludes 0):**
- totals -14.77% [-27.5, -2.06] (333 bets / 262 games).
- EV band 2-5 -9.86% [-17.6, -2.15] (1,045 / 559; predicted ~+4.1%).
- price 0.30-0.45 -15.17% [-28.5, -1.81] (170 / 117).
- path model_edge -8.28% [-15.3, -1.29] (1,258 / 638).
- Kalshi -6.71% [-12.9, -0.57] (1,078 / 610).
- stake Q1 (7.1% of $) -10.66% [-19.9, -1.41] (393 / 306).
- Back inside noise today: Polymarket -7.84% [-20.5, +4.83]; NCAAF -10.97% [-24.1, +2.13]; Q2 -8.74% [-18.0, +0.49];
  **Q4 (63.7% of $) -8.13% [-16.4, +0.15]**.

**Operations (48 readings).**
- Anomaly kinds, by readings flagged: GATE 35 (unclassified loads 5 on 26, 1 on 5; clock pending on 4); SETTLEMENT
  late 35 (one bet); ENDPOINT slow 6 flags (live_today 3, live_all 2, page 1); WEB gunicorn WORKER 2.
- Endpoint reads over 2 s: 9; over 3 s: 7 (2:04 AM CST live_today 10.1 s + live_all 6.9 s; 1:38 PM CST live_today
  7.7 s, live_all 3.7 s, page 3.4 s; 2:04 PM CST live_all 7.3 s; 4:34 PM CST live_today 16.1 s).
- Plan cadence: 115 Kalshi and 115 Polymarket live-plan writes in the CST day; plan age > 20 min on 4 of 48 (max 41.9).
- Orders 11-29: 19, of which 15 filled and 4 did not.

**Studies and window reads (this run).**
- **CHANGE N, Polymarket stale cancel SHADOW, 11-29 tally:** 0 would-cancel, 0 untouched >= 15 min of 8 orders,
  `cancel_stale=0 cancel_sent=0`, covered. Line in its Log.
- **CHANGE P, live EV floor OFF, 11-29:** `live_ev_floor_on_lines=0`. Ledger: pregame plan 4 (Kalshi 3, Polymarket 1),
  maker-pilot 3 (Kalshi), 1 other pregame (Polymarket, `market_fair`), in-play 11 (Kalshi). Line in its Log.
- Due next: F27 +7 d after 12-01 5:00 AM CST; the CHANGE P 7-day summary after 12-01 12:00 PM CST; the PM-stale 12-08
  summary after 12-07 5:00 AM CST. S5, S6 and S8 are finished.

### What the data teaches (11-29)
- **The 30 d gain is still the window.** r30 -9.49 → -7.74 → -6.91% over two days while the 7 d book is +3.95% on
  only 84 games (flat -2.20%, excess wins -0.7): nothing in the 7 d separates from breakeven, and its volume is about
  half the 11-26 7 d (84 vs 154 games) since the floor came off.
- **7 d fee-net CLV is negative for the 7th straight reading** (-0.99, -1.18, -1.26, -2.17, -1.92, -1.42, -2.06 pp),
  and gross 7 d CLV is now negative too (-0.52 pp, beat close 51.1% on 29 games). The +13 pp wins-minus-close says
  the 7 d result is luck against the close, not price.
- **Persistent beyond noise, still holding:** totals (-14.8% on 262 games, 9th+ day), price 0.30-0.45 (-15.2% on 117),
  EV 2-5 (-9.9% realised vs +4.1% predicted on 559: ~14 pp overstatement, was ~16 on 11-28, ~18 on 11-27), Kalshi
  (-6.7% on 610), fees 3.80% of stake (~55% of the 30 d loss).
- **The large-stake signal is fading:** Q4 is inside noise for the first time (-8.1%, upper +0.15) and Q1, the
  smallest stakes, is now the worst quartile beyond noise (-10.7% on 306 games). Quartiles stay non-monotone
  (Q3 -0.4%). With the 11-26 uniform-shrink KILL, sizing is not where the loss concentrates.
- Polymarket and NCAAF each held two days beyond noise and fell back today; neither is persistent.

**One optimization lead (pre-registrable, offline, changes nothing live).**
- *Hypothesis:* since BC-071 (11-24 08:30:37Z) the remaining live paths buy at a worse price relative to the
  same-book close than the 30 d before the load did: post-load fee-net CLV is below pre-load fee-net CLV.
- *Data:* graded live bets in the newest `live_all.json` with a same-book close, split at 11-24 08:30:37Z (pre:
  10-25..11-24; post: 11-24 onwards), fee-net CLV per bet, game-clustered mean with 95% range, and the same split for
  in-play vs pregame.
- *Decision rule:* run only once the post-load set has >= 60 games with a close (else INSUFFICIENT, re-check daily).
  GO (name an in-play / pregame entry-price challenger for a later betting-change window) iff the post-load upper 95%
  is < 0 AND the post minus pre difference's upper 95% is < 0. Otherwise KILL. One run; split instant and windows
  frozen as written.
