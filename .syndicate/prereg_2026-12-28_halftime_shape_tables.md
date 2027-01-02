# Pre-registration: halftime game-shape tables (women's college, men's college, NBA)
Written 2026-12-28 before any table was built. Evaluation owner. Research-only; these tables cannot show a betting edge (no prices), only where the model's shape is off.

## Table A: what happens after halftime, three past seasons (free ESPN scoreboard line scores)
Seasons 2023-24, 2024-25, 2025-26 (2026-27 shown beside them, not pooled), each league, regular-time games only (a game with a period beyond 4 quarters / 2 halves is dropped and counted). Halftime = after Q2 (NBA, women's) / after H1 (men's).
Bins of the halftime LEAD (leader's margin): 0-4, 5-9, 10-14, 15-19, 20+. Per bin and season: games; mean first-half total; mean second-half total; mean (second-half total - first-half total) and its 95% interval (game bootstrap, 2,000 draws, seed 20261229); mean points the trailing team scores in the second half minus its first-half points.
"Large and steady" = in EVERY complete season the bin's mean (H2 total - H1 total) has the same sign, |mean| >= 2.0 points, and its 95% interval excludes 0, with >= 30 games per season in the bin. Nothing else is called steady.

## Table B: our live model at halftime against the final, this season's ledger (2026-27 only; our model has no past seasons)
First strict ledger row (state not newer than the quote) per game with state at/after halftime and before the 3rd quarter's first 2 minutes. Error = model total mean - final total (regulation games). Same lead bins, per league. "Large and steady" = |mean error| >= 1.5 points, 95% interval excluding 0, and the same sign in each of >= 3 week-long blocks with >= 15 games.
Reads of the ledger are the model AS SERVED at the time.
## Counts
Tables A and B are built once. Any other cut (clock, fouls, pace) is a new read, listed with its count in the result.
