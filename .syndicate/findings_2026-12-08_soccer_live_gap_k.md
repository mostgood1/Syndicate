# Soccer live moneyline: per-gap shrink k — fit, held-out read, and PRE-REGISTRATION (2026-12-08)

Lane `layer2-rail-monitor` (area live-rail). From the soccer-owner lead of 2026-12-07: live h2h rows priced at |gap| >= 10 pp
lose to the market. Read-only research; nothing loaded. Betting change: no (the code lands default-off).

## Method
- Rows: `~/syndicate-prod/data/soccer_source/data/live_gameline_ledger/*.jsonl`, market h2h, segment full, `priceable`,
  live. Binary home win (draw = not home). The first row per game per gap bucket (the soccer owner's unit).
- Finals: `live_state` `match_box`, final status (1,047 finals).
- Transform: #847's logit shrink toward the market's fair price (`cell_calibration.calibrate`). k is fitted by maximum likelihood on [0, 1.5].
- Served k = clip(fit-window game-bootstrap CI upper, 0.10, 1.0). Only cells whose CI upper is below 1 are served.
- Script: `C:/SyndicateProd/research/soccer_gap_k/fit.py` (outputs: `fit_1201b.json`, `fit_1207.json`).

## Held out (fit on 10-xx..12-01, scored on 12-02..12-07)
| cell | fit games | test games | Brier raw | market | served k | served |
|---|---|---|---|---|---|---|
| 3-5pp | 194 | 32 | 0.0299 | 0.0316 | 1.0 (not served) | 0.0299 |
| 5-8pp | 359 | 60 | 0.0876 | 0.0853 | 1.0 (not served) | 0.0876 |
| 8-12pp | 600 | 87 | 0.2102 | 0.2109 | 0.413 | 0.2077 |
| 12pp+ | 658 | 91 | 0.2374 | 0.2275 | 0.335 | 0.2227 |

At 8 pp and above, the served shrink beats both the raw model and the market on held-out games. Each cell on its own is
within about 1-1.3 SE (game-clustered). The quote <= 120 s population (the built `SYNDICATE_LIVE_GAMELINE_SOCCER_QUOTE_AGE`)
gives the same picture (k 0.15-0.17, served 0.437 / 0.372).

## Frozen table (fit through 12-07; `live_gap_calibration.SOCCER_TABLE`)
`soccer|ml|8-12pp` = 0.464 (687 games), `soccer|ml|12pp+` = 0.346 (749 games). Switch `SYNDICATE_LIVE_GAP_CALIBRATION_SOCCER`,
absent = off, independent of the basketball `SYNDICATE_LIVE_GAP_CALIBRATION`.

## PRE-REGISTRATION (written before any 12-08+ game is graded)
- Window: soccer games with ledger dates 2026-12-08..2026-12-21. Read on or after 2026-12-22, with the same script on the same
  unit, and the frozen k above (no refit).
- Primary: the pooled 8 pp+ cells, served-minus-raw Brier per row, game-clustered 95% CI. PASS = CI upper < 0 AND the served
  Brier is <= the market's on the same rows. Secondary (reported, not gating): each cell alone, and the quote <= 120 s population.
- Futility: if the pooled point estimate is >= 0, the table is withdrawn, not refitted.
- A PASS makes it a betting-change window item that needs Amyn's LOAD YES (soccer trades live money). Nothing loads before then.
- After the load, confirm reachability: the soccer ledger's h2h rows carry `live_cell_calibration.version == "live_gap_k_soccer/2026-12-08"`.
