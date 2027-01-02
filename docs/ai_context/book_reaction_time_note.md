# Book reaction time, first attempt (2027-01-02): what the saved data can and cannot show
Script `scripts/book_reaction_time.py`. Men's college 2026-12-29: 2,256 scoring events (2+ points between two ledger ticks), four books (Fanatics, BetMGM, DraftKings, FanDuel). Saved quotes and the live ledger only; no credits.

**Result: the naive measure does not work, and I am not reporting a table from it.**
1. A full-game live total does not move when an on-pace basket goes in (the points scored are already in the pace it was priced on). The median move of every book's line after a basket, five minutes out, is 0 to 0.33 points on the median 3-point event, so "the line did not follow the points" is the normal state, not staleness. A line moves when the game DEVIATES from pace.
2. "Did the line rise by 1.2 or more" shows a response in 43-52% of scoring events and 28-36% of ticks with no score at all (same test). The lines move about that much on their own, so the test cannot separate the reaction from drift.
3. The recorder polls every 80-126 s and the ledger every ~40 s, so even a clean measure only sees a reaction to within about two minutes.

**The measure that would work:** the gap between the book's line and a fair projection built from the game state (the edges thread's state-gap fit: gap = (line - score) - expected remaining points). How long a gap takes to close, by book and by sport (a half-life in seconds), is the reaction time. The fit already exists in scripts/state_gap_hunt on branch claude/project-thread-e4ss2z; I have not rebuilt or reused it, so I report no half-lives.

**A one-night fast poll, cost estimate (not verified with a probe):** the soccer and data notes put one bulk call for totals at about 1 credit per market per region. A 10-second poll over a 3-hour window is about 1,100 calls, about 1,100 credits for totals alone, about 2,200 with spreads. One sport's single night is enough to measure a half-life by book with a few hundred events. A 2-credit probe settles the per-call price before any of it.
