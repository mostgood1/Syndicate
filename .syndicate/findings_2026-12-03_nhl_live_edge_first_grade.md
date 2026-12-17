# NHL live model vs the line: the first graded reading (2026-12-03)

Read-only. No lane holds code here; this is idle work for the NHL area, written up for the
`nhl-owner` lane and the `live-rail` owner (who owns `scripts/live_edge_accuracy.py`, todo `#882`).
Betting change: no.

## What was run

- Fleet NHL ledgers `~/syndicate-prod/data/nhl_source/data/live_gameline_ledger/live_gameline_ledger_<date>.jsonl`,
  2026-11-17..12-02 (14 files; 11-20 and 11-26 do not exist), copied read-only to `C:\tmp\nhl_edge_1203\ledgers\nhl`.
- `scripts/live_edge_accuracy.py` at origin/main `24df16725` (PR #137 merged 12-02 added the NHL finals path):
  `--sports nhl --start 2026-11-17 --end 2026-12-02`. Outputs: `C:\tmp\nhl_edge_1203\out.md`, `out.json`, `flags.jsonl`.
- Before PR #137 every NHL flag read `ungraded:no_finals_source_for_sport` (findings_2026-12-01_live_edge_accuracy.md).

## Result

209 flags on 111 games, all 209 graded (moneyline only; the NHL live model publishes no totals or puck-line
distribution, by design, `nhl/live_resim.py:61-80`).

The tool's headline reads **MODEL BEATS LINE, OVER-CONFIDENT: hit - fair +3.8 pp [+1.8, +6.0]**. That headline
is an artifact of the flag unit and does not show skill:

- **98 of 111 games flagged BOTH sides** of the moneyline (home at one tick, away at another). For such a game the
  two hits sum to exactly 1, and the two fair probabilities, taken at different times, sum to 0.966 on average. So
  each pair contributes about +3.4 pp in total (about +1.7 pp per flag) of "hit - fair" with almost no variance.
  That is why the pooled CI is ~2 pp wide on 209 coin-flip outcomes (a binomial alone is about +-6.8 pp).
- Counted once per game (the first flag): **hit - fair +4.4 pp [-4.5, +13.2], n 111. No edge shown.**
- Model over-confidence is real: the flagged side's model probability averages 0.554 against a 0.522 hit rate
  (hit - model -3.2 pp [-5.1, -1.2]).
- Slices (game bootstrap, all flags): away +11.1 [+1.1, +20.3] (n 105), home -3.5 [-12.6, +6.2] (n 104);
  underdog +8.3 [+0.4, +16.1] (n 111), favourite -1.3 [-9.5, +7.7] (n 98). Each of these still carries the pairing
  problem in part, so none is a finding yet; they are candidates for a pre-registered forward test.
- The edge buckets: 12 pp+ reads +22.7 [+6.0, +39.2] on 23 flags / 22 games (calibrated). 3-5, 5-8 and 8-12 pp
  show no edge.

## Why both sides get flagged: the live model runs 200 sims

Every one of the 209 flags has `sims_run` 200. At p = 0.5 that is a Monte Carlo standard error of 3.5 pp, larger
than the 3 pp flag threshold. So most 3-8 pp "edges" are inside the sim's own noise, and the model's number
crosses the line in both directions as it re-draws. In the 98 paired games the median gap between the two
opposite flags was 26 min (p10 3.6 min), and 16 pairs had the same score and period at both flags.

## What follows (none of it is built)

1. **For `live_edge_accuracy.py` (live-rail owner, `#882`):** the ML cells understate their CI wherever both
   sides are flagged. Measured on the 11-17..12-01 flags: NBA ML early 75% of lines, NCAAB ML early 47%, WNCAAB ML
   early 48%, NBA spreads early 24%, NCAAB spreads early 33%. The NCAAB totals closing headline (+10.8 pp) is NOT
   affected: 4% of its lines are two-sided. Suggested fix: report a first-flag-per-line view (or bootstrap per
   line with the pair's net), and print the two-sided share per cell.
2. **For NHL (nhl-owner):** an NHL flag threshold below ~2 x the sim SE (7 pp at 200 sims) grades noise.
   **CORRECTION 2026-12-03 ~12:05 PM CST:** the money path already refuses those. `live_gameline_join` releases
   an edge only at `|edge| >= PRICEABLE_SIGMA (2.0) x sqrt(p(1-p)/simsRun)` (`live_gameline_join.py:81`, `:1748`),
   so no 3-pp NHL edge is bet off a 200-sim number; the 3 pp cut is the grading tool's (and the rail display's).
   Graded at the money bar, first flag per game: **72 games, hit - fair +5.8 pp [-4.5, +15.7], model 0.602 vs
   hit 0.556**: still no edge shown and still over-confident. Below the bar: 87 games, +4.0 [-6.7, +13.9].
   So the useful next step is more NHL games at the 2-sigma bar, not a new threshold. More sims would let more
   edges clear the bar (a betting change: default off, window, LOAD YES), which is only worth it if the bar's
   cell shows skill first.
3. Re-grade weekly per `#882`, first-flag-per-game, and pre-register the away / underdog lean before reading it again.

## Part 2: the live puck-line number, graded for the first time (2026-12-03 ~12:30 PM CST)

The NHL live re-sim's margin histogram rides as a DISPLAY-ONLY P(home covers) on every puck-line row
(`#773`, `nhl/live_resim.py` "THE MARGIN HISTOGRAM RIDES AS displayMarginDist"). Its docstring says pricing a
puck line needs this histogram GRADED first. This is that grade. Read-only, betting change no.

- Script: `C:/tmp/nhl_edge_1203/grade_puckline.py` (fleet ledgers 11-17..12-02, `display_prob` vs the row's
  `market_fair_prob_over`, both P(home - away > line): the ledger line is the home-cover threshold, as
  `scripts/live_edge_accuracy.py:22` says). Live rows, quote age <= 120 s, one row per (game, line, period,
  score). Finals: ESPN, from Part 1's flags (111 of 111 games found). Game bootstrap, 2000 draws.
- **First sighting of each state: Brier model 0.2000 vs market 0.2149, diff -0.0149 [-0.0252, -0.0039], 1,400
  rows / 111 games.** That reading is inflated by the market's lag after a goal:
  - **last sighting of each state (the market has caught up): -0.0064 [-0.0179, +0.0057];**
  - **first sighting with the quote <= 30 s old: -0.0063 [-0.0181, +0.0060].**
  So: the live puck-line number is NO WORSE than the market (point estimate better, CI spans 0). No edge is proven.
- The +-1.5 lines alone (major books in the key): -0.0146 [-0.0234, -0.0062] at first sighting.
- Calibration: over-confident in the tails. Model 0.9-1.0 bin: model 0.949, cover 0.873 (n 71); 0.0-0.1: model
  0.056, cover 0.086 (n 93); 0.4-0.5: model 0.444, cover 0.326 (n 181). The market's fair is compressed toward
  0.5 in the tails (0.29 / 0.70 in those bins), which is where most of the model's Brier advantage comes from.
- What it means for `#773` / `#751`: the "grade it first" gate now has a reading, and it says the histogram is
  safe to compare against the market but not yet an edge. Pricing puck lines would also meet the 2-sigma bar at
  200 sims (~7 pp at p 0.5). Turning it on is a betting change (default off, window, LOAD YES); the reading
  supports a SHADOW (log the would-be edges) before any `on`. Re-grade on last-per-state as more games land.

## Part 3: live NHL totals (2026-12-03 ~1:00 PM CST)

The live total is shown as a mean only (`nhl/live_resim.py`: no total histogram is published). Graded as a side
pick (model mean vs the row's line; hit vs the market's de-vigged price for that side), live rows, quote <= 120 s,
fleet ledgers 11-17..12-02, 111 games. **No edge shown:** one row per game (first) -3.5 pp [-12.6, +6.3]; first
sighting of each state +3.0 [-0.9, +7.0]; quote <= 30 s +2.6 [-1.4, +7.0]. Only the last sighting of each state
reads +4.9 [+1.1, +8.8], which the other units do not back. Model mean - final total: -0.11 goals. Nothing to build.

## Part 4: the puck-line SHADOW (lane `nhl-puckline-shadow-grade`, 2026-12-03 ~1:00 PM CST)

`scripts/nhl_puckline_shadow_grade.py` (tests `tests/test_nhl_puckline_shadow_grade.py`, 7 pass). Read-only:
it rebuilds, from what the ledger already stores, every puck-line bet the pricer WOULD have released if the
display number were priced: the pricer's own bar (`PRICEABLE_SIGMA` x `prob_std_err` x 100, `min_edge_pp`
floor, imported), quote <= 120 s, and the quote updated no earlier than the ledger's first sighting of the current
score (a quote older than the goal is the market's lag; 512 such rows refused). Places nothing; no fleet change;
betting change no.

Run 11-17..12-02 (development data; the unit below was chosen AFTER looking, so this is not a test):

| unit | bets | games | hit | fair | model | hit - fair pp [95% CI] | hit - model pp |
|---|---|---|---|---|---|---|---|
| first bet per line | 321 | 110 | 0.623 | 0.557 | 0.704 | +6.6 [+2.1, +11.3] | -8.1 [-12.6, -3.5] |
| first bet per game | 110 | 110 | 0.564 | 0.522 | 0.624 | +4.1 [-4.4, +12.6] | -6.0 [-14.5, +2.2] |
| all bets (do not read) | 416 | 110 | 0.639 | 0.547 | 0.696 | +9.2 [+6.2, +12.3] | -5.7 |

- 95 of 321 lines were bet on BOTH sides. Pooling them makes the all-bets CI too narrow; a split by "flipped or
  not" (one-sided +17.9, two-sided -1.1) is hindsight. The tool now reports first-bet-per-line first and says so.
- The lane's stated hypothesis (no edge at the bar) HELD per game and was FALSIFIED per line. Read: suggestive,
  not proven. The model is strongly over-confident (0.704 vs 0.623): any `on` would need a shrink toward the
  market, and the ROI at the FAIR price (+13.2%) is not an ROI at a book's price.

### PRE-REGISTERED 2026-12-03 ~1:00 PM CST, before any of these games is played

- Window: NHL slates 2026-12-03 .. 2026-12-16 (Central dates), graded on or after 2026-12-17 with the script above
  exactly as on main at this commit: `--start 2026-12-03 --end 2026-12-16`, default flags.
- Unit: `first_bet_per_line`. PASS if its hit - fair 95% CI lower bound > 0 on >= 40 games; FAIL if the upper bound
  < 0; else HOLD. Also report hit - model (calibration) beside it.
- Only a PASS takes a puck-line `shadow` -> `on` proposal (with a shrink re-fit on 11-17..12-16) to the user, and
  that is a betting change: default off, a betting-change window, the user's LOAD YES.

## Part 5: what the daily optimizer already says about NHL game lines (2026-12-03 ~6:50 PM CST, read-only)

Fleet `reports/model_scorecard/model_scorecard_optimizer.json` (window 11-05..12-02, 28 dates), the NHL game-line
calibration cells (w* = 1 is the model as served; w* > 1 means the model is UNDER-confident vs the market):

| cell | games | w* [95% CI] | Brier model - market | verdict |
|---|---|---|---|---|
| nhl h2h pregame | 197 | 2.19 [0.12, 4.18] | -0.0038 | not_proven |
| nhl spreads pregame | 147 | 1.79 [0.47, 3.03] | -0.0078 | not_proven |
| nhl totals pregame | 166 | 0.94 [-0.44, 2.28] | -0.0030 | not_proven |
| nhl h2h live | 31 | 0.58 [-1.11, 2.14] | -0.0017 | insufficient |

- Pregame, the NHL model's game lines score BETTER than the market at sighting on all three markets, and on h2h and
  spreads it leans UNDER-confident (FDR not passed, so not proven). That is relevant to `#751`: it was held for
  "skill unmeasured"; the optimizer has measured it vs the market at sighting (not vs the close).
- No NHL live spreads or totals cell exists: the live model prices neither (display only). The live h2h cell holds
  31 games in 28 days, while the live ledger held 111 games in 16 days: the scorecard population carries far fewer
  NHL live h2h rows than the ledger. Not chased here.
- No NHL game-line cell has a served k in `model_cell_calibration.json` (only over-confident cells get one), so the
  live ML over-confidence of Part 1 (model 0.55-0.60 vs hit 0.52-0.56) is not being shrunk by `#847` (d).

## 2026-12-11 ~9:10 AM CST: INTERIM look, puck-line shadow 12-03..12-10 (NOT the pre-registered read; that is 12-17 on 12-03..12-16)

- Ran `nhl_puckline_shadow_grade.py --ledger-root <fleet data root> --start 2026-12-03 --end 2026-12-10`, default flags otherwise, read-only. It found 8 ledger files and graded all 252 would-be bets.
- **first_bet_per_line (the pre-registered unit):** 191 bets on 62 games. hit 0.524 vs fair 0.582 vs model 0.744. hit-fair -5.8 [-13.6, +1.9], so it is heading to HOLD or FAIL, not PASS. The forward window is losing where the development window (11-17..12-02) won +6.6.
- **Calibration:** hit-model is -22.1 [-30.0, -14.0]. The live puck-line number is badly OVER-confident, worse than in development (-8.1). Every slice is over-confident, from P1 to P3 and on both sides. Away side vs fair: -11.5 [-21.6, -0.2].
- **Consequence:** no puck-line shadow -> on proposal is coming. The 12-17 read stays as registered, and nothing is acted on from an interim look. The over-confidence matters for display only: the row is display-only (#773), and no money path reads it.

## 2026-12-16/17: REGISTERED READ, NHL live puck-line shadow (slates 12-03..12-16) -- HOLD, nothing proposed

Ran `nhl_puckline_shadow_grade.py --ledger-root <fleet data root> --start 2026-12-03 --end 2026-12-16`, default flags, unchanged from main. 14 ledger files, 414 would-be bets, all graded.

| unit | bets | games | hit | fair | model | hit - fair [95% CI] | hit - model [95% CI] |
|---|---|---|---|---|---|---|---|
| **first_bet_per_line (registered)** | 312 | 103 | 0.571 | 0.580 | 0.738 | **-1.0 [-7.14, +5.39]** | -16.8 [-23.1, -10.1] |
| first_bet_per_game | 103 | 103 | 0.553 | 0.546 | 0.660 | +0.7 [-8.84, +9.78] | -10.6 [-20.1, -1.85] |
| all_bets | 414 | 103 | 0.611 | 0.560 | 0.720 | +5.1 [+1.63, +8.62] | -10.9 [-14.6, -7.04] |

- **Verdict: HOLD.** The rule needs the CI lower bound above 0 for PASS or the upper bound below 0 for FAIL, on >= 40 games. The registered unit has 103 games and a CI of [-7.14, +5.39], so neither holds.
  - No puck-line `shadow` -> `on` proposal and no shrink re-fit follow from this.
  - **`all_bets` flags EDGE SHOWN (+5.1 [+1.63, +8.62]), but it is not the registered unit.** It counts repeat bets on one line, and those sit in the same games, so its CI is too tight. The 11-17..12-02 development window also showed the first-per-line effect fading forward (+6.6 -> -1.0), which is the typical shape of a selected-in-sample edge.
- **Calibration:** the displayed model number is over-confident by 16.8 points (0.738 vs a 0.571 hit rate) on the registered unit and by 10.6 per game. It is worst on the lines other than +/-1.5: 0.791 model vs 0.541 hit (25.0 points), against 8.4 points on +/-1.5.
- **Consequence:** the live puck-line number should not be read as probabilities. It is display-only (#773), and no money path reads it.
- **Closes:** lane `nhl-puckline-shadow-grade` and lead 2026-10-15 (`nhl-puckline-orientation`).
- **Next:** a forward re-read is not scheduled. If the live rail owner wants puck lines priced, the first step is a shrink of the displayed number toward the fair price, with k fitted on 11-17..12-16 and validated forward. That is its own pre-registration, and it is not started.
