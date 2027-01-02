# Forward paper record: NFL Q4 under when the lead is 24+ (written 2027-01-01 22:30Z, before any forward game)
Why: past seasons gave a lead, not a proof (2021-2024: 79 games +21.7% [+5.1, +38.4]; 2025: 26 games +50.3%; per season it swings from -0.4% to +49%). Free data, no spending: the live logger `nfl_q4_paper_log.py` (running since 2027-01-01, restarted 22:26Z to run until 2027-02-15) reads the quote log the fleet already keeps, read-only.
## What is logged (unchanged rule from prereg_2027-01-01_nfl_blowout_q4_under_paper.md)
First poll in Q4 with lead 17+ (kind Q4) and first poll with 5:00 or less left at 17+ (kind E4). Per US book: the under line and price standing at the trigger, and at the first recorder poll that lists the book at least 45 s later, with the delay. Fanatics is first in every table, then the median-line book, then the best other book (non-Fanatics, highest under line, then best price).
## Bands (by the lead AT the trigger)
MAIN: 24+. COMPARISON, logged and reported, never judged: 17-23.
## Judging (forward games only: trigger after 2027-01-01 22:30Z; backtest games never count)
Price = the DELAYED price (the first poll 45 s or more after the trigger), one bet per game, return per 1 unit staked, bootstrap over games. The trigger-time price is shown beside it for information only.
Decision price book: the median-line book for the verdict (Fanatics may not list every game; Fanatics is reported first and judged too once it has 25 or more games).
- Read at 40 forward 24+ games (kind Q4). Expect few: 24+ triggers were 26 of 285 games in 2025, so about 25 a year; 40 games needs about 1.5 seasons (this year's tail gives roughly 3 to 5).
- PASS: point at or above +5% and range above 0 on the 40 or more games, and the 17-23 comparison is not positive by a similar amount.
- FAIL: point at or below 0.
- Anything between: keep going to 80 games, then decide with the same marks.
- The last-5-minutes version (kind E4) is a second reading on the same games, not a second bet and not a second try.
Tries: this adds ONE registered test to the running count. The two-band split was picked after seeing data, which is why only forward games count.
## Known limits
Week 18 and playoff games can have resting starters or different incentives; it is logged as is. The logger uses a 30 s ESPN poll, so the trigger time can be up to 30 s late. If ESPN lags, the record still uses the recorder's own time for prices.
