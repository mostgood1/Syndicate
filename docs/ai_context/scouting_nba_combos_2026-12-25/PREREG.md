# NBA scouting notes in combination: rules written before any result (2026-12-25)

Question 1: does a combination of two notes predict a player's minutes better than the two single notes added together?
Question 2: does it beat the closing line where a line exists? (Minutes are not a posted prop. Closing player-points props exist only from the 2026-27 quote log, so Q2 is run on points for 2026-27 and is expected to be THIN; it is reported, not forced.)

## Data and split (by date, never by game id)
- Player-game minutes from the lineup stints (seconds on court / 60), regular season, 2023-24, 2024-25, 2025-26; 2026-27 to date is reported apart.
- Absence comes ONLY from the final pregame NBA injury report for that date (status OUT, report time before tip). Actual inactives are never used.
- Unit: a rotation player = average minutes over his previous 10 team games >= 15, with at least 5 previous games that season. Everything about the player is known before the game (previous games only, ordered by date).
- Fit 2023-24, choose on 2024-25, test 2025-26 with no refit. Test is reported as a whole; no season is dropped.

## Baseline and single notes
- Base prediction: mean of the player's previous 10 games' minutes.
- Singles (additive, one ridge fitted on 2023-24, penalty chosen on 2024-25): each combination's two component flags entered on their own plus the base.
- Combination model: the same plus the product of the two flags. The only thing tested is the product term.

## The eight combinations (fixed now, about the 10 allowed; no more will be tried)
1. A top-3-minutes teammate OUT x team on a back-to-back (days_since_last_game == 1).
2. A top-3-minutes teammate OUT x close expected game (|closing expected margin| <= 5).
3. Short rotation (team prior 10-minute-rotation length <= 8) x close expected game (<= 5).
4. Short rotation x back-to-back.
5. Coach pulls starters early in blowouts (team prior blowout pull time in the earliest third of the league that season) x big favourite (expected margin >= 10).
6. Same coach as 5 x big underdog (expected margin <= -10).
7. Foul-prone player (own prior fouls per 36 in the top quintile that season) x short rotation.
8. Road trip game >= 3 or timezone shift >= 2 x back-to-back.

## Verdict rules
- Measure: mean absolute error of minutes on 2025-26 games, combination model versus singles model; improvement = relative reduction.
- Cluster bootstrap by game, 1,000 draws; lower bound is the 2.5th percentile of the improvement.
- Holm correction across the eight. PASS needs: improvement >= 2%, lower bound > 0 (Holm-adjusted p < 0.05), and at least 1,500 affected player-games and 300 games in the test; the same sign on 2024-25. Fewer than the minimum = THIN. Otherwise FAIL.
- Report for each: affected player-games and games in fit, choose, test, and 2026-27 separately.
- A PASS here is about minutes only. Whether it is not already in the price is Q2 and stays NOT PROVEN until the closing prop line says so.

## Step two (only if one or more PASS)
One simple model that finds combinations itself (gradient-boosted trees with depth 2, same features), judged on the same unseen 2025-26 games against the singles model. If nothing passes, it is not run, because there would be nothing for it to be compared against and the search itself costs a multiple-comparison penalty.

Memory: single process, under 1 GB, one job at a time (NBA recorder runs from 16:50Z).

## Amendment 1 (written 2026-12-25 before any model was run)
Reason: the 2025-26 and 2026-27 lineup files use ESPN player ids and there is no id-to-name table for them, so the injury-report names cannot be joined; the rest and coaching files also key differently. Rather than guess a mapping:
- Fit 2023-24 (all regular-season dates). Choose: 2024-25 games dated before 2025-02-01. Test: 2024-25 games dated 2025-02-01 or later, no refit. 2025-26 and 2026-27 are NOT RUN in this note.
- The error is measured only on the player-games where BOTH flags of the combination are on (the only rows where a product term can change anything). "Affected player-games" and games are counted on that same set. Minimums for PASS become 600 affected player-games and 150 games in the test split (the period is half a season).
- Combinations 5 and 6 apply to starters only (prior-10 mean >= 28 minutes). Combination 7's "top quintile" and 3's "short rotation <= 8" use fixed cutoffs from the 2023-24 distribution (reported in the results), not the season's own.
- Injury names are matched to player ids by exact lowercase name after removing punctuation and suffixes; the match rate is reported. Where a team has no report row for a date, nobody on it counts as out.

## Amendment 2 (written after the first run showed the pre-registered "short rotation <= 8" cutoff selects almost nothing)
The cutoff of 8 players was chosen without seeing the distribution (league mean 8.96, minimum 7.7). The combinations 3, 4 and 7 are therefore reported as written (THIN, 0 fit rows) AND with a bottom-quintile cutoff from 2023-24 (<= 8.67), labelled X3, X4, X7 and corrected as their own family of three. No effect size had been seen when this was added; the cutoff was changed because of counts alone. The first run also contained a bug that made the teammate-out flag zero everywhere (it ranked only players who played); it was fixed before the numbers below and is not a result.
