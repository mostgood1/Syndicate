# NFL live spreads and totals: why unpriced, what is already recorded, first replay grade `[2026-12-24, lane nfl-total-close-anchor]`

**Why unpriced.** By design, not a fault. `SYNDICATE_NFL_LIVE_DISTRIBUTIONS=record` (loaded 12-08, `REFRESH_WORKER__` env) records the live re-sim's
margin and total histograms but publishes none (`nfl/live_distributions.py`); pricing opens only per cell via `SYNDICATE_NFL_LIVE_PRICED_CELLS`
(empty, so nothing prices) in `cells` mode. With no histogram published the join withholds every full-game spread and total row:
12-20, 1,606 of 2,214 full rows `live_resim_published_no_distribution_for_this_market` (814 spreads, 792 totals).

**Recording our number beside the market already runs; no load is needed.** Every ledger row (`live_gameline_ledger`) carries the market's live line,
`market_fair_prob_over`, quote age and score, plus `model_margin_mean` / `model_total_mean` of the same tick, for spreads and totals, withheld or not.
The evidence log (`live_evidence/nfl`) keeps the full histograms and period/clock (`recordDistributions.live_state`) since 12-08
(ticks with histograms: 12-13 291, 12-14 38, 12-19 6, 12-20 254, 12-21 24, 12-22 24). The gap is grading, not recording. Caveat: 120 sims per tick.

**Replay grade** (`scripts/replay_nfl_live_spread_total.py`, ledger x evidence x nflverse finals; quote age <= 120 s; game-clustered bootstrap, 2000).
The market's live line is its forecast of the final margin / total (spread `line` = expected home margin, checked: |line-model| 3.1 vs 21.9 sign-flipped).
A-B = |model mean - final| minus |market line - final|, so positive = model worse. 23 games only (12-13..12-22 games with both logs and a final):

| market, time left | rows | A-B [CI95] | w* [CI95] |
|---|---|---|---|
| spreads, all | 1003 | -0.00 [-1.11, +1.13] | +0.69 [-0.40, +1.40] |
| spreads 30-60 min | 563 | -0.14 [-1.79, +1.49] | +0.78 [-0.48, +1.63] |
| spreads 15-30 | 252 | -0.12 [-1.15, +1.14] | +0.54 [-0.26, +1.15] |
| spreads 5-15 | 123 | **+0.73 [+0.18, +1.24]** | -0.06 [-0.44, +0.26] |
| spreads 0-5 | 65 | +0.28 [-0.31, +0.78] | +0.43 [-0.30, +1.27] |
| totals, all | 936 | +0.34 [-0.42, +1.18] | +0.16 [-0.38, +0.83] |
| totals 30-60 | 515 | +0.54 [-0.53, +1.86] | +0.14 [-0.61, +0.87] |
| totals 15-30 | 232 | +0.22 [-0.82, +1.12] | -0.08 [-1.64, +1.58] |
| totals 5-15 | 129 | -0.10 [-0.93, +0.78] | +0.45 [-0.22, +1.19] |
| totals 0-5 | 60 | +0.02 [-1.67, +1.29] | +0.62 [+0.04, +1.10] |

Read: a tie with the live market almost everywhere on 23 games, which is too few to call anything proven. Two cells worth the next look: spreads with 5-15 minutes
left, where the model is reliably worse (+0.73), and totals 0-5 minutes, where w* is positive (+0.62 [+0.04, +1.10], one cell of ten, so a lead only).
Nothing here supports pricing any cell. Each Sunday adds about 12 games; the replay re-runs on whatever the logs hold.
