# NBA quarter-total pace rule: FROZEN before the Dec 26 2026 tips (committed 2026-12-25)

Found in-sample on 274 games, 36 sample dates (`scripts/nba_line_form_study.py`, results beside it). Nothing below may change; a change means a new rule with a new start date.
Graded on games that start on or after 2026-12-26 only (first tip that day). The Dec 25 and earlier games are the sample the rule came from.

- **Market:** quarter totals q1, q2, q3, q4 only. Not halves, not full game.
- **Books:** DraftKings (`draftkings`) first; if it has no qualifying quotes, Fanatics (`fanatics`). No other book.
- **Sample times:** wall clock, every 150 s starting 300 s after the first ESPN play, until the segment has under 240 s left.
- **Line used for the signal:** median over all books of each book's last over-side line for that quarter, books fresh (updated within 120 s, seen within 120 s of the update), at least 3 books.
- **Signal:** pace_excess = points in the last 5 game minutes - (line - quarter points so far) / (quarter minutes left) x 5.
  pace_excess >= +6 -> OVER. pace_excess <= -6 -> UNDER. Otherwise nothing.
- **One bet per game and quarter:** the first sample in that quarter that signals. No second bet in that quarter.
- **Execution price:** the chosen book's SECOND quote (by book update time) strictly after the sample time, posted within 300 s of the sample, with at least 90 s of the quarter left at the time we saw it. That quote's line and its over (or under) price. A pushed line is void.
- **Settlement:** the quarter's points from ESPN (overtime does not touch q1-q4).
- **Pass bar for the forward test (read mid-January 2027):** at least 150 bets in at least 60 games, return after the vig above zero, and the lower end of the 95% range (bootstrap by game, 2,000 draws) above zero. Anything less: record-only, no stake.
- **Return:** flat 1 unit per bet, American price as quoted; no vig removal; no line shopping.

## Addendum 2026-12-25 (a fact, not a rule change)
Fanatics has no NBA quarter-total quotes in our log (quarter books present: fanduel, draftkings, hardrockbet, betrivers, bovada, espnbet, betmgm, pinnacle), so "DraftKings, else Fanatics" means DraftKings only.
In-sample price check at DraftKings (scripts/nba_pace_rule_grade_results_2026-12-25.txt): the frozen rule loses to the vig (115 bets, 84 games, return -11.8% per unit, 95% range -30.0% to +6.3%);
taking the first quote after the signal instead of the second: 662 bets, 265 games, win 48.9% vs 53.3% break-even, return -8.4% [-15.0%, -2.0%]. The forward test therefore stays RECORD-ONLY (no stake) unless it clears the pass bar above.
