# Pre-registration: the 5-point live alert, one main question per league (registered 2027-01-01 ~01:30Z)

Owner: Evaluation. Paper grading only. No alert, rule or bet changed. Amyn chose the 5-point cutoff; the app has sent phone alerts since 2026-12-31 6:49 PM CT (00:49Z 2027-01-01).

## What is already seen (NOT proof)
The season grade of this rule (`prereg_2026-12-31_basketball_gap_alert.md`, run 12-31 on 2026-11-09..12-30 saved readings) was read before this file. Its numbers for the main questions below are disclosed in `data_2027-01-01_alert5_season_main_and_splits.txt` and are **seen data**. The clean test is the alerts the app sends from 00:49Z 2027-01-01 on. Nothing in the reserved slates (men's college spreads, women's college totals from board date 12-22 on) is read.

## Main question, one per league (everything else is exploratory)
Full game, gap 5+ (our live number vs the median main line of >=3 US books, quotes <=300 s), lead under 20, first trigger per game and direction, entry at the line standing at the first quote at or after reading + 45 s; flat 1 unit; push void; ESPN final incl. overtime. Totals and spreads both count.
Books: the **middle book** (US book nearest the median), and **Fanatics for men's** as its own line. Which book an alert names is not stored in the alert log, so the middle book stands in for it until the alert stores its book. Quote rule: fresh = the quote's age <=120 s at entry (headline); "seen after the reading" (<45 s) reported beside it.
Leagues: NBA, men's college, women's college.

## Pass bar and reads
Per league: return >= +3% with 95% game-clustered bootstrap lower bound > 0 (2,000 draws, seed 20270101) on >= 100 games, on the middle book (men's also read on Fanatics: a Fanatics verdict needs >= 100 games). FAIL: >= 100 games and upper bound < +2%. Otherwise CAN'T TELL. First read at 100 games per league and not before 2027-01-15; then once a month. A league whose middle-book return is below -10% over its first 100 games is flagged to the coordinator at once.
Reported apart, not pooled into the main question: lead 20+ (the blowout rule), segments (half, quarter), gap bands 5-7, 7-10 and 10+, clock left, over vs under, lead under 10 vs 10-19, and late close-game unders (last 4 minutes, margin 8 or less). These are exploratory.

## Count of tries
Main questions: 3 (one per league), plus one Fanatics line for men's. Splits are exploratory and not corrected.
