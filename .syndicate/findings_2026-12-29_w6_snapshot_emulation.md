# W6 at 5-minute snapshots: how many games survive (emulated free from this season's saved quote log; coordinator question 12-29)
Script `scripts/evaluation_feeds/basketball_history/w6_snapshot_emulation.py`; output `data_2026-12-29_w6_snapshot_emulation.txt`. Window 11-05..12-21, 390 blowout spots (first 2nd-half play <= 5:00 with margin >= 20). A price counts only if its line was re-recorded within AGE seconds of the 5-minute mark S (a stand-in for the feed's last_update age); score and clock come from the ESPN play at or before S, so price and state are lined up at S.
## 1. The registered rule moved to the snapshot (R0): first mark S >= T + 30 s; at S need clock <= 5:00, margin >= 20, line - score_S >= 21
- Of 390 spots x 10 books, a main line existed at the snapshot in 1,649 book-rows (age 120 s); still inside 5:00 with margin >= 20 at S: 1,344; **gap >= 21 at S: 47 bets in 24 games** (+47.0% [+8.9, +74.8]). Age 300 s: 123 bets, 50 games, +54.5% [+30.1, +75.0].
- That is 6% (age 120) to 13% (age 300) of the 390 spots, against 39% in the live version (152 games). Scaled to a season (1,937 triggers, x5): about 120 games (age 120) or 250 (age 300); both seasons ~240 / ~500.
- The shipped slot list would be graded wrongly if the condition were the gap at the TRIGGER: it picks 522 bets in 179 games here (+26.2%), but a bettor at S cannot know the line at S is still 21 over the score then. Only the gap at S counts.
## 2. A rule scaled to the clock (R1, NEW, chosen on this season): first mark with 3:00-7:00 left, margin >= 20, implied rate (line - score_S) / minutes left >= 4.2 points a minute (the registered rule's own 21 / 5:00)
892 bets in 246 games (age 120): +31.2% [+19.9, +42.3]; age 300: 1,138 bets, 256 games, +38.7% [+28.7, +48.9]. About 63% of spots qualify. Chosen and measured on the SAME season: development only, not evidence. Scaled to a season: ~1,230 games.
## Power (95% bound > 0; per-game SD ~100 points)
| rule | games per season / two seasons | P(pass) true +15% / +8% / 0% |
|---|---|---|
| R0, age 120 | ~120 / ~240 | one season 0.28 / 0.12 / 0.02; two seasons 0.64 / 0.23 / 0.02 |
| R0, age 300 | ~250 / ~500 | two seasons 0.91 / 0.43 / 0.02 |
| R1 | ~1,230 / ~2,460 | one season ~1.0 / 0.79 / 0.02 |
R0's pass mark (>= 300 games) is not reachable at age 120 even with two seasons.
## 4. Finer history
The provider's docs say historical snapshots are 5 minutes apart (5-minute spacing since 2022-09); nothing finer is described for featured markets.
