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
