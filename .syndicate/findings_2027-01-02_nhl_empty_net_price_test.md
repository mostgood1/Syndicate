# NHL empty-net and period-edge price tests: plan (2027-01-02, written before the script runs)

Branch `claude/nhl-en-switch` will carry the empty-net refit SEPARATELY from PR 694's package (the package files and the 01-04 registration are not touched).

## Price test 1: a team up one late in the third
Situation: the first live-state row (`live_gameline_ledger`) with period 3, clock at or under the entry mark (10:00 left; a second entry at 5:00 left) and the score apart by exactly 1. Decision time = that row's `live_state_as_of` + 40 seconds; the price is the first quote from DraftKings or Fanatics captured at or after it (best price of the two), so the delay is recorded (quotes come every 1-3 minutes).
- Bet A: the leader at -1.5 (live spread quote on the leader's side, line exactly -1.5). Wins if the leader's regulation margin ends 2 or more (an OT win is one goal, so it cannot win).
- Bet B: the over at the live total line whose price is closest to even money. Graded on the final total; a game tied after regulation adds one goal for overtime or the shootout.
- Read: record, ROI at the quoted price with a game bootstrap, and the hit rate against the price's implied chance. CHOOSE <= 2026-11-15 only checks the sign; JUDGE 2026-11-16..12-13 carries the result. Alive only if the JUDGE ROI interval lower end is above 0 and the CHOOSE sign agrees. 12-14 on never read. One flat unit per game, no stake sizing.

## Price test 2: period edges
Situation: second or third period, 2:30 left (first ledger row at or under 150 seconds), any score. Bet: the live over at the main live total line (closest to even money), price 40 seconds later, graded on goals scored in the remaining time of that period only when it can be read from the play-by-play; the game total is also graded. Same read and same alive rule. A second read: goals in the last 2 minutes of a period against the book's own implied remaining goals (line minus goals so far, spread over the remaining clock).

## Also: pregame puck line with a higher empty-net rate
Re-run the 459 games' pregame -1.5 chance with empty_net_p 0.42 (no refit), compare with the no-vig pregame close -1.5 price: mean absolute gap before and after. Then refit the tie weight with the new rate (results only, CHOOSE, graded on JUDGE) before any switch is proposed.
