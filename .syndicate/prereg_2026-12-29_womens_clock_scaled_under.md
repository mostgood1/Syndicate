# Pre-registration: women's clock-scaled blowout under (R1-W) — written 2026-12-29 before the women's saved quotes were run on it

Women's college plays four 10:00 quarters, so the window is the 4th quarter.
Rule, one sentence: in the 4th quarter, at any moment with 3:00 to 7:00 left, when the leader is 20 or more ahead and the book's main full-game total is at least 3.8 points per minute left above the combined score, bet the UNDER at that book (one bet per game and book, the first such moment).
Rate 3.8 is the women's already-registered late-blowout rule's own (19 points at 5:00; prereg_2026-12-29_late_blowout_under_women_nba.md), carried over unchanged, not fitted. Required total above the score: 7:00 -> 26.6; 6:00 -> 22.8; 5:00 -> 19.0; 4:00 -> 15.2; 3:00 -> 11.4.
Execution, guard and grading: identical to the men's R1 (w6_scaled_validate.py; 5-minute marks plus three shifted grids; first poll >= 30 s later; fresh within 20 s or named; push void; ESPN official final; game-clustered bootstrap, 2,000 draws, seed 20261229).
The women's late-blowout under on its own quote log was +24.0% on 77 games [+0.7, +45.2] under the old trigger (a lead only); this check on the same season is NOT independent of that read. It is a no-look-ahead rebuild, not a confirmation.
Pass mark for a past season priced at snapshots (committed now): at least 300 qualifying games, lower 95% bound > 0, return >= +5%, at the DraftKings-or-best-of-`us` pooled verdict set with the update-age limit named by dated amendment after the women's step-1 check, before any pull.
No credit spent by this document.

## Amendment 1 (2026-12-29, after Amyn's step-1 check of 2026-02-01 snapshots, before any women's price is bought): verdict books and age limit
Step-1 raw output (`wncaab_history_probe/check_snapshot_2026-02-01T013000Z.json.gz`, 3 live games): live totals updated after tip-off at BetRivers, BetMGM and Fanatics; no DraftKings or FanDuel in that snapshot. Update ages at the snapshot: BetRivers 37 s (3 of 3), BetMGM 38 s (3 of 3), Fanatics 38 s (2) and 190 s (1).
Verdict set: BetRivers and BetMGM, pooled, one bet per game and book, game-clustered bootstrap, lines updated within 120 s of the snapshot. They are the books with the widest women's coverage in our own quote log (586 and 599 live games, 11-01..12-28) and both showed ~37 s ages in history.
Fanatics: read separately, information only. Our own quote log has no women's Fanatics lines, so the rule was never checked there, and one snapshot is too little to rest a verdict on. DraftKings, FanDuel and others: shown if present, information only.
Pass mark unchanged (>= 300 qualifying games, lower 95% bound > 0, return >= +5%); with two books the game count may fall short of 300 even if the return is good, in which case the result is reported as underpowered, not as a pass.
Cost unchanged: 24,760 credits (one call returns every book and every game at that snapshot; adding books does not add credits).
