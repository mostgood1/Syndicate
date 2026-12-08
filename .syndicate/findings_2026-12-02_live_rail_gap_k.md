# Live rail: per-cell shrink k by sport x market x GAP SIZE (lane layer2-rail-monitor, 2026-12-02)

Research only. Nothing loaded, nothing imports it. Betting change: no. Any use of these k values is a betting change for a window with the user's LOAD YES.

**Asked by:** the 12-02 lead from basketball-owner (leads.md, area:live-rail). It said to fit #847's per-cell k per sport x market x gap on PR #137's all-priced-rows set.

**Data:** PR #137's `scripts/live_edge_accuracy.py`, rerun with `--min-edge-pp 0 --flags-out`. It covers nba, ncaab, wncaab, nfl and ncaaf, 11-17..12-01, first sighting per line, graded against ESPN finals. That gives 105,400 rows: the lead's 92,338 (nba 37,100, ncaab 47,031, wncaab 8,207, nfl 52 aside) plus ncaaf 13,010. Full-game rows only. 5,742 NBA rows before 11-19 were dropped by #847's I-25 floor. Ledgers: the local copies in `C:\tmp\live_edge_accuracy\ledgers`.

**Fit:** `C:\tmp\railown_k\fit_gap_k.py`. Transform #847's: logit p' = logit fair + k (logit model - logit fair). k is the maximum-likelihood value, clipped to [0, 1.5]. The CI is a 200-resample game bootstrap. Held out by date: fit on <= 11-26, Brier scored on 11-27..12-01. Output is `C:\tmp\railown_k\gap_k.json` (75 cells), also on the Owner Watch live-rail panel (`inputs\live_rail_cell_k_latest.json`). Log: `C:\tmp\railown_k\fit.log`.

## Result

- **NCAAB spread: k is low at every gap of 3 pp or more.** 3-5 0.28, 5-8 0.07, 8-12 0.21, 12+ 0.28 [0.15, 0.42], n 2,322 / 552 games. The held-out Brier gain over the raw model grows with the gap (12+: +0.021). Shrunk is only about as good as the line (k minus fair +0.001). So the big NCAAB spread gaps are over-confidence, not information.
- **NCAAB total: k falls with the gap.** 0-3 0.87, 3-5 0.62, 5-8 0.34, 8-12 0.42, 12+ 0.49 [0.09, 0.99]. At 12+, shrunk beats fair held-out (-0.008), so part of the disagreement is real.
- **WNCAAB spread** is like NCAAB spread: 12+ k 0.28 [0.03, 0.53], held-out gain +0.019. **WNCAAB total** 12+ k 0.38, beats fair held-out (-0.019).
- **NBA: k is about 0 on alt spreads and alt totals at every gap of 5 pp or more** (CI upper <= 0.53; 8-12 and 12+ alt CIs [0, 0.22]). Held-out gains are +0.014 to +0.040. NBA main totals disagree: train k is about 0, but on held-out dates the raw model beat the shrink (gain -0.004 to -0.013 at 3-12 pp). **Not stable. Don't load an NBA totals k from this window.**
- **NCAAF goes the other way: the big gaps are where the model is right.** Spread 12+ k 0.96 [0.76, 1.21], total 12+ k 1.20 [0.74, 1.50]. On held-out dates the raw model beats fair by 0.035 (spread) and 0.062 (total) Brier. Any shrink here destroys value. #847's served k is never above 1 and is only set on cells that are `overconfident`, so this is consistent. A flat k would be wrong.
- Several 0-3 pp cells fit k >= 1 (NBA spread_alt, WNCAAB total and ML). That means small gaps are under-confident. #847 never amplifies, so these stay at k = 1.

## What it means for the rail

The lead's selection reading holds for basketball spreads and alt lines. Over-confidence grows with the gap, and the gap-dependent shrink recovers Brier on held-out dates. It does NOT hold for NCAAF, and it is unstable for NBA main totals. #847's cell key (`sport|market|segment|phase`) has no gap dimension. Adding one, `|gap`, is a design change to `cell_calibration.cell_of_row` and the optimizer overlay. That is the betting-change item to queue, default off, for a window.

Owed before any load:
1. Pre-register the cell set and held-out test on a later window (12-02..12-08).
2. Grade it.
3. Decide the gap key with the area owners: basketball-owner, college-basketball, and football for NCAAF's "do not shrink".


## 2. PRE-REGISTRATION: re-test on unseen dates (written 2026-12-02 11:37 AM CST (17:37Z), user "proceed")

This was written before any game dated 12-02 was graded. Nothing below has been fitted on the test dates.

**Frozen table** (`C:/tmp/railown_k/frozen_gap_k_1202.json`, sha256 81bddeef...):
- Cells where k's 95% CI upper bound is below 1, with at least 50 games, a gap of 3 pp or more, and NBA main totals excluded (unstable held-out, section 1).
- Served k = clip(CI upper, 0.10, 1.0). This is #847's served-k rule: the smallest shrink the evidence supports, with K_FLOOR at 0.10.
- 25 cells:

| sport\|market\|gap | served k |
|---|---|
| nba|spread|5-8pp | 0.933 |
| nba|spread|8-12pp | 0.47 |
| nba|spread|12pp+ | 0.903 |
| nba|spread_alt|5-8pp | 0.526 |
| nba|spread_alt|8-12pp | 0.1 |
| nba|spread_alt|12pp+ | 0.1 |
| nba|total_alt|3-5pp | 0.374 |
| nba|total_alt|5-8pp | 0.405 |
| nba|total_alt|8-12pp | 0.233 |
| nba|total_alt|12pp+ | 0.221 |
| ncaab|ml|8-12pp | 0.992 |
| ncaab|spread|3-5pp | 0.662 |
| ncaab|spread|5-8pp | 0.383 |
| ncaab|spread|8-12pp | 0.432 |
| ncaab|spread|12pp+ | 0.425 |
| ncaab|total|5-8pp | 0.871 |
| ncaab|total|8-12pp | 0.846 |
| ncaab|total|12pp+ | 0.992 |
| ncaaf|spread|3-5pp | 0.831 |
| ncaaf|spread|5-8pp | 0.524 |
| ncaaf|spread|8-12pp | 0.76 |
| wncaab|spread|5-8pp | 0.681 |
| wncaab|spread|8-12pp | 0.439 |
| wncaab|spread|12pp+ | 0.534 |
| wncaab|total|12pp+ | 0.929 |

**Test window:** game dates 2026-12-02..2026-12-07.
- Data is PR #137's `live_edge_accuracy.py` at `--min-edge-pp 0 --flags-out`: first sighting per line, full game, graded against ESPN finals.
- Ledgers are copied fresh from the fleet after the 12-07 slate.
- Grader: `C:/tmp/railown_k/grade_gap_k.py` (sha256 a43fd5e0...). No refit.

**Primary (gates any load):** pooled over the frozen cells, gain = Brier(raw model) - Brier(served k), with a 95% game-cluster bootstrap CI (2000 resamples, seed 20261202).
- **PASS iff the lower bound is above 0.**
- FAIL means no load, and the table is re-fit on the longer window before any new claim.

**Per sport:** the same gain is computed for each sport. A sport whose whole CI is below 0 is DROPPED from the table, even on an overall PASS.

**Controls (reported, never gating):**
- (a) NCAAF spread/total 12 pp+, Brier(raw) - Brier(fair): predicted below 0 (the model beats the line at big NCAAF gaps).
- (b) NBA main totals 3 pp+, Brier(raw) - Brier(fair): no prediction.

**Grade time:** after the 12-07 slate is final, about 1 AM CST 12-08.

**Load path:**
- If the grade PASSES and the code is on main default-off before 08:00Z 12-08, the change is offered for the 12-08 window. Otherwise it goes to the 12-22 window.
- Either way it needs the user's LOAD YES.

**The code it needs:** a gap dimension on #847's cell key (`cell_calibration`), behind its own switch. Absent = today's behaviour, with an off != on test. It is a betting change only when switched on.

## 3. GRADE of the pre-registered re-test (run 2026-12-08 07:21Z, 1:21 AM CST; coordinator's dated wake)

Ran exactly as registered. Grader `C:/tmp/railown_k/grade_gap_k.py` sha256 a43fd5e00c535dee (matches), frozen table
sha256 81bddeeff4f9c98f (matches), no refit. Data: PR #137's `live_edge_accuracy.py` (the `C:/tmp/railown_k` copy) at
`--min-edge-pp 0`, read straight from the fleet's ledgers (`\wsl.localhost\...\syndicate-prod\data`) for game
dates 2026-12-02..2026-12-07, nba/ncaab/wncaab/ncaaf: graded flags nba 10,594, ncaab 21,302, wncaab 4,369, ncaaf
1,067. Outputs kept at `C:/SyndicateProd/research/railown_k_grade1208/` (grade.json, run.log).

**PRIMARY: PASS.** Pooled over the 25 frozen cells, gain = Brier(raw) - Brier(served k) = **+0.00985, 95% CI
[+0.00716, +0.01251]**, 15,269 rows / 374 games. Lower bound > 0.

| sport | rows | games | gain | 95% CI | drop? |
|---|---|---|---|---|---|
| nba | 5,348 | 29 | +0.02156 | [+0.01573, +0.02767] | no |
| ncaab | 8,217 | 265 | +0.00295 | [+0.00133, +0.00464] | no |
| wncaab | 1,444 | 70 | +0.00764 | [+0.00356, +0.01216] | no |
| ncaaf | 260 | 10 | -0.00091 | [-0.00587, +0.00437] | no (CI spans 0) |

No sport is dropped. The gain is carried by NBA alt lines (total_alt 12pp+ +0.042, spread_alt 12pp+ +0.030) and
basketball spreads at 8pp+ (ncaab spread 12pp+ +0.012, wncaab spread 12pp+ +0.022). The NCAAB totals cells and the
NCAAF spread cells are each at zero within noise. NBA rests on 29 games.

**Controls (not gating):** (a) NCAAF spread/total 12pp+ Brier(raw) - Brier(fair) = -0.0776 [-0.1108, -0.0517],
10 games: below 0 as predicted (the model beats the line at big NCAAF gaps, so NCAAF must not be shrunk there).
(b) NBA main totals 3pp+ raw - fair = +0.0015 [-0.0119, +0.0151], 29 games: at fair (no prediction).

**Load path:** the code (`live_gap_calibration.py` + the `_cell_calibrate` hook, switch SYNDICATE_LIVE_GAP_CALIBRATION,
absent = off) is on main default-off (7d4010769). The 12-08 window batch was already pinned, so this goes to the
**12-22 window**, and only on the user's LOAD YES. Switching it on is a betting change (it moves live probabilities
the in-play path prices on).
