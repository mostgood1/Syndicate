# NCAAF live full-game registry rows re-measured (evaluation owner, 2026-12-24; betting change YES when switched on, default OFF, listed for 01-05)

Rows: `measured_market_skill.MEASURED_MARKET_SKILL[("ncaaf", market, "full", "live")]`, measured 2026-09-14 on 75 games of weeks 1-2.
Method: raw fleet `ncaaf_source` live ledger 10-01..12-23, STRICT (state not newer than the quote), quote <= 120 s, one row per game x line x score, ESPN finals, game-clustered bootstrap (2,000, seed 7). `scripts/evaluation_feeds/ncaaf_live_totals_regrade/registry_remeasure.py`. Same metrics as the registry (MAE of the model's mean vs the live line for totals and spreads, Brier vs the de-vigged market for h2h).

| market | row today | window | games | model | market | diff [95%] | new class |
|---|---|---|---|---|---|---|---|
| totals | LOSES, MAE +1.88 [+0.79, +3.04] | 10-01..12-23 | 461 | 9.679 | 9.431 | +0.249 [-0.031, +0.542] | **PARITY** |
| | | 10-01..11-08 | 252 | 10.069 | 9.429 | +0.640 [+0.269, +1.026] | loses |
| | | 11-09..12-23 | 209 | 9.337 | 9.432 | -0.095 [-0.521, +0.361] | parity |
| spreads | PARITY, +0.51 [-0.40, +1.40] | 10-01..12-23 | 461 | 9.471 | 9.552 | -0.080 [-0.324, +0.165] | PARITY (both halves parity) |
| h2h | PARITY, Brier -0.014 [-0.031, +0.002] | 10-01..12-23 | 537 | 0.1609 | 0.1490 | **+0.0119 [+0.0054, +0.0185]** | **LOSES** (+0.0115 early, +0.0123 since 11-09) |

I used the WHOLE season as the registry window, not the 11-09-on regime, because the registry's rule is that a thin or favourable window must not erase a measured loss. The totals row therefore reads parity, not "beats". The h2h row was wrong in the other direction: the 09-14 parity became a loss once there were 537 games.

## Which surfaces read these rows (and whether the new numbers change them)
1. `layer2_board._apply_skill_reliability`: ranks a row's score by `skill_reliability` (1 - 5 x the established relative loss, floor 0.5). Totals 0.530 -> **1.000**; h2h 1.000 -> **~0.82**; spreads unchanged.
2. `portfolio_commit` (stake sizing): the stake's model edge is multiplied by the same factor, so NCAAF live totals stakes would GROW (about 1.9x) and h2h stakes shrink 18%. It never refuses.
3. `projection_skill` label on each row (the verdict text the rail/board shows).
4. `cell_grades` registry row (shadow; stake multiplier min-across-sources; display only today).
Surfaces 1 and 2 move money, so it is a betting change. **Default OFF** behind `SYNDICATE_MMS_NCAAF_LIVE_REMEASURE=on` (overlay at import; absent = today's table, byte for byte). The registry's own stake rule is one-sided: only the h2h half is risk reduction (could go in a window sooner, as a risk reduction, if wanted); the totals half raises stakes on a cell that is otherwise unconfirmed, so it should wait for the G5 reads. They share one switch today; splitting them is a two-line change if wanted.

## Matching fix vs green status (coordinator, 16:41Z)
With `SYNDICATE_STRICT_FINALS_LOOSE_MATCH=on` both NCAAF cells would pass strict, the totals cell by 0.0001. Now separated: `strict_live_cells.UNCONFIRMED` forces `pass=False` (keeping `pass_computed` and `held`) for `ncaaf|totals|full|live` and rail rule `G5_ncaaf_totals_any`, whatever the switch says. The fix can load without any new green; an entry comes out only with its held-out read (G5: 01-05 interim, 01-20 final; the totals cell: a read on games dated 12-24 on).

## avg_clv book-clock patch (released by the NBA games owner via the coordinator)
`closing_quotes` refuses a close whose parsed `book_updated_at` is at or after the start when `SYNDICATE_CLOSING_QUOTES_BOOK_CLOCK=on`; default behaviour unchanged. Test added. Display (portfolio `avg_clv`) and the NBA/WNBA tick fallback only; 01-05 list.
