# Findings 2026-12-06: NFL live spreads/totals, per-cell grade and the per-cell switch (lane nfl-live-cells)

User 2026-12-06 17:21:42Z (via coordinator): "this needs to be revisited. This goes against all of our guidance that
nothing shoul dbe globally thrown out - every game, every line, is its own entity". The global gate in question:
`nfl/live_resim.build_game_lens` has withheld `marginDist` / `totalRunsDist` since September (cutoff-replay margin
calibration FAIL, worst bucket 0.4290 vs #499's 0.150), so every live NFL spread/total row is refused
`live_resim_published_no_distribution_for_this_market` and the recorder carries `mp = None` for all of them.

## D5 offline grade (read-only; C:\tmp\livrail\d5, prereg.md written before outcomes)

Population: published `live_resim` ticks in `live_evidence/nfl` 2026-11-09..11-28 that carry both histograms (775
ticks, 31 games). Market: in-play de-vigged main line (most-quoted, >= 3 books, captured -180 s..+60 s of the tick,
same score). Outcome: finals from the nflverse pbp (D4 `finals.json`). Score: per-game mean Brier(model) - Brier(fair),
game-clustered 95% CI. Coverage drops: 33 no quotes per market, 28 spreads / 56 totals under 3 books.

IMPORTANT LIMIT: only OUT-OF-BAND ticks are in this population. In-band ticks (smoothed home win prob 0.35-0.65) are
refused before publication and stored no histogram anywhere. The `record` mode below exists to fix that.

Pooled: spreads 714 ticks / 31 games, gap +0.0215 [-0.0042, +0.0472] NO SIGNAL; totals 686 / 31, +0.0499 [+0.0139,
+0.0859] LOSES.

Per cell (post hoc; a cell that looks good is a lead for a forward grade, never a pass):

| market | cell | ticks / games | gap [95% CI] | verdict |
|---|---|---|---|---|
| spreads | Q1 / Q2 / Q3 | 89/25, 259/31, 161/30 | +0.015, +0.011, +0.015 (all CIs span 0) | no signal |
| spreads | Q4 | 205/31 | +0.041 [+0.009, +0.074] | LOSES |
| spreads | Q4 x model-market gap 15pp+ | 75/28 | +0.124 [+0.048, +0.200] | LOSES |
| spreads | gap < 15pp (any quarter) | 507 | ~0 | no signal |
| totals | Q1 | 89/25 | +0.002 | no signal |
| totals | Q3 / Q4 | 161/30, 190/31 | +0.040, +0.073 | LOSES |
| totals | gap 5-15pp / 15pp+ | 289/31, 221/30 | +0.033, +0.090 | LOSES |
| totals | gap < 5pp | 176/28 | -0.0003 | no signal (ties the market) |

Per game: the sim beat the market in 13 of 31 games on spreads and 12 of 31 on totals. No cell BEATS.
Full table: `C:\tmp\livrail\d5\cells_result.json` (scripts `grade_cells.py`, `cells.py`).

## The switch (default off)

`SYNDICATE_NFL_LIVE_DISTRIBUTIONS` (absent = off), `syndicate/features/nfl/live_distributions.py`:
- `off`: byte-identical snapshot (tested in and out of the band).
- `record`: every tick's histograms + state ride on the lane as `recordDistributions`, including in-band ticks; the
  evidence log keeps it in `extra`. Pricing keys untouched; the join's hit carries no distribution (tested). NOT a
  betting change. Needs a refresh-worker restart (the NFL live re-sim runs in-process) plus the env key.
- `cells`: record + `projection.marginDist` / `totalRunsDist` only for cells on `SYNDICATE_NFL_LIVE_PRICED_CELLS`
  (`market:quarter:scoregap`, `*` wildcard). Empty list = record. A non-empty list IS a betting change (window +
  LOAD YES). In-band ticks never price.

Rule for the list: a cell joins only when its FORWARD game-clustered Brier-gap CI is wholly below 0 (the D5 rule).
On 12-06 no cell qualifies.
