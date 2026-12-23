# NBA live props: does shrinking the re-sim toward the book price help? -- area `nba-props`

Betting change: no (analysis only). Data: first-sighting rows, 11-18..12-20, 139,400 rows, 214 games, 30 dates
(same grader run as findings_2026-12-23_nba_live_props_window.md, re-run on the laptop with `--dump-rows`).
Script: `scripts/nba_live_props_shrink_test.py <dir with rows_full.csv>`. p = p_books + k (p_model - p_books).
dBrier = Brier(shrunk) - Brier(books); positive = worse than the books. CIs are 95% bootstrap clustered by game.

## Result: the best shrink is near zero. The re-sim adds nothing to the book price.
| rows | k* (all dates) [95% CI] | held-out (fit 11-18..12-03, test 12-04..12-20): fitted k | k=0.2 | raw model |
|---|---|---|---|---|
| all quote ages | 0.092 [0.039, 0.146] | k=0.113: -0.0002 [-0.0010, +0.0007] | +0.0006 [-0.0009, +0.0021] | +0.0419 [+0.0343, +0.0498] |
| quote <= 120 s | 0.051 [-0.007, 0.107] | k=0.046: -0.0001 [-0.0005, +0.0002] | +0.0008 [-0.0007, +0.0024] | +0.0412 [+0.0330, +0.0493] |
| quote <= 30 s | -0.048 [-0.146, 0.048] | k=-0.038: -0.0001 [-0.0006, +0.0004] | +0.0030 [+0.0002, +0.0059] | +0.0535 [+0.0387, +0.0683] |
Leave-one-block-out (4 date blocks): fitted k 0.03-0.11, dBrier between -0.0008 and +0.0005 -- every interval spans zero.
By market, k* (<=120 s): threes 0.15, points 0.06, assists 0.06, combos 0.05, rebounds 0.02; the all-age k* is 0.09-0.16.

## Reading
- The earlier "about 5x too extreme, shrink 0.2" estimate does NOT survive held-out dates: a fitted shrink is no better than
  the books (all CIs include 0), k=0.2 is at best level and at <=30 s significantly worse, and the fresh quotes (<=30 s) favour k=0.
- With the quote fresh, the re-sim carries no information beyond the book. A shrink is not worth shipping.
- Recommendation: do not tune a shrink; label live NBA player-prop re-sim rows "Not a bet" (page/label only), until a
  re-sim change beats the books on held-out dates. Threes (k*~0.15) is the only market worth re-checking on more data.
- Not yet done: by-hand check of the worst rows (a bug could hide a signal).
