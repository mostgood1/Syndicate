# Portfolio monitor findings — 2026-12-28

## WEEKLY SUMMARY — week ending Sun 12-27 (Central), written 01:58 CST by the weekly learning review

**BROKEN INPUT FIRST:** `C:\SyndicateProd\portfolio_watch\history\daily_rollup.json` has its newest row at **2026-12-13**, fifteen days before this run (limit: 2 days). The file's `Built` meta reads 2026-12-22, so the builder ran but wrote no rows after 12-13. `performance.json` is also stale: as of 12-22 03:34 CST, with `rows: []`, so it carries no 7-day or 30-day slices. The Windows task `SyndicatePortfolioWatch` is not producing the daily figures. The week 12-21..12-27 cannot be computed, and no week ROI is reported.

Census history is stale too: the newest record is 2026-12-21 15:00:27Z, and there are no records for 12-22..12-27.

### Performance
- **Week ending 12-27:** not computable (no rollup rows and no slice after 12-13).
- **Last readable 7-day figures (rollup, 12-13):** 68 bets / 36 events, ROI -4.83% (7-day row for 12-09) and the 12-13 row's r7 of 53 bets / 24 events, ROI -17.28%. These are old and are not the week in question.
- **Last readable 30-day figures (rollup, 12-13):** 807 bets / 431 events, ROI -3.90% [95% range -11.21, +3.40]; fees 3.02% of stake; net CLV -0.82 pp.
- **Versus last week:** the prior summary (12-21 file) reported the 30-day book at 396 bets / 237 events, ROI -4.35% [-14.56, +5.86], but that reading was from a performance probe as of 12-21 that now reads as empty. The two figures use different sources and windows, so they are not comparable.

### 30-day slices beyond noise
- None can be read. `performance.json` has no rows as of 12-22. The prior summary's flagged slices (stake Q2, all-time window) cannot be confirmed as persisted or lapsed, so they are reported as **unverified**, not as persisted.

### Census (`venue_census\history.jsonl`, week 12-21..12-27)
- 12-21: PAUSED (15:00Z; only the live taker pause refused).
- 12-22..12-27: **no records** (census stopped after 12-21).
- Earlier in the file (for context): 12-14 ALERT then PAUSED x3; 12-15, 12-16, 12-18, 12-19, 12-20 ALERT; 12-17 no record. No CLEAR verdict appears anywhere in the history.
- Current ALERT (from `latest.txt`, pass window 12-20 15:02Z .. 12-21 14:46Z, 12 pages, 380 ORDER_PATH lines):
  - `ALERT polymarket PLACEMENT never_places: 109 position(s) over 191 pass(es), placed=0, refusals={'live_taker_paused': 92, 'outside_price_band': 17}`
  - `ALERT kalshi PLACEMENT never_places: 68 position(s) over 190 pass(es), placed=0, refusals={'over_max_order_dollars': 8, 'live_taker_paused': 3, 'game_started': 57}`
  - The Polymarket refusals are mostly the live taker pause, so this is the pause operating, not a new fault. The `latest.txt` report is itself from 12-21, so it is not current for this week.

### What the data teaches
- The monitor is blind for the week: the daily rollup has no row after 12-13 and the 30-day probe is empty as of 12-22 (0 of 7 days of the week covered).
- Census coverage: 7 of 7 recorded days in 12-14..12-21 were non-CLEAR (6 days with ALERT, 2 days with PAUSED; 12-14 had both). Of the last 10 census records in the file, none is CLEAR.
- Placement: in the last census window, 0 of 381 passes placed an order on either venue (Kalshi 0 of 190, Polymarket 0 of 191). The refusal counts are dominated by `game_started` (57 Kalshi refusals) and `live_taker_paused` (92 Polymarket refusals).
- Last readable 30-day ROI on the rollup is -3.90% [-11.21, +3.40] over 807 bets; the range includes 0, so it is not beyond noise.

**Lead (one, stated as a test; carried over from 12-21, no new evidence):**
- **Hypothesis:** the sim's predicted EV is overstated in the 2-5% EV band. Realised ROI runs below predicted, so the fair-price calibration for those lines, not sizing, is the likely cause.
- **Deciding data:** the next 300 graded bets in the 2-5% EV band, reading predicted EV minus realised ROI on the same bets. This cannot be read until the rollup and the EV-band slice are back.
- **Decision rule:** if the predicted-minus-realised gap stays at or above 5 pp with the range excluding 0, open a calibration test on that EV band. If it falls under 5 pp, drop the lead. No action on the book in either case.

**Fix needed (not done here; read-only task):** restart or repair `SyndicatePortfolioWatch` so the rollup and `performance.json` write again, and check why the census stopped after 12-21.

Betting change: no. Read-only; no fleet change; no orders placed.
