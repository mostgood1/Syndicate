# NCAAF totals accuracy: diagnosis (2026-12-04, accuracy program, coordinator hand-off of Amyn's 12-04 05:44Z ask)

Question: why are NCAAF totals the worst-calibrated game lines (scorecard 11-05..12-02: live full w* -0.21, Brier
vs market +0.035; pregame every period loses). Diagnose direction, total size and game state; fix; held-out backtest.

## Data (fleet, read-only)
- Rows: every priced NCAAF totals side in the fleet recorder (`reports/intelligence/opportunity_population/*__ncaaf__part*.jsonl`),
  10-01..12-04, 178,845 rows. Model probability = `fp + me/100` (the scorecard's p_model). Rows with a model edge:
  pregame 52,526, live 13,123. Pregame = latest sighting before kickoff per (game, segment, line); live = latest per
  (game, segment, line, 10-minute bucket). Over-equivalent probability (under rows flipped). Pushes dropped.
- Outcomes: ESPN college-football scoreboard (FBS, 46 dates), quarter linescores; joined home/away by display name,
  522 of 571 games (swapped pairs refused). h2 includes OT, as `segment_actuals` does.
- Result rests on 16,352 graded line rows over ~490 games, 10-01..12-03. Scripts: `C:\tmp\ncaaf_totals\` (join.py,
  build.py, diag.py, fitcal.py, k847.py).

## Findings
1. NO DIRECTION BIAS on full-game totals. Pregame full: mean P(over) model 0.501, market 0.500, actual 0.499 (5,102 rows /
   471 games). Live full: 0.491 / 0.490 / 0.502. Model-says-over and model-says-under lose equally (Brier gap +0.0285 /
   +0.0286 pregame).
2. THE DEFECT IS NOISE, NOT LEAN: the model's disagreement with the market is large (mean |d| 0.13 pregame, 0.15 live)
   and carries no information (w* -0.05 pregame, -0.15 live). Consistent with #816's college-basketball result and with
   `game_projections.NCAAF_MEASURED_SKILL["totals"]` (correlation with actual 0.14).
3. BY TOTAL SIZE: the sim compresses toward the league level. Pregame lines < 45: model P(over) 0.619 vs market 0.541 vs
   actual 0.499. Lines >= 64: 0.327 / 0.449 / 0.609 (72 games, Brier gap +0.068). Live the same shape (lines 60+: model
   0.35-0.39 vs market 0.44-0.45 vs actual 0.45-0.46).
4. BY GAME STATE (live, wall minutes since kickoff): loses in every bucket, worst in the first hour (+0.039 / +0.044),
   least late (+0.030). No bucket has w* above +0.08.
5. SEGMENTS lean in the #808 direction: h1 and q2 model lean UNDER (P(over) 0.475 / 0.447 vs actual 0.513 / 0.518),
   q3 / q4 lean OVER (0.550 / 0.536 vs 0.487 / 0.529). This is the engine's end-of-half clock defect that todo #808's
   FIT measured (Q2 13.71 vs league 16.23; Q4 14.39 vs 13.83).

## Held-out backtest (fit on board dates < 11-16, graded on >= 11-16; 95% game bootstrap)
| cell | raw gap | logit shrink fitted on train | 
|---|---|---|
| live full (127 g) | +0.0153 [+0.0010, +0.0310] | +0.0011 [-0.0016, +0.0041] (k -0.18 -> market) |
| pregame full (127 g) | +0.0270 [+0.0044, +0.0490] | +0.0007 [-0.0011, +0.0025] |
| pregame h1 | +0.0390 [+0.0188, +0.0604] | +0.0003 [+0.0000, +0.0006] |
| pregame q2 | +0.0258 [-0.0006, +0.0521] | -0.0014 [-0.0074, +0.0054] |
| pregame q1 / q3 / q4 / h2 | +0.0225 / +0.0163 / +0.0011 / -0.0018 | +0.0030 / +0.0041 / -0.0024 / +0.0001 |
Adding a total-size term or an intercept did not beat the plain shrink held-out (h2 got worse). The calibration fix
reaches PARITY with the market; nothing in the model's total beats it.

## The fix that exists: #847, queued for the 12-08 window
The fleet's #847 table (generated 12-03 11:30Z) already carries every NCAAF totals cell at k 0.10-0.34. Applied to the
same rows (partly in-sample, the table read 11-05..12-02): live full +0.0370 -> +0.0015, pregame full +0.0286 ->
+0.0034, h1 +0.0228 -> +0.0008, q2 +0.0216 -> +0.0013, q3/q4/h2 slightly below 0. So the 12-08 load of #847 (c) and
(d), plus (b) for the display, removes the NCAAF totals loss. No duplicate calibration built.

## What would make the SIM accurate (not built; needs sims, host is tight)
- Anchor the NCAAF total LEVEL to the close in the pregame generator and the live re-sim (`ncaaf/total_level.py`
  already scales the level; the anchor would set it so the sim's mean total equals the close, keeping the sim's shape and
  margin). Expected: totals at parity by construction, and the props and segment lines that are drawn from the same game
  inherit a market-consistent scoring environment (NCAAF rushing yards props are w -0.02, the other prop cells over-confident).
- The #808 end-of-half clock work (Q2 short, Q4 long) is what the segment lean shows; v2 FIT is on hold for the host.

## Weather signal check (coordinator data-gap hand-off, 12-04 06:35Z)
Question: does kickoff weather explain what the market misses on NCAAF totals? If not, a weather input cannot make the
sim beat the close on totals, and the build is not worth its cost.
- Weather: Open-Meteo hourly (`api.open-meteo.com/v1/forecast`, past dates), kickoff hour through +3.5 h, at the ESPN venue
  city geocoded by Open-Meteo (138 venues, 0 missing), 558 completed games. Close: latest pregame full-game over row,
  most balanced line. 515 games with both; 496 outdoor.
- Final minus close: mean +1.18, SD 15.87. By wind: 0-5 mph +0.81, 5-10 +1.19, 10-15 +2.29 (56 g), 15-20 +5.5 (5 g).
  By temperature, 32-45 F -1.85 (48 g), others +1.1 to +2.1. Precipitation is too thin to read (24 + 12 games).
- OLS on outdoor games, (final - close) ~ wind + temp + precip: wind +0.12 ± 0.23 (t +0.54, the wrong sign for "wind
  lowers scoring"), temp +0.02 ± 0.06, precip -0.34 ± 0.38. NOTHING.
- Verdict: the market already prices weather. A weather input could only move the sim toward what the close already
  says, and anchoring to the close does that exactly. NOT BUILT. Scripts `C:\tmp\ncaaf_totals\weather.py`, `wxsig.py`;
  per-game table `C:\tmp\ncaaf_totals\wx\game_weather.json`. Re-test if a sharp weather-move signal (forecast change after
  the open) is ever wanted; that is a line-movement question, not a sim input.
- CFBD efficiency: the NCAAF sim's ratings ARE SP+ (CFBD) with a PPA fallback (`generate_smartsim2_ncaaf_projections.
  build_projection`), so "add opponent-adjusted efficiency" is already the input. The defect is how the level is applied
  (total compression above), not a missing feed.

## Totals anchor to the market, tested offline; next football cell (2026-12-04 ~12:30 PM CST, coordinator standing task)
ANCHOR. A pricing-level anchor (every NCAAF pregame totals line priced as Normal(close x league segment share, sd), shares
fitted on finals before 11-16: q1 .209 q2 .304 q3 .214 q4 .264, sd fitted per segment on train) graded held-out on
>= 11-16 (127 games): full +0.0054 [-0.0055, +0.0166], h1 +0.0081, q1 +0.0049, q2 +0.0004, q3 -0.0027, q4 -0.0026,
h2 -0.0023. The fitted sds run to 28-40 points (a coin flip off the main line), so the anchor is the market again, and
it is no better than #847's shrink on the same rows (full +0.0007). NOT BUILT: it would duplicate #847 (queued 12-08).
An ENGINE-level anchor (solve the rating level so the sim's mean total is the close) can only show its value in the
props and segment shape drawn from the same game; that test needs sims and waits for the host.

NEXT FOOTBALL CELL CLOSEST TO BEATING THE MARKET: NFL pregame Q3 sides. Scorecard state (12-04 05:38 CST, game
bootstrap): nfl|h2h|q3|pregame gap -0.0199 [-0.0366, -0.0026], w* 2.36 (57 g); nfl|spreads|q3 -0.0088 (72 g);
nfl|totals|q2 -0.0145 (72 g). Re-derived on the FULL recorder population (latest pregame sighting per line, ESPN Q3
scores): h2h 91 games Brier model 0.2275 vs market 0.2334 (w* 1.16); spreads 115 games 0.2411 vs 0.2495 (w* 1.56).
By period: Oct +0.017 / +0.009 (losing), 11-01..15 -0.010 / -0.014, 11-16+ -0.037 / -0.027. The turn lines up with the
NFL #808 profile work; the 12-08 #752 NFL segment re-grade is the registered test, so nothing loads before it.

A GRADING-COVERAGE FLAG (for the evaluation owner): ncaaf|h2h|full|pregame reads as BEATING the market in the scorecard
(-0.0205 [-0.0394, -0.0006], 51 games on 4 dates), but over the full recorder population (448 games with a model edge,
10-03..11-29) it LOSES: Brier model 0.2008 vs market 0.1939, w* 0.15. The scorecard grades ~1 in 9 of those games
(10, 9, 11, 21 games on 10-31, 11-07, 11-14, 11-28; none on 11-21). Do not act on that cell until the gap is explained.

## NCAAF live spreads green decision: YELLOW (2026-12-04 ~12:35 PM CST)
Independent re-grade of the accuracy thread's corrected rule (main d80261474 says first sighting q<=120 -0.040
[-0.055, -0.025], 114 g). Recorder rows `|spreads||full|` gs=live with a model edge (9,623 rows), home side only, first
sighting per (game, line) with |me| >= 10 pp, p = fp + me/100 (the scorecard's p_model), ESPN finals, home covers when
H - A + home_line > 0 (spot check: Fresno State +20.5, 10-38 -> no cover). All lines incl. alts, no quote-age filter.
- all dates: 437 games / 2,863 lines, Brier gap +0.0201 [+0.0048, +0.0355]; model side hit 0.527 vs fair 0.499
- since 11-19: 92 games / 356 lines, +0.0218 [-0.0093, +0.0527]; hit 0.483 vs fair 0.482
Decision: yellow until the accuracy thread reconciles its served-probability grade against these rows line by line.
Scripts in `C:\tmp\ncaaf_totals\` (spr_live_rows.jsonl + the inline grader in this session).
