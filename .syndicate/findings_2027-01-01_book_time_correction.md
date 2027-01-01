# Correction: entry prices keyed on the time the book showed them (written 2027-01-01, counted as corrections, not new tries)

**Problem.** The quote log stamps a quote at `captured_at`, up to about a minute after the book showed it (`book_updated_at`). My graders priced the entry at reading + 45 s from what had been CAPTURED by then, so a price the book had already moved was still used. Found 2027-01-01 by comparing my women's blowout rebuild with the recorder's rows (Vanderbilt-Arkansas at BetMGM: book moved 192.5 -> 190.5 at 03:39:53Z, log captured 03:40:39Z).
**Fix.** `basketball_gap_alert_grade.py load_quotes(sport, timing="bua", only=...)` keys a quote on min(book_updated_at, captured_at); the samples scripts read `ENTRY_TIMING=bua` for ENTRY prices only. The SIGNAL side (our number, the consensus line at the reading) stays on captured time: that is what the system had seen at the moment. Rules and bars unchanged; both versions kept side by side and run on the same games (the quote and live logs now include 12-30/12-31 evening, so "old" below is a re-run on the same current data, not the earlier published figures).

## 1. Men's game-driven gap rule (registered both-gaps + 8-minute hold) by book, all dates 11-09..12-31 (430 games); check set 12-06..12-31 (150 games)
| | captured time (old) | book time (corrected) |
|---|---|---|
| middle book, all | +13.6% [+3.2,+23.5] | +5.7% [-4.4,+15.2] |
| middle book, check | +10.1% [-6.3,+27.5] | +6.1% [-11.4,+23.6] |
| DraftKings, all | +8.9% [-1.8,+19.4] | -1.0% [-11.7,+9.3] |
| FanDuel, all | +7.2% [-3.9,+18.3] | +4.6% [-6.5,+15.5] |
| Fanatics, all | +5.2% [-6.7,+17.1] | +1.6% [-9.6,+13.3] |
| TODAY'S rule (gap 5+ alone), middle book, all (1,125 g) | -3.8% [-9.5,+1.9] | -7.3% [-13.3,-1.3] |
Detail: data_2027-01-01_both_rule_booktime_compare.txt. Scripts: basketball_both_rule_booktime_compare.py.
