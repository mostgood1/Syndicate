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
