# NBA live projection — findings (lane nba-live-projection, 2026-12-04)

User 2026-12-04 05:42Z: "Yes we need to get NBA live fixed so don't show green until we fix it ... Accurate projections
that create the lean to a side or over/under." Betting change: the code lands default-OFF; loading is a betting change.

## Data (read-only)
Fleet NBA live ledgers 11-17..12-02 (15 dates), priced full-game rows, one sampled state per game x market x line x 1/48
of regulation: 263,375 states, 117 games, all graded on ESPN finals (`states.py`, scripts and outputs in
`.syndicate/research/2026-12-04_nba_live_projection/`). Every row: sims_run = 100; prob_scale 1.57 (spreads, anchored)
and 2.16 (totals), applied to alt lines too.

## Three faults
1. **#780's k tempers ALT lines toward 50%.** Fair 0-20% band: totals_alt hit 4.1%, fair 10.2%, served 27.9%, unscaled
   sim 11.5%; LL served-fair +0.178, unscaled-fair +0.015. Same shape on spreads_alt and the 80-100% band. k was fitted
   on main lines (fair ~50%) where it does help (served beats unscaled there).
2. **Totals over-project remaining points**: model/actual remaining points 1.043 early, 1.048 mid, 1.075 late
   (line/actual 1.015-1.028). Model minus final total by date was +8..+20 before 11-23, -5..+5 after (#834 loaded 11-24).
3. **The sim mean carries little beyond the market before Q4**: slope of (final-line) on (sim mean-line) spreads
   -0.02 / -0.03 / 0.29 / 0.37, totals 0.02 / 0.09 / 0.26 / 0.15 (early/mid/late/close; bootstrap CIs in `an.txt`).
   Best probit blend weight on the model is 0.00-0.05 early and mid in every market.
Also: the sim's state lags the record by median 74 s (p90 200 s); 42% of main-spread rows are 4+ points behind the
scoreboard. Effect on LL is modest (+0.007 at lag 0 vs +0.02-0.03 lagged).

## Fix (default off): `syndicate/features/nba/live_projection.py`, switch `SYNDICATE_NBA_LIVE_PROJECTION=on`
market mean m = main line + sd(t)·Φ⁻¹(fair at main); μ = m + w(phase)·(sim mean − m); every line of the family, main and
alt, P = 1 − Φ((L − μ)/sd(t)). Tables fitted 11-17..11-26: w margin .05/.25/.20/.30, total 0/0/0/.20; sd by twelfth of
regulation. w = 0 cells are withheld `nba_projection_market_only` (no sim lean, no rail colour).

## Backtest, TEST 11-27..12-02 (LL minus fair; negative = better than the market; game bootstrap 95% CI)
| market | phase | served | projection | CI |
|---|---|---|---|---|
| spreads | early/mid/late/close | +.024/+.064/+.021/-.008 | -.002/+.013/-.020/-.084 | close [-.134,-.043] |
| spreads_alt | early/mid/late/close | +.111/+.105/+.063/+.053 | -.010/-.012/-.021/-.082 | mid [-.023,-.001] |
| totals | early/mid/late/close | -.014/-.032/-.023/-.026 | +.004/-.000/-.019/-.070 | (w=0 before close) |
| totals_alt | early/mid/late/close | +.109/+.105/+.099/+.073 | -.006/-.014/-.026/-.080 | late [-.035,-.016] |
Caveats: (a) LL vs the no-vig fair is not ROI vs the price; (b) w=0 already beats the alt fairs, i.e. part of the gain is
the alt ladder disagreeing with the main line, not the sim; (c) main totals: served (k=2.16) beats the projection
early-late — the projection withholds there instead of claiming a lean; (d) 6 test dates.

## Owed
Forward grade 12-04 onward with the frozen tables (`bt.py`'s scorer on new dates, no refit), per the rail owner's pass
test (served beats market per gap band) before NBA gets rail colour back. Load only in a betting-change window on
Amyn's LOAD YES.
