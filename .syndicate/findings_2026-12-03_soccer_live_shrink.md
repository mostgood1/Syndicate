# Soccer live probability: how far to shrink toward the market (2026-12-03, soccer-owner, read-only)

Why: user 2026-12-03 "when idle, pick the next optimization or useful new item and start on it". The 12-02 soccer grade
(`findings_2026-12-01_live_edge_accuracy.md`, soccer sections) found soccer the most over-confident live sport
(hit - model -10 to -13 pp; 15-20 pp at gaps of 12 pp+) while its edge over the fair is real and late. That grade saw
only >= 3 pp first-sighting flags. This fit uses every live row.

Soccer is paper-only. Nothing here changes a live-money bet. Betting change: no (read-only).

## Method

- Script: `C:\tmp\soccer_shrink\fit.py` (comparison: `cmp.py`). Outputs: `fit_1117_1201.txt` (linear),
  `fit_logit_1117_1201.txt` (logit), `cmp.txt`. Run on the fleet at nice 19, ledgers read from
  `~/syndicate-prod/data/soccer_source/data/live_gameline_ledger/` (production disk, not the git mirror).
- Population: ledger dates 11-17..12-01, `v >= MIN_LEDGER_VERSION`, `game_state` live, segment full, h2h / spreads /
  totals, quote age <= 120 s, both probabilities in (0, 1). Settled by the soccer owner's ESPN finals
  (`soccer_live_finals.jsonl`, 90-minute score; a level h2h final = home did not win). Pushes dropped. Thinned to the
  first row per (match, market, line, 5-minute bucket). **20,458 rows, 195 matches.** Dropped: 33,454 thinned,
  14,949 quote > 120 s, 2,148 pushes, 1,229 no probability, 1,033 not full-game.
- Phase from ESPN key-event wall clocks (`SoccerFinals.progress`): early < 0.40 <= mid < 0.70 <= late.
- Transform = `cell_calibration.calibrate`: `sigmoid(logit fair + k (logit model - logit fair))`. k = 1 is the model,
  k = 0 is the market. In-sample k* by log loss; walk-forward by ledger date (fit on earlier dates, score the next),
  match-clustered bootstrap 95% CI. The linear form (`fair + w (model - fair)`) gives the same picture.

## Result (Brier x 1e4; walk-forward negative = fitted k better)

| cell | rows / matches | k* | B(k=1) | B(market) | WF fitted - model | WF fitted - market |
|---|---|---|---|---|---|---|
| h2h all | 3,929 / 193 | 0.02 | 1604 | 1381 | -256 [-413, -105] | +6 [-19, +32] |
| spreads all | 9,125 / 192 | 0.18 | 2521 | 2250 | -287 [-419, -169] | -12 [-52, +32] |
| spreads late | 2,415 / 191 | 0.18 | 2403 | 2020 | -462 [-632, -288] | -24 [-94, +45] |
| totals all | 7,404 / 195 | 0.22 | 2509 | 2361 | -114 [-206, -24] | +53 [-46, +160] |
| totals late | 1,804 / 192 | 0.24 | 2404 | 2236 | -226 [-373, -91] | -10 [-112, +96] |

Every phase is in `fit_logit_1117_1201.txt`; k* runs 0.00-0.14 for h2h, 0.10-0.20 for spreads, and 0.16-0.28 for totals.

1. **The soccer live model is worse than the no-vig market in every cell and phase.** Shrinking it is a large, clear
   gain over the model (CIs exclude 0 everywhere except h2h/spreads early).
2. **Shrunk, it is not distinguishable from the market.** No cell's walk-forward beats the market with a CI clear of 0.
   The model adds direction (the flag grade's +4 pp hit over the fair), not a level.
3. **h2h has no information beyond the market** (k* about 0).

## What the fleet already holds (#847)

`reports/model_scorecard/model_cell_calibration.json` (generated 2026-12-03 11:30Z) already carries soccer live cells.
Its served `k` is the upper CI bound (`optimizer_factor`), not the posterior mean:

| cell | table k | post_mean | Brier at table k | at post_mean | market |
|---|---|---|---|---|---|
| soccer h2h live | 0.324 | -0.107 (0 used) | 1399 | 1381 | 1381 |
| soccer spreads live | 0.587 | 0.388 | 2322 | 2256 | 2250 |
| soccer totals live | 0.627 | 0.392 | 2399 | 2355 | 2361 |

At the table's k, soccer stays worse than the market in all 12 cells (spreads +72, totals +38, h2h +18 x1e4, pooled).
At post_mean it is about the market. #847 (d) `SYNDICATE_CELL_CALIBRATION_LIVE_PROB` is item F of the 12-08 window.
When it loads, soccer's paper live number would use k about 0.6, about three times the k this fit supports.

## Next (the evaluation owner's call; #847 is not soccer's code)

- Lead to the evaluation area: for cells where the walk-forward cannot beat the market (soccer live), serve the
  posterior mean or k*, not the upper CI bound. Or report the phase split, since late is where soccer's edge lives.
- Soccer owner: re-run this after 12-15 on 12-02..12-14 (blind to this fit) before anyone relies on k* for soccer.
