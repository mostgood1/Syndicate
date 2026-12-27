# Pre-registration: test 4b — NBA same-game combos priced from SPORTSBOOK legs (2026-12-25)

Separate from test 4 (which closed: 0 NBA / 302 soccer usable on Kalshi leg quotes). Written before any book price or outcome was compared to a combo.
Read-only; no bets, no exchange calls.

**Population.** The 3,130 NBA two-leg same-game combos in the capture (10-31..12-20) with a settled result and a pregame print (last print before commence,
price in (0.02, 0.98)). Leg `X` in the ticker means "X or more" and is mapped to the over line X - 0.5 (the 'no' side is the under at that line).
Markets: points, rebounds, assists, points+rebounds+assists, threes.

**Leg price.** Exact-line only (no conversion between lines): a book counts if it quoted BOTH over and under at that line, with its last row for each
side captured within 30 minutes BEFORE the print. Leg probability = mean of no-vig probabilities across books; need >= 2 books for each leg.
Counted separately (reported, not used for the PASS): the looser count that accepts the last row at any time before the print while the recorder was alive
(the log is change-only, so a held price is silent).

**Count gate.** >= 300 combos over >= 60 games, else CLOSE and park. Same-player combos (same player in both legs) are flagged and reported separately.

**If the gate is met (scoring).** Arms: (a) legs multiplied, (b) legs + our measured copula (`nba_sgp_correlations.json`, market cells, rho by the cell
for the two markets and the same-player relation), (c) the combo price. Log loss and Brier of the combo's yes outcome; game-clustered bootstrap
(1,000 draws, seed 7). Money: buy the side the copula favours at the print, net of the combo fee (upper bound m = 1.0). Report which games the correlation
file was fitted on (from its metadata) and exclude those games from the test. PASS: copula beats the combo price on log loss with lower 95% bound > 0 AND
the money read lower bound > 0, same sign in both date halves.
