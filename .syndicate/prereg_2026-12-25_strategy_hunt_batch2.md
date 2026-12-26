# Pre-registration, batch 2 (2026-12-25, written before any of these results; betting change: no, read-only)
Already seen: batch 1 (S2/B1 at DraftKings/Fanatics prices: most of the published gap is a flag line the two books were not offering). Data stops at 12-21; later games stay unread as the final test.
Common: DraftKings/Fanatics prices at the first poll >= 30 s after the signal (live) or the last quote before start (pregame); flat 1 unit; bootstrap by game, 2,000 draws; Holm across the tests inside each block.

## A. Does our live college model add anything to the book's price? (the "start from the price" model)
Men's and women's, full spreads and totals = 4 tests. One snapshot per game per 4-minute block (first ledger row with a model mean, state age <= 120 s). x = (model mean - book line) / sd, sd = 11 (margin) or 13 (total) x sqrt(minutes left / 40), clipped to +-3.
Fit logit(P) = logit(book no-vig) + b x on 11-08..12-07, test on 12-08..12-21. PASS: train b > 0 with z > 2, test log-loss gain over the book's own chance with lower bound > 0 (Holm). It PAYS only if bets with P x price > 1.02 return > 0 with lower bound > 0.
## B. Where is the book's favourite most right, and does it pay?
Pregame moneylines, last DraftKings/Fanatics quote within 60 minutes before start, 10-13..12-21, nba, nfl, ncaaf, ncaab, wncaab. Bands of no-vig chance: 50-60, 60-70, 70-80, 80-90, 90+. Report win rate, stated chance, return on the favourite and on the underdog.
PASS for "right" = win rate within the interval of the stated chance; PASS for "pays" = return lower bound > 0 (Holm over the 5 pooled bands). Sports are descriptive.
## C. First-half college lines (men's, women's), pregame
Consensus = mean of >= 3 OTHER books' last quotes before start. Signal: DraftKings or Fanatics first-half spread or total is >= 1.0 point better for a side than the consensus line. Bet that side at that book's price. Result from ESPN first-half scores. 4 tests (sport x market).
PASS: return lower bound > 0 with >= 100 bets. Split small-conference (neither team in ACC, Big 12, Big Ten, SEC, Big East) reported beside it. Same rule on full-game lines as the comparison.
## Forward rule registered from batch 1 (graded once with the 01-05 grade)
S2X: an S2 flag (raw gap >= 10, quote <= 30 s, first sighting) where DraftKings or Fanatics, at the first poll >= 30 s later, shows the flagged line or better for the flagged team. Bet at that price. Slates 12-22..01-04. PASS: return > 0 with 95% lower bound > 0 on >= 60 games; FAIL: upper bound < +2%; otherwise OPEN, repeat weekly to 02-01. B1X: the same for B1.

## Added after batch 2 results, before the results below
### A2. Same price-anchor test on the other live models (written before any was run)
nba, nfl, ncaaf; full spreads and totals = 6 tests. Same snapshot, price and fit rules as A; sd (margin/total) nba 12/18 over 48 min, nfl 13/13 and ncaaf 16/16 over 60 min. Train = slates before 2026-11-22, test = 11-22..12-21. Same pass rule, Holm over 6.
A price counts only if re-recorded within 20 s of the poll ("fresh"): batch 1 showed that a price the log leaves standing can be a closed market, and those look falsely good.
### Forward rule W1 (women's live totals, start-from-the-price), graded 01-05 and weekly to 02-01
wncaab full totals; first ledger row per 4-minute block with state age <= 120 s; |x| >= 0.5 (definition in A); bet the model's side at DraftKings at the first poll >= 30 s later, only if DraftKings' line is
fresh (<= 20 s) or named for that line in `books_key` of a ledger row 20 s before to 75 s after the poll. Slates from 12-22. PASS: return > 0 with 95% lower bound > 0 on >= 100 games; FAIL: upper bound < +2%; OPEN otherwise.

## Batch 3 (written before any result below; A2 is read: nba no, ncaaf no pass)
### A3. Pregame college sim against the book's pregame price
ncaab, wncaab; full and first half; spreads and totals = 8 tests. x = (sim mean - book line) / sd (full 11/15, first half 8/10), clipped +-3; price = last DraftKings/Fanatics quote after the sim's `computed_at` and before start. Train slates before 12-01, test 12-01..12-21. Same fit and pass rule as A, Holm over 8.
### D. NBA alternate player lines: which rungs are most right, and do they pay?
DraftKings and Fanatics alternate OVER rungs, last quote before tip, slates 10-23..12-10 only (12-11..12-24 stays closed as another thread's final test). Bands of the raw price chance (1/decimal): under 20, 20-40, 40-60, 60-75, 75-85, 85-92, 92+. One row per player, market, line at the better of the two prices; player who did not play = void. Result from ESPN box scores.
Report hit rate, price chance and return per band; interval clustered by game. "Pays" = return lower bound > 0 (Holm over 7). Also by market for the 75+ bands, descriptive.

## Batch 4: "what else behaves like women's live totals?" (written before any result below)
Seen first (counts only): women's in-play prices exist for full game only (DraftKings), so women's halves, quarters and team totals CANNOT be tested; no team totals are recorded for men either. DraftKings men's first and second half: 2,135+ games each.
Prices: DraftKings, fresh (<= 20 s) at the first poll >= 30 s after the snapshot. Snapshots, clip, fit, windows (11-08..12-07 / 12-08..12-21) as in A. Holm over the 9 tests. A market is "like women's totals" only if b > 0 with z > 2 in BOTH windows; it pays only if the return's lower bound > 0.
1-2. Men's second half spread and total, in period 2: our number = full-game mean minus the first-half score. sd 11 / 13 x sqrt(minutes left / 40). Overtime counts in the second half (assumed book rule).
3-4. Men's first half spread and total, in period 1: our number = score now + (full mean - score now) x (minutes left in half / minutes left in game). Same sd form on minutes left in the half.
5-6. Men's full-game spread and total where neither team is in ACC, Big 12, Big Ten, SEC or Big East.
7-8. No model: DraftKings' own full-game line minus the first-half score, against its second-half line (x = difference / sd).
9. NHL live full-game total, our model mean, sd 2.3 x sqrt(minutes left / 60), train before 11-22, test 11-22..12-21.

## Batch 5: does a book's second-half line lag its own full-game line? (written after an exploratory look, before the runs below)
Already seen, so NOT evidence: batch 4 tests 7-8 at the 4-minute snapshots with no delay (totals |x| >= 0.2: 112 bets, .652; spreads 133 bets, .617). They prompted this.
Rule H2L: once the first half is over, at any poll where the same book's full-game line and second-half line are both fresh (<= 20 s), gap = (full line - first-half score) - second-half line, in points. If |gap| >= 1.5, take the second-half side the full-game line points to, at the first LATER poll >= 30 s after, at the line then shown, only if that line is fresh. First signal per game, market and side. Overtime counted (assumed book rule); also shown without overtime games.
Runs: men's college at DraftKings (the same games as the look, but delayed); at BetMGM, Caesars, BetRivers, FanDuel, Bovada (same games, other prices); NBA at DraftKings (new games, slates 10-20..12-10).
Controls: the opposite side; and the full-game line bet the other way (if that wins instead, the full line is the slow one). Gaps of 1.0, 2.0, 3.0 shown as a dose check.
Real only if DraftKings men's delayed return > 0 in both halves of the dates AND the NBA or the other-book runs agree in sign. It is not called proven without the forward read (slates 12-22 on, graded 01-05, same rule, PASS = lower 95% bound > 0 on >= 60 games).
