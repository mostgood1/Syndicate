# Pre-registration: forward test of the men's blowout under — written 2026-12-30 ~04:08Z (10:08 PM CT 12-29), before any 12-30 game starts

12-29 and earlier (including the live log of 12-29, 19-3 across books) do NOT count toward this test. It was not registered beforehand.
Counted games: men's D1 games with ESPN US game date 2026-12-30 or later. Source: our own live quote log and ledger, ESPN play-by-play, ESPN official final (overtime included). Sportsbooks only (no Kalshi, Polymarket or other exchanges).

## 1. Rule (identical to the Ask flag as corrected, rule frozen)
Men's, 2nd half. At a recorder poll of a book, the game qualifies for that book when ESPN shows 3:00-6:00 left, a lead of 20 or more, and the book's main full-game total (line whose over and under prices are closest) is at least 4.2 points per minute left above the combined score, with the under priced -125 or better at the trigger. The line must be fresh: re-recorded within 20 s of the poll, or named in the ledger's `books_key` (this stands in for the flag's "under 60 s old"; our log is change-only and has no book update time). First qualifying poll per game and book. Nothing in overtime.
Last season's grade of the same rule (history, not forward): Fanatics 3:00-6:00, age < 60 s, price >= -125: 156 games, +16.4% [+1.5, +31.7]; lead 20-29 -0.6% [-19.2, +17.0] (97 games); lead 30+ +44.5% [+22.3, +63.7] (59 games).

## 2. Four records, one row per game and record
- **FANATICS**: the first qualifying poll at Fanatics. Split lead 30+ and lead 20-29.
- **OTHER BOOKS**: at the first poll where any non-Fanatics sportsbook qualifies, take the qualifying book with the HIGHEST total (ties: best under price, then book name alphabetical). One row per game. The choice is fixed by this rule at that poll, not by outcome. Split lead 30+ and lead 20-29.
The four records are graded separately: Fanatics 30+, Fanatics 20-29, Other 30+, Other 20-29. The lead is the lead at the qualifying poll.
Entry, headline return: the executable one. Enter at that book's first recorder poll at least 45 s after the trigger, at the line and price then standing (it must still be fresh). If the book has no fresh quote within 5 min of the trigger the row is a MISS (reported, counted as no bet). Return at that entry is the verdict number. Return at the trigger moment is shown beside it.

## 3. Pass mark, minimum games, read date, stop rule
- Read ONCE per record, when the record reaches its minimum games or on 2027-03-15, whichever is first; weekly looks are descriptive only and change nothing.
- Minimum games (qualifying rows, MISSes excluded): Fanatics 30+ 40; Fanatics 20-29 60; Other 30+ 60; Other 20-29 100.
- PASS for a record: lower 95% game-clustered bound (bootstrap, 2,000 draws, seed 20261230) above 0 AND return >= +5%, at the executable entry.
- A record that has not reached its minimum by 2027-03-15 is reported as underpowered, not as a pass or a fail.
- STOP: if any record shows return <= -20% over at least its first 30 games, the flag stops recommending that record until Amyn decides; this is checked at the weekly look but acts only through Amyn.
- Fanatics is a verdict book; Fanatics 20-29 is the record on trial (history +- zero), Fanatics 30+ the claim.

## 4. Was the price still there?
For every row: the book's first recorder poll at least 30 s and at least 60 s after the trigger, with that poll's line and under price. "Still there" = line equal or higher than at the trigger AND under price not worse than 15 cents of the trigger price (for example -125 to -140 still counts). Report the share still there at 30 s and at 60 s, the share MISS, and the return with those rows only (a selected subset, labelled) beside the headline.

## 5. What is NOT claimed
This is a test of the flag as Amyn will see it, in one season. A pass is not a promise; the history is last season at 5-minute snapshots.

## Amendment 1 (2026-12-30 ~04:10Z, before any 12-30 game): real line age
Correction: the quote log DOES carry `book_updated_at` on every sportsbook quote (Fanatics, BetMGM, DraftKings: 0 null in 12-29's file; null only for Kalshi), plus `captured_at`. The ledger also carries `quote_updated_at` and `quote_age_seconds`.
Line age for this test = the poll's `captured_at` minus the latest `book_updated_at` recorded for that book's main line, and it must be under 60 s (the flag's own limit). This replaces the 20 s re-record / books_key stand-in written above. A line whose latest record is older than 60 s at the poll is not qualifying.
Everything else is unchanged.
