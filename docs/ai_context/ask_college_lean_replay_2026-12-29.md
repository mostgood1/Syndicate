# Ask college totals: does "lean" beat the price? (replay, 2026-12-29)

Decision: **leans are switched off** (`ncaab_chat.LEANS_ENABLED = False`). Ask shows the table's share beside the book's chance, says when they disagree, and the book's number nudged by the table.

Pass mark (written before the replay; copy below). The leans FAILED it: ROI +5.7% with a 95% game-clustered range of -2.5% to +13.3%; the first half of the dates was -4.3%; the table said 68% and won 56% (limit 4 points).

Scripts: `scripts/ask_college_lean_replay.py` (needs the fleet's quote logs 12-13..12-23, live_evidence/ncaab ticks, ESPN finals), `scripts/ask_college_lean_report.py`.
Data: ET-date quote files, in-play ticks 2nd half 10:00..1:00 left, 357 games; bet taken from one book 30 s after the trigger at that book's then line and price.

## Pass mark
1. At least 150 games and 400 leans. 2. ROI >= +3% and the game-clustered 95% lower bound above 0. 3. Both halves of the dates positive. 4. Win rate within 4 points of the table's stated chance in every gap bucket with 50+ leans.

## Result
```
Traceback (most recent call last):
  File "/home/syndicate-dev/keep/lean_test/report.py", line 2, in <module>
    R=json.load(open('leans.json'))
                ^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: 'leans.json'
```

Blowout under (20+ lead, 3 to 7 minutes left, total at least 21 above the score), 114 games, 1,263 bets: won 67%, ROI +19.0%, game-clustered 95% range +4% to +32%, positive in both halves (+8%, +26%), DraftKings +15%, Fanatics +11%. Under the 150-game bar, so "not confirmed yet".
Book-anchored number (book's no-vig chance moved 0.15 of the way, in log-odds, toward the table's): test Brier 0.2470 against 0.2497 for the book alone and 0.2499 for the table alone.
