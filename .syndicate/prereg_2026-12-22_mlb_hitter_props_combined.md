# PRE-REGISTRATION: combined hitter-props information test (lane mlb-owner, 2026-12-22 ~23:15Z)

Written BEFORE the 07-16..09-27 hitter-props rows are looked at. Nothing about that window has been read by this lane.

**Motivation (already seen, in-window 05-28..07-12, regular season).** Hits, RBI, runs and total bases show w* 0.16-0.38 against the de-vigged book, none surviving Holm over 23 cells. They come from the same players and games, so they are ONE hypothesis, not four.

**Hypothesis H.** The sim's hitter-prop probabilities carry information beyond the de-vigged pregame book price.

**The single test.**
- Rows: regular-season (gameType R) priced rows for ``batter_hits``, ``batter_total_bases``, ``batter_rbis``, ``batter_runs_scored``, with a book quote retrieved before first pitch and a final outcome; sims are as-of (frozen or pregame-status). Excluded: ``batter_hits_runs_rbis`` (a sum of the four), ``batter_home_runs`` (one-sided quotes cannot be de-vigged).
- Grading window: **games 2026-07-16..2026-09-27 only.** The 05-28..07-12 window is the motivating sample and does not count.
- Statistic: pooled w* = argmin_w sum (y - (p_book + w(p_model - p_book)))^2 over all four markets' rows; game-clustered bootstrap, 2,000 draws, seed 7.
- **PASS** iff one-sided p(w* <= 0) < 0.05 AND the lower 95% bound of pooled w* > 0.05. One test, so no multiplicity correction; per-market w* are reported as descriptive only and can't rescue a fail.
- Minimum sample: 150 games and 3,000 rows, else the result is INSUFFICIENT, not a fail.

**If PASS:** January build = the hitter-props model improvement (default-off). **If FAIL:** move on to the level errors (starter outs, HR rate, count shape). A fail is final for this window; re-testing needs fresh games (2027).

**Blocker.** The window has sims (WSL ``~/asof_out_statsapi``) and results but NO book quotes on this PC (see findings 12-22 coverage). Grading needs historical hitter-prop quotes re-bought, 4 markets over 74 dates; cost not yet estimated and spending needs the user's OK. Without it the test can only be graded forward on 2027 games.
## AMENDMENT 2026-12-22 ~23:25Z (still before any 07-16..09-27 price is seen): sampling rule and cost

**Sampling rule (fixed now).** Sort the 74 as-of sim dates (2026-07-16..2026-09-27) and take every 3rd date starting with the first (index 0, 3, 6, ...): 25 dates, 327 games: 2026-07-16 2026-07-19 2026-07-22 2026-07-25 2026-07-28 2026-07-31 2026-08-03 2026-08-06 2026-08-09 2026-08-12 2026-08-15 2026-08-18 2026-08-21 2026-08-24 2026-08-27 2026-08-30 2026-09-02 2026-09-05 2026-09-08 2026-09-11 2026-09-14 2026-09-17 2026-09-20 2026-09-23 2026-09-26. 
No date is added or dropped after prices are seen. The pass rule, window and exclusions above are unchanged; 327 games clears the 150-game minimum.

**Cost, OddsAPI historical (published/measured billing: 10 credits per market per region per event, plus ~1 credit for each date's event list; the 10-09 buy of 19 markets x 985 games cost 186,984, i.e. 190 per game, which matches).** Not bought; no paid call was made.

| option | games | credits |
|---|---|---|
| all four hitter markets, all 74 dates | 985 | ~39,500 |
| hits + total bases only, all 74 dates | 985 | ~19,800 |
| four markets, the 25-date sample above (recommended) | 327 | ~13,100 |
| four markets, every 6th date (13 dates, floor) | 161 | ~6,500 |

Store any bought data under a permanent backed-up folder inside the data root, never `C:\tmp`.