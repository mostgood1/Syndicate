# NHL rebuild step 1: back-to-backs, rest and travel — pre-registered plan

Written 2027-01-01 ~18:20Z, before any result. Lane `nhl-live-period-state`. Coordinator 17:35Z: start with rest/travel and overtime, fit on 2025-26, check on 2026-27 through 12-13, 12-14 holdout stays closed, everything switched off, one result at a time.
Today: no rest, back-to-back or travel input anywhere in the NHL game-line features (code read 2027-01-01).

## Question
Does a rest / back-to-back / travel term add anything to our RAW model (no market anchoring: `p_home_ml_raw`), measured against real results and next to the market's own error, and does it still add anything once the closing line is known?

## Features (all known before puck drop, from the schedule)
home_b2b, away_b2b (played the previous calendar night); home_3in4, away_3in4 (third game in 4 nights); rest_diff (days since last game, away minus home, capped at 4); travel: great-circle miles from the previous game's arena to this arena for each club (0 for a club still at home) and time-zone hours crossed; first game of the season excluded. Arena coordinates and zones are a fixed 32-row table, frozen in the script.

## Data and windows
- Schedule, scores and who won (shootout included) for every regular-season game 2025-10-07..2026-12-13 from the league's public score feed; home/away from it. The 12-14 onward games are not pulled.
- FIT: 2025-26 (1,312 games). CHECK: 2026-27 2026-10-07..2026-12-13 (about 500 games). The fit never sees 2026-27.
- Model side: `p_home_ml_raw` from the fleet `predictions_<date>.csv` (last write of the day; the history file is default-off and short) for 2026-27 only. Closing line: the fleet quote log's last pre-puck-drop Fanatics/DraftKings h2h, no-vig. 2025-26 has no recorded closing line in hand, so the FIT stage cannot use the market.

## Stages and pass marks (frozen)
**Stage A, does rest matter at all (FIT 2025-26, no model, no market):** logistic home win on team strength (season-to-date goal difference per game shrunk n/(n+20) toward last season's final, home minus away) plus the rest features. Report each coefficient with a game-bootstrap CI95 and the implied points of win probability.
**Stage B, does our raw model miss it (CHECK 2026-27):** regress logit(raw) - logit(close) on rest_diff and the b2b terms. If the market prices rest and we do not, this gap correlates with rest.
**Stage C, does adding it help (CHECK 2026-27):** p_new = expit(logit(raw) + b . x) with b FROZEN from Stage A (never refit on 2026-27). d = Brier(p_new) - Brier(raw) on real results, and the same d against the close: Brier(p_new) - Brier(close).
**PASS (proposes a load, switched off):** Stage A has the rest-differential or b2b coefficient with CI95 excluding 0 AND Stage C has d vs raw < 0 with CI95 upper bound < 0. "Adds something once you know the line": additionally the gap Brier(p_new) - Brier(close) is closer to 0 than Brier(raw) - Brier(close) with a CI95 that excludes the old gap, else reported as "helps our number, not beyond the market".
**Power warning, stated before the run:** a 2-point b2b effect needs thousands of games to see in one season (1,312 games give about a 0.14 logit standard error on a feature present in about 15% of games). A "cannot tell" is the expected outcome; that is a result, not a failure of the test. Goal margin is reported as a second, more powerful outcome (mean goal difference vs rest state).
**Switched off, no bet effect:** nothing here changes a served number. A pass would be proposed as a default-off input to the game-line projection.

## Stage A result `[2027-01-01; FIT 2025-26 only, 2026-27 not read]`
Scripts `scripts/nhl_rest_travel_features.py`, `scripts/nhl_rest_travel_stage_a.py`. Deviation from the plan, stated: strength is season-to-date goal difference per game shrunk n/(n+20) toward 0 (not toward last season's final: 2024-25 games are not in hand), and a game needs both clubs at >= 10 games played, so 1,145 of 1,312 games are used. Home win rate 52.05%. Prevalence: home b2b 12.7%, away b2b 20.8%, home 3-in-4 20.9%, away 23.8%.

| term | logit | CI95 | goal margin | CI95 |
|---|---|---|---|---|
| strength diff (per goal/game) | +0.486 | 0.246 .. 0.740 | +0.878 | 0.563 .. 1.189 |
| home back-to-back | +0.232 | -0.227 .. 0.712 | +0.046 | -0.534 .. 0.640 |
| away back-to-back | +0.091 | -0.329 .. 0.512 | +0.165 | -0.374 .. 0.704 |
| home 3-in-4 | +0.033 | -0.288 .. 0.348 | +0.009 | -0.394 .. 0.386 |
| away 3-in-4 | +0.077 | -0.257 .. 0.419 | +0.101 | -0.335 .. 0.582 |
| rest diff (away rested more, days) | -0.142 | -0.333 .. +0.054 | -0.070 | -0.309 .. +0.173 |
| travel diff (1000 mi) | +0.084 | -0.208 .. 0.384 | +0.097 | -0.262 .. 0.467 |
| time-zone diff | -0.106 | -0.336 .. 0.123 | -0.053 | -0.343 .. +0.203 |

**Stage A does not pass**: no rest, back-to-back or travel term has a CI95 excluding 0, and both back-to-back terms have the WRONG sign (a tired home or away club does no worse). Only the rest-difference sign is the expected one. The CIs are wide (about +-0.45 logit, +-11 points of win probability on a back-to-back term): **a season of games cannot see a 2-3 point effect, so this is "cannot tell", not "no effect"**. Stages B and C were NOT run: the plan freezes Stage A's coefficients into Stage C, and a set of noise coefficients would only add noise to our number. Nothing was changed or proposed. What would decide it: 3-4 more seasons of schedule (the public feed allows pulling 2021-22..2024-25 for Stage A in minutes; strength from each season's own start), which is the cheap next step if it is wanted.

## Stage A-extended (pre-registered before running, 2027-01-01): more seasons for power
Same specification, frozen as above, fit on regular seasons 2021-22 through 2025-26 (each season's strength restarts at 0 with the same n/(n+20) shrink and >= 10 games; the league feed's `gameType == 2`; 2020-21 skipped). Pass mark unchanged: a rest-difference or back-to-back coefficient with CI95 excluding 0 AND the expected sign (a tired club does worse). Anything else = "cannot tell / no detectable effect at this size". 2026-27 stays unread until a PASS, then Stages B and C run as written.

## Stage A-extended result `[2027-01-01; FIT 2021-22..2025-26, 5,720 games; 2026-27 not read for this step]`
Scripts as above (ARI added to the arena table; rest and strength restart each season). Home win 53.6%. Prevalence: home b2b 10.8%, away b2b 21.2%.

| term | logit | CI95 | goal margin | CI95 |
|---|---|---|---|---|
| strength diff | +0.696 | 0.611 .. 0.783 | +1.014 | 0.904 .. 1.115 |
| home back-to-back | -0.162 | -0.363 .. +0.042 | **-0.322** | **-0.607 .. -0.062** |
| away back-to-back | **+0.267** | **0.068 .. 0.442** | **+0.326** | **0.106 .. 0.546** |
| home 3-in-4 | -0.149 | -0.314 .. -0.001 | -0.156 | -0.354 .. +0.053 |
| away 3-in-4 | -0.032 | -0.176 .. +0.116 | +0.014 | -0.176 .. +0.210 |
| rest diff (days, away more rested) | -0.063 | -0.142 .. +0.008 | -0.039 | -0.134 .. +0.053 |
| travel diff (1000 mi) | +0.121 | -0.018 .. 0.258 | +0.076 | -0.097 .. 0.246 |
| time-zone diff | -0.081 | -0.185 .. +0.027 | -0.058 | -0.187 .. +0.077 |

**Stage A-extended PASSES its pre-registered mark**: the away back-to-back logit CI95 excludes 0 with the expected sign (a tired visitor does worse), and both back-to-back goal-margin terms exclude 0 with the expected sign (about a third of a goal). A tired home club is the weaker of the two (logit CI includes 0). Travel and time zone: nothing detectable. Coefficients frozen (`frozen_b`, saved with the run) and not refit.

## Stages B and C `[CHECK 2026-10-07..2026-12-13, 459 of 478 games with both our raw number and the close]`
Script `scripts/nhl_rest_travel_stage_bc.py`. Raw = `p_home_ml_raw` from the day's last `predictions_<date>.csv` write; close = the last pre-puck-drop no-vig h2h, Fanatics and DraftKings averaged. Brier: raw 0.2314, with-rest 0.2317, close 0.2281.
- **Stage B (does our raw differ from the close in the direction of rest?):** yes, strongly. logit(raw) - logit(close) on home b2b = **+0.253 [+0.182, +0.323]** (we rate a tired home club too high), on away b2b = **-0.171 [-0.227, -0.108]** (we do not credit a tired visitor), 3-in-4 away -0.059 [-0.110, -0.011], time-zone +0.039 [+0.009, +0.069]. The SIGNS match the 5-season outcome fit, and the sizes are similar to it (0.16 and 0.27). The market prices rest; our raw number does not.
- **Stage C (frozen rest terms added to raw):** Brier d vs raw **+0.0003 [-0.0031, +0.0038]**; vs close +0.0036 [-0.0007, +0.0079]; raw vs close +0.0033 [-0.0009, +0.0073]. The shift is sizeable (SD 3.9 points of win probability) but 459 games cannot resolve a Brier change this small (the paired CI half-width is +-0.0035).

**Decision under the pre-registered rule: Stage C does NOT pass** (needs a CI95 upper bound below 0), so nothing is proposed as a load. Reading: the outcome evidence for a rest effect is real over five seasons, and the market already prices it where we do not, but one season-to-date slice cannot confirm the Brier gain. Not pre-registered, offered as the next step: use the market as the teacher (fit the rest terms on logit(raw)-logit(close) over many more games as they accrue) and re-test forward on the 12-14+ games.

## Our false gaps with the closing line `[2027-01-01, coordinator 17:55Z; CHECK window 2026-10-07..12-13, 459 games; 12-14 onward still closed]`
Script `scripts/nhl_rest_false_gaps.py`. A "gap" = the side our RAW number likes more than the no-vig close by at least 2, 3 or 5 points. Bet at the last pre-puck-drop price of Fanatics, and of the best bettable book (Fanatics, DraftKings, FanDuel, BetMGM, Caesars, BetRivers, Bovada; never exchanges or MyBookie). Raw is used, not the served 65/35 blend, so these are gaps in our model, not the board's own recommendations. CIs are game bootstraps and all are wide.

Gap >= 3 points (242 of 459 games; our side wins 39.7%, we lean to the underdog):
| group | bets | Fanatics ROI [CI95] | best book ROI [CI95] | win rate |
|---|---|---|---|---|
| all gaps | 242 | -7.8% [-22.4, +7.8] | -4.9% [-19.7, +10.0] | 39.7% |
| a back-to-back on either club | 63 | **-19.2% [-46.9, +10.7]** | -17.1% [-46.5, +12.4] | 33.3% |
| the back-to-back is on OUR side | 62 | -17.9% [-45.6, +13.6] | -15.8% [-46.1, +16.2] | 33.9% |
| no back-to-back | 179 | -3.9% [-20.8, +14.2] | -0.6% [-17.9, +17.7] | 41.9% |
| gap disappears with the frozen rest terms | 90 | +2.4% [-22.1, +27.0] | +5.4% [-19.7, +31.0] | 44.4% |
| gap stays | 152 | -13.9% [-32.0, +4.4] | -10.9% [-30.9, +8.8] | 36.8% |
Of the 242 gaps, 63 (26%) involve a back-to-back, and 90 (37%) vanish once the frozen rest terms are applied (46 of the 63 back-to-back gaps, 44 of the 179 others, so the terms also move gaps with no back-to-back, through 3-in-4, rest difference, travel and time zone). The 2-point and 5-point cuts tell the same story (2 points: back-to-back gaps 69, Fanatics -15.2%; 5 points: 45, -14.6%). **Reading:** the direction is what you suspected: the gaps where a club is tired are the worst of ours (about one win in three, -15% to -19% at Fanatics), and the gaps the rest terms remove break even while the ones that stay lose. But every interval spans 0, so this is a lead, not a proof. Roughly 60 bets a season-slice cannot settle a 15-point ROI difference.

## Setting check, 2026-12-22 move `[2027-01-01]`
From the saved NHL `predictions_<date>.csv` files (projections only, no outcomes read), weekly means 2026-09-28..2027-01-03:
- average model total 6.14-6.23 every week (6.19 first weeks; 6.156 / 6.140 / 6.167 / 6.174 the four weeks around 12-22; no step);
- average raw home win chance 0.495-0.535 every week (0.535 / 0.514 / 0.502 the weeks around 12-22; the week of 10-19 and the week of 12-28 are the lowest, both inside normal week-to-week noise at 35-55 games);
- served (anchored) home win chance 0.488-0.536, the anchor weight is 0.35 on every row of every week and 100% of rows are `anchored` (no `no_market` rows after the move).
**Nothing stepped on 12-22.** (No files exist for 12-23..12-25: no NHL games.) The NHL fitted settings are code constants (`adapters.py`, `projection.py`, `goalie_gsax.py`) and the season xG inputs the producer rebuilds daily; neither depends on a file that the laptop move could have dropped, and the weekly averages above confirm the behaviour is unchanged.

## PROPOSAL, switched off, for Amyn's yes `[2027-01-01; nothing loaded, no code written]`
**What it would change:** the NHL game-line projection would shift each club's expected goals, before the market anchor, so that the home win probability moves by the terms below (total goals held). It reads only the schedule (no new data feed). Off by default; one env key would turn it on. It changes the served moneyline, puck line and any price made from the same draws, so **it is a betting change** and can load only in a window (next 2027-01-05 08:00Z-13:00Z) with Amyn's typed yes.
**The terms (five seasons, 5,720 games, logit scale; CI95 in brackets):** away club on a back-to-back **+0.267** [+0.068, +0.442] (about +6.5 points at an even game); home club on a back-to-back **-0.162** [-0.363, +0.042] (about -4 points); I propose these two ONLY. Home 3-in-4 (-0.149, CI touches 0), rest difference, travel and time zone are not proposed: their evidence is not clear.
**Second opinion on size:** the market's own gap to our raw on 2026-27 (459 games) is +0.253 on a home back-to-back and -0.171 on an away one, so the market's tilt is roughly 0.17-0.25, somewhat below the 0.27 away figure; Amyn may prefer the smaller pair (0.20 each) as the conservative size.
**Reach:** a back-to-back is involved in 21% of the 2026-27 games to 12-13 (over five seasons the home club was on one in 10.8% of games and the away club in 21.2%). On the 478 games of 2026-27 to 12-13, all seven terms together moved 47% of games by 2 points or more; the two-term version moves only the back-to-back games.
**Evidence for (this is the case):** five-season outcomes (CI excludes 0 for the away term and for both goal-margin terms); the market prices it and we do not (Stage B, CI well away from 0); our own recent gaps add little: back-to-back gaps went 33% wins (-19% at Fanatics) but every interval spans 0, and the two-term version removes 41 gaps losing 7% and creates 22 at +5% (noise at this size; see the correction above).
**Evidence against / not shown:** Stage C, Brier on 459 games, did not improve (+0.0003 [-0.0031, +0.0038]) and could not have, at that size; the false-gap ROI intervals all include 0.
**How we would know after loading:** the forward read on 12-14 onward back-to-back games, Brier and ROI by back-to-back state against the close, read at 150 back-to-back games or 2027-03-01, whichever comes first. **Revert rule, stated now:** if the with-rest Brier on back-to-back games is not below the without-rest Brier by then, turn it off.

## Correction to the false-gaps table `[2027-01-01, coordinator 17:58Z]`: split by what the terms do, and the two-term version
`scripts/nhl_rest_false_gaps.py` rewritten to split our gaps (>= 3 points, raw vs close, Fanatics price; the best-book column is in the script output) into: VANISH (same side's gap falls below 3 points after the terms), STAY, and NEW (no gap before, a gap after, on whichever side the shifted number prefers). Two versions: all seven terms, and only the two back-to-back terms proposed.

**Why 90 gaps vanished but only 63 involve a back-to-back:** the other terms did it. With all seven terms 46 of the 90 vanished gaps were back-to-back games and **44 were games with no back-to-back** (3-in-4, rest difference, travel and time zone moving the number). Those 44 went +17.5% (52% wins, interval -17% to +52%), which is what made "the gaps the terms remove break even" look bad for the change. They are noise terms that are not being proposed.

| version / set | games (b2b) | Fanatics ROI [CI95] | win rate |
|---|---|---|---|
| our gaps before (242) | 242 (63) | -7.8% [-22.6, +7.1] | 39.7% |
| ALL 7 terms: vanish | 90 (46) | +2.4% [-21.8, +27.3] | 44.4% |
| ALL 7 terms: stay | 152 (17) | -13.9% [-33.1, +4.7] | 36.8% |
| ALL 7 terms: new gaps | 72 (22) | **-22.0% [-45.7, +0.2]** | 38.9% |
| **TWO b2b terms: vanish** | **41 (41)** | **-7.0% [-41.8, +30.5]** | 39.0% |
| **TWO b2b terms: stay** | 201 (22) | -8.0% [-23.9, +7.4] | 39.8% |
| TWO b2b terms: stay, back-to-back games only | 22 | -41.8% [-84.5, +5.9] | 22.7% |
| **TWO b2b terms: new gaps** | **22 (22)** | **+4.9% [-38.2, +51.0]** | 50.0% |
No side flips in either version; games with no back-to-back are untouched by the two-term version (179 gaps stay as they were, -3.9%).

**Reading:** with only the two back-to-back terms, the 41 back-to-back gaps it removes lose 7.0%, the same as our average gap (-7.8%), so removing them neither costs nor saves anything we can see; the 22 back-to-back gaps it keeps lose heavily (22.7% wins, -42%), which, if anything, says the shift is too small for those games; the 22 it creates are about even (+4.9%). **With 22 to 41 bets in each cell and intervals of +-40 points, this is noise: no cell is distinguishable from break-even or from each other.** The earlier "vanished gaps are our better ones" was an artefact of the five terms that are not proposed. **The case for the change therefore rests on the five seasons of outcomes and on the market's own gap (Stage B), not on our own recent gaps.** The proposal below is unchanged (two terms only), and says so.
