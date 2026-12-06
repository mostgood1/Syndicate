# Portfolio monitor findings, 2026-12-05 (lane `portfolio-monitor`)

## DAILY SUMMARY — Sat 12-05 (Central), written Sun 12-06 2:00 AM CST by the daily learning review

Sources: `daily_rollup.json` and `performance.json` built from the 1:34 AM CST 12-06 watch reading (ledger saved
07:34:02Z), and the 48 watch readings dated 12-05 CST (none missing, all measured). Settlement: **0 started-and-unsettled
at the latest reading** (late_settlements 0); 12-05 is fully graded.

**Performance.**
- **12-05: 6 graded bets / 3 games, ROI -48.51% [-135.3, +38.3]**; won 33.3% against a 62.5% breakeven. Unreadable:
  4 of the 6 bets sat on ONE NBA game (1 in-play h2h + 3 pregame Polymarket props; 1 won).
- **7 d: 64 bets / 54 games, -6.47% [-28.5, +15.6]**; inside noise (won 51.6% vs 61.8% breakeven).
- **30 d: 1,291 bets / 627 games, -1.73% [-7.61, +4.15]**: inside noise, 5th day. r30: 11-30 -5.54, 12-01 -4.65,
  12-02 -2.77, 12-03 -2.68, 12-04 -1.54, **12-05 -1.73**. All-time: 2,544 bets / 1,392 games, -9.95% [-16.6, -3.34].
- **Fee-net CLV:** 30 d -0.73 pp (gross +1.04); 7 d -1.54 pp.
- **Fees: 2.92% of stake on 12-05, 3.51% over 30 d.** The 30 d loss (-1.73%) is half the fee load.
- **Gate: 3 of 800 games, clock BC-085 from 20:51Z 12-05 (2:51 PM CST**; Polymarket NHL label-market props by canonical
  key, outside window as a broken money path on the user's override). BC-084's clock reached 2 before the reset. Not
  pending, unclassified 0.

**30-day slices beyond noise (95% range excludes 0):**
- stake Q1 (8.6% of $) **-16.54% [-25.9, -7.16]** (322 bets / 260 games); Q2 (12.4% of $) **-12.88% [-22.9, -2.89]**
  (322 / 233). 7th day for both.
- WNCAAB +18.41% on 10 bets / 9 games: narrow only because of 9 clusters; not a signal.
- Inside noise: Q3 +0.76%, Q4 (63.1% of $) +1.84%; EV 2-5 -4.11% [-10.7, +2.47] (894 / 468; predicted +4.16%);
  EV 5-10 +7.23% [-3.2, +17.6]; totals -8.26%; price 0.30-0.45 -4.40%, 0.45-0.55 -5.78% [-16.4, +4.8];
  NCAAF -12.51% [-27.4, +2.3]; Kalshi -1.53%, Polymarket -2.81%; NHL +5.53% [-8.0, +19.1].

**Operations (48 readings).**
- Anomalies: PLAN stale 1 (68.6 min at 12:04 AM CST, overnight); ENDPOINT slow 1 (page 3.86 s at 5:34 AM CST). No
  GATE, SETTLEMENT, WORKER, BALANCES, BANNER or TOKEN flags.
- Endpoint reads over 2 s: 5 (live_all 3.44 s 2:34 AM, page 3.86 s 5:34 AM, live_all 2.17 s 11:04 AM and 9:34 PM,
  live 2.66 s 3:34 PM); over 3 s: 2.
- Plan cadence: 36 plan commits in the evening window, max gap 35.8 min; plan age > 20 min on 2 of 48 (68.6 min at
  12:04 AM, 25.7 min at 10:04 PM).
- Orders 12-05: 8; 6 filled, 1 rejected, 1 resting (Kalshi NFL Receptions maker-pilot). Kalshi in-play 4 (NHL 3,
  NBA 1; 1 rejected); pregame Polymarket plan 3 (NBA props), Kalshi maker-pilot 1.

**Studies and window reads (this run).**
- **CHANGE N, Polymarket stale cancel SHADOW, 12-05:** 0 would-cancel, `cancel_stale=0 cancel_sent=0`, covered;
  untouched >= 15 min 0 of 5. Line in its Log.
- **CHANGE P, live EV floor OFF, 12-05:** `C:\tmp\w1124_floor\kit_after_up_floor.sh` still missing, floor-on count NOT
  taken. Ledger: pregame plan 3 (Polymarket), maker-pilot 1 (Kalshi), in-play 4 (Kalshi). Line in its Log.
- Due next: N tally 12-06; the PM-stale 12-08 decision summary on the first run after 12-07 5:00 AM CST (that is the
  12-08 ~2 AM run, inside the window; an interactive session may want it on 12-07 instead). The P floor-on check needs
  the kit rebuilt.

### What the data teaches (12-05)
- **The 30 d book stays near zero; the recovery has stalled, not reversed.** r30 -1.54 → -1.73% as the set went 649 →
  627 games; 30 d fee-net CLV is flat at -0.73 pp for the 4th day (gross +1.04). Fees (3.51%) remain about twice the loss.
- **Volume is the binding constraint on every daily read:** 5, 3 graded games on 12-04/12-05 and 54 in the 7 d (72 a
  week ago). At ~8 games a day the 30 d window will hold ~250 games by early January, widening its range by ~60%.
- **Q1/Q2 persist (7th day) and are stable, not worsening:** Q1 -17.20 → -16.54%, Q2 -11.58 → -12.88%; Q3/Q4 stay
  positive (+0.76 / +1.84%). The 12-03 hold-out (12-04..12-24) remains the registered read; this is in-sample.
- **Same-game stacking is NOT a loss source (30 d, game-date clusters, 95%, seed 1206):** games with 1 bet -2.33%
  [-11.8, +6.6] (460 games, 40.9% of $); 2 bets +2.71% [-7.8, +13.1] (151 games, 24.4%); 3+ bets -4.15% [-14.7, +5.9]
  (118 games / 529 bets, 34.7%). 12-05's four-bets-on-one-game day is noise, not a pattern to cap.
- **Persistent-list check (11-20 signals):** totals, price 0.30-0.45, EV 2-5, Kalshi and the large-stake quartile all
  stay inside noise; only the fee point (fees > 30 d loss) holds.

**One optimization lead (unchanged; the 12-04 registration stands, nothing new is registered today).**
- *Hypothesis:* on pregame `model_edge` bets the claimed EV is overstated where the EV-only Kelly fraction is low (near-
  even prices); the bottom half by `stake_fraction_ev_only` realises lower net ROI than the top half at equal or higher
  claimed EV.
- *Data/rule:* as registered in the 12-04 section (hold-out 12-05..12-31, median split, game-clustered 2,000 resamples,
  seed 1204; INSUFFICIENT < 120 bottom-half games; GO iff difference upper 95% < 0 AND bottom mean `ev_pct` >= top).
  Accrued so far: 3 pregame `model_edge` bets / 1 game (12-05).
