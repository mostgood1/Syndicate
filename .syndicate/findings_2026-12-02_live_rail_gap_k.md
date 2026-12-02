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
