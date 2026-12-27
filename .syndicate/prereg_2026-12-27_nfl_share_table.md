# Registered check: does a score-margin share table predict the rest of an NFL game's receptions and carries better than the similar-spot method Ask uses? (written 2026-12-27 before the comparison was computed)

Context: the 12-26 request (snap and target share by score margin and quarter) was left at "checking data" when the session restarted; this picks it up. What Ask uses now: `syndicate/features/scenario/props.py::similar_spot` over `nfl_player_index.npz` (player-games at the same clock, weighted by progress against his usual total, team margin and level; `live_nfl_talk.leg_status`).

## What is built
A per-player table, fit on regular-season play-by-play 2016-2024 (nflverse pack on the laptop): for each of 15 cells (quarter just finished 1/2/3 x team margin bucket: behind 9+, behind 1-8, tied, ahead 1-8, ahead 9+) the player's share of the team's REMAINING pass attempts that he catches (receptions per team pass attempt), his share of the team's remaining rushes (carries per team rush), and the yards per opportunity, each shrunk toward players of the same usage tier (by his prior-game receptions or carries per game: three tiers each) with weight 100 team plays per cell and a player-level scale (his overall rate over the tier's overall rate, shrunk with weight 100 plays). Team remaining pass and rush attempts per cell come from the same history (league level). Snap share is added from `snap_counts` only as a descriptive column (not used in the prediction below).

## Comparison
- **Population:** rows of `nfl_player_index.npz` (the same player-games Ask can answer) from seasons 2025 and 2026 (regular season through week 15), stats `rec` and `rush_att`, at the checkpoints 15, 30 and 45 minutes (end of Q1, Q2, Q3), players with a prior (3+ games) as in the index. The index pool for A is restricted to seasons up to 2024, so no tested game or later is in A's candidates; the table sees the same cut.
- **A, current:** `similar_spot(idx_pool, stat, t, so_far, margin, expect=prior)`; rest-of-game distribution from its weights; rows where A returns nothing are dropped from BOTH.
- **C, table (primary):** mean rest = team remaining attempts in the cell x [player's cell rate blended with this game so far: (his so-far count + 20 x cell rate x team so-far attempts / ... ) i.e. share = (his so-far count + 20 x cell rate) / (team so-far attempts + 20)] x team remaining attempts; distribution negative binomial with the dispersion fitted on the 2016-2024 fit residuals of the same quantity.
- B: table without the in-game blend; shown, cannot decide. Yards (`rec_yds`, `rush_yds`) are NOT evaluated in this round.
- **Metrics:** RMSE of the predicted rest mean, and the Brier score of P(rest >= n) pooled over n = 1,2,3,4 for receptions and n = 2,4,6,8 for carries (A's probability from its weights with no calibration step; C's from the negative binomial; no calibration for either). Difference A minus C with a game-clustered 95% bootstrap (2,000 draws).

## Keep rule
C is kept as an addition to Ask only if, for BOTH `rec` and `rush_att`, its RMSE is lower than A's AND the pooled Brier difference (A - C) has its interval above 0. One stat only = partial, not handed over as the default. Otherwise not kept, and said so. Test seasons are scored once.

Script: `scripts/nfl_share_table.py` (committed before it is run on the test seasons).

## Implementation details fixed before the test seasons are scored (added 2026-12-27, before any test-season number was computed)
- The table is fit on the rows of `nfl_player_index.npz` for seasons up to 2024 (the same role-gated player universe Ask answers, zero games included), joined to team-game pass-attempt and rush counts at each checkpoint from the play-by-play. A model fitted on a different universe would flatter itself on selection.
- Usage tier = tercile of the row's `prior` (cut points from the fit rows, per stat). Cell rate = (rest total + 100 x tier all-cell rate) / (team rest plays + 100). Player scale = (n_prior x prior/tier mean prior + 8) / (n_prior + 8), capped to [0.4, 2.5]. Expected team remaining attempts = league mean in the cell (quarter x margin bucket), not the actual remaining count, so nothing from after the checkpoint is used.
- In-game blend: share = (his count so far + 20 x cell rate x scale) / (team plays so far + 20)... applied to the expected remaining team attempts. Negative-binomial alpha = max(0.01, sum((y-mu)^2 - mu) / sum(mu^2)) on the fit rows.
- Checkpoint indexes 15, 30, 45 of the 60-second grid; margin from the index's own margin array (same as A). Team plays so far from the play-by-play (pass_attempt / rush_attempt, regulation only).
