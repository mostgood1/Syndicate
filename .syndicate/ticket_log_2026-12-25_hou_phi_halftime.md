# HOU @ PHI 2026-12-25 halftime test tickets (nfl-games, record only, nothing placed by Syndicate)

State 02:38Z: halftime, HOU 10 PHI 7. Model: `scripts/nfl_sgp_halftime/` (Poisson/NB second-half model on 2016-2025 pbp, prior 8 games, first-half stat, margin,
total, spread; held out 2024-25: stated 65% hit 66%; fitted <= 2025 for the live read). Quotes from `book_grid_inplay_2026-12-24.json` at 02:38:17Z.

Ticket A (joint 34% copula on residual correlations, product 34%, market-product 23%, half-blend ~28%):
| leg | actual at half | our | market no-vig | price (book, age) | worst price |
|---|---|---|---|---|---|
| Woody Marks (HOU) under 3.5 receptions | 2 | 0.74 | 0.682 | -250 bovada, 80 s | -245 |
| Nico Collins (HOU) under 5.5 receptions | 3 | 0.705 | 0.602 | -170 draftkings, 275 s | -205 |
| Tanner McKee (PHI) under 0.5 interceptions | 0 | 0.66 | 0.562 | -150 draftkings, 194 s | -170 |
Ticket B swaps Marks for Dalton Schultz (HOU) under 1.5 receptions (0 at half, our 0.729, market 0.601, -170 draftkings, 127 s); joint 0.337.
Grade after the game from final box score: leg hits if Marks final rec <= 3, Collins <= 5, McKee INT == 0, Schultz rec <= 1.
Caveat: our props have not beaten the market; the model disagrees with the market by 10-40 pts on many yardage/attempt lines (no game-script input).

## Ticket SHOWN to Amyn (coordinator, 02:40Z): swap ticket B, minimum payout +300
Legs: Dalton Schultz (HOU) under 1.5 receptions (0 at half) -170 DK, Nico Collins (HOU) under 5.5 receptions (3 at half) -170 DK, Tanner McKee (PHI) under 0.5 interceptions (0 at half) -150 DK.
Coordinator's tightened worst leg prices: -200, -185, -155; minimum ticket payout +300 (half-blend chance ~27%, so +220 would lose). Grade with ticket A after the final.
Presence at 02:40Z (ESPN box, halftime): Schultz has NO target, reception or other box-score line in the first half; he is not on the injury list; the feed carries no play text, so whether he was on the field is unconfirmed.
