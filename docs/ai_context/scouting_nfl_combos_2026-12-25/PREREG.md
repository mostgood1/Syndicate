# NFL scouting-note combinations: rules written before any result (2026-12-25)

Same method as the NBA combinations (PR 459): combinations written first, fit early, test late by date, Holm correction, THIN is a valid verdict.

## Fresh vs seen
- Fit 2016-2021; choose (ridge penalty only) 2022; secondary 2023-2025 (SEEN: the N2 teammate-absent grades in PR 455 used 2022-2025 target and carry shares).
- **Primary test: 2026 weeks 1-16 (fresh for player and game-level combinations; it appeared only in the coaching N1 grade).** Regular season only. Ordered by season and week.

## Definitions (pregame only)
- Out = `report_status == "Out"` on the final pregame injury report row of that team and week (latest `date_modified`; the 2016 and 2017 files have none, so the last row in the file). Never actual inactives.
- Trailing numbers use the player's previous games in the same season (at least 3), mean of the last 6. Top receivers = team's top by trailing targets; top RB = trailing carries; QB1 = trailing pass attempts. An injured player keeps his trailing numbers, so he stays on the list.
- Favourite/underdog >= 7 points from the schedule file's spread (positive = home favoured). Closing total and spread are the schedule file's `total_line`, `spread_line`.
- Player baseline: mean of last 6 prior games' value of the outcome stat.

## Six combinations
1. Two or more of a team's top-5 receivers (WR/TE/RB by trailing targets) Out. Applies to the other top-5 receivers who play. Primary outcome: receiving yards. Singles: number of top-5 Out (linear).
2. Top RB Out x team favourite by 7 or more. Applies to the team's next RBs by trailing carries (ranks 2 and 3) who play. Primary: rushing yards. Singles: the two flags.
3. Top-2 receivers (WR/TE) Out x team underdog by 7 or more. Applies to the team's QB1 who plays. Primary: passing attempts. Singles: the two flags.
4. Team-level: both teams missing a top-2 receiver. Outcome: total points minus closing total.
5. Team-level: home QB1 Out and away QB1 not (the QB1 rule needs the trailing leader to be listed Out). Outcome: (home - away points) minus closing spread.
6. Two or more offensive linemen (positions OL, T, G, C) Out on the team's final report. Applies to QB1 who plays. Primary: sacks suffered. Singles: number of OL Out (linear).

## Verdicts
- Player-level: improvement in mean absolute error on the affected player-games, combination model vs singles model (same ridge, penalty chosen on 2022), cluster bootstrap by game (1,000 draws). PASS needs: improvement >= 2%, lower bound > 0, Holm p < 0.05 over the six, >= 300 affected player-games and >= 100 games in the fresh test, same sign in 2023-2025.
- Team-level: shift fitted on 2016-2022 flagged games, shrunk by n/(n+30); improvement = reduction in squared error of (line + shift) vs the line alone on flagged fresh games; PASS needs >= 2%, lower bound > 0, Holm, >= 60 flagged fresh games, same sign in 2023-2025.
- Secondary outcomes (other stats) shown, never graded. If nothing passes, NFL combinations are closed too.
