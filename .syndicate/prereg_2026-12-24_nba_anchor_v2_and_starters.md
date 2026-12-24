# Pre-registered rules, written 2026-12-24 before any fresh game is scored -- area `nba-games`
Fresh window = games on 2026-12-24 and later (none scored yet). Read on 2027-01-03 by the owner.

## A. Starter fix (SYNDICATE_NBA_STARTER_PLAYED_DENOM), tested alone, default off
Data: rotation_stints/player_checks for fresh dates; flags rebuilt as-of each date with the key off and on (scripts/eval_nba_starter_denominator.py, window edited).
PASS = Brier(new) - Brier(old) vs who actually started has a 95% CI (bootstrap clustered by game) entirely below 0 AND
non-starters flagged starter (prob>=0.6) rises by no more than 25% relative to old. The earlier 11-18..12-20 result (-0.0091) is development evidence, not the test.
Not tested here: sim/props accuracy (needs the flag loaded); that stays "not yet".

## B. Anchor v2 (team total held fixed), default off
Change vs v1: each calibration iteration also rescales the team target fed to the engine by (original target / sim team total), so the team total returns to
the original target. Hyperparameters (gain 0.8, 4 iters, 30 sims) fixed now; development (sanity of the team total only) on dates < 2026-12-04.
Metrics on fresh games, 95% bootstrap CI clustered by game:
 1. |sim team total - original-target total| mean <= 0.5 points and C-A of |total - line| and |margin - line| CI includes 0 or below.
 2. Player points MAE vs actual: C-A CI below 0.
 3. Live props vs books (needs live re-sim replay, NOT built): closes at least half of today's gap, CI of C-A below 0.
All three scored or the result is "not yet". Nothing loads without Amyn's LOAD YES.
