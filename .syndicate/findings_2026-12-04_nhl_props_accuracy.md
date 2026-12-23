# NHL pregame player props: why they lose to the market, and what a fix buys (2026-12-04)

Read-only. Betting change: no. Lane `nhl-period-lines` session (NHL owner thread), coordinator hand-off of the
accuracy program ("We need our sim engines ... focused on accuracy across games and props", Amyn 12-04).

## Data

- Fleet opportunity-population recorder, NHL, 11-05..12-03: first PREGAME sighting per key (36,396), graded with
  the scorecard's own `NhlPopulationSettler` (NHL API box scores): 35,586 graded (669 dnp_void, 141 name issues).
- Served model = `nhl/prop_projections.price_p_over`: Poisson(lam) (saves NB k 16.4), lam = hockeysim's mean.
  lam recovered exactly by inverting the recorded `mp` (0 misses). One observation per (game, player, market, line).
- Split: FIT 11-05..11-20 (11,609 obs), HELD-OUT 11-21..12-03 (9,724 obs, 101 games). Game-clustered bootstrap.
- Scripts: `C:\tmp\nhl_props_acc\` (extract.py on WSL, grade.py, fit.py, fit_constrained.py, shrink2.py).

## Two causes

1. **Level bias: the sim under-projects the over at higher lines** (served vs hit rate vs fair, all dates):
   points 1.5 0.251 / 0.334 / 0.346; SOG 3.5 0.379 / 0.411 / 0.449; saves 23.5 0.441 / 0.545 / 0.501; assists 0.5
   0.304 / 0.333 / 0.332. Goals is level (0.299 / 0.288 / 0.296).
2. **Almost no per-player signal beyond the market**: held-out w* 0.13-0.27 on every market (1 = model as served).

## What the fixes buy, on held-out dates (Brier model - market, 95% CI)

| market | served | mean x a + NB re-fit (plausible bounds) | shrink to market, w fitted on FIT only |
|---|---|---|---|
| assists | +0.0055 [+0.0015, +0.0097] | +0.0054 (a 1.14) | 0.0000 (w 0) |
| goals | +0.0006 [-0.0002, +0.0014] | +0.0005 (a 0.96, k 5) | -0.0001 [-0.0003, +0.0001] (w 0.24) |
| points | +0.0035 [-0.0006, +0.0079] | +0.0031 (a 1.16, k 5) | 0.0000 (w 0) |
| saves | +0.0075 [-0.0097, +0.0250] | +0.0010 (a 1.18, k 5) | 0.0000 (w 0) |
| sog | +0.0085 [+0.0023, +0.0146] | +0.0055 [+0.0004, +0.0107] (a 1.10, k 5) | -0.0006 [-0.0015, +0.0003] (w 0.13) |

- A level / dispersion re-fit helps SOG and saves but does not reach the market. Unbounded fits go degenerate
  (SOG a 1.46 with k 1.0: a nearly flat distribution, i.e. the market by another route). Not worth building.
- Shrinking to the market reaches parity, and the fitted weight is 0 for assists, points and saves: held out,
  the honest NHL prop number for those three IS the market. That machinery already exists (todo #847 cell
  calibration: served k for these cells 0.17-0.53, in `model_cell_calibration.json`), but its switches are all
  absent on the fleet (`SYNDICATE_CELL_CALIBRATION_DISPLAY` / `_RANK_STAKE`; state_model.md), so the board serves
  the raw, losing number. Loading `_DISPLAY` is display only; `_RANK_STAKE` is a betting change (its owner's window item).
- **So no new pricing code is proposed.** The gain has to come from per-player signal; see the input audit below.

## NHL live scorecard cells (the coordinator's second question)

The recorder is not the gap. 11-05..12-02 it holds live NHL rows with a model number on every market: live-aware
h2h 132 games, spreads 105, totals 108; props carry the PREGAME number (no live prop model). The scorecard forms
`p_model = fair + model_edge_pct` (`bucket_search.py:565`), and `model_edge_pct` is None on rows the board does not
price: live NHL spreads and totals are display-only by design (`#773`, `nhl/live_resim.py`), live props are
refused (a pregame projection on a live row), and live h2h carries a model edge on only 31 of the 132 games
(why the other 101 carry none was not chased: a lead for the evaluation owner). So: nothing is
missing from the recorder; NHL live spreads / totals / props are simply not priced.

## Input audit: are the goalie, deployment and xG inputs actually FED? (coordinator relay 12-04 06:35Z)

Read on the fleet's own files (`~/syndicate-prod/data/nhl_source/data/processed`, slates 12-02..12-04) and code paths.

| input | fed? | evidence |
|---|---|---|
| confirmed starting goalie | **yes** | `confirmed_goalies.overlay` rewrites `starting_goalies_<date>.csv` from Daily Faceoff (Confirmed + posted before puck drop); `loaders.build_player_features` sets `is_starting_goalie` by the lineup's name. 12-03: 24/24 rows `confirmed/dailyfaceoff`; 12-04 at 12:05 AM: 7 of 8 still `projected/hockeysim_toi` (confirmations land later in the day). Wrong-starter signature in the graded saves rows: 3 of 574 (lam < 18). Not the loss. |
| line slot / PP unit / TOI | **yes**, NHL API | `ingestion/lineups.py`: 8-game window of api-web box scores, real PP/SH minutes per player (`special_teams_toi`), PP1/PP2 from real PP minutes, L1-L4 / D1-D3 from TOI rank. 12-03: proj_toi 481/481, line_slot 428/481, pp_unit 240/481, proj_pp_toi 333/481 (every team has real PP minutes; blanks are extras). **TOI trend: none** -- `proj_toi` is a flat 8-game mean; line slots are inferred from TOI, not published combos. |
| xG / shot quality | **team: yes; player: no** | team xGF/xGA in-season + score-adjusted (`inseason_team_xg.py`, `team_xg_scoreadj_2026-2027.csv`) drives the game lines. Player finishing is `goal_weight / shot_weight` (blended goals and shots per game, `inseason_season_inputs.py`, W 20 / 10 games of last season); no per-shot location or xG per player. |

Note on the scorecard's timing: the recorder is append-once per key, so the graded number is each key's FIRST
pregame sighting, median 15-26 h before puck drop (saves 6.8 h). The last pregame sighting differs from the first on
0-8% of keys, and its gap to the market is the same within 0.0003. Grading later sightings would not change the story.

### Player-average baseline (held out 11-21..12-03, 101 games; current-season box scores, games strictly before the slate)

Brier(model) - Brier(de-vigged market), game bootstrap:

| market | n | served sim | season avg | last 10 | last-10 rate x last-5 TOI |
|---|---|---|---|---|---|
| SOG | 2,005 | +0.0087 [+0.0022, +0.0148] | **+0.0045** [+0.0002, +0.0090] | +0.0123 | +0.0129 |
| goals | 3,364 | +0.0005 | +0.0007 | +0.0024 | +0.0024 |
| assists | 1,859 | +0.0057 | +0.0081 | +0.0156 | +0.0156 |
| points | 2,060 | +0.0038 | +0.0068 | +0.0152 | +0.0152 |
| saves | 233 | +0.0098 | +0.0151 | +0.0180 | +0.0229 |

- A season average alone beats the sim on SOG. Short windows and a TOI trend are much worse (noise), so a
  recency/TOI-trend input is **not** worth building.
- Saves: the sim's saves mean is uncorrelated with the goalie's own season saves per start (r -0.23 held out,
  -0.11 all dates). Too few rows (233) to fit anything; left alone, noted for a later look.

### Built (default OFF): season-average blend, weight fitted on the FIT window only

lam = (1 - w) x sim lam + w x current-season per-game average (>= 5 games before the slate), w fitted by log loss on
11-05..11-20, scored on 11-21..12-03:

| market | w | served | blend | blend - served (paired) |
|---|---|---|---|---|
| SOG | 0.4 | +0.0087 [+0.0022, +0.0148] | +0.0038 [-0.0010, +0.0085] | **-0.0049 [-0.0072, -0.0026]** |
| assists | 0.3 | +0.0057 [+0.0017, +0.0097] | +0.0030 [+0.0001, +0.0060] | **-0.0027 [-0.0045, -0.0009]** |
| points | 0.3 | +0.0038 [-0.0004, +0.0083] | +0.0012 [-0.0019, +0.0045] | **-0.0026 [-0.0045, -0.0009]** |
| goals | 0.0 | +0.0005 | (unchanged) | 0 |
| saves | (0.8 fit; not shipped) | +0.0098 | +0.0088 | -0.0011 [-0.0265, +0.0268] |

It is a real improvement on three markets, but it does NOT beat the market: SOG and points become not significantly
worse than the market, assists still lose. Shrink-to-market (above) remains the honest number for betting.

Code: `syndicate/features/nhl/prop_season_blend.py`, hooked in `scripts/build_nhl_artifacts.build_props_for_date`
(worker); switch `SYNDICATE_NHL_PROP_SEASON_BLEND=1`, absent = off and byte-identical (tested, off != on).
Reads the boxscore cache `refresh_inseason_season_inputs` already keeps under `nhl_source/data/ingestion_cache/`.
Log line when on: `[hockeysim] NHL_PROP_SEASON_BLEND ... blended= no_history=`. **Loading it changes served prop
prices: a betting change** (window + LOAD YES). Backtest scripts: `C:\tmp\nhl_props_acc\gamelog.py` (WSL),
`baseline.py`, `first_vs_last.py`, `saves_lam.py`.

Not built: player xG (needs a shot-location model from play-by-play; goals is already at market parity, so the
upside is the goals market only), TOI trend (measured worse), published line combos (no free source checked).

## NHL edge hunt (2026-12-04 ~12:30 PM CST, standing task from the coordinator: "hunt for the next sim edge in NHL")

### Live moneyline: the certification read
`scripts/sim_accuracy/live_served_grade.py nhl` (served `model_home_win_prob`, live full-game h2h, quote <= 120 s),
re-run with END 12-03 (copy at `C:\tmp\nhl_props_acc\lsg_1203.py`):

| cell | window | games | Brier model - market [95% CI] | LODO | verdict |
|---|---|---|---|---|---|
| h2h >=10pp | 11-05..12-03 | 102 | -0.0274 [-0.0512, -0.0037] | -0.0216 | PASS |
| h2h >=10pp first, q<=120 | 11-05..12-03 | 87 | -0.0291 [-0.0538, -0.0066] | -0.0221 | PASS |
| h2h >=10pp | 11-19..12-03 | 67 | -0.0221 [-0.0500, +0.0076] | -0.0172 | not yet |
| h2h all gaps | 11-05..12-03 | 163 | -0.0063 [-0.0134, +0.0005] | -0.0054 | not yet |

The effect is stable across both windows (-0.027 vs -0.022). The recent window lacks games, not signal: at that effect
size the CI clears zero at roughly 115 games since 11-19, about 10 more slates. Re-read on/after **2026-12-14**
with END = the day before; certification = PASS in both windows (the green list's own rule). Nothing to build.

### Next-closest cell: pregame game lines (anchor weight)
The daily optimizer (fleet, 12-04 11:30Z) has every NHL pregame game-line cell ahead of the market but unproven and
UNDER-confident: h2h -0.0037 (198 g, w 2.20), spreads -0.0060 (147 g, w 1.51), totals -0.0057 (173 g, w 1.38).
w > 1 on an anchored number points at `SYNDICATE_NHL_MARKET_ANCHOR_WEIGHT` (0.35) pulling the sim too far to the market.

**It cannot be tested on existing files.** `predictions_<date>.csv` is rewritten after the games and its stored odds
see the result: on 208 games 11-04..12-03 those odds score Brier 0.166 (no pregame NHL moneyline does; ~0.24 is
normal), so any anchor sweep on them is void (run and discarded: `C:\tmp\nhl_props_acc\anchor_w.py`).

Built instead (read-only, no runtime change): `scripts/nhl_anchor_weight_grade.py` on the period-line FREEZE, which
keeps each game's first write of the day with `p_home_ml`, `p_home_ml_raw`, `anchor_weight` and the odds the anchor
used. p(a) is exact at a = 0 and a = 0.35, linear in between (labelled approximate). The freeze starts with item Y's
load (12-08). PRE-REGISTERED: run `--start 2026-12-09 --end 2026-12-22 --fit-end 2026-12-15` on/after 12-23; if the
chosen a beats the served 0.35 held out with the CI of (chosen - market) below the served one's point, propose an
anchor-weight change as a betting change for the next window (12-22 is too early: the earliest is the window after).

## Saves props: a shots-against x save% baseline (2026-12-05, read-only; existing files only)

Baseline lam = opponent's current-season shots-for per game (box scores, games before the slate, >= 5) x league save%
(or the goalie's, shrunk to league with ~500 shots). Goalie = the one with 30+ minutes that night. 558 graded saves
rows, 188 games (`saves_base.py` in the scratch folder named above). Brier model - market:

| window | served sim | baseline (league sv%) | baseline (goalie sv%) | baseline - served, paired |
|---|---|---|---|---|
| all 11-05..12-03 | +0.0171 [+0.0046, +0.0294] | +0.0111 [+0.0019, +0.0209] | +0.0108 [+0.0012, +0.0208] | -0.0063 [-0.0141, +0.0018] |
| held out 11-21.. (91 g) | +0.0101 | +0.0033 | +0.0031 | blend (w fit = 1.0) -0.0071 [-0.0184, +0.0054] |

The baseline is better on the point estimate but the paired CIs include zero, and it still loses to the market.
**Not built.** Re-test with more games (the saves sample grows ~6 games a slate); a saves fix needs a paired CI
below zero first. Sim and baseline means correlate 0.84, so the sim is not broken, just noisier.

## 2026-12-06: live certification re-checked against stale quotes; live totals priced from the ledger mean

**Stale-quote check.** The green-list grader admits a row whose game state is newer than its quote
(`live_state_as_of` > `quote_updated_at`), i.e. the model has seen a goal the quote has not. Dropping those rows
(`lsg_strict.py` in the scratch folder named above), NHL live h2h, 11-05..12-03 unless noted:

| cell | as graded | state not newer than quote |
|---|---|---|
| >=10pp, 28 d | -0.0274 [-0.0512, -0.0037] PASS (102 g) | -0.0210 [-0.0408, +0.0010] (109 g) |
| >=10pp first sighting q<=120, 28 d | -0.0291 [-0.0538, -0.0066] PASS | -0.0102 [-0.0302, +0.0075] |
| >=10pp since 11-19 | -0.0221 [-0.0500, +0.0076] | -0.0262 [-0.0474, -0.0025] PASS (77 g) |

Part of the measured edge (most of the first-sighting cell) is quote staleness, which a bettor cannot take if the book
has moved. The 12-14 re-read uses BOTH filters; certification needs the strict one to pass. Lead filed (area:evaluation)
to re-check every green-list cell the same way.

**Live totals (display only today: `live_resim_published_no_distribution_for_this_market`).** The ledger already
carries `model_total_mean` on every live NHL totals row. Pricing P(over) as score so far + Poisson(mean - score)
(`live_totals.py`), quote <= 120 s, one row per (game, line, score), 161 games:

| filter | all rows | gap >= 10 pp |
|---|---|---|
| as recorded | -0.0070 [-0.0160, +0.0023] | -0.0239 [-0.0480, -0.0032] (152 g) |
| state not newer than quote | -0.0052 [-0.0155, +0.0053] | -0.0168 [-0.0419, +0.0075] (144 g), LODO -0.0108 |

Negative-binomial remaining goals (k 20 / 8) changes nothing. Not proven once staleness is removed, so nothing is
built: it can be re-graded from the ledger at any time with no code. Re-read with the live ML on 12-14.

## 2026-12-06 evening: NHL live totals cell hunt, a candidate cell (read-only; PREREGISTERED forward grade)

Same pricing as the 12-06 live-totals section: score so far plus Poisson(model_total_mean - score), quote <= 120 s, and the
strict filter (state not newer than quote). 927 rows, 161 games, 11-05..12-03. Sliced by period and by lean
(`live_totals_cells.py strict`, about 14 cells, so read with multiple comparisons in mind):

- Under-lean (model below the market by >= 10 pp): +0.009 [-0.025, +0.043], 107 games. No edge in any period.
- **Over-lean (model above the market by >= 10 pp): -0.0574 [-0.0972, -0.0185], 84 games, 20 dates, LODO worst -0.047;
  since 11-19 -0.070 [-0.118, -0.018] (55 games). First sighting per game: -0.046 [-0.091, -0.001].**
- It is concentrated in the largest gaps: 10-15 pp -0.005 (CI crosses 0), 15-25 pp -0.012 (crosses), and **>= 25 pp
  -0.181 [-0.264, -0.081], 31 games**. On average there, the model said 0.73 and the market 0.50, and the over hit 0.69.
- Not obviously quote lag: in the >= 25 pp rows the score had been at its current value for a median of 237 s, against 278 s
  in no-gap rows. Shape: the median line is the current score + 0.5 (one more goal), and it is mostly period 3. That fits a
  real mechanism, the pulled goalie and empty-net goals that the sim plays and the market may underprice late. Unproven.

PREREGISTERED (no code: the ledger already records every input). Cell: NHL live full-game totals, strict filter,
quote <= 120 s, model P(over) - market fair >= 0.25, one row per (game, line, score). Window 2026-12-07..2026-12-20,
read on/after 12-21 with `C:\tmp\nhl_props_acc\live_totals_cells.py` (move the date window). PASS: Brier gap CI upper < 0
over >= 30 games AND LODO < 0. Also report the >= 10 pp over-lean cell. Until then live totals stay display-only.

## 2026-12-07: the over-lean cell's fix, built default off

`SYNDICATE_NHL_LIVE_TOTALS_PRICING` (absent = off) in `nhl/live_resim.py`. With it on, the live lane publishes
`totalRunsDist` as score + Poisson(projection.total - score), which is the exact estimator graded above (tested to
1e-4 against the grader's pricer). It does not publish the re-sim's raw histogram. The shared join prices live totals
from that key, so on = every live NHL total gets a model probability and an edge. Off, the lane is byte-identical
(tested). This is a betting change. It loads only if the preregistered forward grade (read on/after 12-21) passes,
then in a window on LOAD YES. Whether admission is the >= 25 pp cell or all rows gets decided with that grade: the
all-rows gap is about 0, so admitting all rows would mostly add noise.

## 2026-12-07: the registered live reads moved into the repo (`scripts/nhl_live_cell_grade.py`)

The scratch graders lived in a folder that gets wiped, so they are now one durable script. The coordinator holds the 12-14
and 12-21 reminders. Verified on 11-05..12-03, strict:
- `lines` reproduces the registered h2h numbers to the digit: >= 10 pp -0.0210 [-0.0408, +0.0010] (109 g),
  since 11-19 -0.0262 [-0.0474, -0.0025] (77 g). This needs the registered bootstrap: one shared RNG stream and the
  original row order. A plain per-cell bootstrap put the 28-day cell at [-0.0397, -0.0002], which would flip the verdict.
  That cell sits on a bootstrap knife-edge, so the 12-14 read must use this script unchanged.
- `totals-cells` reproduces the over-lean >= 25 pp cell exactly: -0.1811 [-0.2641, -0.0814], 31 g, LODO -0.159.
Commands:
- 12-14: `py -3 scripts/nhl_live_cell_grade.py lines --start 2026-11-05 --end 2026-12-13 --strict`, plus the same
  command without `--strict`.
- 12-21: `py -3 scripts/nhl_live_cell_grade.py totals-cells --start 2026-12-07 --end 2026-12-20 --strict`.

## 2026-12-08 ~8:40 AM CST: PRE-REGISTRATION, NHL live h2h >=10pp ANY-SIGHTING (a new rule, not a switch)

- Context: evaluation's strict producer (drops rows whose state is newer than the quote) shows NHL h2h |gap| >=10pp at ANY
  sighting passing in-sample at -0.0276 [-0.0494, -0.0041], 91 games, 11-19..12-07. The registered 12-14 read is
  FIRST-sighting and still fails. Choosing any-sighting after seeing this would be a post-hoc switch, so it gets its own
  forward test. The 12-14 first-sighting read stays as registered, with no change.
- Rule under test (FROZEN with the live rail owner, 12-08 ~8:35 AM CST, before any window data): full-game NHL live h2h,
  model-vs-market |gap| >= 10pp, quote age <= 120 s, EVERY sighting. Graded by evaluation's strict live-cell producer
  (drops rows whose state is newer than the quote), with game-clustered bootstrap CIs.
- Window: games 2026-12-09..2026-12-22 ONLY (none of the 91 in-sample games). Read on 2026-12-23.
- PASS: the bootstrap CI95 upper bound < 0 (model beats market) with >= 60 games. FAIL: the upper bound >= 0. INCONCLUSIVE:
  < 60 games, which extends to 01-05 once with no other change. The cell stays yellow until it passes.
- Promotion on PASS: it goes to the live rail owner as a green-cell candidate, which is a betting change (window +
  LOAD YES). Nothing changes on the rail before then.

## 2026-12-09 ~2:15 PM CST: PRE-REGISTRATION, NHL player_points PREGAME forward grade (evaluation's candidate cell)

- In-sample: evaluation's 28-day scorecard to 12-08 has `nhl|points|full|pregame` Brier skill +0.016 and family/LODO
  pass, with model-side ROI +20.5% [+0.8, +49.2] on 31 games (lead 2026-12-09, product-optimization-program). It is
  thin and at the 30-game floor, so it is not green.
- Rule (FROZEN now, before any window data): the same cell as the daily-accuracy scorecard produces it (`nhl|points|full|pregame`,
  the scorecard's own rows, price convention and settlement). Bet the MODEL'S SIDE on every graded row; ROI and Brier
  skill come from that producer, with game-clustered bootstrap CIs (game = cluster).
- Window: games 2026-12-10..2026-12-30 ONLY (in-sample ends 12-08; 12-09 is excluded from both). Read on 2026-12-31.
- PASS needs all three:
  - (a) >= 60 games.
  - (b) ROI CI95 lower bound > 0.
  - (c) Brier skill vs market > 0.
- TWO-SIDEDNESS gate: report the share of graded rows where BOTH over and under carried a book price, and the split
  by line (0.5 vs 1.5+). If more than half the rows are one-sided, or the ROI comes only from the 0.5 line, the verdict is
  "PASS, one-sided / line-concentrated" and is not promotable to green.
- FAIL: the ROI CI95 upper bound < 0, or Brier skill <= 0. INCONCLUSIVE: otherwise, or < 60 games. That extends once to 01-13
  with no other change.
- Promotion on a clean PASS is a betting change (window + LOAD YES). Nothing changes on the rail or slips before then.

## 2026-12-10 ~7:30 PM CST: SOG props, the sim IGNORES the opponent's shots allowed (mechanism gap; small price gain)

Scripts:
- `scripts/nhl_sog_opponent_read.py` runs on Windows. It reads `C:\tmp\nhl_sog\` (graded.jsonl, gamelog.json), built from fleet files with the extract/gamelog/grade copies in that folder.
- `scripts/nhl_sog_team_elasticity.py` runs on the fleet.
- Population: SOG pregame first sightings 11-05..12-09, graded with the scorecard's NHL settler, 10,284 graded rows (5,075 keys with 5+ prior games).
- Opponent factor: the opponent's prior shots allowed per game, shrunk to league with 10 pseudo-games, divided by league.

**The mechanism gap: the projection does not respond to the opponent's shots allowed.**
- Team-level elasticity, measured on 106 team-games from the fleet `props_recommendations_all_markets` sums vs box scores:

  | quantity | own shots-for | opponent shots-allowed |
  |---|---|---|
  | projected team SOG | +0.82 | **-0.06** |
  | actual team SOG | +0.75 | **+0.71** |

- The level is low too: projected 25.7 vs actual 27.5 per team-game.
- At player level, the served/market lambda ratio falls as the opponent leaks more shots (slope -0.86). It is 1.10 vs the stingiest opponents and 0.89 vs the leakiest. The market's own lambda rises with the factor (+0.06..+0.46 by window), and realised over-minus-fair is flat across the bins. So the book prices the opponent and our sim does not.

**What a fix buys: small.**
- Fitted on dates before 11-21: lambda' = 1.04 x lambda x factor^0.6.
- Held out (11-21..12-09, 2,870 rows, 140 games), Brier minus market goes from +0.00894 to +0.00845. On 12-04..12-09 it goes from +0.00959 to +0.00833.
- The CIs overlap heavily, and the sim stays well behind the market (same conclusion as the 12-04 w* reading).
- Not built as a price change.
- The engine-level fix is the right home: feed opponent shot suppression into the event engine's shot generation, not a post-hoc multiplier. It is logged as a lead for the engine, with this table as its acceptance check: projected opponent elasticity should move from about 0 toward about +0.7.

## 2026-12-10 ~8:30 PM CST: SOG opponent shots-allowed scaling BUILT default-off (`SYNDICATE_NHL_SOG_OPP_SUPPRESSION`)

**Re-fit with the level held at 1.0** (`scripts/nhl_sog_opponent_read.py`, last section; fit on dates before 11-21, held out 11-21..12-09, 2,870 rows, 140 games). Paired game-bootstrap results:

| base | fitted e | Brier minus market (held out) | paired difference |
|---|---|---|---|
| sim alone | 0.6 | +0.00894 -> +0.00813 | -0.00081 [-0.00155, -0.00009] |
| sim + season blend (0.6 sim / 0.4 season average) | 0.5 | +0.00394 -> +0.00324 | -0.00070 [-0.00131, -0.00008] |

Both CIs exclude 0. The model remains behind the market, but by less.

**Built:** `syndicate/features/nhl/prop_opp_suppression.py`, hooked in `scripts/build_nhl_artifacts.build_props_for_date` after the season blend.
- What it does: SOG lambda is multiplied by factor^0.5. The factor is the opponent's prior regular-season shots allowed per game (skater sog from the box-score cache), shrunk with 10 pseudo-games, divided by the league average.
- Absent switch = off, with byte-identical output.
- Tests: `tests/test_nhl_prop_opp_suppression.py` has 5 tests, including the producer off != on reachability test. The season-blend tests still pass (10 in total).
- On the fleet's real cache (before 12-11): 32 teams, factors 0.865 (CAR) to 1.083 (VAN), applied multipliers 0.93..1.04.
- Input: the same `ingestion_cache` the season blend already reads (disk-backed under the data root).
- **Betting change** (it moves served SOG prices): load only in a window with LOAD YES, together with or after `SYNDICATE_NHL_PROP_SEASON_BLEND`. e = 0.5 was fitted on top of the blend.
- After-load reading: on 14+ slates after the load, SOG Brier minus market vs the pre-load served number (the props blend Z reading). Also re-run `scripts/nhl_sog_team_elasticity.py` and expect the projected opponent elasticity to rise from ~0 to ~+0.5.

## 2026-12-10 ~9:30 PM CST: POINTS props, opponent goals-allowed term: NULL (not built)

- Method: `scripts/nhl_points_opponent_read.py`, the SOG read pointed at points. 10,378 graded points first sightings 11-05..12-09. The factor is the opponent's prior goals allowed per game, shrunk and divided by league.
- Unlike SOG, the sim already responds to the opponent here: served elasticity is +0.19..+0.28, against the market's +0.37..+0.49, so the gap is small.
- Fit on dates before 11-21 with the level fixed, then held out 11-21..12-09 (140 games):
  - Sim alone: e 1.3, paired +0.00044 [-0.0017, +0.0026].
  - On top of the season blend: e 1.4, paired +0.00024 [-0.0021, +0.0026].
  - Neither helps.
- A market-plus-opponent tilt (market lambda x factor^0.5) beats the market on the fit window (-0.0010 [-0.0019, -0.0001]) and on 12-04..12-09 (-0.0020 [-0.0036, -0.0004]). It is flat on the larger held-out window (+0.00005 [-0.0008, +0.0009]), so it is unstable and not a cell.
- Nothing built. Points stays under the pre-registered 12-31 forward grade.

## 2026-12-10 ~10:15 PM CST: which NHL prop edges on the board were never graded against their venue (coordinator question)

Board read (`/api/board/layer1?sport=nhl`, 12-11 ~02:35Z, 11 games, 2 pregame):
- Pregame prop rows carrying `edge_vs_market_pct`: SOG 44, POINTS 49, ASSISTS 46, GOALS 33, SAVES 10, and the Polymarket player_assists 24 / player_points 28 / player_goals 1. Live prop rows carry none (pregame number, display only).
- The book-side markets (SOG/POINTS/ASSISTS/GOALS/SAVES) are graded against the de-vigged book: the 12-04 table above, the 12-10 SOG and points reads, and evaluation's scorecard.
- The board's `model_skill.status` still says "unmeasured" on every one except SAVES. That label is stale against the graded evidence, which says the model is behind the book on SOG, assists and points.
- The Polymarket `player_*` rows had NOT been graded by the NHL owner. Graded now: 2,346 first sightings 12-04..12-09, 34 games, scorecard settler.

| market | Brier model minus Polymarket fair | ROI betting the model side at the Polymarket price |
|---|---|---|
| player_assists | -0.019 [-0.035, -0.005] | -10.6% [-19.2, -0.0] |
| player_points | -0.024 [-0.040, -0.008] | +14.9% [-3.8, +41.5] (edge > 0.06: +22.2% [-3.8, +55.0]) |
| player_goals | +0.001 [-0.003, +0.005] | -27.3% (edge > 0.06: -20.2% [-32.3, -8.8]) |

- Reading:
  - The model "beats" the Polymarket fair on Brier because that fair is a poor price. Many quotes sit at -900 / +1000 asks, which makes the comparison weak, not tradable.
  - At the actual prices, assists and goals lose. Points is positive but its CI spans 0.
  - Points agrees with evaluation's book-side points cell (+20% on 31 games).
- PRE-REGISTRATION ADDENDUM (frozen now, secondary to the 12-31 points grade above): the same rule on Polymarket `player_points` pregame first sightings.
  - Window: games 12-10..12-30. Bet the model side at the quoted Polymarket price when model minus fair > 0.
  - PASS needs >= 60 games and an ROI CI95 lower bound > 0. It is read on 12-31 beside the book-side grade.
- Nothing changes on the rail before then.

## 2026-12-10 ~11:00 PM CST: SOG level and dispersion after the blend + opponent fix: no new build

Base: the season blend (0.6 sim / 0.4 season) times opponent factor^0.5, i.e. what loads if both switches load. Held out 11-21..12-09, 140 games. `scripts/nhl_sog_opponent_read.py`, last sections.

- **By line (held out), model / fair / hit:**
  - 1.5: 0.504 / 0.524 / 0.523
  - 2.5: 0.421 / 0.447 / 0.413
  - 3.5: 0.415 / 0.451 / 0.348 (n 158)
  - The model sits ~2-4 pp under the book's P(over) at every line. Realised hits land between them, or below both at 3.5.
- **Level alone is NULL.** A Poisson level fit chooses 1.02; held-out paired +0.00016 [-0.0003, +0.0006].
- **Dispersion "helps" but is not real dispersion.** NB k 4 x level 1.10 cuts held-out Brier minus market from +0.00324 to +0.00148 (paired -0.0018 [-0.0027, -0.0009]). But the unbounded fit runs to k 1.5 x 1.28, the degenerate flat-distribution case the 12-04 section already warned about.
  - Measured per-player SOG dispersion is near-Poisson: pooled var/mean 1.07 over 240 skaters with 20+ games and mean > 1.5, median NB k ~48.
  - So k 4 is not the outcome's spread. It mixes over the model's own lambda uncertainty, which is shrinkage toward the market by another route.
  - That job belongs to the existing cell calibration (#847, `SYNDICATE_CELL_CALIBRATION_DISPLAY` / `_RANK_STAKE`, evaluation's switches) and to board's PR 277 SOG hold. It does not belong in the sim.
- Not built. The remaining SOG gap needs per-player signal the sim lacks (line deployment changes, PP1 shifts within the game). That is a lead only.

## 2026-12-11 ~3:30 AM CST: next-cell hunt -- SAVES and GOALS props: no cell (read-only)

- **Recorder inventory, pregame first sightings 10-16..12-11.** goals 19.5k, points 17.2k, SOG 16.6k, assists 15.5k, saves 2.2k (largest model-vs-fair gap, 0.10), Polymarket player_* ~1.1k each; game h2h / totals / spreads ~0.7k each.
- **SAVES** (scorecard settler, 681 over-side lines, 229 games):
  - Model leans UNDER by 7 pp (lambda 23.2 vs fair-implied 24.1); the over hits at the fair rate.
  - Brier minus market: <11-21 +0.0193 [+0.0018, +0.0360]; >=11-21 +0.0029 [-0.0126, +0.0185].
  - A walk-forward level fix (x1.06, fit <11-21) is held-out paired +0.0007 [-0.0138, +0.0162]. NULL, not built.
  - Same shots-level cause as the SOG section (model team shots 25.7 vs 27.5). If the SOG fixes load on 12-22, re-read saves after.
- **GOALS** (11,160 graded): ROI betting the model side by edge bucket, both windows:
  - The [0, 0.02) longshot-over bucket loses ~-48%.
  - 0.02-0.05 is flat; 0.05-0.10 is -13..-15%.
  - >= 0.10 is +9.9% on the fit window, but -24.8% [-45.8, -3.6] held out.
  - No cell.
- Nothing built; betting change no.

## 2026-12-11 ~6:55 AM CST: 12-22 load-readiness replay -- season blend + SOG opp suppression on PRODUCTION inputs

- **Method.** `scripts/build_nhl_artifacts.py --date 2026-12-11 --props`, run twice: switches off, then `SYNDICATE_NHL_PROP_SEASON_BLEND=1` + `SYNDICATE_NHL_SOG_OPP_SUPPRESSION=1`.
  - Fleet python, this branch's code (= main e5d4bc743).
  - Run on a SCRATCH copy of the fleet's `nhl_source/data` (processed, ingestion_cache, props, odds), with `SYNDICATE_DATA_ROOT` pointed at the scratch and `SYNDICATE_NHL_CONFIRMED_GOALIES=off`. Nothing touched the fleet data root. Scratch deleted after.
- **On-arm log lines:**
  - `NHL_PROP_SEASON_BLEND players_with_history=823 blended=419 no_history=13`
  - `NHL_SOG_OPP_SUPPRESSION teams_with_history=32 scaled=144 no_factor=0`
- **Rows.** 732 = 732, the same keys.

  | market | changed | on/off lambda ratio min / mean / max |
  |---|---|---|
  | SOG | 144 / 144 | 0.708 / 1.028 / 1.280 |
  | ASSISTS | 139 / 144 | 0.700 / 0.987 / 1.436 |
  | POINTS | 140 / 144 | 0.700 / 0.977 / 1.302 |
  | GOALS / BLOCKS / SAVES | 0 changed | 1.000 |

  - These match the design: only the blended markets move. SOG rises on average, consistent with the measured under-level.
- **Verdict.** Both switches are reachable and inert where they should be on real inputs. They are ready for the 12-22 window with LOAD YES.

## 2026-12-14 ~9:30 AM CST: REGISTERED READ, NHL live h2h >=10pp certification (END 12-13) -- NOT CERTIFIED

Ran the registered commands unchanged: `nhl_live_cell_grade.py lines --start 2026-11-05 --end 2026-12-13`, once with `--strict` and once without. The rule is PASS in BOTH windows under the strict filter.

| cell (h2h) | strict | games | dB model-market [95% CI] | LODO | verdict |
|---|---|---|---|---|---|
| >=10pp, 11-05..12-13 | yes | 158 | -0.0199 [-0.0388, +0.0004] | -0.0162 | not yet (knife-edge) |
| >=10pp, 11-19..12-13 | yes | 126 | -0.0230 [-0.0437, -0.0022] | -0.0203 | PASS |
| >=10pp first q<=120, 11-05.. | yes | 158 | -0.0061 [-0.0207, +0.0079] | -0.0014 | no |
| >=10pp, 11-05.. | no | 145 | -0.0249 [-0.0457, -0.0027] | -0.0207 | PASS |
| >=10pp, 11-19.. | no | 110 | -0.0208 [-0.0446, +0.0036] | -0.0174 | not yet |
| **5-10pp, 11-19..** | **yes** | **149** | **+0.0081 [+0.0002, +0.0162]** | **+0.0098** | **LOSES to market** |
| repeat per>=2, 11-05.. | yes | 46 | -0.0511 [-0.0911, -0.0119] | -0.0436 | in-sample only |

- **Verdict: NOT CERTIFIED.** The strict filter passes only one of the two windows. The cell stays yellow, and nothing is promoted.
  - The pre-registered any-sighting forward test (games 12-09..12-22, read 12-23) is the next look.
  - The effect is stable at about -0.02, but the CI still touches 0 on the full window.
- **New finding:** under the strict filter, the 5-10pp band LOSES to the market since 11-19. The money path's 2-sigma bar on a 200-sim number (SE ~3.5pp) admits gaps from about 7pp, which is inside this band. Lead filed to the live rail owner. Live is MAKER_ONLY paused from the 12-11 up, so no money flows meanwhile.
- **Repeat sightings** (per>=2) look strong (-0.051), but they were chosen after seeing the data. Recorded as a hypothesis only.

## 2026-12-15 ~10:10 PM CST: PRE-REGISTRATION, NHL live h2h >=10pp REPEAT sightings in P2+ (found in-sample on 12-14)

- **In-sample (chosen after seeing the data, so a hypothesis only).** At the 12-14 read, strict, 11-05..12-13: the cell `h2h all >=10pp repeat per>=2` (a gap of 10pp or more, NOT the game's first sighting, period 2 or later) scored -0.0511 [-0.0911, -0.0119], LODO -0.0436, on 46 games / 21 dates. Since 11-19 alone: -0.0474 [-0.0868, -0.0036], 45 games.
  - **Mechanism to test:** a gap that persists past the first sighting is less likely to be 200-sim noise (SE ~3.5pp) or a stale quote, so it carries more signal than the first flag.
- **Rule (FROZEN now, before any window data).** Run `py -3 scripts/nhl_live_cell_grade.py lines --start 2026-12-16 --end 2027-01-25 --strict` and read the row `h2h all >=10pp repeat per>=2`. The script is used unchanged from main at this commit.
- **Window:** games 2026-12-16..2027-01-25 ONLY, none of the 46 in-sample games. Read on or after **2027-01-26**. The window is long because the cell fires on about 1.2 games a day.
- **PASS:** CI95 upper < 0 AND LODO < 0, on >= 40 games. **FAIL:** CI upper >= 0 on >= 40 games. **INCONCLUSIVE:** < 40 games, which extends once to 2027-02-08 with no other change.
- **On PASS:** it goes to the live rail owner as a green-cell candidate. That is a betting change (window + LOAD YES). Nothing changes before then.
- The registered 12-23 any-sighting test (games 12-09..12-22) stands unchanged. That rule includes first sightings and all periods, so the two tests do not grade the same population.

## 2026-12-21 ~10:15 AM CST: REGISTERED READ, live totals over-lean cell (>= 25 pp, strict, 12-07..12-20) -- INCONCLUSIVE; live totals pricing stays off

`nhl_live_cell_grade.py totals-cells --start 2026-12-07 --end 2026-12-20 --strict`: 583 rows, 103 games.

- **Registered cell (over-lean gap 0.25-1):** **8 games**, fewer than the 30 the PASS rule needs, so INCONCLUSIVE. The pre-registered window had too few late-P3 over-lean events, and the in-sample 31-game cell (-0.181) does not replicate yet.
- **Cell read above it:** over-lean 0.15-0.25: 15 games, 0.10-0.15: 18 games, first sighting per game: 32 games at +0.0062 [-0.0595, +0.0755], LODO +0.028. None passes.
- **Whole live totals population loses to the market:** ALL +0.0110 [+0.0005, +0.0218], LODO +0.0131 (LOSE), 103 games. The model-under-by-10pp cell loses at +0.0422 [+0.0055, +0.0815], 64 games.
- **Verdict:** `SYNDICATE_NHL_LIVE_TOTALS_PRICING` does NOT load at the 12-22 window. The rule stays one extension (window to 01-04 for the 25 pp cell, no other change) or a close. I extend the window once to 01-04, read on or after 01-05; if it is still under 30 games it closes.
- **Betting change:** no.

## 2026-12-22 ~11:00 AM CST: item Z (props season blend, LOADED 12-08) forward grade, 12-08..12-21 -- REVERT by the rule, but not distinguishable from off; no change proposed on this alone

- **Script.** `scripts/nhl_prop_blend_forward_grade.py` (read-only; rule written into its docstring BEFORE the first run). Served model P(over) (`mp`) vs market-fair P(over) (`fp`) from the opportunity-population recorder, first pregame over-row per (event, market, player, line), outcome from FINAL boxscores. Brier gap, model minus market, clustered by game.
- **Rule (pre-registered 12-22 ~10:50 AM CST).** Bar = the 12-04 backtest's OFF gap to market: SOG +0.0087, assists +0.0057, points +0.0038. KEEP a market if the forward gap is below its bar; REVERT if at or above it.
- **Result (101 games each):**

  | market | rows | forward gap (blend ON, served) | CI95 | bar (off) | backtest ON | verdict |
  |---|---|---|---|---|---|---|
  | SOG | 2,129 | +0.00954 | [+0.00495, +0.01409] | +0.0087 | +0.0038 | REVERT |
  | assists | 1,893 | +0.00254 | [-0.00111, +0.00619] | +0.0057 | +0.0030 | KEEP |
  | points | 2,073 | +0.00485 | [+0.00154, +0.00843] | +0.0038 | +0.0012 | REVERT |

- **Reading it honestly.** The forward gaps are worse than the backtest ON gaps on all three markets (the 11-21..12-03 fit window flattered the blend), and on SOG and points they are no better than the OFF bar. But both of those CIs contain the bar, so the data cannot tell blend ON from the old OFF. The bar also comes from a different population (backtest standard lines, all books) than this one (first pregame sighting, any book), so the comparison is loose. There is no forward OFF arm: only the ON arm was served.
- **Decision.** Nothing proposed. A revert is a betting change (window + LOAD YES) and the evidence is "no demonstrable help", not "harm". The test that would settle it is a paired off/on replay of the same forward slates; the raw sim lambda is not stored, so it needs a scratch replay on the fleet inputs (the 12-11 readiness replay is the pattern). Betting change: no (read only).

## 2026-12-22 ~11:50 AM CST: item Z PAIRED off/on replay, 12-08..12-21 -- blend ON beats OFF on all three markets; KEEP, no revert (supersedes the loose bar comparison above)

- **Script.** `scripts/nhl_prop_blend_paired_replay.py` (read-only). The OFF arm is exact with no re-sim: served lam = (1-w) sim + w season_avg, so sim = (served - w avg)/(1-w), with avg from `prop_season_blend.season_averages(cache, date)` (strictly before the date) and the module's own weights (SOG 0.4, assists 0.3, points 0.3, >= 5 games). Both arms priced Poisson(lam, line), as production prices non-saves props. Served lam = the csv `proj_lambda` for 874 rows (only ~35 players a day are in the csv), else inverted from the recorder's served `mp` (5,221 rows). The pairing is therefore built on `mp`, so the arms inherit any histogram-vs-Poisson difference in `mp` equally. On the 874 csv rows, Poisson(csv lam) vs `mp`: median |diff| 0.0095, p90 0.059.
- **Rule (pre-registered 12-22 ~11:20 AM CST, before the first run, coordinator's wording):** ON is better only if the CI95 upper of (Brier on - Brier off) is < 0; otherwise SOG and points go to Amyn as a revert for 01-05, assists stay.
- **Result (101 games each, first pregame sighting per line, any book, outcome from FINAL boxscore):**

  | market | rows | ON - OFF Brier | CI95 | verdict |
  |---|---|---|---|---|
  | SOG | 2,129 | -0.00776 | [-0.01015, -0.00550] | ON better |
  | assists | 1,893 | -0.00479 | [-0.00656, -0.00307] | ON better |
  | points | 2,073 | -0.00311 | [-0.00467, -0.00144] | ON better |

- **Verdict: KEEP the blend on all three. No revert.** The blend's forward gain over off (-0.0078 / -0.0048 / -0.0031) matches the 12-04 backtest (-0.0049 / -0.0027 / -0.0026) and its CIs exclude 0. The earlier "REVERT" (forward gap to the market vs the backtest's off bar) compared different populations and is withdrawn: the model still sits +0.0095 / +0.0025 / +0.0049 behind the market, but the unblended model would sit at +0.017 / +0.0075 / +0.0082 on the same rows.
- Loaded since 12-08; nothing to load or revert. Betting change: no (read only).

## 2026-12-23 ~10:45 AM CST: REGISTERED READS -- any-sighting live h2h >=10pp FAIL; period lines 14-slate grade; anchor weight (10 games, not decisive)

Data: ledger 12-17..12-22 and period freeze/book_quotes 12-16..12-22 read from the laptop (`syndicate-ro`); 12-09..12-16 ledger and 12-08..12-15 freeze/quotes from the frozen PC copy (the laptop read denies those files; PC copy matches the laptop byte for byte on 12-19..12-21). Scripts used unchanged from main.

- **Any-sighting live h2h >=10pp (rule 5b26d018e).** `nhl_live_cell_grade.py lines --start 2026-12-09 --end 2026-12-22 --strict`, cell `h2h all >=10pp`: 76 games, 14 dates, 143 rows, model-minus-market Brier **+0.0047 [-0.0307, +0.0402]**, LODO +0.0124. Upper bound >= 0 on >= 60 games, so **FAIL** by the registered rule. The cell does not go to the live rail as a green candidate. Same read for the other cells: first sighting <=120 s +0.0164 [-0.0067, +0.0409]; 5-10pp band **LOSES** +0.0165 [+0.0040, +0.0283]; repeat per>=2 -0.0155 [-0.0868, +0.0712] on 20 games (the separate 01-26 registration stands).
- **Period lines, loaded 12-08, 15 freeze days 12-08..12-22** (`nhl_period_grade.py`): 115 games, 932 rows. ALL +0.00354 [+0.00077, +0.00636] w* -0.51 **LOSES_TO_MARKET**. h2h +0.00392 [-0.00007, +0.0080] NOT_PROVEN; spreads +0.00377 [+0.00006, +0.00764] LOSES; totals +0.00304 [-0.00202, +0.00823] NOT_PROVEN; p1 +0.00365, p2 +0.00439, p3 +0.00264, each NOT_PROVEN. w* is negative everywhere: the period model carries no signal beyond the market. No period line is promotable.
- **Anchor weight** (`nhl_anchor_weight_grade.py`, 12-08..12-22): only **10 games** are anchored; 105 freeze rows are `not_anchored`. On those 10: raw (a=0) +0.0223 [+0.0066, +0.0374], served a=0.35 +0.0164 [+0.0049, +0.0274], a=0.7 +0.0106. A heavier anchor is closer to the market, but 10 games cannot move the 0.35 weight. Re-register once `NHL_PREDICTIONS_HISTORY=1` lands (freeze rows then carry the anchor).
- Betting change: no.
