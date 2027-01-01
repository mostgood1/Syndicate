# NCAAF number rebuild: pass marks (written 2027-01-01, before any result)

Lane `ncaaf-number-rebuild`. Everything stays OFF until Amyn has seen the result.
This file is written first so no mark moves after a number is seen. Any edit below
the line "RESULTS" is additive; an edit above it is logged in "Changes to marks".

## Data actually used (fleet `ncaaf_source/historical_truth`, read-only)

- Games 2023 to 2026 (regular season; 2026 postseason kept apart): final score,
  quarter scores, neutral site, conference, CFBD pregame Elo.
- Drives 2023 to 2025 (no 2026 until the ESPN summaries land): plays, yards, start
  yard line, clock, score at start and end, result.
- SP+ `sp_ratings_<Y>.json` is CFBD `/ratings/sp` for season Y. That is the
  season-FINAL rating, so it is usable only as a preseason prior for season Y+1,
  never inside season Y (look-ahead). Season 2023 has no prior (2022 absent).
- CFBD pregame Elo in the games file is dated per game (pregame), usable weekly.
- Closing lines: 2026 only (book quotes from 2026-10-01). No 2021/2022 data at all.

## Protocol

- Walk forward by week: a game in week w of season Y sees only games before it
  (weeks < w of Y, all of earlier seasons) plus a prior fixed before the season.
- Population: FBS vs FBS games, played, regular season. Postseason reported apart.
- Error: MAE of predicted margin (home minus away) and of predicted total,
  in points. Every comparison is paired on the same games. CIs: game-clustered
  bootstrap, 2,000 draws, seed 7.
- Tune on 2023 to 2025 only (parameters, feature choices, step keep/drop).
  2026 is a one-time check: after it is read, any further change turns it back into
  tuning data and the check is spent. The read is logged below.
- Slices reported EVERY time: both teams top 25 (proxy: both in the top 25 of the
  CFBD pregame Elo that week, until polls are fetched), power-conference games
  (both teams in SEC, Big Ten, Big 12, ACC), teams that have been winning big
  (home or away team's average margin before the game at least +14), and
  neither-team-power.

## Benchmarks held already

- B0: home-field constant only.
- B1: CFBD pregame Elo difference mapped to margin, slope fitted on prior seasons only.
- B2: prior-season SP+ difference (preseason only, fades out nowhere: the honest
  "what we knew in August" number).
- B3 (2026 only): the published sim, and the DraftKings close, from
  `read_ncaaf_pregame_vs_close.py` (margin +0.90 and total +1.64 points worse than
  the close, n=578).

## Pass marks

Step kept means: it beats the step before it on the tuning walk-forward (2023 to
2025 pooled, weeks 4 and later so ratings have games) by the amount below, and is
not worse in any single season by more than 0.10 points.

1. **Step 1, drive-based ratings.** Margin MAE at least 0.15 points better than the
   plain points-per-game ridge blend (the rebuild's own re-creation of what week 16
   does), bootstrap CI excluding 0. Must also not lose to B1 (Elo) on the pooled
   set; if it loses to Elo, Elo is the bar and the step is not enough.
2. **Step 2, joint schedule adjustment and fading preseason prior.** At least 0.10
   better than step 1, CI excluding 0. Conference strength is a fitted term, not
   hand-set. The prior must reach zero weight by week 10.
3. **Step 3, totals as pace x efficiency.** Total MAE at least 0.25 points better than
   step 2's total, and the winning-big slice must improve (the bias there falls by
   half or more). If it does not, totals stay as they are.
4. **Step 4, who is playing.** Counts only if starting-quarterback changes improve
   margin MAE on the games where the quarterback changed by at least 0.5 points,
   with at least 100 such games; no harm (within 0.02) on the rest.
5. **Step 5, market-informed.** Only judged where lines exist. Final = close + w *
   (ours minus close). Passes only if the lower end of the w CI is above 0 AND the
   blend beats the close by at least 0.10 points of MAE with the CI excluding 0.
   Until past lines are fetched this is judged on 2026 alone and is reported as
   thin, not as a pass.

Pure-number marks against the close (2026, n about 578, read once):
- Margin gap to the close at most +0.30 (from +0.90). Total gap at most +0.60
  (from +1.64).
- Each weak spot (both top 25, power conference, winning big) at most +0.60.
- "Adds anything beyond the line" is step 5's mark, not this one.

Not a pass, stated now: a lower MAE than the current sim on 2026 alone, a
step that wins only one season, or a result that depends on a tuned constant
picked after looking at 2026.

## Changes to marks

(none)

## RESULTS

(none yet)
