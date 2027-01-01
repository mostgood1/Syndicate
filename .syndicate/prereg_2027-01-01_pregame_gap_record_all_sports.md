# Pre-registration: our record when our pregame number disagreed with the line (shared grader, college football first)
Written 2027-01-01 ~11:45 CST BEFORE any result was read. Amyn: "we have a full season of OUR results" and "you should be thinking this way for ALL sports".

Question: when our published pregame number disagreed with the line, by how much and on which side, who was right, and at the price a bettor had?

Data: our published projections (`smartsim2_projections_<season>_wk*.csv`, one file per week, `generated_at` column) joined by game id to ESPN/CFBD finals; book quotes from the recorder log (change-only). A game counts only if `generated_at` is before kickoff and the quote exists. Weeks with no published file are not graded (no rebuilds mixed in).

Rules fixed now:
1. Spread bet: our margin vs the line; side = the side our number prefers. Total bet: over if our total > line, else under. Moneyline is graded separately with our win probability against the no-vig price (gap in probability points).
2. Gap = our number minus the consensus (median of fanatics, draftkings, fanduel, betmgm, caesars where present, at least 3 books) at the quote snapshot. Gap bands for spreads and totals: under 2, 2-4, 4-7, 7+. Side cells: spread favorite / underdog; total over / under. Bowls and playoffs (postseason games) are their own group, never pooled with the regular season.
3. Price snapshot: the last quote at or before the projection's generated_at (what a bettor saw when we published), with the close (last quote before kickoff) as a second view. Each bet is priced at the listed book's OWN line and price, Fanatics first, then DraftKings, FanDuel, BetMGM. Flat 1 unit, push void, game-clustered bootstrap 2,000 draws, 90% range.
4. Train/check split by date: train = games on or before the end of week 9 of the file set, check = later regular-season weeks. Bowls are not used to fit anything.
5. A cell HOLDS only if: train n >= 30 games, train return >= +5%, AND check n >= 30 games with return >= +3% and 90% lower bound > 0. Anything else is "not proven". A cell with a losing check (return < 0 and n >= 30) is "loses".
6. Accuracy: mean absolute miss of our margin and total against the result, beside the consensus line's miss, on the same games; difference with a game bootstrap range.
7. Every cell read is counted and the count is printed next to any result. With that many cells, about 1 in 10 would show a 90% lower bound above 0 by luck alone; a single passing cell is reported as "one of N".
8. A cell that holds gets a forward test registered; it is not an edge until the forward games say so.
