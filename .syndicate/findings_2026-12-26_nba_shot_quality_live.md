# NBA shot-quality luck vs the live line: no signal, and the bet test is too small to read (run 2026-12-26; betting change: no)

Rules: `prereg_2026-12-26_nba_shot_quality_live.md`, committed (ec61ccc62) before any luck was joined to a price or outcome. Script `scripts/nba_shot_quality_live_test.py`, raw `data_2026-12-26_nba_shot_quality_live_result.json`. One run, 70 s, nothing re-run or changed after the numbers were read.

**Result: NO.** Both markets are UNREADABLE as a bet (fewer than the 100 bets the bar needs), and the descriptive slopes, which have the power of every test game, show nothing in the expected direction.

## Data actually used
- Expected-points model: 236,296 field goals from 2025-26 (ESPN court x/y and shot type). On 2026-27 (79,610 field goals) it predicts 1.089 points per shot against 1.069 actual, so it is about 2% high on average; luck therefore carries a small negative drift, the same for both teams.
- 272 games with plays, shots and live quotes (816 game-breaks): 153 fit (before 12-01), 119 test. Quotes at the first DraftKings/Fanatics/FanDuel capture 10-180 s after the break existed for 257 / 246 / 251 games at breaks 1 / 2 / 3. (3,882 box-score games had no plays, shots or quotes in the ledgers and were dropped.)
- Luck cut-offs (70th percentile of |luck| in the fit games), total / difference: break 1 7.9 / 9.3 points, half 12.6 / 11.8, break 3 15.1 / 14.3. Luck really is large; shot quality is not a small effect on the score.

## Primary: ROI of fading the lucky side at the quoted price (test games, 12-01 on)
| market | bets | games | ROI | one-sided 97.5% lower bound | placebo 95th pct | verdict |
|---|---|---|---|---|---|---|
| Totals (lucky scoring: under; cold: over) | 65 | 65 | -10.3% | -33.5% | +10.4% | UNREADABLE (65 < 100 bets), and the point estimate is negative |
| Spreads (fade the lucky side) | 61 | 61 | -17.4% | -39.1% | +12.2% | UNREADABLE (61 < 100 bets), point estimate negative |
Split halves: totals -9.3% then -11.0%; spreads +9.1% then -34.5% (placebo medians about -4 to -7%). No pass condition is met anywhere; with one bet per game and 119 test games the registered 100-bet bar could not have been reached by this rule, which is itself a finding about sample size, not a rescue.

## Secondary: all test game-breaks with a quote (the slope of the residual against the live line on luck; expected sign negative)
| | test slope per point of luck [95% by game] | fit slope |
|---|---|---|
| Totals, all breaks (n 351, 119 games) | +0.039 [-0.098, +0.178] | -0.041 [-0.173, +0.074] |
| Totals, break 1 / half / break 3 | +0.082 / +0.079 / +0.002 (all intervals contain 0) | -0.181 / -0.021 / -0.015 |
| Spreads, all breaks | +0.043 [-0.124, +0.197] | +0.028 [-0.088, +0.127] |
| Spreads, break 1 / half / break 3 | -0.075 / +0.123 / +0.044 (all contain 0) | +0.131 / +0.020 / -0.014 |
The slopes change sign between fit and test, and none is distinguishable from 0. If the live line over-carried luck, a lucky team's points would be too high and the slope would be clearly negative; the best-estimated slope (all breaks, totals) is about 0 within roughly +-0.15 points per point of luck. So the data say the live line does not over-extrapolate the shooting luck of the first 12 to 36 minutes by more than a few percent, at the prices recorded, on these 272 games.

## Reading
- This sits with the earlier tests: 484 A2 (live game lines, including a 3-point-luck signal) failed, and 477's form study found pace, runs and fouls add nothing to line plus clock. Shot location and type add no new information on top of those.
- What this does NOT show: that shot quality never matters (no power for a gap under about 0.15 points per point of luck on 119 test games), anything about player props, or other books' lines (only DK/Fanatics/FanDuel, only main lines). Two-sided check against the half-time price at other books is not made.
- Counted tries: second try on live NBA game lines after A2. Funnel: do not use shot-quality luck as a live signal on this evidence.
- Next (registered separately, after this result is read): foul-trouble minutes with the same method.
