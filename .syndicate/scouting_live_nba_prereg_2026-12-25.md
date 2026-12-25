# NBA live scouting notes: rules fixed BEFORE today's games (first tip 17:00Z; dated by its git commit)

Dating: the time of this rule is the git commit time of this file in the repo (.syndicate/scouting_live_nba_prereg_2026-12-25.md), not any time written in the text.

Purpose: pregame notes are already in the prop line (73-81% of the minutes shift is in the first stored line). Live is where a note and the price may separate. Today's NBA games count as clean forward data only if these rules and the capture fields exist before tip. Nothing here bets; a bet is considered only if grades A and B pass (below).

## Four live notes, thresholds fixed now
| id | Trigger (first time it becomes true in a game) | Claim (a number) |
|---|---|---|
| F | Foul trouble: a STARTER has >= 2 fouls by the end of Q1, or >= 3 before halftime, or >= 4 before the end of Q3 | His remaining minutes = baseline remaining minutes x the ratio fitted on 2019-20..2022-23 event logs for that trigger. Same ratio then applied to 2023-24+ without refit |
| R | Short rotation: at halftime, <= 8 players on a team have played >= 4 minutes | That team's starters' second-half minutes = baseline x ratio fitted on 2019-20..2022-23 |
| I | Early injury: a rotation player (>= 15 pregame expected minutes) leaves and is ruled out or does not return within 5 game minutes | Teammates' remaining minutes shift, named, by the with/without table built from stints |
| B | Blowout pull: lead >= 20 with <= 9:00 left in Q4 | Starters' remaining minutes = baseline x ratio fitted on 2019-20..2022-23 |
Baseline remaining minutes = the player's pregame expected minutes scaled by game time left, AND separately his minutes-so-far pace. Both are reported; a note must beat both.

## Grades (fixed)
- Trigger F is tested two ways: the MAIN test pools all three foul levels together as one note; the three levels (2 by end Q1, 3 before halftime, 4 before end Q3) are reported separately as extras and never rescue a failed pooled test.
- A (did the claim come true): remaining-minutes error of the claim at least 10% below BOTH baselines; n >= 300 triggers over >= 100 games, historical event logs first (2023-24 on is the test), forward games second. Cluster by game.
- B (was it already in the price): at trigger + 60 s, the live prop line for that player (points, rebounds, assists, PRA) moved toward the claim by >= 70% of the claimed stat change in the median trigger, with quotes <= 30 s old. If yes, no room.
- C (bet test), only for notes passing A and B: under (or over) at the quotable price at a named book after fees; MAIN yardstick: settled result at the next quotable price after the trigger (bet taken at that price after fees; edge = realized hit rate minus that price's no-vig implied probability, >= +1.5 pp, lower 95% bound > 0). SECONDARY, reported only: edge vs the last live line before the stat settles (closing live line), n >= 150 triggers with quotable prop lines over >= 60 games, forward dates only. Expect about 5 such triggers a day with prop quotes, so this takes about a month; say so, do not stop early on a good-looking week.
- Multiplicity: 4 notes, Holm. Every cut tried is reported. A THIN verdict is a valid result.

## What the recorders must capture, per live NBA game, from tip (fields, not code)
1. A snapshot at least every 15 s: wall-clock UTC, event id, period, clock_seconds, home and away score, the five on the floor for each team (player ids), per-player fouls and minutes played so far.
2. An event log with the wall-clock time we RECEIVED each item: substitutions, personal fouls (with player), timeouts, ejections, injury leave/return, with period and clock.
3. Live player prop quotes: player id, stat, line, over and under prices, book, the book's own quote timestamp AND our capture time. Every book we get, including DraftKings and Fanatics.
4. Live full-game total, spread and moneyline quotes with the same two timestamps.
5. Pregame inputs frozen at tip: each player's pregame expected minutes, the first and last pregame prop line per player, the injury report state.
6. A feed-delay field: our score/clock feed time vs the TV clock if any check exists (otherwise record "unmeasured").
7. After the game: the final box score (minutes, fouls) joined by player id.
Missing fields make a note ungradable; a game with gaps over 60 s in the snapshot is flagged, not dropped.

## Not claimed
No live note is shown as proven. The report page shows each with its record ("not graded yet" until A and B are written).
