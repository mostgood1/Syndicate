# Pre-registration: forward test of six board-record leads
Written 2026-12-30T19:41Z (1:41 PM CST; commit 06fb5c2e7), before any game of the 12-30 night slate is graded and before any row dated 12-30 or later was read. Owner: Evaluation. Status: registered, nothing loaded, no betting change (display and grading only).

## Where the leads came from (and why the bar is high)
The suggested-set record for board dates 12-02..12-29 (held-back slates excluded) was cut into 74 cells (sport x market x phase, 30+ games each): `data_2026-12-30_board_record_cells.csv`. The whole set is -1.84% [-2.91, -0.85] over 87,654 bets and 1,990 games. No cell had a lower 95% bound above 0 (about 2 of 74 would by luck). Six cells were positive in BOTH halves of the month (split 12-15):

| lead | games | return 12-02..12-29 | half 1 / half 2 |
|---|---|---|---|
| L1 nba h2h pregame | 110 | +12.6% [-3.6, +29.8] | +17.7% / +10.6% |
| L2 nhl h2h live | 117 | +8.3% [-9.7, +29.9] | +10.2% / +6.5% |
| L3 nfl passing tds pregame | 48 | +8.8% [-11.9, +30.1] | +5.4% / +13.1% |
| L4 ncaab spreads pregame | 130 | +8.1% [-8.1, +24.0] | +5.0% / +15.7% |
| L5 nba player_rebounds_assists pregame | 167 | +5.1% [-3.0, +13.4] | +7.4% / +3.6% |
| L6 nba h2h live | 167 | +3.5% [-1.8, +9.3] | +2.0% / +4.8% |

They were picked after looking at 74 cells, so the best of them is expected to shrink. This month is SEEN data: it is a lead list, not evidence. Men's college spreads from 12-22 on are held back and are not in L4's numbers.

## What counts
- Source: the suggested-set grader (`scripts/grade_suggested_set.py`), one graded row per identity, first sighting only, board dates 2026-12-30 onward, rows whose sighting time is after this file's commit. Cell = sport | market | phase exactly as in the CSV (alt lines included as in the CSV). Phase is the row's own phase label.
- Unit: flat 1 unit per bet at the row's recorded price. Pushes count 0. Game-clustered bootstrap, 2,000 draws, seed 20261231.
- Two records per lead, both read: (a) the row's own book and price; (b) FANATICS: only rows where Fanatics' quote for the same bet (same event, market, line, side) was in force at the sighting with age <= 120 s, graded at Fanatics' price. Fanatics is the primary book, so (b) decides whether a lead is bettable for Amyn; (a) is reported beside it.
- Every row is counted; no row is dropped after the result is known. A cell with no Fanatics quote on most rows is read as "not bettable at Fanatics".

## Minimums and the pass mark
- Read a lead only at 100 games in its own cell for record (a); for record (b), 60 games. L3 (NFL) cannot reach these before the season ends: it is read at season end as INSUFFICIENT unless it reaches 40 games, and is never called proven on fewer than the minimum.
- Pass (all must hold): return >= +3% AND the one-sided lower bound above 0 at 99% (allowing for six leads, 0.05/6 = 0.8%, rounded to 1%) AND at least one half-sample positive when the forward games are split at the median game.
- Pooled read of L1-L6 at the same time: the six leads together must have a 95% lower bound above 0. A lead may pass alone and the pool fail; say both.
- A pass means "worth a staged real-money trial", not proven; any trial or display of a label is Amyn's call.
- Fail: lower bound below 0 at the minimum, or return < +3%.

## Stop rules
- Drop a lead after its first 40 games if return <= -15% (record (a)).
- Read at the minimum, or on 2027-03-15 whichever is first; whatever the count is on that day is stated with its interval. No extension to rescue a lead.

## What can go wrong
- The recorder only writes a line at its first sighting per (board date, phase); the 87,654-row month carries the same limit.
- The price may not have been bettable at the first sighting; the freshness check of 12-30 (`data_2026-12-30_board_record_join.txt`) says how often. Records (a) and (b) use quotes as logged, nothing is simulated.
- Counting: this registration adds six tests to the 74-cell pool; if any further cell is added later it counts as a new try with its own correction.
