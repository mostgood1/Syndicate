# FINDINGS: why the prop sim's `projected` stopped predicting beyond the price from 11-13 — no upstream change did it; in NBA the books' lines caught up with the current-season averages the projection is built from, and NCAAF's fall is mostly slate-level outcome shocks `[2026-11-29 ~1:00-1:50 PM CST, lane sim-projection-info-loss, session b7ea4e63; READ-ONLY, nothing loaded; betting change no]`

Asked by lane `cheat-sheet-optimization` (todo `#862`, findings `findings_2026-11-27_cheat_sheet_optimization.md` §11,
proposal 3). Hypotheses H1-H6 were pushed (`6d8b4dbbe`, lanes.md) BEFORE any test.

## Verdict

- **No change upstream of the sheet removed the sim's information.** For each candidate there is a measurement:
  - the join: the sheet's `projected` equals the NBA sim file's served mean on 100% of matched rows in every period;
  - staleness: the sim file is ~19 h old at tip in every period;
  - the calibration: same factor file since 10-04, applied in every period;
  - the minutes (#772): no step;
  - the NCAAF week join: every row matches its own week's artifact.
- **NBA (the robust part):**
  - The served projection is mostly the player's season-to-date average. Its gap to the line correlates +0.95 / +0.93
    with the season-average gap.
  - Over 10-22..11-13, the books moved their lines off last season and onto this season's averages. The median
    |season avg − line| / line went 0.136 → 0.091, then stayed flat. The distance to last season's average went the
    other way, 0.118 → ~0.15.
  - The plain season average lost its excess at the same time as the sim did. In a joint fit (bootstrap over dates):
    - season-average gap +2.02 [+0.88, +3.07] → +0.36 [-1.12, +1.63];
    - the sim's own residual +6.58 [+1.83, +10.85] → -0.67 [-4.42, +3.86].
  - The season average is public. A public number losing its edge means the price changed, not the engine. This is
    the "market began pricing the same information" alternative, measured.
- **NCAAF:** the forward fall is mostly slate-level shocks.
  - 11-13..11-20, overs lost to the fair by 11.2 pts across ALL rows. Actuals went from +15% over the line to −0.8%.
  - The projection sits 10-13% above the line, so 56-60% of the sides it backs are overs.
  - Within slate × side (bootstrap over dates) the slope is +1.25 [+0.00, +2.31] fit vs +0.29 [-1.20, +3.44]
    forward. Those cannot be told apart.
- **Size of the effect being explained.** The pooled fall is about 2 standard errors. Within slate × side the slope
  is +1.14 [+0.57, +1.66] fit vs +0.48 [-0.30, +1.32] forward. NBA alone is about 1.9 SE. The fit window is also the
  window that chose the rule, so some fall was expected anyway. NFL and NHL never had a slope beyond noise in either
  window.

## 1. What the numbers rest on

- **Substrate: production (the fleet)**, read-only, nice 19. The fleet checkout was `e0fe19f7f`; the runs were
  19:32-19:44Z (1:32-1:44 PM CST).
  - Sheets: `~/syndicate-prod/data/cheatsheets/<sport>/<date>.json` + `.reconciled.json`.
  - NBA sim files: `~/syndicate-prod/data/nba_source/data/processed/cards_sim_detail_<D>.json`, read in place.
  - `player_logs.csv` (copied read-only into the kit).
  - NCAAF weekly artifacts: `ncaaf_source/data/ncaaf_prop_projections_2026_wk{4..13}.json`.
- **Population:** every graded, two-sided, featurable primary row, rules-5 primaries applied to EVERY window, so the
  sheet's rule changes cannot move the population (H6).
  - All sports, 10-15..11-27: the sim-form-regression kit's `rows.jsonl` (13,010 rows; with a projection: fit 7,196,
    forward 4,238).
  - NBA 10-20..11-28: re-extracted with the sim file joined. 6,120 rows on 38 dates, 5,069 of them with a projection.
    Fit 10-20..11-12 = 23 dates (2,731 rows with a projection), forward 11-13..11-28 = 15 dates (2,338).
  - NCAAF 10-15..11-28: re-extracted with every week's artifact joined. 2,108 rows; 32 dates carry a projection. 12 of
    those dates are forward, including 3 Saturdays (11-14, 11-21, 11-28).
  - Forward NCAAF in `rows.jsonl` (to 11-27) rests on 11 dates. With a date bootstrap, its intervals are wide.
- **Measures**, per 10% of edge (`cs.sim_edge`, clipped ±0.5):
  - excess slope = section 11's measure;
  - outcome slope = 100·y on the edge;
  - price slope = 100·p_market on the edge (excess = outcome − price);
  - `c_rel` = the share of the sim's relative gap to the line that lands in the actual stat (continuous).
  Bootstrap over games (section 11's method) unless it says dates.
- **Kit (durable):** `C:\SyndicateProd\research\sim_projection_info_loss_2026-11-29\`.
  - Fleet extractors: `extract_nba.py`, `extract_ncaaf.py`, run by `run_extract_*.sh`.
  - Windows analyses: `decomp_by_period.py`, `nba_decomp.py`, `split_slope.py`, `weekly.py`, `daily.py`, `lean.py`,
    `lean_weekly.py`, `line_vs_avg.py`, `level.py`, `within_date.py`, `nba_minutes.py`, `nba_timing.py`,
    `ncaaf_match.py`, `pmodel_edge.py`.
  - Outputs: `nba_rows.jsonl`, `ncaaf_rows.jsonl`, `*_out.txt`.

## 2. The trace: what fills a row's `projected` (file:line, main `e23c603b6`)

1. Sheet: `scripts/build_cheat_sheets.py:646` copies `(r.get("projection") or {}).get("projected")` from the board row.
   - The rows come from `fetch_rows` (`:174`), which reads `/api/board/layer2-shortlist`.
   - A game that has started keeps the last build's rows (`merge_with_record`, `:941`). For NBA that is the last full
     build, ~21:35-21:45Z: the price is ~2-3.5 h before tip.
   - `cheat_sheets.sim_edge` (`syndicate/features/shared/cheat_sheets.py:667`) reads it, plus `line` and `side`.
2. Board: `pipeline/layer2_shortlist.py:2808` and `syndicate/features/shared/book_grid_artifact.py:663` call
   `board_enrichment.attach_projections` (`:1520`), then `_attach_projections_by_sport` (`:1666`).
3. **NBA:** `nba_projections.load_nba_prop_projections` (`syndicate/features/shared/nba_projections.py:97`) reads ONLY
   `cards_sim_detail_<D>.json` over D-1..D+1 (`:112`). `attach_nba_prop_projections` (`:293`) sets
   `projected = prop_ladders[stat].mean` (`:338`).
   - The file is written by `scripts/refresh_nba_oddsapi_props.py::_export_cards_sim_detail_snapshot` (`:4221`). It
     is frozen at its first write: existing games never follow re-sims. Since #778, missing games are added
     (`_merge_missing_cards_sim_detail_games`, `:4162`).
   - Each player's means are calibrated in the sim (`basketball_props_smart_sim.py:4692` →
     `nba_prop_calibration.apply_nba_prop_calibration`, `:364`): `mean = b·m1 + (1−b)·season_avg`.
     - `m1` is the sim minutes × a rate shrunk toward the player's own season rate.
     - The fleet's `nba_prop_calibration.json` (unchanged since 10-04 12:40 CST) sets the weight on the sim at
       b = pts 0.45, reb 0.40, ast 0.50, threes 0.65.
     - With MIN_GAMES = 3, a player with fewer than 3 current games uses the prior season instead.
4. **NCAAF:** `ncaaf/prop_projections.attach_ncaaf_prop_projections` (`syndicate/features/ncaaf/prop_projections.py:1046`)
   reads `newest_index_at_or_before(season, game_week)` (`:875`) and sets `projected = entry["mean"]` (`:1160`).
   - That mean is the player's season-to-date per-game mean, shrunk toward a role or prior-season prior (module
     docstring). It is the same kind of estimator as NBA's.

## 3. Hypotheses (pre-registered) and verdicts

| | hypothesis | measurement | verdict |
|---|---|---|---|
| H1 | staleness: from 11-13 the projection is an older sim | NBA sim file age at tip (median): 19.5 / 19.2 / 18.7 / 19.4 h by period; price age 2.1 / 3.4 / 3.4 / 3.5 h. NCAAF: each row matches its own week's artifact (§5) | **FALSIFIED** |
| H2 | an engine/input change 11-09..11-14 changed the means | `c_rel` NBA 0.28 / 0.47 / 0.29 / 0.49 (unchanged). Calibration file unchanged since 10-04. Sim minutes MAE ÷ season-avg minutes MAE 1.20 / 1.12 / 1.10 (11-11..11-12) / 1.16 / 1.18 (no step). Draw count alternates 100/500 in both windows | **NOT SUPPORTED** |
| H3 | join/source: `projected` stopped equalling the sim | NBA: projected == the file's served mean on 1,074/1,074, 1,651/1,651, 1,205/1,205, 1,100/1,100 matched rows | **FALSIFIED** |
| H4 | the market began pricing the same information | NBA: lines converged on the season average (0.136 → 0.091, flat from 11-13). The price's lean on that average rose (weekly 0.66 → 1.02 → 1.17 → 1.09 → 1.30 → 1.52 → 1.59 → 1.30). The season average lost its excess with the sim | **SUPPORTED (NBA)** |
| H5 | NCAAF has its own cause | slate × side shocks: over-bias −11.2 pts 11-13..11-20, actual vs line +15% → −0.8%. Within slate × side not distinguishable | **SUPPORTED, as a different cause from NBA's** |
| H6 | an artefact of the sheet's population | rules-5 primaries in every window reproduce section 11 exactly (pooled +1.26 / +1.23 / −0.36 / +0.49; NBA +1.85 / +2.22 / −0.20 / +0.71) | **FALSIFIED** |

## 4. NBA: the projection is mostly the season average, and the lines caught up with it

- **Composition:** corr(sim gap, season-average gap) = +0.953 fit, +0.926 forward. The sd of the gaps is 0.193 vs
  0.197. Calibration source by period:
  - 10-20..10-28: prior season on 802 of 1,074 rows;
  - 10-29 on: season on ≥ 99% of rows.
  The calibration's own transition (~10-29) is NOT the 11-13 step: the slope held for two weeks after it.
- **The lines converged** (`line_vs_avg.py`; median |X − line| / line per week, one row per player × market × date):

| week | median gp | \|season avg − line\| | \|prior season − line\| | \|sim − line\| |
|---|---|---|---|---|
| 10-22..10-28 | 3 | 0.136 | 0.118 | 0.149 |
| 10-29..11-04 | 5 | 0.113 | 0.129 | 0.113 |
| 11-05..11-08 | 8 | 0.107 | 0.135 | 0.110 |
| 11-09..11-12 | 10 | 0.103 | 0.164 | 0.092 |
| 11-13..11-16 | 12 | 0.091 | 0.143 | 0.091 |
| 11-17..11-20 | 13 | 0.095 | 0.147 | 0.094 |
| 11-21..11-24 | 15 | 0.095 | 0.161 | 0.094 |
| 11-25..11-28 | 17 | 0.089 | 0.139 | 0.097 |

- **What lost the excess** (`lean.py`; rows with gp ≥ 5 and a prior season; per 10% of each predictor's gap toward
  the row's side):

| predictor | fit outcome | fit price | fit excess | fwd outcome | fwd price | fwd excess |
|---|---|---|---|---|---|---|
| sim projected | +3.36* | +1.21* | +2.15* | +1.60* | +1.34* | +0.25 |
| raw sim (before calibration) | +2.30* | +0.65* | +1.65* | +0.63 | +0.49* | +0.15 |
| season-to-date avg | +2.80* | +1.23* | +1.57 | +1.70* | +1.45* | +0.25 |
| last-5 avg | +1.40* | +0.80* | +0.60 | +1.02 | +0.76* | +0.26 |
| prior-season avg | +0.31 | +0.94* | −0.63 | +1.27* | +0.79* | +0.48 |

  (\* = the interval excludes 0.)
  - In the fit window the market leaned on LAST season (price +0.94) where the outcomes did not (+0.31). It leaned
    too little on THIS season.
  - Forward, the price leans more on this season's average (+1.45) and the edge is gone.
  - Joint fit, bootstrap over dates (`nba_minutes.py`): season-average gap +2.02 [+0.88, +3.07] → +0.36
    [−1.12, +1.63]; sim residual (projected − season avg) +6.58 [+1.83, +10.85] → −0.67 [−4.42, +3.86]. The residual
    is the engine's own contribution beyond the average. It is small in size and its forward interval is wide: whether
    IT lost information cannot be told.
- **Split of the excess slope** (`split_slope.py`, NBA by period):
  - outcome +2.87 / +3.32 / +1.17 / +2.03;
  - price +1.02 / +1.11 / +1.37 / +1.37.
  - The price rise is beyond noise between windows. The outcome fall is within noise per period.
  - `c_rel` on the continuous actual did not fall (0.28 / 0.47 / 0.29 / 0.49). The sim still knows the actual stat
    beyond the line about as well. That part is now in the price.
- **Within slate × side, bootstrap over dates** (`within_date.py`): +1.85 [+0.87, +2.84] → +0.25 [−1.14, +1.51]. The
  NBA fall is not slate-level shocks.
- **Weekly** (`weekly.py`): the excess was +2.24 in 11-09..11-12, then −1.61 / +1.10 / +1.46 / −0.16. Each 4-day bin
  is ±2.7 wide, so this cannot tell a step at 11-13 from the end of a three-week convergence. The line convergence
  above IS gradual, finishing ~11-13.
- The 11-13..11-20 week also had a market-wide NBA over-run: actuals +12.3% over the line against ~0-3% before, and
  over-bias +2.8 pts against −1.9 / −4.0 in the fit window. In the fit window the sim's money came mostly from the
  unders it backed (+7.6 / +7.3 excess), while unders broadly beat the price. Over-runs move levels. They do not
  explain the within-slate fall.

## 5. NCAAF: the right artifact, a mean-vs-line rule, and November slates

- **Join and freshness** (`ncaaf_match.py`): every row's `projected` equals its own week's artifact (lag ≤ 0) in all
  four periods. The 22 "lag +1" rows are Sunday 11-15 games my week mapping puts in week 12. There is no staleness.
  The weekly artifacts' last writes are each Saturday ~11 PM CST (wk10 11-07, wk11 11-15, wk12 11-21, wk13 11-28).
- **Level and side** (`level.py`):

| period | gap (proj − line)/line | actual (v − line)/line | over-bias (pts) | backed sides that are overs | backed overs excess | backed unders excess |
|---|---|---|---|---|---|---|
| 10-15..10-28 | +0.130 | +0.166 | +2.9 | 60% | +8.2 | −1.7 |
| 10-29..11-12 | +0.109 | +0.153 | −0.1 | 60% | +3.9 | +4.3 |
| 11-13..11-20 | +0.119 | −0.008 | −11.2 | 56% | −14.2 | +10.8 |
| 11-21..11-28 | +0.102 | +0.080 | −5.3 | 56% | −6.2 | +6.3 |

  - The projection is a season MEAN of a skewed stat, so it sits 10-13% above a median-like line all season. That
    makes "Sim vs the line" lean over.
  - When a November slate's outcomes fall below the lines everywhere, the market misses too (over-bias −11.2), and
    the sim-backed overs miss more.
  - Removing each slate × side mean moves the forward slope from −0.87 to +0.29 [−1.20, +3.44], against +1.25 fit.
- The game bootstrap treats a Saturday's games as independent, and they share weather and news. Over dates, forward
  NCAAF has 11 clusters. Section 11's NCAAF reading (+1.38 → −0.40) should be read with that width.

## 6. The loads of 11-09..11-14, each against its measurement

| load | what | why it is not the cause |
|---|---|---|
| `8fc72076d` #772 (11-09 15:30Z) | NBA pregame pool roster filter, readmit, expected-minutes merge | sim minutes error vs a season-average baseline: no step (1.12 → 1.10 → 1.16) |
| `c468657e5` #775 (11-10 17:06Z) | NBA book name → engine name at the join | 95% of forward NBA rows are players with a fit-window sim number (§11) |
| `54c43581d` #778 (11-11 00:30Z) | add missing games to `cards_sim_detail_<D>` | existing entries are untouched; projected == file 100%; file age at tip unchanged |
| `3422cb018` #790 (11-13 19:53Z) | season phase once per scoreboard | the calibration ran on season rates for 1,204 of 1,226 rows 11-13..11-20 (phase resolved regular) |
| `9cd7a15d2` / `754d5f3e4` rules v2 / v3 (11-13) | the sheet's sections | read `projected` only; the population here uses rules 5 everywhere |
| `5ed692ea5` (11-14 19:29Z) | NBA grid per-build lookups | projected == file 100% after it |
| `40d5d6a4a` #801 (11-14) | NCAAF evening kickoffs on their own date's board | NCAAF rows match their own week's artifact before and after |
| env BC-007 / BC-008 (11-10) | NCAAB live mechanisms | NCAAB live only |

## 7. Proposals (a person decides; nothing here was built or loaded)

1. **No engine fix is indicated.** Nothing upstream broke. Changing the NBA prop engine or its calibration because
   of this reading would be fixing a defect that was not found.
2. **Section 11's v6 proposal stands, and this gives it a mechanism.** v6: Sim vs the line stops featuring as a bet
   section; the sim's number and "Our sim" line stay on the rows. The section's launch record was an early-season
   effect. It is display only, not a betting change.
3. **Optional, pre-registered for next season (not now):** feature Sim vs the line in NBA only while the lines are
   still off the current-season averages.
   - The test: median |season avg − line| / line above ~0.11, or a median of under ~10 games played.
   - Register it before the 2027-28 opener. Score it on that season's first four weeks against the matched-row
     control.
   - It rests on one season, which is why it is a test and not a rule.
4. **NCAAF structure (for the section's owner):** a mean compared with a median-like line leans over.
   - The sim-form-regression hand-over raised this too.
   - POST-HOC, it does not help NBA: the served `p_model` − fair edge collapses the same way, +16.2 [+1.7, +28.9] →
     −0.5 per 10 pts.
   - For NCAAF it is +2.4 [+0.05, +4.2] → +1.1 [−2.4, +5.1], which cannot be told apart. No change is proposed on
     this evidence.

## 8. Leads (not followed)

- **The NBA sim's minutes are worse than the player's plain season-average minutes in every period.** MAE ratio
  1.10-1.20; the sim under-projects by 0.4-2.1 min. One row per player × date, 1,967 player-nights, 10-20..11-28.
  It is an engine lead (the model-engine standard's "estimator vs mechanism" question). It is not this lane's cause:
  the ratio has no step.
- **The excess of the sim's own residual** (projected − season avg) was +6.58 per 10% in 10-29..11-12. If a forward
  sample confirms it, that is the engine's real, priceable contribution, and it is a small number. Before spending
  on the engine, measure it on a full forward month.
