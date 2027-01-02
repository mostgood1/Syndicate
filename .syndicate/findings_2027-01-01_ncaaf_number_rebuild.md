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

### R1 (2027-01-01 ~18:00Z): what production uses; first walk-forward read; 2026 same-games table

**Production (read from `generate_smartsim2_ncaaf_projections.py` and the week-16 blend artifact).** Not points per game.
A prior-centred ridge: prior = last season's SP+, observations = CFBD per-game PPA (garbage time excluded) x beta 44.5,
k=2.0 games. Week 16 is built from games through week 15, about 87% current season. The per-game PPA values are fetched
live and are NOT saved on disk, so production cannot be replayed for 2024/2025. Week-16 ranks (blend / 2025 SP+ / Elo):
Wake Forest 4/48/5, Texas 18/20/6, Louisiana Tech 46/78/68, Memphis 62/45/37. Final-2026 SP+ has seen every game and is
description only, never evidence.

**Walk-forward 2024+2025 (FBS v FBS, weeks 4+, n=1,229 common games), margin MAE:**
Elo 12.86 / 12.42 (2024 / 2025); points ridge 12.94 / 12.71; drive-based target 12.96 / 12.92 (totals worse: 13.4 v 12.5,
target drops garbage-time points that still count in the final total, to be fixed in step 3); ridge + Elo-fed fading prior
+ conference term 12.84 / 12.50 (points) and 12.78 / 12.52 (points/drive mix).
- Step 1 (drive target vs points): no gain on margin, worse on total. FAIL on the written mark.
- Step 2 (prior + conference) vs plain points ridge: -0.18 [-0.32,-0.03], winning-big slice -0.38 [-0.71,-0.05];
  both-top-25 and power-vs-power slices not separated from 0. Passes the 0.10 bar on the pooled set. NOT yet cross-season
  checked (tuned on the same two years).
- Step 2 v Elo: +0.01 [-0.20,+0.21], a tie. 50/50 average of the two v Elo: -0.09 [-0.19,+0.02].

**2026 same-games table (DK close, n=560 FBS v FBS, weeks 5-15; Elo uses only games before each week; the tuned model is NOT read on 2026):**
MAE margin: close 11.82, Elo 12.36, production sim 12.66.
- sim - close: all +0.84 [+0.43,+1.24]; both top 25 (Elo proxy, n=41) +1.45 [+0.15,+2.76]; power v power (296) +0.90
  [+0.37,+1.44]; winning big (132) +0.97 [+0.21,+1.78]; neither power (250) +0.68 [+0.08,+1.33].
- Elo - close: all +0.53 [+0.14,+0.94]; both top 25 +0.52 [-0.62,+1.74]; power v power +0.81 [+0.28,+1.32];
  winning big +0.32 [-0.48,+1.12]; neither power +0.09 [-0.52,+0.68].
- sim - Elo: +0.31 [-0.17,+0.77] (not separated). w* against the close: sim +0.08, Elo +0.10 (CIs not computed for Elo).
- Top-25 slice uses CFBD Elo rank as a proxy; polls not yet loaded.

### R2 (2027-01-01 ~18:30Z): the lost calibration profile, and the sim total vs a plain average

**Defect found.** Weekly sim rows carry `profile_source`. Through the 2026-12-21 08:52Z run it is `artifact`
(`ncaaf-goal-line-refit-1`, from `data/calibration/ncaaf_profile.json`); from the 2026-12-22 09:07Z run it is
`default` with no version, and it still is in the 12-30 and 01-01 runs. 17 of 44 week-16 totals moved by 3 or more (mean -2.7).
The fleet moved to the laptop at 08:47Z that day, same commit; the profile path is inside the code checkout
(`<checkout>/data/calibration`), which I cannot see from here. The cause is a lead, not proven.
The Indiana 12-06 gap (margin -14.9 vs +15.5) is a separate slip: the 11-30 run listed UCLA as home, so the same
~15-point Indiana win had the opposite sign; the last pregame run (12-05 01:55Z, neutral-site symmetric, Indiana home
as in the game record) is right.

**Offline A/B (`scripts/ncaaf_profile_ab.py`).** Same saved weekly ratings (the in-season blend artifact), current
level shrink and neutral-site symmetric, 300 seeds, artifact profile vs in-source default, one process each.
Harness check: it reproduces the saved week-14 production rows exactly (10 of 10 games, difference 0.00 on margin
and total). Sample: every second FBS-vs-FBS regular-season game with a DraftKings close, weeks 5-14, n=280.
| | margin MAE | margin signed | total MAE | total signed | mean total |
|---|---|---|---|---|---|
| close | 11.96 | -0.86 | 12.10 | +0.03 | 51.4 |
| artifact | 12.88 | -1.91 | 14.13 | -0.12 | 51.2 |
| default | 12.90 | -2.07 | 13.74 | -2.39 | 49.0 |
artifact - default: margin -0.03 [-0.34,+0.27]; total MAE +0.39 [+0.01,+0.77]. Total bias vs close: artifact -0.15
[-0.94,+0.65], default -2.42 [-3.12,-1.72]. Both worse than the close on total (artifact +2.03 [+1.32,+2.77], default
+1.63 [+0.99,+2.35]) and on margin (+0.92 and +0.94). Result: the profile fixes the LEVEL of totals (about 2.2 points),
not accuracy, and does nothing for margin. Same pattern the NFL owner reported.

**Sim total vs a plain earlier-games average, 2026 weeks 5-15, n=550 FBS games with a DK total.** Plain average =
(home points scored + away points allowed)/2 + (away scored + home allowed)/2 over earlier 2026 games, at least 3 each.
Correlation with the real total: close 0.454, plain average 0.337, served sim 0.231. MAE: close 12.28, plain 12.98,
sim 13.98. plain - sim -1.00 [-1.57,-0.45]; close - plain -0.70 [-1.02,-0.39]. The plain average beats the served sim
on college totals too. (w* of either against the close is negative.)
