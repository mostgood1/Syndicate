# Pre-registration: clock-scaled blowout under (R1) — written 2026-12-29 before any past-season price was bought or read

Rule, one sentence: in the 2nd half, at any moment with 3:00 to 7:00 left, when the leader is 20 or more ahead and the book's main full-game total is at least 4.2 points per minute left above the combined score, bet the UNDER at that book (one bet per game and book, the first such moment).
Required total above the score: 7:00 -> 29.4; 6:00 -> 25.2; 5:00 -> 21.0; 4:00 -> 16.8; 3:00 -> 12.6.
Rate 4.2 is the registered W6 rule's own (21 points at 5:00). It was not fitted; the 3:00-7:00 window was widened after seeing W6, so 11-05..12-21 is a development window for R1.

Execution: first poll of that book at least 30 s after the qualifying moment; main line = over/under prices closest; fresh within 20 s or named in the ledger books_key; push void; price after vig.
History grid: Odds API snapshots are every 5 minutes, so history decides AND prices at the snapshot (price proxy; ~1/3 of live lines move within 5 min). Only this proxy can be tested in history.

Development-window result (this season, 11-05..12-21, own quote log, no look-ahead; .syndicate/data_2026-12-29_w6_scaled_validate.txt):
5-minute marks 594 bets / 234 games +24.2% [+12.2, +35.7]; three shifted grids +22.5%, +21.1%, +16.4% (lower bounds +10.9, +9.2, +3.0).
Weak spots: 6:00-7:00 left -0.4% [-24, +25]; margin 30+ +15.0% [-3.6, +33.7]; Caesars +8.0%; week 47 +16% [-10, +43]. Every week and every book with 30+ games positive.
Not proof: the rule shape was chosen on these games.

Pass mark (committed now): 2025-26 priced at snapshots, at least 300 qualifying games, lower 95% game-clustered bound above 0 AND return at least +5%; 2024-25 is an untouched second confirmation with the same mark, read once. One read per season; no rule change between them. Each fail is reported with its numbers.

## Amendment 1 (before any price arrives): grader frozen
`scripts/evaluation_feeds/basketball_history/w6_scaled_grade.py` is the grader for the 2025-26 snapshots. At a snapshot a game qualifies for a book when ESPN play-by-play at that moment shows 3:00-7:00 left in the 2nd half, a margin of 20 or more, and the book's total (last_update after tip-off) is at least 4.2 x minutes-left above the score. The bet is the under at the snapshot price; one bet per game and book (the first qualifying snapshot). The verdict uses lines updated within 120 s of the snapshot; 60 s and 300 s are shown for information only. Finals are ESPN's official score. Pass mark as above (>= 300 games, lower 95% bound > 0, return >= +5%). The ESPN timelines file used is built by w6_timelines.py; no rule or parameter changes after the first price is read.
