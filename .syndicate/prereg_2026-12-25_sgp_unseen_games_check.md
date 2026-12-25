# Pre-registration: does the SGP correlation file hold on games it was NOT fitted on? (NBA, NFL; 2026-12-25)

Written before any outcome was joined to a prediction. Only the files' build metadata was read.

**Fitted on (from the files).** NBA: 2025-26 regular season, 1,208 graded games, built 2026-10-17. NFL: seasons 2023, 2024, 2025, built 2026-10-16.
**Unseen = every completed game of the 2026-27 NBA season and the 2026 NFL season** in our quote log (NBA from 2026-10-20, NFL from 2026-10-12).

**Legs.** Per (game, player, market) one main line: the line with most books quoting both sides (>= 2 books); ties go to the line closest to 50%.
Leg probability p = mean no-vig P(over) across those books from each book's last row before commence. Drop p outside (0.03, 0.97).
Void: player did not play, or stat equals the line (push). A pair with a void leg is dropped.
NBA markets: PTS REB AST FG3M STL BLK PRA PR PA RA. NFL: the file's markets.

**Pairs.** Every pair of legs in the same game with different (player, market). Relation = same_player, teammate or opponent. Pair type = file market-cell key
`MKT_A~MKT_B~relation` (sorted). Only market cells (the NBA file has no role cells; NFL role cells are not used, so NFL is the market-level read).

**Model.** Gaussian copula `p11 = Phi2(Phi^-1(pA), Phi^-1(pB); rho)` with rho = the file's shrunk market-cell rho. Baseline: pA * pB.

**Statistic per pair type** (>= 300 pairs and >= 30 games, else "too few"): y = 1[both over] - pA*pB, d = p11 - pA*pB, slope b = sum(d*y)/sum(d*d).
b = 1 means the file is right on unseen games; b = 0 means the legs behave independently. Game-clustered bootstrap (1,000 draws, seed 7). Also reported: both-over rate actual vs
model vs independence, and pair count / game count. Holm correction over all types that qualify (per sport).

**Reading.**
- REAL: b lower 95% bound > 0 and Holm-adjusted p < 0.05. The size is the file's rho times b.
- INDEPENDENT: b CI includes 0 and (|rho| <= 0.05 or b upper bound * |rho| < 0.03). The page should treat the legs as independent.
- UNDERPOWERED: anything else. Same-player nested cells (e.g. PTS and PRA of one player) are flagged: those legs overlap and are not independent bets in any sense.

## Amendment A1 (written after a first NBA read that is DISCARDED, before the amended read)
The first NBA read used the registered statistic on raw book probabilities. It showed nearly every teammate/opponent cell as "REAL" with slopes of +2 to +9 on rho of about -0.03.
Cause: the books' no-vig over probability is biased high on these markets (actual both-over rate was about 0.02 below the independence product in almost every cell),
so y = 1[AB] - pA*pB is negative everywhere and says nothing about dependence. The file's own fit removes this with within-cell marginal recalibration. Same here:
- Each leg's p gets a logit shift per market, estimated on the EARLIER half of the unseen games (by kickoff) so that mean(p) = actual over rate.
- Pairs are scored on the LATER half only (no outcome from a scored pair is used to calibrate it). Everything else in the rule is unchanged.

## Amendment A2 (written after the A1 NBA read; the A1 read is superseded)
A1's marginal check on the later half showed the over rates DRIFTED from the earlier half: assists +3.1 pts above the calibrated p, PA +2.4, PR +2.4, PRA +2.5, others under 1.
That drift alone predicts a lift of about +0.026 in the both-over rate of AST~PR pairs (observed +0.027), so A1's "REAL" teammate/opponent assist cells are artifacts of drift, not dependence.
Fix: the per-market logit shift is fitted on ALL unseen games' legs of that market (marginals only, one parameter per market, as the file's own fit does within-cell) and every unseen game
is scored. A pair's joint outcome never enters the shift. The leakage this allows (a market's overall over rate, not any pair's dependence) is stated here. The slope statistic,
bootstrap, Holm and reading rules are unchanged.
