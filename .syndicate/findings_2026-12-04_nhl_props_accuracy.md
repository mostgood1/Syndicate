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
- **So no new NHL prop code is proposed.** The accuracy gain has to come from the sim's INPUTS (per-player
  signal), not its pricing. Next: an input audit of hockeysim's prop path (TOI / line slot / PP unit / opponent
  shot suppression) against a player-average baseline, per `model_engine_standard.md`.

## NHL live scorecard cells (the coordinator's second question)

The recorder is not the gap. 11-05..12-02 it holds live NHL rows with a model number on every market: live-aware
h2h 132 games, spreads 105, totals 108; props carry the PREGAME number (no live prop model). The scorecard forms
`p_model = fair + model_edge_pct` (`bucket_search.py:565`), and `model_edge_pct` is None on rows the board does not
price: live NHL spreads and totals are display-only by design (`#773`, `nhl/live_resim.py`), live props are
refused (a pregame projection on a live row), and live h2h carries a model edge on only 31 of the 132 games
(why the other 101 carry none was not chased: a lead for the evaluation owner). So: nothing is
missing from the recorder; NHL live spreads / totals / props are simply not priced.
