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

## RESULTS (2027-01-02; `scripts/nhl_en_price_test.py`, `scripts/nhl_en_pregame_pl.py`)
**Limit first:** the live ledger before 11-17 has no period clock (older v6 rows), so the CHOOSE window cannot place the "10:00 left" entry; every live price result is JUDGE only (11-17..12-13), so the rule "alive needs CHOOSE to agree" cannot be met: these are informational. Quotes arrive every 1-3 minutes, so the price "about 40 seconds later" was in practice 172 s on average (median 129 s).
- **Leader -1.5 live, up one at 10:00 left:** 19 of 58 won (32.8%) at prices implying 44.5%: ROI -27.7% [-53.7,+1.3]. At 5:00 left: 18 of 54 (33.3% vs 45.0%), -28.5% [-54.7,-1.2]. 7 games had no -1.5 line.
- **Live over at the main line, up one:** 10:00: 26 of 60 (43.3% vs 58.2%), -26.8% [-47.3,-4.0]; 5:00: 24 of 58, -26.8% [-49.6,-4.1]. The books already carry the empty-net burst; betting it loses. Nothing in live EN to bet from our side.
- **Period-edge over at 2:30 left (main line):** second period 73 of 153, -10.5% [-25.0,+4.7]; third period 14 of 31, -4.6% [-44,+36]. No pay seen; the third-period sample is too thin.
- **Pregame puck line, empty-net rate 0.3006 -> 0.42, no refit, 293 games with a +-1.5 close:** our home -1.5 chance 33.4% -> 35.1% (close 38.4%, result 35.8%); mean absolute gap to the close 5.34 -> 4.05 points (signed -5.06 -> -3.36). Brier vs result 0.22097 -> 0.22037 (-0.0006 [-0.0024,+0.0012]: cannot tell; close 0.21929). Model total 6.213 -> 6.245 (actual 6.290).
Reading: the higher rate moves our pregame puck line toward the market and toward results, and the total up a few hundredths of a goal. Next: re-fit rate and tie weight together on results (CHOOSE 10-07..11-15, JUDGE 11-16..12-13), then write the sixth switch on this branch only.
