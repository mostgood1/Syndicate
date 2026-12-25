# Pre-registration: should NBA price plays say "our sim sees this side lower than the price"? (lane cheat-sheets, 2026-12-25)

Written before any result on the test days. Betting change: no (display only).

## Finding being tested
Parlay builder thread, NBA props 11-?..12-10, 6,850 legs: sheet picks hit 1.3 pts under their no-vig price [-2.2, -0.6]; the bottom fifth by sim gap (sim below the price) 3.6 under. My read on the sheets' own graded picks (picks section, one per player-game, 11-13..12-10): 248 bets, -7.5 [-13.4, -2.3]; sim below 198 -7.6, sim at/above 39 -6.1. Days 12-11..12-23 (126 bets): +2.7 [-6.5, +11.0]; below +0.8 (51), at/above +5.4 (65): not confirmed. 244 of 248 early picks were PRICE PLAYs (no sim backing by construction); the sim sat below the price on ~80%.

## Test (run on 2027-01-05, `scripts/nba_sim_below_price/read.py --sheets ~/syndicate-prod/data/cheatsheets --from 2026-12-11 --to 2027-01-04`)
- Population: NBA picks-section props with a pick_id, graded win/loss, ONE per player-game (first card), dates 2026-12-11 through 2027-01-04. Nothing from 11-13..12-10 is used (the finding's own days).
- Metric: hit rate minus the fair price shown (`p_market`), points; 95% interval resampled by GAME.
- Groups: BELOW = `p_market - p_model >= 0.02`; REST = the other picks that carry a sim number.
- Prediction under test: BELOW does worse than REST.

## Decision rule (fixed now)
- **Build the note** (display only, wording "Our sim sees this side lower than the price. Not proven yet.", never hides) if ALL hold: BELOW has >= 100 graded bets and >= 60 games; BELOW mean is below 0 AND below REST's mean; and the 95% interval of (BELOW minus REST) excludes 0 (upper bound < 0).
- **No note** if BELOW minus REST's interval includes 0 with BELOW >= 100 bets: the sim split does not separate the picks; record it and stop.
- **Extend and re-read** (+14 days) if BELOW < 100 bets.
- Not a criterion: ROI, any single week, or any other sport (NHL and NFL reported beside it, no decision from them).
- If BELOW's mean is POSITIVE the note is dropped regardless.

## Owed
Run the read on 2027-01-05, write the result under this file, and either open the note PR or close the item. Betting change: no.
