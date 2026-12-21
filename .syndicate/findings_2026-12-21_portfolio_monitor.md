# Portfolio monitor findings — 2026-12-21

## WEEKLY SUMMARY — week ending Sun 12-20 (Central), written 01:58 CST by the weekly learning review

**BROKEN INPUT FIRST:** `C:\SyndicateProd\portfolio_watch\history\daily_rollup.json` has its newest row at **2026-12-13**, eight days before this run (limit: 2 days). The Windows task `SyndicatePortfolioWatch` is not writing the daily rollup. The week's daily figures (12-14..12-20) do not exist, so no week ROI is reported below.

No earlier WEEKLY SUMMARY exists in `.syndicate/findings_*_portfolio_monitor.md` (files 11-17..12-06 checked; none contain the section). Nothing is compared with last week.

### Performance
- **Week 12-14..12-20:** not computable (rollup stops at 12-13; `performance.json` 7-day slice is blank).
- **Last 30 days** (`performance.json`, as of 12-21 00:04 CST, probe over the live book): 396 bets / 237 events, ROI -4.35% [95% range -14.56, +5.86]; win 56.3% vs breakeven 60.9%.
- **All-time in the same file:** 2,617 bets / 1,426 events, ROI -10.04% [-16.54, -3.54].
- **30-day fees % of stake and net CLV:** not in `performance.json`. The rollup's last values (12-13, stale): fees 3.02% of stake, net CLV -0.82 pp.
- **Versus last week:** no prior summary on file.

### 30-day slices beyond noise (range excludes 0)
All flagged slices are **new** (no prior weekly summary to say whether they persisted).
- Stake quartile Q2 (9.3% of $): 99 bets / 83 events, ROI -27.64% [-44.07, -11.21]. Negative.
- All-time window (above): ROI -10.04% [-16.54, -3.54]. Negative.
- Near the line, not beyond it: Polymarket 30 d ROI -20.34% [-41.04, +0.36] (130 bets); NCAAF +9.64% [-10.77, +30.05] (66 bets).

### Census (7 days, `venue_census\history.jsonl`)
- 12-14: ALERT, then PAUSED x3 (last PAUSED 17:28Z)
- 12-15: ALERT
- 12-16: ALERT
- 12-17: no record
- 12-18: ALERT
- 12-19: ALERT
- 12-20: ALERT

Current ALERT (from `latest.txt`, 12-19 15:00Z pass window): `ALERT polymarket PLACEMENT never_places: 117 position(s) over 188 pass(es), placed=0, refusals={'outside_price_band': 57, 'live_taker_paused': 60}`. Kalshi: `ALERT kalshi PLACEMENT never_places: 57 position(s) over 189 pass(es), placed=0, refusals={'outside_price_band': 57}`. The Polymarket refusals include the live taker pause, so this is the pause itself, not a new fault.

### What the data teaches
- The 30-day book is flat-to-negative: ROI -4.35% over 396 bets (CI includes 0); win 56.3% against breakeven 60.9% (-4.6 pp).
- EV band 2-5%: 248 bets / 149 events, predicted EV +4.13%, realised ROI -6.48% (CI [-20.92, +7.97]). A gap of about 10.6 pp.
- EV band 5-10%: 66 bets / 52 events, predicted EV +5.12%, realised -7.39% (CI [-31.17, +16.38]). Same direction; too few bets to call.
- Stake Q2 is the only stake quartile beyond noise (99 bets, -27.64%). Q4 is +2.01% (99 bets), so the loss sits in the middle sizes, not the largest.
- The census is ALERT on every recorded day except the PAUSED days. The alerts are a placement-never-fires pattern from the refusal reasons, not a data fault.

**Lead (one, stated as a test; per-line / calibration, not market-wide):**
- **Hypothesis:** the sim's predicted EV is overstated in the 2-5% EV band. Realised ROI runs about 10 pp below predicted, so the fair-price calibration for those lines, not sizing, explains the gap.
- **Deciding data:** the next 300 graded bets in the 2-5% EV band (248 bets per 30 days at the current rate, so about 5 weeks), reading predicted EV minus realised ROI on the same bets.
- **Decision rule:** if the predicted-minus-realised gap stays at or above 5 pp with the range excluding 0, open a calibration test on that EV band. If it falls under 5 pp, drop the lead. No action is taken on the book in either case.

Betting change: no. Read-only; no fleet change; no orders placed.
