# NCAAF lined props vs the de-vigged book, full season: RESULT (prereg `..._lined_props_vs_market_preregistration.md`, commit fdcca20b1, before any outcome)

Lane ncaaf-props-owner. Kit `C:\SyndicateProd\research\ncaaf_atd_2026-12-23\study_lined.py`. Data: frozen old fleet copy (415 events, all matched to ESPN; 406 with a stats-snapshot game), production artifacts `ncaaf_prop_projections_2026_wk4..16`. 6,239 units after drops (void/DNP 1,873; name not in that week's artifact 398; ambiguous name 73; no game 292; pushes dropped). FIT weeks <= 8, TEST weeks 9-15 scored once.

## Verdict: no market holds up
Paired Brier, model p_over minus de-vigged consensus p_over (positive = model worse), game-clustered 95% CI:

| market | TEST n / games | actual over rate | mean fair | mean model | model - fair | blend (FIT w) vs fair |
|---|---|---|---|---|---|---|
| Receiving Yards | 1,238 / 215 | 0.489 | 0.499 | 0.489 | **+0.0119 [+0.0052, +0.0186]** worse | w 0.1: -0.0002 [-0.0009, +0.0004] |
| Rushing Yards | 767 / 217 | 0.464 | 0.499 | 0.424 | **+0.0336 [+0.0223, +0.0447]** worse | w 0.0 (adds nothing) |
| Passing Yards | 339 / 210 | 0.448 | 0.500 | 0.411 | +0.0164 [-0.0017, +0.0371] no verdict | w 0.0 |
| Receptions | 1,006 / 204 | 0.458 | 0.487 | 0.480 | **+0.0086 [+0.0012, +0.0162]** worse | w 0.3: -0.0003 [-0.0025, +0.0019] |
| Passing TDs | 348 / 213 | 0.454 | 0.489 | 0.460 | +0.0110 [-0.0044, +0.0274] no verdict | w 0.0 |

Bar (fixed in advance): model CI upper < 0, or a blend with w >= 0.5 and CI upper < 0. None passes. Three markets are significantly worse than the book; two have too few games for a verdict (their CIs lean the same way); every FIT blend puts at most 0.3 weight on the model and ties the book.

## Lead (not a result, and not a market drop): the over side loses to the fair in EVERY market
Actual over rate sits below the de-vigged fair in all five: -1.0, -3.5, -5.2, -2.9, -3.5 points. Voiding players with no stat row removes would-be unders (zero yards), so the true gap is, if anything, larger. This matches the 11-29 over-lean finding and is the cleaner pooled version of the midweek read already pre-registered (`..._midweek_over_lean_preregistration.md`), now seen on the full season rather than 11-13..11-27. It says unders beat fair across the whole season, it does not yet say the over/under difference is bettable after the shown price; that needs the ROI read per cell at the displayed price.

Rushing and passing yards: the model is also biased LOW (mean 0.42 / 0.41 vs actual 0.46 / 0.45 and fair 0.50): it is anchored on player means that skew below the line.

## Caveats
Void rule as above; the artifact join drops 398 players whose name is not in the artifact for that week (counted, not defaulted); the book is the consensus of whatever books quoted pregame; pre-12-06 captures of CSV-only weeks are fine here because the shards carry captured_at.

## Next
1. Pooled and per-cell UNDER read at the displayed best price (pre-register first), this season, then forward on the bowls.
2. Rushing/passing yards low bias: check the artifact's role-prior and mean construction before any change.
3. Anytime TD stays an August research item (usage, depth chart, red-zone role), per the owner decision.
