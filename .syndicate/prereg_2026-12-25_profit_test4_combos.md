# Pre-registration: profit test 4 — our correlation model vs Kalshi combo prices (2026-12-25)

Written before any outcome or price comparison was read. Read-only: no bets, no exchange calls, no purchases, no scraping.
Prior art that this does NOT repeat: E4 Stage 2 and A5 (`findings_2026-11-24_e4_a5_pregame_prints.md`) priced combos with the SIM joint and
book-consensus marginals (NBA same-player 272 combos / 109 games; soccer 1,749 / 174; both no edge on YES). This test asks a different
question: Kalshi's OWN single-leg prices as the marginals.

## Population (count first, sent before any result)
A combo counts only if ALL hold:
1. Capture row: `n_legs == 2`, both legs same game (`same_game` has one group), `trades_status == ok`, `result` in yes/no (settled).
2. At least one trade `t` strictly before the game's commence time (taken from our quote log), and that trade is the COMBO PRICE (last pregame print).
3. Each leg is a Kalshi contract with a Kalshi quote row in our own quote log; each leg's most recent quote at or before the print is no older
   than 10 minutes, and the two legs' quotes are within 5 minutes of each other. Else counted as "legs not close in time".
4. Prints at the placeholder extremes (price <= 0.02 or >= 0.98) are dropped and counted.
Coverage reported: combos in capture by cell, then each loss step, then games.

## Arms (after the count, if >= 300 combos over >= 60 games; otherwise STOP and report as too thin)
- (a) independence: p_A * p_B from the legs' Kalshi quotes (mid, side-adjusted).
- (b) our measured copula: Gaussian copula with rho from `<sport>_source/sgp/<sport>_sgp_correlations.json` cells, same marginals.
- (c) the combo price itself (last pregame print, side taken).
Scores: log loss and Brier of the combo outcome for (a),(b),(c); game-clustered bootstrap, 1,000 draws, seed 7.
Money: buying the combo side the copula favours at the print, return net of the combo fee (upper bound m=1.0, as in E4), same clustering.
PASS (model beats price): copula log loss better than the combo price's, lower 95% bound > 0, AND the money read lower bound > 0 after fees,
>= 300 combos over >= 60 games, same sign in both date halves. "Copula beats independence" is reported as a separate descriptive result.

## Amendment A1 (written before any price or outcome comparison; the log was found to be change-only)
Rule 3's "quote no older than 10 minutes" cannot be tested: a change-only log is silent while a price holds, so an old row may still be current.
Replacement: each leg's most recent Kalshi row at or before the print must exist, AND the recorder must have been alive for that game, meaning at
least one Kalshi row for the same game within 5 minutes before or after the print. The leg rows' ages are reported (median, p90, share over 60 min)
but do not exclude. Soccer legs are matched to the log by game date and team-code against team names (reported as a match rate).
