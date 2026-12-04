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
