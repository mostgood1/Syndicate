# Registered test: does shot-quality luck at the quarter breaks predict the rest of the game beyond the live line? (NBA, written 2026-12-26 before any luck number is joined to any outcome or price)

Question (coordinator relay 06:23Z, Amyn's data lane): from shot location and type, compute expected points for each team up to a break, compare with actual points (shooting luck), and test whether that gap predicts the rest-of-game total and spread beyond the book's live line at that moment.

**Closest prior work, checked before writing this (PRs 467, 480, 484, 477, 451):** PR 484 A2 tested live game lines with a "3-point luck" signal (3PM - 0.36 x 3PA) inside a larger score: gain -0.0060 [-0.0134, +0.0010], 119 test games, FAIL; totals and spreads by luck alone were not isolated. PR 477's form study (pace, runs, fouls, FTA, turnovers) found nothing beyond line plus clock. Nobody has used shot LOCATION and TYPE (two-point quality, rim vs mid-range) or tested it against the recorded live price at the break. This is a new, narrower test, and a second try on live NBA game lines after A2 (counted below).

## Data (all recorded before this document)
- Shots: ESPN game-summary shooting plays with court x/y and play wall-clock, `~/nba_history/shots/espn/nba_espn_shots_{2025_26,2026_27}.csv` (collector PR 493). Free throws and plays without coordinates are excluded from luck (luck is field goals only).
- Plays and scores: `~/ledgers/nba_espn/<espn id>.json` (wall-clock per play, score, period, clock).
- Live prices: `~/ledgers/nba_q/q_<date>.jsonl.gz` (kind game, market `totals` / `spreads`, segment `full`, books DraftKings, Fanatics, FanDuel only), 11-06..12-23. Games joined to ESPN ids by date and teams through `~/espn_nba_box`.
- Games with fewer than 200 plays, no coordinates for 90% of field goals, or no qualifying quote are dropped, and the counts are printed.

## Expected points
Model: gradient-boosted classifier of make probability, trained ONLY on 2025-26 ESPN field goals (never on 2026-27). Features: distance to the rim at (25, 5.25), angle, three-point flag (points attempted = 3), shot-type text group (layup/dunk/finger roll, tip/putback, jump, pullup, step-back/fade, floater, other), and nothing about the player, team or game state. Expected points of a shot = make probability x points attempted. Luck of a team at a break = actual field-goal points minus the sum of expected points, over plays with wall time at or before the break. Total luck = home + away; luck difference = home - away.

## Decision points and prices
Breaks: end of period 1, end of period 2 (half), end of period 3. Break time T = the wall-clock time of the period's last play. Price = the first DraftKings, Fanatics or FanDuel quote on the same market whose `captured_at` is at least 10 s after T and at most 180 s after T; no such quote = no bet at that break. For `totals` the line is the main full-game live total; for `spreads` the main live full-game home line. The actual quoted price is used (vig included); a push is void.

## Rule (fixed now)
- **Totals:** if total luck >= +tau_t bet UNDER; if <= -tau_t bet OVER. **Spreads:** if luck difference >= +tau_s bet the AWAY team; if <= -tau_s bet the HOME team (the lucky side is faded; the direction is the hypothesis: the market and its pace extrapolation carry luck forward).
- tau for each market and break = the 70th percentile of |luck| among FIT games at that break (a single quantile, no other search).
- One bet per game per market: the first break (1, 2, 3 in order) where the rule fires AND a quote exists.
- Split: fit = games with date before 2026-12-01 (sets only the tau values; the xP model is the 2025-26 one); test = games from 2026-12-01 on, no refit.

## Pass bar (two markets, so Holm over 2; the family also counts as try 2 on live NBA game lines after A2)
- **Primary:** ROI per unit staked at the actual price, game-clustered bootstrap (2,000 draws, cluster = game). PASS for a market = the 97.5% lower bound of ROI is above 0 AND at least 100 bets on at least 30 games. Fewer than 100 bets or fewer than 30 games = UNREADABLE (said as such, not a pass).
- **Secondary (descriptive, does not rescue a fail):** over ALL test games and all three breaks, the slope of (final total - line) on total luck and of (final home margin + home line) on luck difference, game-clustered 95% interval, and the same slope split by break. Expected sign: negative on both (luck regresses). Also the fit-period slopes, to show the test is not just a fit-period story.
- **Placebo:** repeat the primary bets 200 times with each game's luck replaced by another game's at the same break; the real ROI must beat the placebo 95th percentile for a PASS.
- **Same-sign check:** first half and second half of the test dates must both show ROI above the placebo median.
- Fee and limits are not modelled; ROI is at the quoted price.

## What counts as nothing
Any market failing the primary bar is reported as a no, with the number of bets and the interval, and shot-quality luck stays out of the funnel. Foul-trouble minutes (second study) get their own pre-registration after this result is read.

Script: `scripts/nba_shot_quality_live_test.py` (committed with this file before it is run on any price or outcome).
