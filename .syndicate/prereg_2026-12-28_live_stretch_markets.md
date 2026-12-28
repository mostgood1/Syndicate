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
