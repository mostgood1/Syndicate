# Registered check: does a per-player rotation table predict fourth-quarter minutes and points better than the current Ask model? (NBA, written 2026-12-26 before the comparison was computed)

Purpose (coordinator relay 13:14Z): make the live chances in Ask more accurate. The table is kept ONLY if it predicts better than the model in `syndicate/features/scenario/live_nba_talk.py` (PR 500) on later games than it was fit on.

## Data
`scripts/nba_player_rotation_rows.py`: per player-game minutes and points by quarter, fouls after each quarter, margin after Q3, exits and returns in Q2 and Q4, from the ESPN play log (2025-26 and 2026-27 regular season, 1,683 games, through 12-23) and the box scores. The on-floor rebuild matches box-score minutes within 1 minute for 99.7% of non-overtime player-games (checked before this registration). Overtime points and minutes are excluded.

## Table (all constants fixed now)
Role from a player's average minutes in the FIT games: starter-like 28+, rotation 16-28, bench under 16; fewer than 5 fit games: role from this game's Q1-3 minutes x 48/36 with the same cuts. Every player value is shrunk toward the role mean as (n x player + k x role) / (n + k) with k = 8 games for minutes by quarter and exit/return rates, 6 games for fourth-quarter minutes by margin bucket (|margin after Q3| 0-8, 9-14, 15+), 5 foul events for foul-loss ratios, 60 minutes for points per minute by quarter. Sample sizes are columns.

## Comparison (end of the third quarter, the situation of the 12-25 ticket)
Split by date: first 70% of games fit, last 30% test (as in PR 500). Population: players with 6+ minutes in Q1-3; the starters subset reported separately. Targets: Q4 minutes (MAE and RMSE), and P(Q4 points >= 2, 3, 4, 5) scored by Brier.
- **A, current model:** `leg_status` formulas re-implemented from live_nba_talk.py (share = minutes so far / 36 clipped .2-.95; foul_factor, blowout_factor, q4_minutes_factor; rate = (points so far + prior x 12) / (minutes so far + 12) with prior = last-10 points average / 30 from earlier box scores, or the starters' average with weight 45 when none; PTS_Q4_SCALE; probabilities from the module's own `p_at_least`; no card projection).
- **C, table (primary):** minutes = player's Q4 minutes in his margin bucket (shrunk), times the role-level foul-loss ratio when he has 4+ fouls; points = (points so far + table Q1-3 points per minute x 12) / (minutes so far + 12), times the role-level Q4 pace ratio (fit, split at 8 points), x minutes; probabilities from the same `p_at_least`.
- B (table minutes x table Q4 points per minute, no in-game information) and D (average of A's and C's minutes) are shown as secondary and cannot decide.

## Keep rule
Keep the table only if C beats A on BOTH populations (all 6+ minute players, and starters): lower Q4 minutes MAE, AND lower pooled Brier (mean of the four thresholds) with the game-clustered 95% interval of (A - C) above 0. If it wins on one population only, it is reported as partial and not handed to the question engine as the default. Anything else = not kept, and said so.

Script: `scripts/nba_player_rotation_table.py` (committed before it is run in evaluation mode).
