# NBA combinations, second pass: rules written before any result (2026-12-25)

Why a second pass: pass 1 (PREREG.md, PR 459) had one fit season, 70% injury-name matching and mostly thin counts; it found nothing but could not have found much.

## Fresh vs seen data (be exact)
- SEEN in pass 1 (minutes only, other flags): 2023-24 and 2024-25.
- NEVER LOOKED AT by any model or table: 2019-20 to 2022-23 and 2025-26. The primary test is **2025-26 only (fresh)**.
- Fit 2019-20 to 2022-23. Choose (ridge penalty only) 2023-24. Report 2024-25 as a secondary check (seen, so it cannot make a PASS on its own). 2026-27 is not used.
- Everything is by date. Regular season only.

## Definitions
- Teammate out: from the box score. A player who was in a team's top-4 by trailing-10-game minutes (previous games that season, ranked before the game, including players who are absent) with trailing mean >= 20, and who has 0 minutes in the game, is "out". This ASSUMES the absence was known before tip (it includes coach's decisions and in-game exits before playing). It is not the injury report.
- Back-to-back: the team played the previous calendar date (computed from the game dates in the files).
- Expected margin and total: the closing line in our files (2019-20..2024-25 from the offline odds database, unlicensed, offline use; 2025-26 from the ESPN closing lines).
- Player baseline: mean of the player's previous 10 games (at least 5 that season), rotation = baseline minutes >= 15.
- Outcomes for players: minutes, points, rebounds; assists only through 2024-25 (the 2025-26 lineup source has no assists). Primary outcome per combination is named below; others are reported, not graded.

## Six combinations
1. Two or more of the top-4 teammates out together (own player present). Compared against the single-note model "number of top-4 teammates out" (linear). Primary outcome: points.
2. A top-2 teammate out x back-to-back. Singles: the two flags. Primary: minutes.
3. Big favourite (expected margin >= 10) x back-to-back, starters (baseline minutes >= 28). Primary: minutes.
4. Coach who pulls starters early in blowouts (prior pull time in the earliest third of 2019-20..2022-23 team-games) x big favourite (>= 10), starters. Primary: minutes.
5. Both teams missing a top-2 player (box-score absent). Team-level: game total points minus the closing total. Question 2 directly.
6. Home team missing a top-2 player while the away team is not. Team-level: home margin minus the closing expected margin. Question 2 directly.

## Verdict rules
- Player-level (1-4): improvement of the mean absolute error of the primary outcome, combination model vs singles model (same ridge, penalty chosen on the choose split), on rows where the combination flag is on, fresh test only. PASS needs: improvement >= 2%; cluster-bootstrap (by game, 1,000 draws) lower bound > 0; Holm over the six; >= 500 affected player-games and >= 150 games in the fresh test; same sign on 2024-25.
- Team-level (5-6): shift = mean of (actual - line) on flagged games in the fit seasons, shrunk by n/(n+30). Improvement = reduction in the squared error of (line + shift) vs the line alone on flagged test games. PASS needs: improvement >= 2%, lower bound > 0 (bootstrap), Holm over the six, >= 150 flagged fresh games, same sign on 2024-25. (500 is not reachable for rare team flags in one season; below 150 = THIN.)
- Secondary outcomes (the other of points/minutes/rebounds/assists, and the other half of 5/6 such as margin vs total) are shown and never graded.
- If none passes: NBA combinations are closed, and the same method is run once for the NFL. The model that finds combinations by itself runs only if at least one passes.

Memory: one process, under 1 GB, nothing started while the NBA recorder is the larger load.
