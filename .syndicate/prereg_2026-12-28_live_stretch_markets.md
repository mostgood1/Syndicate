# Pre-registration: live half and quarter totals after a run, fouls or a blowout (basketball owner, 2026-12-28)

Written 2026-12-28 evening, before any outcome for these rules was read. Saved data only; no new spending; nothing loaded on the live side. Request: Amyn via coordinator, "NBA and college basketball should be the priority. We need edges." Nothing here is a bet until it passes; the label stays "Not proven yet". The frozen NBA quarter pace rule is not touched.

## Common rules
- Prices: DraftKings over/under pair for the SAME segment total (men's college `h2`; NBA `q2`, `q4`), first pair captured at or after the spot tick and within 120 s of it. No pair, no bet. ROI uses actual American prices after the vig. Fanatics lists full game only, so it cannot be used.
- Spot: the first ledger tick with the stated clock at or below the cut, state age at most 120 s, quote age at most 60 s. Margin and every count are measured AT THE SPOT. One bet per game per rule.
- Outcome: the segment's points (ESPN period scores, overtime excluded for NBA quarters, counted in the second half for men's college); push is a void.
- Windows: NBA DEV 10-20..11-30, CONFIRM 12-01..12-25 (12-26 excluded). Men's college DEV 12-08..12-14, CONFIRM 12-15..12-21 (the 12-22 21Z flags belong to other registered reads and are not opened). Forward: games from 12-29, read once at 60 priced games.
- Statistic: mean return per bet, bootstrap by game (2,000 draws, seed 20281228), 95% interval. Pass: the CONFIRM lower bound is above 0, at least 60 priced games, same sign in DEV, and Benjamini-Hochberg q = 0.10 over the 5 rules below. Under 60 games THIN; under 30 not read. A rule whose DEV result has the wrong sign is dropped without a CONFIRM read.

## The five rules (count of tries: 5)
| id | market and spot | condition at the spot | side |
|---|---|---|---|
| S1 | men's college second-half total, 10:00 left in H2 | at least one team has 7 or more team fouls in H2 so far (bonus on) | over |
| S2 | men's college second-half total, 10:00 left in H2 | one team has outscored the other by 10 or more over the last 5:00 (a run) | under |
| S3 | NBA q4 total, 6:00 left in Q4 | lead of 20 or more | under |
| S4 | NBA q4 total, 6:00 left in Q4 | lead of 5 or less and both teams have 3 or more team fouls in Q4 | over |
| S5 | NBA q2 total, 6:00 left in Q2 | one team has outscored the other by 10 or more over the last 4:00 | under |

Direction is fixed above and not chosen from results. Foul counts and runs come from ESPN play-by-play (men's: the 2025-26/2026-27 corpus; NBA: the ESPN NBA pull in `scripts/collect_espn_nba_pbp.py`), never from the book's line.

## Counts first (no outcomes)
Before any outcome is read, `scripts/live_stretch_counts.py` prints, per rule and window, the priced games. A rule with under 30 priced games in CONFIRM is reported "not read" and waits for the forward window.

## Not tried (so the count stays honest)
NBA foul trouble on a named star (needs player-level fouls; separate pre-registration), bench-unit rules (needs lineups from substitutions), women's quarters and halves (no in-play prices recorded: DraftKings lists the full game only).

## Amendment 1 (2026-12-29 00:55Z, before any result of the wider rules; S1 stays closed and is not reopened)
Why the first counts were small (counts only, no outcomes): they used (a) one book (DraftKings), (b) our model ledger ticks with state age <= 120 s and quote age <= 60 s, and (c) the 12-08..12-21 window only, although men's second-half totals are quoted from 11-05 and by FanDuel, BetMGM and Bovada as well; NBA Q2/Q4 totals by DraftKings, FanDuel, Hard Rock, BetRivers, BetMGM, ESPN Bet and Bovada. Recounting from the raw quote logs, all those books, and ESPN's play-by-play clock widens the pool.
Four NEW rules, each a new try (family total with S1-S5: 9; Benjamini-Hochberg q = 0.10 over 9). Same conditions and directions as S2-S5, nothing tuned:
| id | market, spot | condition | side |
|---|---|---|---|
| W2 | men's second-half total, first play with 10:00 or less left in H2 | one team outscored the other by 10+ over the last 5:00 | under |
| W3 | NBA Q4 total, first play with 6:00 or less left in Q4 | lead of 20 or more | under |
| W4 | NBA Q4 total, 6:00 | lead of 5 or less and both teams have 3+ team fouls in Q4 | over |
| W5 | NBA Q2 total, 6:00 | one team outscored the other by 10+ over the last 4:00 | under |
**Spot and clock:** ESPN play-by-play (clock, scores, fouls, runs) for each game; spot time T = the wallclock stamp of the spot play. ESPN's feed can trail the live screen by 20-60 s, so no price is taken before T+30 s.
**Price:** every book that can be bet (DraftKings, FanDuel, BetMGM, Caesars, BetRivers, Bovada, ESPN Bet, Hard Rock, Fanatics; not Pinnacle or exchanges). A book qualifies only with a FRESH pair: a recorded over/under row pair for that segment captured in [T+30 s, T+150 s]; the log records changes only, so an unchanged price never counts as open. Bet at the best line for the bettor (lowest line for over, highest for under), ties by the better price; one bet per game. ROI at that actual American price after the vig.
**Outcome:** the segment's points from ESPN period scores (Q2, Q4 without overtime; second half includes overtime). Push void.
**Windows:** men's DEV 11-05..12-07, CONFIRM 12-08..12-21; NBA DEV 10-20..11-30, CONFIRM 12-01..12-25 (12-26 excluded). Forward: games from 12-29, read at 60 priced games. The 12-22 21Z onward college data stays unopened.
**Pass:** CONFIRM lower bound above 0, at least 60 priced games, same sign in DEV, BH q = 0.10 over 9; 30-59 games THIN; under 30 not read; a rule with a wrong-sign DEV is dropped without a CONFIRM read. Bootstrap by game, 2,000 draws, seed 20281229.
**Counts first:** `scripts/basketball_hunt/wide_counts.py` prints priced games per rule and window before any outcome is read.

## Amendment 2 (2026-12-29 01:10Z, before any W6 result): the blowout-under rule exactly as given to Amyn
**W6 (men's full-game total, blowout under).** First play in the 2nd half with 5:00 or less left (ESPN clock) where the margin is 20 or more. For each bettable book (DraftKings, FanDuel, BetMGM, Caesars, BetRivers, Bovada, ESPN Bet, Hard Rock, Fanatics) with a FRESH full-game over/under pair captured in [T+30 s, T+150 s] (T = the wallclock stamp of the spot play), implied more points = line - score at the spot. **The condition is on the price: bet the under only if implied more points is 21 or more** (taking the highest such line, ties by the better price); one bet per game. Actual price after the vig. Outcome: ESPN final total (overtime included), push void.
**Window and independence:** the discovery window is 11-05..12-07 (never read for this family). 12-08..12-21 was already read for the DraftKings-only B4 test (B4: margin 20+ under, DEV +35.4% on 33 games, CONFIRM +14.6% on 32, pooled +25.1%); it is reported as a descriptive extra and does NOT count as confirmation. Confirmation = forward games from 12-29, read once at 60 priced games. 12-22 21Z onward stays unopened.
**Pass:** discovery return lower bound (95%, bootstrap by game, 2,000 draws, seed 20281229) above 0 on at least 60 priced games; then the forward read passes on the same rule. 30-59 games THIN; under 30 not read. Count of tries in this family: S1-S5, W2-W5, W6 = 10; Benjamini-Hochberg q = 0.10 over 10.
**Counts first** (`scripts/basketball_hunt/wide_counts.py`), then the read.
