# Pre-registration: do the college live greens S2 and B1 pay at DraftKings / Fanatics prices? (written 2026-12-25 before any return was computed; betting change: no, read-only)

What I had seen before writing: the published hit-minus-fair results for S2 (+14.4 to +14.9 points, 12-08..12-21) and B1 (+9.5), the quote-log schema, one day's row counts, poll gaps
(about 80 s median) and the lag of our capture behind the book's own stamp (about 25 s median). No price-based return, win rate at a book price, or line move after a flag.

**Correction to an earlier finding.** `findings_2026-12-24_college_s2_b1_forward_and_tradability.md` item 5 says no per-book NCAAB/WNCAAB live quotes exist. They do: `<sport>_source/tracking/book_quotes/<date>.jsonl[.gz]`
holds 14 books in play (12-19 men's: 229,913 in-play rows, DraftKings 36,310, Fanatics 30,388), each with `book_updated_at`; `book_quotes_heartbeat/<date>.jsonl` holds every poll time.
So no paid recorder run is needed.

## Flags
- S2: ncaab, `spreads`, segment full, `priceable`, |edge_pp| >= 10, quote_age_seconds <= 30, first sighting per (event, team, team line).
- B1: wncaab, `totals`, segment full, `priceable`, |edge_pp| >= 12, quote_age_seconds <= 30, first sighting per (event, side, line).
- Raw ledger gap, so looser than the registered served-gap S2 (stated, not a change later).
## Price
- The bet is made at the first recorder POLL (heartbeat listing that event and that book) at least 30 s after `recorded_at`, on the flagged team/side, at whatever line and price that book then shows
  (its latest row captured at or before that poll). Unlike "next changed quote", a poll is not selected by the price having moved.
- The book must have written some row for that event in the 180 s before the poll; otherwise it is treated as suspended and there is no bet from it.
- PRIMARY = better of DraftKings and Fanatics (better line first, then price). Also each alone, delays of 0, 60 and 120 s, and "only if the line is no worse than at the flag".
- Flat 1 unit, push = 0, result from the ESPN final. Interval: bootstrap by game, 2,000 draws, seed 20261225.
## Windows
- MAIN 12-08..12-21 (slate dates). EARLIER 11-08..12-07, reported separately: the rules were found on part of it and the model has changed since, so it can only count against them.
- **12-22 onward is not read.** The loader refuses it; it stays for the registered 01-05 grade.
## Verdict per rule (two rules, so 97.5% intervals)
- PASS: MAIN mean return > 0 with its lower bound > 0, AND the one-bet-per-game version is > 0, AND EARLIER is > 0.
- FAIL: MAIN upper bound < +2%. OPEN otherwise.
## Checks that must hold or the run is void
- Betting BOTH sides of every flag's quote returns about minus the vig (-3% to -7%), so grading is not one-sided.
- Joined finals are consistent with the ledger's running score (no team's running score exceeds its final).
- About 10 flags read by hand, wins and losses.
## Scored separately, because being correct matters on its own
Win rate, the price's own chance (no-vig at the bet), and the model's stated chance, for the same bets.
