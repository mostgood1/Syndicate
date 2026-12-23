# NBA live prop re-sim vs the books, 11-18..12-20, first sighting -- area `nba-props`

Script: `scripts/grade_nba_live_props_window.py` (wraps `scripts/nba_live_prop_grade.py`, the lane nba-live-prop-grade grader
from commit e5f629d8c, whose pre-registered 11-11..11-16 run found the engine worse than fresh books in all twelve cells).
Full numbers: `docs/ai_context/nba_live_props_window_2026-11-18_12-20.json`. Run read-only on the old fleet's frozen files
(`live_evidence/nba`, `nba_source/tracking/book_quotes`, `player_logs.csv` to 12-20). 214 games, 1,816,401 graded ticks,
139,400 first-sighting rows. d = Brier(re-sim) - Brier(books' de-vigged median), 95% bootstrap CI clustered by game; positive =
re-sim worse.

## Result (first sighting): the re-sim LOSES to the books in every market group and age cell
| group | <=30 s | 30-120 s | 120-900 s |
|---|---|---|---|
| all | +0.049 [+0.039, +0.058] | +0.039 [+0.033, +0.044] | +0.036 [+0.031, +0.042] |
| points | +0.046 | +0.035 | +0.034 |
| rebounds | +0.041 | +0.039 | +0.031 |
| assists | +0.037 | +0.033 | +0.030 |
| threes | +0.016 [+0.002, +0.030] | +0.015 | +0.016 |
| combos | +0.057 | +0.043 | +0.041 |
Every interval is above zero. Rows where re-sim and books differ by >= 5 pp (<=120 s quotes, all groups): the re-sim CLAIMED +20.4 pp,
the realised edge was +1.0 pp [-0.1, +2.1].

## Fault hunt (coordinator's four checks), partly done
- Calibration by model probability (<=120 s quotes, first sighting): the re-sim is monotone but about 5x too extreme.
  model 0.06 -> hit 0.44; 0.15 -> 0.47; 0.25 -> 0.48; 0.35 -> 0.47; 0.45 -> 0.48; 0.55 -> 0.51; 0.65 -> 0.52; 0.75 -> 0.53;
  0.84 -> 0.55; 0.92 -> 0.61. So the SIDE is not flipped (a flipped side would be reversed), but the probabilities carry
  little more than a fifth of their spread. A shrink toward the book price is the obvious test (candidate k about 0.2).
- Not done: stats-so-far / remaining-minutes check by hand on the worst rows, state freshness vs quote, the Suggested rows
  where model edge and price edge disagree (needs the board's per-tick row log, not the raw pre/post-tip summary file).
- 100-draw Monte Carlo noise (~0.002 Brier) does not explain a +0.04 gap.

## Resume
`py -3 scripts/grade_nba_live_props_window.py --data-root <data root> --from 2026-11-18 --to 2026-12-20 --json out.json --dump-rows rows.csv`
(data root on the laptop; run at low priority, ~25 min, ~600 MB). Needs `SYNDICATE_DATA_ROOT` set to the same root.
