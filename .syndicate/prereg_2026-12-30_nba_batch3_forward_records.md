# Pre-registration: forward-only records, NBA slow-quarter under and star points under (written 2026-12-30, before any game from 2026-12-25 on was read)
Betting change: no. A record, not a bet. Both rules were shaped on 10-20..12-24 (NBA batch 3, `prereg_2026-12-30_blowout_like_hunt.md` addendum E): slow quarter under 28 games about +22%, star under 29 games about +17%, both with ranges including zero. Only games from 2026-12-25 on count here, graded on the SAVED quote log (no new recorder, no credits).
## Rules (frozen; identical to addendum E)
- **F1 slow quarter, UNDER:** NBA quarters 1-3, 3-6 minutes left in the quarter, fresh `totals` q1/q2/q3 under quote (`book_updated_at` within 60 s of the quote's `captured_at`) at a US sportsbook, quarter points so far / minutes played <= 0.75 x (quarter line / 12). State: ESPN summary play-by-play, 30 s lag. Book = the highest line. One record per game and quarter, first qualifying quote.
- **F2 star points UNDER:** Q4, lead >= 20, 6-12 minutes left, a player's live points line >= 15.5 and he still needs 3.0 or more to reach it (line minus his points so far), under price -150 or better; the player with the highest line, book = highest line. One per game.
- Reverse directions are NOT records (they were negative in the shaping data).
## Entry and grade
The book's first listed recorder poll at least 45 s after the trigger (within 5 min), at the line and price then standing; push void; official final box score (a player who does not play = void and counted). The exact-45 s return is logged beside it. Missing poll = MISS, reported.
## Read, pass, stop
- Read ONCE per record at 100 games or 2027-04-15 (end of the regular season), whichever is first. Weekly counts are descriptive. At the expected rate (about one game every two days each) a record is probably underpowered by 04-15; that is reported as underpowered, not as pass or fail.
- PASS: lower 95% game-clustered bootstrap bound (2,000 draws, seed 20261230) above 0 AND return >= +5% at the entry.
- STOP: return <= -20% over the first 30 games.
## How to read it
`python scripts/state_gap_hunt/nba3_extract.py 2026-12-25 <END>` (appends `q3.tsv`, `props.tsv`), `python scripts/state_gap_hunt/extract.py nba 2026-12-25 <END>` (ledger and heartbeat), `python scripts/state_gap_hunt/nba3_timeline.py`, `python scripts/state_gap_hunt/analyze3.py --forward`. Do not run the `--forward` read before the read date.
## Not claimed
No claim until the pass mark is met. E1 (blowout Q4 under) is not a record: it never triggers.
