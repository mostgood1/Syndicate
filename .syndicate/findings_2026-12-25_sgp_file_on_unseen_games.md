# Does the SGP correlation file hold on games it was not fitted on? NBA and NFL, 2026-12-25

Rule: `prereg_2026-12-25_sgp_unseen_games_check.md` (A1 and A2 amendments are explained there; the A1 read is discarded: over rates drifted between halves and made assist cells look real).
Fitted on: NBA 2025-26 regular season (1,208 games, built 2026-10-17); NFL 2023-25 (built 2026-10-16). Tested on: NBA 2026-27 games 10-20..12-24 (420 games with book legs and a box score; 38 events unmatched),
NFL 2026 games 10-12..12-24 (147 games; 19 unmatched). Legs: book no-vig over probability, one main line per player and market (>=2 books), shifted per market so the average matches the actual over rate (marginals only).
Statistic: slope b of (both over - pA*pB) on (model joint - pA*pB). b = 1: the file is right. b = 0: independent. Game-clustered bootstrap, Holm over the types tested. Full tables: `data_2026-12-25_sgp_unseen/`.

## NBA (141 pair types tested)
- **Same player, overlapping markets (e.g. points with points+rebounds+assists): the file holds.** 12 types are REAL after Holm with slopes 0.88-1.09 (PA~PR rho +0.92 b 1.09; FG3M~PTS +0.72, 1.03; FG3M~PRA +0.63, 1.00; PR~RA +0.48, 0.96; PTS~REB +0.24, 0.88; AST~REB +0.18, 1.08). The rest of the same-player types agree in direction (slopes 0.4-1.4) but are underpowered (blocks, steals, assists with 3s).
  These legs overlap by definition, so they are not independent bets whatever the number says.
- **Teammates and opponents: treat the legs as independent.** 105 of the 108 non-same-player types read INDEPENDENT (file rho within +/-0.05, slope CI includes 0). Actual both-over rates sit within about 0.01 of the product.
- **One small real effect:** teammates' points. PTS~PTS teammate rho -0.06 (actual both-over 0.2285 vs product 0.2392; slope +1.11 [-0.03, +2.25]) and PR~PTS teammate rho -0.055 (0.2241 vs 0.2348; +1.23 [+0.13, +2.39]). Direction and size agree with the file, but not significant after Holm. Worth a point lower, not more.

## NFL (57 types tested, 25 too few; 147 games)
- **Same player:** receiving yards~receptions rho +0.82, b 0.97 (REAL); rushing attempts~rushing yards +0.72, b 1.03 (REAL). Overlapping legs.
- **Quarterback with his teammates is the real cross-player dependence.** Passing yards~receiving yards +0.33, b 1.14 [0.37, 1.91], Holm p < 0.001; passing attempts~receptions +0.31, b 1.38 [0.64, 2.16], Holm p < 0.001. Passing yards~receptions (+0.27, b 1.22) and passing attempts~receiving yards (+0.23, b 1.32) have the same sign and size but did not clear Holm. The file's size is about right or a little low.
- Every other NFL type with enough pairs (rushing with receiving, opponent pairs, interceptions) reads independent or underpowered.
- Anytime TD pairs had too few matched legs in this window to read.

## Table for the parlay page
| Treat as correlated (use the file) | Treat as independent |
|---|---|
| NBA same player across overlapping markets (PTS with PRA, 3s with PTS, etc.), rho 0.15-0.92 | NBA teammate and opponent prop pairs (105 types), except the slight negative below |
| NFL QB with his receivers: passing yards or attempts with receiving yards or receptions, rho 0.23-0.33 | NFL rushing with receiving, and all opponent pairs |
| NFL same-player receiving yards with receptions, rushing attempts with rushing yards | NBA blocks and steals with anything |
| NBA teammate points pairs: slightly negative (-0.06), not significant, so a mild haircut at most | |

Limits: NBA 420 games, NFL 147 (74 would have been scored under A1); the books' no-vig probabilities are biased high on overs by 1-3 points, so the marginal shift matters and is fitted on the same games (marginals only);
role cells are not tested (NBA has none; NFL role cells were not used). Scripts: `scripts/evaluation_feeds/profit_tests/sgp_*.py`.
