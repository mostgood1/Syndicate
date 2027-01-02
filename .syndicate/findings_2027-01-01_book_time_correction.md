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

**Correction to the correction (same day).** My first book-time version of the WOMEN'S blowout rebuild moved the signals to book time as well as the entries, which lets a rule see quotes the recorder had not yet captured. Fixed: signals stay on captured time; only entry prices use book time (`TIMING=bua` in basketball_womens_blowout_three_questions.py now does this). Corrected women's history: +36.4% at the alert, +32.1% at +45 s (66 games), not +27.0%. The men's both-gaps rule above and the 5-point alert below were built with entries-only book time from the start.

## 2. 5-point gap alert (full game, gap 5+, lead under 20, fresh quote), capture time re-run vs book time
| | capture time | book time |
|---|---|---|
| NBA middle | -7.6% [-24.5,+7.7] (111 g) | -16.1% [-32.3,+1.1] (107 g) |
| NBA best other | +3.9% (98 g) | +10.4% [-7.5,+27.0] (95 g) |
| Men's middle | -3.6% [-9.2,+1.9] (1,040 g) | -5.2% [-10.5,+0.3] (1,045 g) |
| Men's best other | +1.8% (923 g) | +1.6% (892 g) |
| Men's Fanatics | -11.1% [-17.3,-5.2] (824 g) | -10.2% [-16.7,-3.8] (788 g) |
| Women's middle | +9.1% [-4.2,+22.1] (164 g) | +8.9% [-4.1,+22.2] (165 g) |
| Women's best other | +18.4% [+4.2,+31.9] (147 g) | +18.7% [+3.6,+32.1] (147 g) |
| Women's middle, lead 20+ | +35.2% [+6.3,+60.5] (29 g) | +31.2% [+0.1,+58.1] (27 g) |
Conclusions unchanged: men's and NBA negative at the middle book, men's Fanatics negative, women's positive but fragile. NBA middle is the only full-game row that moves by more than two points and its interval was already wide. Files: data_2027-01-01_alert5_main_capture_time_rerun.txt, data_2027-01-01_alert5_main_book_time.txt.

## 3. Men's blowout bands by book (the page's record)
The page's men's blowout record comes from the POLL-BASED rebuild (late_rebuild_analyze.py, data_2026-12-30_rebuild_ncaab_blowout_45s.txt): its "executable" entry is the price standing at the first recorder poll at least 45 s after the trigger, and the log stamps each record at the poll that saw it, so it is not exposed to this error. Not re-run. My reading-grid rebuild (basketball_womens_blowout_three_questions.py SPORT=ncaab) moves little with entry timing: OTHER 20+ +32.0% (capture) vs +31.0% (book time) at +45 s on 230 games; Fanatics 20+ -13.8% vs -14.9% on 52 games. That rebuild's Fanatics sample (52 games) is much thinner and stricter than the poll-based one (273 games, +13.9%); the two are NOT reconciled. Forward recorder rows: Fanatics 5-3 (+5.6%) on 8 games at +45 s.

## 4. Record file
Two book-time versions, identical except `paused_rules` (B only): data_2027-01-01_alert_records_v1_booktime_A.json and _B.json. Rows: the 31 published row names kept; the largest changes versus the published file are NBA full middle -7.6% -> -16.1%, NBA quarters (16-31 games each, 15 to 24 point swings, intervals all include 0), men's 20plus (30 games, wide). Every men's and women's full-game under20 row moves by under 2 points.
