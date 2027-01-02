# College live totals: pace when ahead (rules written before any result, 2027-01-02)

Basketball reason: a team that leads late in the second half runs clock, so the game's scoring slows, while the live total still carries the earlier pace. Some teams do this more than others, so the habit is taken from each leader's own prior games, known before the trigger.

Data: evaluation's men's recorder set (`~/hunt_1230`, 2026-10-20 to 2026-12-24), machinery from `scripts/state_gap_hunt/analyze.py` (first recorder poll with live state no older than 75 s; entry = the median-line book's quote at the first poll listing that book at least 45 s later, within 5 min; 4 or more US books on both sides; one bet per game; a push pays 0). Choose on games before 2026-12-15, judge on 2026-12-15 on.

Trigger: period 2, leader ahead by 10 to 19 (20+ excluded, already covered), 6:00 to 12:00 left. Bet UNDER.
- P1A: every trigger.
- P1B: P1A where the leading team has at least 3 prior games (before the trigger date) in which it led at half by 6+, and its average of (second-half total minus first-half total) in those games is below the median of the choose window.
- P1C: P1B and game pace so far (points per minute) in the top third of the choose window.
Three tries. Forward only if held-out return is positive with a 90% bootstrap interval above 0 and the choose window agrees.

## P2 press / turnover chaos (written before its result)
Reason: a pressing team that forces turnovers and a sloppy ball-handling team both add possessions, which the live total under-counts. Per team, last season's (2025-26 corpus) average of own turnovers per possession and turnovers forced per possession, halved and summed; game score = mean of both teams (names normalised the same way as the hunt code). Trigger: first qualifying poll, period 2, 12:00 to 18:00 left, any lead. Top third of the choose window (before 2026-12-15) -> OVER, same entry rule. One try.
