# Pre-registered B1 / B2 live totals rules: graded once, 2026-12-22

Lane `layer2-rail-monitor` (live-rail owner). Read only, betting change no. Rules, population and verdict logic are exactly as registered in `scripts/live_edge_prereg_1208.py` on 12-08, before any outcome was read. Window 2026-12-08..12-21, graded once on 12-22.

Data: this PC's frozen fleet ledgers (12-21 ledgers present for both sports) plus ESPN finals; `live_edge_accuracy.py` -> `live_edge_context.py` -> `live_edge_prereg_1208.py`. Output and context are in `C:\SyndicateProd\research\b1b2_1222\`.

| rule | flags | games | hit - fair | 95% CI (games) | verdict |
|---|---|---|---|---|---|
| **B1** WNCAAB full totals, gap >= 12 pp, quote <= 30 s | 382 | 145 | **+9.48 pp** | [+1.59, +17.08] | **PASS** (lower bound > 0 and point >= +2.4) |
| **B2** NBA full totals, same rule | 6 | 5 | -15.57 pp | [-49.2, +31.6] | **THIN** (needs 40 games) |

**B1 detail.** The model is over-confident here: hit 0.597 vs fair 0.502 vs the model's 0.675 (hit - model -7.85 [-15.79, -0.19]). So the edge is real but about half of what the model claims, and a displayed gap overstates it. A split of the window into halves reads 12-08..12-14 +11.77 [-0.17, +25.29] on 57 games and 12-15..12-21 +7.92 [-0.99, +16.88] on 88 games, which are not separately significant, but both are positive. The two-sided share is 0.5%, so the CI is not understated by paired hits.

**B2.** There were only 6 qualifying flags in 14 days. The reason is that the NBA totals cell has priced about 0 since the per-cell k stamp (evaluation 51a3d2027), so there were almost no rows at a gap >= 12 pp to grade. The rule cannot be judged, and under the current k the cell would not show greens anyway. Nothing to decide for NBA.

**Proposal for Amyn's approval (nothing switched on).** The 12-04 rule "never green without a forward-graded cell" is now met for WNCAAB full totals with a gap >= 12 pp and a quote <= 30 s. I propose a green on the rail for exactly that cell, shown with the cap-shrunk gap (k from `/api/model-scorecard/live-cell-k`), not the raw gap, given the over-confidence above. This is display-only (no staking), and the same tier rules apply as for G1. Recommend leaving it off until Amyn says go; I would write it default-off in the intelligence.html tier table. Whether any bet should follow is execution's decision, not live rail's.
