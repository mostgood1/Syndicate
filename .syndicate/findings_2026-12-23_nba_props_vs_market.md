# NBA props vs the books' de-vigged price, pregame, 2026-10-20..12-22 -- area `nba-props`

Grader: `scripts/grade_nba_props_vs_market.py` (re-run: `python scripts/grade_nba_props_vs_market.py --data-root ~/syndicate-prod/data`).
Numbers: `docs/ai_context/nba_props_vs_market_2026-12-23.json`. Fleet data frozen at 12-22 08:38Z.

## Result

On the pregame cheat-sheet rows (11,736 settled, one per game/player/market/side/line, latest pregame sheet) the model
is **tied with the book in every lined market**. d = Brier(model) - Brier(book), 95% CI clustered by date; positive =
model worse. None of the eight markets is significantly worse, none is better:

| market | n | d | 95% CI |
|---|---|---|---|
| points | 2,591 | -0.0004 | [-0.0014, +0.0007] |
| rebounds | 1,375 | +0.0002 | [-0.0011, +0.0014] |
| assists | 1,144 | -0.0006 | [-0.0015, +0.0004] |
| threes | 1,077 | +0.0001 | [-0.0004, +0.0007] |
| points+rebounds | 1,502 | -0.0004 | [-0.0016, +0.0009] |
| points+assists | 1,207 | +0.0003 | [-0.0012, +0.0018] |
| rebounds+assists | 1,013 | -0.0006 | [-0.0022, +0.0012] |
| PRA | 1,732 | -0.0011 | [-0.0027, +0.0006] |

Steals (57), blocks (38), double/triple double (no two-sided consensus on the sheet): too few to say.
Label from this: `Not proven yet` on the eight markets (cheat sheet + `/nba/props` card), no `Not a bet`.

## Retraction of the first grade posted 2026-12-23

The first grade (model 48% vs hit 39%, ROI -18.7%, points -26%, dd/td overs "worst") used `props_edges_<D>.csv`.
**6,702 of its 10,389 rows are in-play snapshots** (`snapshot_ts` >= `commence_time`), priced after the game began, and the
rest are only the lines the engine flagged. Restricted to pregame rows the picture is mild (ROI -1% to -15% by market, the
loss being mostly the vig) and the de-vigged Brier test above shows no gap. `oddsapi_player_props_<D>.csv` keeps only
the late snapshots, so an edge row's own pregame two-sided pair cannot be rebuilt; the sheet's consensus `p_market` is the
usable pregame de-vigged price. The "model is 20 points high on points" reading is withdrawn.

## What the numbers do show

- Over/under asymmetry in the combos: PA overs hit 43.3% (n=659) vs a fair 50.9%, PRA overs 45.3% (877) vs 50.2%; the unders
  hit 49.6% / 52.4%. Book and model both sit near 50%, so Brier does not move, but a pick-the-under rule on the combos
  paid +2% (PA), +5% (PRA) against -15% / -10% for the overs. Both unproven here; a lead, not a label.
- The sheet's `p_model` runs within 1 point of `p_market` on average; if the model is already shrunk to the market the
  tie is partly by construction. Whether the raw sim beats the book is a separate read.
- `cards_sim_detail` player rows (12-19..12-22) still carry no `team`/`opponent` key (home/away nesting identifies the side).
