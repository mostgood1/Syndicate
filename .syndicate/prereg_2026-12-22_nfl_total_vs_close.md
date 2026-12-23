# NFL pregame total vs the close — pre-registration (written 2026-12-22, before any outcome is read)

Question: does the NFL sim's pregame full-game TOTAL carry information the close does not (the NCAAF 12-04 finding was
w* ~0 there, which motivated PR 210's close anchor)? Test on data already collected; no new load.

Step 0 (coverage, before any result): per family (sim projections, closing totals, final scores) print the 2026 weeks
present and their intersection; report n games. Use fleet/laptop artifacts, not the git mirror. If n < 120 games, stop and
report coverage only.

Metric (paired, same games, game bootstrap CI95, 2000 resamples):
- A = |sim_total - final_total|, B = |close_total - final_total|, A - B MAE.
- Optimal blend w*: final = close + w*(sim - close); report w* and CI. Anchor alpha = 1 - w* if w* in [0,1].
- Brier of P(over close) sim vs the 50/50 no-skill baseline, secondary.

Pass rule (fixed now): the anchor is worth building only if w* CI95 upper bound < 0.5 AND the sim does not beat the close
on MAE (A - B CI lower bound > 0). If w* CI95 lower bound > 0.2, the sim carries information: do NOT anchor; log it.
Anything else = inconclusive, no build.

Splits reported but not decision-bearing: weeks 1-8 vs 9-16, dome vs outdoor, total band.
Nothing is loaded by this study. Any resulting switch ships default-off, with an off != on reachability test.
