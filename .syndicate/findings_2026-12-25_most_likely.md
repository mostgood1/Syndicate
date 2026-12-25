# Most Likely page: what the chance should be built from `[2026-12-25, Amyn: "the MOST likely to occur props and game lines ... not based just on the betting price but our sims, trends, advanced analytics, weather"]`

Display only, betting change: no. Page `/most-likely`, API `/api/most-likely`, code `syndicate/features/shared/most_likely.py`, study `scripts/study_most_likely.py`.

## Which probability is most accurate (held out)
Source: `reports/suggested_set/suggested_set_state.json`, 24,668 pregame graded rows 10-13..12-23 (the rows the board suggested, graded at the price shown; picked for
price edge, so not a random sample of all lines). Per sport x family: weight on the sim fitted on the earlier 70% of dates, scored on the later 30%, game-clustered bootstrap.

| cell | test n | w fitted | Brier gain from blending (market minus blend) |
|---|---|---|---|
| nba prop / nba alt / nba main / ncaaf main | 2324 / 2147 / 97 / 251 | 0 | 0 (the sim equals the price here) |
| nhl prop | 930 | 0.05 | -0.0001 [-0.0003, +0.0002] |
| nfl prop | 438 | 0.10 | -0.0006 [-0.0020, +0.0007] |
| ncaab main | 290 | 0.65 | -0.0001 [-0.0010, +0.0005] |
| soccer main | 99 | 0.55 | -0.0052 [-0.0171, +0.0074] |
| nfl main | 71 | 0.20 | +0.0045 [-0.0025, +0.0102] |

**Reading.** In no cell does blending the sim into the books' consensus improve the probability beyond noise, and where the sim stands alone it scores worse than the price
(nhl prop .2427 vs .2341, nfl prop .2688 vs .2484). This agrees with the NFL total, NHL, NBA and NCAAF findings of 12-24. So the page's headline chance is the consensus
de-vigged price (median of each book's own two-way de-vig, fresh quotes only), and the sim is a cross-check flag ("sim sees it lower / higher"). NFL main (n 71) is the only
point estimate that favours the sim; its interval spans 0 and the cell is too thin to act on. `BLEND_WEIGHT` in the module is the one place to change that with a better test.

**Trends, advanced analytics, weather.** They are not separate inputs on the rows the page reads. They reach the sim only through its rates (`current_season_rolling`, ladders,
sample games), and the NFL engine has no roof or weather term (dome bias -5.3 on totals, `findings_2026-12-24_nfl_total_vs_close.md`). Since the sim adds nothing past the price in
held-out tests, a weather or trend overlay would be unmeasurable here until one is fed to the engine and tested the same way. Not built, said plainly on the page footer.

## High hit rate is not the same as profit
Reliability of the market chance, pregame Suggested rows (stated, hit, return at the price shown):
- props: 60-70% stated .638 hit .649 (917), return +5.1%; 70-80% stated .734 hit .754 (305), +6.3%
- alternate lines: 70-80% stated .745 hit .748 (504) +3.3%; 80-90% stated .835 hit .873 (308) +7.7%; 90%+ (34) +7.4%
- main game lines: 60-70% stated .645 hit .580 (176) **-7.4%**; 80-90% stated .850 hit .778 (63) -5.9%
Props and alternates hit about as often as the price says, and returned positive because they were picked on price edge. Main-game-line picks in 60-70% hit 6.5 points below stated.
A plain "most likely" list, with no price-edge filter, carries the books' margin on every row (the page shows the gap: typically -1 to -4 points). Page shows both.

## Defaults (change on the page)
Chance 60% to 88%, DraftKings or Fanatics price present, fresh quote under 1 hour, 4+ books (3 for props), one most-likely rung per ladder (so one player's ladder cannot fill the list).
Not shown: three-way markets (soccer h2h with a draw), one-sided props (anytime scorer). NBA has no book-grid artifact on the fleet today, so NBA rows will not appear until one is built (lead for the board owner).

## Reading this on the fleet
Web reads each sport's `book_grid_<date>.json` (<= 9 MB for NFL) one at a time, keeps only the small candidate list, caches 120 s. Reaches the app at the next `reload-web` (a fleet event, Amyn's yes).
