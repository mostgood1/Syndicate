# G1 cell (NCAAB live full totals, shown gap >= 10 pp) added no flags on 12-10: a small slate, not a defect

Lane `layer2-rail-monitor`, 2026-12-11 (read 09:55Z). Read only, nothing changed on the fleet. Betting change: no.

## Ask
Coordinator: "The G1 cell added no new flags on 12-10, so look into why."

## Hypotheses checked
1. **The display shrink (`LIVE_RAIL_EDGE_CAP_ON`, ncaab|totals|full k = 0.277 at the 12-10 11:30Z fit) collapsed the cell.** EXONERATED.
   `layer2_rail_monitor_probe.py:423` writes `gap_pp = edge.edge` and `model = edge.model`, which are the raw values. The shrunk value lives in `edge.shown` and is never written to flags.jsonl. The check: at 12-11 03:03Z, Howard/Loyola u139.5 was flagged at 7.03 pp. With k = 0.277, that shown gap would need a raw gap of about 25 pp.
2. **The model stopped producing big gaps.** EXONERATED.
   The ledger's main-line share of |edge| >= 10 pp held steady. "Main line" is, per recorded_at batch, the row whose fair is closest to 0.5.

   | slate | games | main-line rows | big rows (share) | games with a big row |
   |---|---|---|---|---|
   | 12-06 | 35 | 3,574 | 132 (3.69%) | 29 |
   | 12-07 | 14 | 1,938 | 79 (4.08%) | 13 |
   | 12-08 | 43 | 5,172 | 139 (2.69%) | 33 |
   | 12-09 | 38 | 5,050 | 114 (2.26%) | 31 |
   | 12-10 | 15 | 1,493 | 33 (2.21%) | 14 |

3. **A small slate, sampled every 20 minutes.** SUPPORTED.
   - 12-10 had 15 NCAAB games, the smallest slate since 12-07.
   - Big rows are short-lived: in 14 games, the episodes spanned 7 to 99 minutes but held only 2 to 17 rows each, out of 246 to 370 rows per game.
   - Across the 36 rail readings between 12-10T20:03Z and 12-11T07:43Z, only 5 game-readings had a newest ledger row at >= 10 pp. They came from 4 games: Fordham, Coppin St, McNeese and Howard ×2.
   - In each of those 5, the newest row was on an off-main line, for example Fordham 136.5 against a rail main of u135.5 at 3.55 pp, and Howard 144.5 against u139.5 at 7.03 pp. So the rail correctly showed a smaller gap on the main line.
   - Scaling 12-09's 5 shown flags by slate size (15/38) gives about 2 expected flags, and P(0 | 2) is about 0.14.
   - Rail NCAAB full-totals flags in the window: 33, max 9.17 pp.

## Verdict
There is no defect. The cell is thin because it rests on the slate size and a 20-minute sample of a signal that lasts a few minutes. No action: G1 keeps grading. If the coordinator wants G1 to grow faster, the lever is reading cadence (more frequent railmon readings during the college window), not the model or the display.

Scripts: `C:\SyndicateProd\research\exit_window_1209\g1_main.py`, `g1_join.py` (run in WSL).

## Follow-up 2026-12-11 ~11:20Z: count G1 from the ledger instead of a faster rail cadence
The coordinator suggested a faster railmon cadence. Instead of making the Windows renderer do more, I checked parity first: 217 of the 219 rail NCAAB full-totals flags from 12-08..12-10 match the ledger's newest row on the same line, with a median |gap - ledger edge| of 0.36 pp (p90 3.4). The ledger therefore already holds the rail's signal at about 1-minute cadence.

New `C:\SyndicateProd\railmon\evcheck\g1_ledger_shadow.py` (read-only). It takes the main line (fair nearest 0.5 per batch) and the first sighting per (game, line, side) at |edge| >= 10, priceable, with quote <= 120 s. It grades on the railmon final chips with a game bootstrap.

| G1 since 12-01 | n | games | hit | fair | hit-fair CI90 |
|---|---|---|---|---|---|
| rail sample (green_cell, 12-11 close) | 90 | 74 | 0.533 | 0.505 | [-0.057, +0.116] |
| ledger, every sighting | 755 | 222 | 0.629 | 0.510 | [+0.070, +0.168] |
| ledger, gap >= 20 | 42 | 34 | 0.714 | 0.499 | [+0.096, +0.336] |

Per day (ledger): 12-01 134, 12-02 125, 12-03 33, 12-04 48, 12-05 186, 12-06 67, 12-07 34, 12-08 69, 12-09 46, 12-10 13. So 12-10 was not 0 in the ledger.

Caveat: the two are different populations. The ledger's first sighting is the minute a gap opens. The rail sees it at the next 20-minute tick, by which time it is often gone or reduced. The ledger count includes gaps no rail reader would have seen. It is the better count for the MODEL; the rail sample stays the count for what a user is SHOWN. Both are now logged nightly: close_auto.py runs g1_ledger_shadow.py after green_cell (logged as `g1_ledger ...`, inside try, and does not affect rc; backup close_auto.py.bak-20261211). No cadence change, no fleet change, betting change no.

## Follow-up 2026-12-11 ~13:20Z: the G1 edge lives in the first ~2 minutes
`railmon/evcheck/g1_decay.py` (read-only) takes each ledger first sighting (n = 755 / 222 games, 12-01..12-10) and grades the same (game, line, side) again at +2, +5, +10 and +20 min. Each later grade uses the fair of the first ledger row at least that many minutes later, and within 120 s of it.

| lag | n | games | hit | fair | hit-fair CI90 | still >= 10 pp |
|---|---|---|---|---|---|---|
| +0 | 755 | 222 | 0.629 | 0.510 | [+0.070, +0.168] | 755/755 |
| +2 min | 253 | 135 | 0.538 | 0.512 | [-0.037, +0.090] | 95/253 |
| +5 min | 184 | 105 | 0.587 | 0.515 | [+0.001, +0.147] | 50/184 |
| +10 min | 124 | 77 | 0.581 | 0.532 | [-0.033, +0.131] | 23/124 |
| +20 min | 45 | 31 | 0.533 | 0.565 | [-0.194, +0.129] | 7/45 |

The later rows exist only while the book still quotes that line. That is survivorship: n falls fast as the main line moves off. Among the survivors, fair drifts toward our side (0.510 -> 0.565), so the book moves to the model.

The first-sighting edge is not a stale-quote artefact. By quote age at the first sighting:

| quote age | n | games | hit | fair | CI90 |
|---|---|---|---|---|---|
| 0-30 s | 297 | 158 | 0.663 | 0.513 | [+0.091, +0.207] |
| 30-60 s | 292 | 152 | 0.586 | 0.508 | [+0.013, +0.146] |
| 60-120 s | 166 | 112 | 0.645 | 0.506 | [+0.064, +0.222] |

Reading: the G1 value sits in the minute a gap opens. A 20-minute rail sample sees what is left (+2.8 pp [-5.7, +11.6]). This is in-sample (10 days), so it is not yet a basis for anything that bets.

**Pre-registration (forward, 12-11..12-24 slates; read on or after 12-25):** ledger G1 at +0 by `g1_ledger_shadow.py` (unchanged), restricted to days >= 12-11.
- PASS if games >= 150 and the hit-fair CI90 lower bound is > 0.
- FAIL if the CI90 upper bound is < +0.03.
- Otherwise HOLD and extend to 01-07.

A PASS makes this a case for a latency-first surface ("a gap just opened" on the rail, and execution's own call). It does not make it a load by itself. Betting change: no.

## Same decay read on other sports (12-11 ~14:30Z; `g1_decay.py <sport>`)
- **WNCAAB** live full totals, 12-01..12-10: +0 n=559 / 75 games, hit 0.571 vs fair 0.504, CI90 [-0.006, +0.134]. +2 min n=160, [-0.049, +0.150]. No clear first-minute concentration. Still >= 10 pp holds at 30-44% out to +20 min, so the gaps there are long-lived rather than brief. The first-minute shape is NCAAB only, so far.
- **NBA / NHL** main full totals: not graded. On 12-08 the NBA ledger had 1 main-totals row at |edge| >= 10 out of 612, and NHL had none, with edge_pp null on totals. The railmon chips also key those sports by abbreviation ("BOS @ ATL"), so this join does not apply. No cell to measure.

## Interim 2026-12-14 ~15:20Z (after the freeze; this is not the pre-registered look)
- Nightly closes for 12-11, 12-12 and 12-13 all ran with rc 0. They graded 97/102, 670/682 and 299/315 flags.
- Forward ledger G1 (days >= 12-11): n=114 over 52 games. Hit 0.702 vs fair 0.509, CI90 [+0.096, +0.295].
- The look needs >= 150 games and is read on or after 12-25. At about 17 games a day, it reaches 150 around 12-20.
- The rail sample since 12-01 keeps drifting down: n=116 / 90 games, hit-fair CI90 [-0.085, +0.078], realised at fair -1.0%. That is consistent with the decay finding. What the rail shows 0-20 min late has no edge.

## 2026-12-19 ~12:30 PM CST: NCAAB live full totals stopped pricing after 12-13 (fleet ledger, read-only)
Forward ledger G1 sightings were 79 on 12-12, 25 on 12-13, 1 on 12-14, 0 on 12-15, 1 on 12-16 and 0 on 12-17/12-18. The cause is not the slate size. 12-15 had 12,930 full-totals rows with an edge, 12-18 had 8,187.

Every withheld row on those days carries `prob_interval_swamps_edge`.

| slate | total_cal c (as_of) | priceable / rows with edge |
|---|---|---|
| 11-25 | 0.296 (fitted) | 4,591 / 20,462 (22%) |
| 12-01 | 0.274 | 6,475 / 22,755 (28%) |
| 12-08 | 0.280 (level zero) | 8,336 / 17,780 (47%) |
| 12-11 | 0.262 | 2,240 / 5,422 (41%) |
| 12-12 | 0.239 | 7,099 / 31,604 (22%) |
| 12-13 | 0.221 | 770 / 8,435 (9%) |
| 12-14 | 0.198 | 9 / 3,344 |
| 12-15 | 0.200 | 40 / 12,867 |
| 12-16 | 0.203 | 12 / 9,601 |
| 12-17 | 0.167 | 0 / 4,374 |
| 12-18 | 0.174 | 0 / 8,187 |

The gate itself is unchanged and applied consistently: every row is withheld exactly when |edge| < sigma (2) * prob_std_err. What changed is the ceiling on |edge| / (2 se). Its p99 was 1.16 on 12-12, 0.95 on 12-14/16 and 0.80 on 12-18.

That fits the calibration's own error model. `total_prob_calibration.std_err` scales the sim error by c and adds the fit's (a, c) uncertainty at the line's disagreement x. For a large x the ratio tends to roughly c / sd(c), so once the daily-refit c is no longer about 2 sd from 0, no NCAAB live total can clear. I did not read var_c directly: the WSL hop timed out, with the host under disk pressure. Treat the mechanism as a strong reading of the ratio ceiling, not a measured sd.

The sims are unchanged (200) and the median se is unchanged. The one join commit in the 12-14 build range (0caf493c3) is record-only.

**Possible link to the decay finding (a hypothesis, untested):** the c fit weights every row of a game. The first-minute sightings carry the information (+0: +7..+17 pp; +2 min: about 0). A fit dominated by later rows would show a falling c even if the first sighting stays informative, and the forward G1 interim before the collapse read [+9.6, +29.5] pp. Fitting c on first sightings, or by time since the gap opened, is the college-basketball owner's call. It is a betting change (it changes what prices).

The forward G1 pre-registration (12-11..12-24) will starve: 116 sightings / 54 games so far, against the >= 150 games needed. It stays on the books. HOLD and extend per its rule.

## 2026-12-19 ~1:30 PM CST: the same collapse in three more live cells, from the per-cell k (`cell_cal`)
`railmon/evcheck/priceable_share.py` (new, no AI) is now in the nightly close as `priceable ...` lines. It compares each live cell's full-game priceable share for the day with the prior 7 days. On 12-18 it raised ALARM on ncaab|totals, wncaab|spreads, nba|spreads_alt and nba|totals_alt. nba|totals (main) also fell, from 7.8% to 0%.

The three new cells are not the college total calibration. Their rows started carrying a live per-cell k stamp (`cell_cal`: cell, k, k_sd) on 12-12 to 12-14, and from then every withheld row is `prob_interval_swamps_edge`:

| cell | before the stamp | with the stamp |
|---|---|---|
| nba totals_alt | 16,647 / 20,446 (12-12) | 0 every day 12-13..12-18; k 0.278 -> 0.110 -> 0.100 (the floor), k_sd 0.105-0.112 |
| nba spreads_alt | 9,737 / 13,319 (12-13) | 2,037 / 23,531 (12-14) -> 7 / 11,753 (12-18); k 0.578 -> 0.419 |
| wncaab spreads | 193 / 398 (12-11) | 298 / 1,128 (12-12, k 0.909) -> 0 / 1,027 (12-18, k 0.446) |

This is the same ceiling as the college totals: once k / k_sd drops to about 2 or below, the k-carried interval swamps every edge. I have not read which load put `cell_cal` on pricing rows from 12-12 (cell-calibration lanes, #847; PR 257's post_mean was queued for the 12-22 window), so that is the open question for evaluation. Live is MAKER_ONLY until the 12-22 START, so these cells cannot bet now. At the restart they will price nothing unless that is the intended outcome.

## 2026-12-19 ~12:45 PM CST: evaluation's answer (session a9fdc75f)
- **No new load put `cell_cal` on these rows.** It comes from #847 (d), `SYNDICATE_CELL_CALIBRATION_LIVE_PROB=on`, loaded 12-08 08:41:18Z (BC-091), and from 12-08 on it carried the k_sd term in `cell_calibration.live_std_err`.
  - A cell gets a stamp only once the nightly table refit (model-scorecard cron, 11:30Z, `reports/model_scorecard/model_cell_calibration.json`) SERVES it: the verdict must be overconfident and the cell must pass the optimizer's games/dates floor.
  - These three cells entered the served table as the window filled. That matches stamps starting 12-12..12-14, but it is not measured: the table keeps no dated history.
  - PR 257 (`SYNDICATE_CELL_K_SERVE`) is NOT loaded. The fleet env has no such key, so the served k is "upper", the CI upper bound.
- **The table on 12-19, per cell:**

| cell | served k | w* (best shrink) | 95% CI | games | k_sd |
|---|---|---|---|---|---|
| nba totals_alt live | 0.10 (floor) | -0.29 | [-0.50, -0.07] | 121 | 0.107 |
| nba totals live | 0.18 | -0.29 | [-0.76, +0.19] | 174 | 0.242 |
| nba spreads_alt live | 0.62 | +0.17 | [-0.26, +0.63] | 109 | 0.229 |
| wncaab spreads live | 0.42 | -0.08 | [-0.57, +0.43] | 253 | 0.256 |

- **Reading:** in all four cells the best held-out blend puts about zero weight (or negative weight) on the model's move away from the market. In nba totals_alt it is proven negative. Pricing nothing there IS the design: "a k the data barely supports cannot by itself clear the gate".
- **Under PR 257's post_mean, k would be LOWER.** totals_alt and wncaab spreads go to the floor and spreads_alt to 0.17, so loading PR 257 on 12-22 prices these cells even less, not more.
- **ncaab|totals is NOT cell_cal.** (d) skips college basketball totals (`_LIVE_PROB_SKIP`); #816 owns them.
- **Recommendation:** zero pricing in these cells is intended; keep it. Pricing a narrower rule inside such a cell (e.g. a big-gap first-sighting rule) needs that rule's OWN measured k (Bet slip per-rule k, e1d17e311, default-off), not a looser cell k. Betting change no.


## 2026-12-19 ~1:30 PM CST: both owners answered — the zeros are intended
- **college-basketball (de6a03fc3).** The first-half c fell to 0.00 for 12-12..12-18; the second half holds 0.20-0.43. Neither a per-half c nor a first-sighting c is worth serving today. My own lead covers serving the gap age honestly, gated on the G1 forward pass.
- **evaluation (51a3d2027).** The #847(d) k-uncertainty term loaded on 12-08, and each cell got its stamp once its 25-day window filled. The held-out blend gives the model's move about 0 or negative weight in all four cells (nba totals_alt -0.29 [-0.50, -0.07]). Narrow rules price through the Bet slip per-rule k (e1d17e311).
- `priceable_share.py` now prints those five cells as `known(<owner ref>)` rather than ALARM, so a new collapse elsewhere still stands out. Both leads are answered.
