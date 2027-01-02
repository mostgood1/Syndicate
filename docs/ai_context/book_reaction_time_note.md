# Book reaction time, first attempt (2027-01-02): what the saved data can and cannot show
Script `scripts/book_reaction_time.py`. Men's college 2026-12-29: 2,256 scoring events (2+ points between two ledger ticks), four books (Fanatics, BetMGM, DraftKings, FanDuel). Saved quotes and the live ledger only; no credits.

**Result: the naive measure does not work, and I am not reporting a table from it.**
1. A full-game live total does not move when an on-pace basket goes in (the points scored are already in the pace it was priced on). The median move of every book's line after a basket, five minutes out, is 0 to 0.33 points on the median 3-point event, so "the line did not follow the points" is the normal state, not staleness. A line moves when the game DEVIATES from pace.
2. "Did the line rise by 1.2 or more" shows a response in 43-52% of scoring events and 28-36% of ticks with no score at all (same test). The lines move about that much on their own, so the test cannot separate the reaction from drift.
3. The recorder polls every 80-126 s and the ledger every ~40 s, so even a clean measure only sees a reaction to within about two minutes.

**The measure that would work:** the gap between the book's line and a fair projection built from the game state (the edges thread's state-gap fit: gap = (line - score) - expected remaining points). How long a gap takes to close, by book and by sport (a half-life in seconds), is the reaction time. The fit already exists in scripts/state_gap_hunt on branch claude/project-thread-e4ss2z; I have not rebuilt or reused it, so I report no half-lives.

**A one-night fast poll, cost estimate (not verified with a probe):** the soccer and data notes put one bulk call for totals at about 1 credit per market per region. A 10-second poll over a 3-hour window is about 1,100 calls, about 1,100 credits for totals alone, about 2,200 with spreads. One sport's single night is enough to measure a half-life by book with a few hundred events. A 2-credit probe settles the per-call price before any of it.

## Half-life version: rule written 2027-01-02 ~06:30Z, BEFORE any result
Data: the edges thread's saved extracts (`~/hunt_1230/<sport>/ledger.tsv`, `quotes.tsv`, `finals_<sport>.json`; 2026-11 to 2026-12-29, nothing newer). Their fitted expected-remaining-points model is refit by me the same way (OLS per sport on train dates < 2026-12-15: remaining points per lead bucket x time bucket plus pace). No prices are bet; nothing is graded.
- State polls: ledger rows late in the game (last 40% for basketball, 56% for football), at least 1.5 minutes left, state age <= 75 s.
- Gap g(t) for a book = (its full-game total line standing at t - score) - expected remaining. A trigger is a poll where |g| >= 0.75 sd of the fit's residual on train.
- Closure(h) = how much of the trigger gap is gone h seconds later, signed toward zero, divided by the trigger gap. Horizons 30, 60, 120, 300, 600 s. Horizons under the recorder's 80-126 s poll spacing are shown but not counted as resolved.
- The projection has its own error, so absolute closure is partly that error. The test is therefore RELATIVE: each book's closure minus the median closure of the other three (Fanatics, BetMGM, DraftKings, FanDuel) on the same trigger, game-clustered bootstrap, 2,000 draws, seed 20270102, 90% interval.
- SLOW (a book in a sport): at the 120 s horizon its relative closure is at least 0.15 below the others, the 90% interval excludes 0, and its own median closure at 120 s is under 0.5; read on both halves of the dates (split at the median date), same sign in both. NOT SLOW (a sport): every book's median closure at 120 s is 0.5 or more (half-life at or under the poll spacing, which this data cannot resolve below). Anything else: CAN'T TELL.
- Order: men's college first, then NFL. Tries: 2 sports x 4 books = 8 reads, counted.

### Half-life result (`scripts/book_reaction_halflife.py`, run ~06:50Z; 8 reads: 2 sports x 4 books)
Men's college: 1,490 games with finals, 17,233 state polls, residual sd 9.4; NFL: 186 games, 42,024 polls, sd 8.7. Train dates before 12-15 fit the projection; data ends 12-29. Median closure of the trigger gap, and each book's closure relative to the median of the other three (90% interval; halves in the run output):
| sport | book | closure at 120 s | relative at 120 s | relative at 30 / 60 s (below poll spacing, n 40-90) |
|---|---|---|---|---|
| men's college | Fanatics | +0.28 | -0.12 [-0.14, 0.00] | -0.38 / -0.23 |
| | BetMGM | +0.30 | -0.13 [-0.18, -0.12] | -0.13 / -0.12 |
| | DraftKings | +0.28 | 0.00 [-0.11, 0.00] | 0.00 / (too few) |
| | FanDuel | +0.25 | 0.00 [0.00, 0.00] | -0.12 / (too few) |
| NFL | all four | +0.02 to +0.04 (+0.20 to +0.26 at 300 s) | 0.00 [0.00, 0.00] for every book and horizon | 0.00 |
Verdict by the rule fixed above: **no book is SLOW, and no sport is NOT SLOW (closure at 120 s is under 0.5 everywhere): CAN'T TELL in both.** BetMGM comes closest (-0.13, interval excludes 0, but not the -0.15 bar); Fanatics is slower than the others under a minute in men's college, but those horizons are below the recorder's spacing and small samples.
Reading: in NFL the four books move in lockstep (relative closure 0.00 in every cell), so no book has a stale line that another does not; the gap to our projection closes slowly for all of them, which says more about the projection (and lumpy live totals) than about any book. In men's college all four close about 30% of a big gap in two minutes. Where a one-night fast poll would help is therefore not shown: no sport has a book that is clearly slow against the others at the resolution we have. Recorded as a null, not a lead. Tries: 8.
