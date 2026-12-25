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

## Round 2 `[2026-12-25, goal narrowed by Amyn: best legs for parlays and SGPs, judged on accuracy not profit]`
Script `scripts/study_prop_inputs.py` (NBA player props, 13,988 graded rows from the daily sheets, 10-20..12-23; sheet pool, not every priced line). Features use only games before the row.
Logistic on the no-vig price as a fixed offset + one feature; fit on the earlier 70% of dates, scored on the later 30%; interval widened for 8 features (Bonferroni).

| input | rows | Brier gain vs price alone | adjusted 95% | reading |
|---|---|---|---|---|
| last-10 form vs this line | 13,845 | -0.00023 | [-0.0011, +0.0006] | nothing |
| sheet projection | 12,393 | -0.00011 | [-0.0014, +0.0010] | nothing |
| record vs this opponent | 4,862 | -0.00085 | [-0.0024, +0.0005] | nothing |
| minutes trend (last 5 vs 15) | 10,912 | +0.00005 | [-0.0013, +0.0014] | nothing |
| rest days | 10,912 | +0.00019 | [-0.0006, +0.0010] | nothing |
| 15-game level vs line | 10,912 | -0.00053 | [-0.0022, +0.0011] | nothing |
| opponent allows (stat, prior games) | 6,472 | +0.00016 | [-0.0008, +0.0010] | nothing |
| sim vs price | 12,393 | +0.00059 | [-0.0004, +0.0015] | nothing |
| all together | 3,900 | -0.0046 | [-0.0088, -0.0011] | WORSE (overfits) |
Positive gain = helps. Agreement (>=2/3/4 of 5 signals favour the side): hit minus priced -1.6 / -0.6 / +1.9 pts; the last has n=1,082, interval [-1.4, +5.5], not distinguishable from 0.
**Not tested (said plainly):** injuries/lineups (sheet `injury` is empty on 2,253 of 2,253 recent rows, `dvp`/`matchup` also empty), weather and roof (no weather data on any row; no free feed pulled), home/away, pace, NFL/NHL/NCAAF props. Those need their own feeds before they can be tested.

**Price bands, ALL graded NBA sheet props (not only Suggested):** 50-60% stated .531 hit .530 (6,121); 60-70% stated .637 hit .643 (775); 70-80% stated .708 hit .758 (66). The price is well calibrated on props.
**Leg accuracy table** (Suggested pregame, by sport x line type x band, game-clustered interval): NBA alternate lines 70-80% hit .755 vs .746 stated, 80-90% hit .874 vs .835 (CI -1.5 to +9.5 pts); NHL props 60-80% hit 0.8-1.6 pts above stated; NBA/NCAAB/NCAAF/soccer main lines 50-60% hit 1-7 pts BELOW stated (CIs mostly span 0, soccer -6.6 [-14.5, +0.5]).

**Same-game pairs, NBA props, both legs >=55%** (joint hit minus product of the chances; game-clustered): same player same direction **+7.1 pts [+1.2, +13.0]** over 750 pairs (later 30%: +3.6 [-2.3, +10.9]); same player opposite direction -2.1; teammates and opponents about 0, and the later 30% flips sign (-3.3 / -1.4), so they cannot be told from independent. Suggested-pool pairs (>=60% each): same player +15.7 pts [+3.4, +28.4] (71 pairs); other categories indistinguishable. So only "same player, same direction" is shown as moving together; everything else is treated as independent and labelled so. Our sims' joint outcomes are not stored per leg, so no model joint was tested.

**NBA odds grid (coordinator question 4):** not a fault. The refresh worker builds a grid only for the Central "today" (12-24) and a sport with no shard that day is `skipped_no_shard`; NBA's quotes are in `tracking/book_quotes/2026-12-25.jsonl` (12.7 MB, written 00:59Z). The NBA grid for a date is a 10-44 MB file, so web must not parse it: this PR makes the worker write a small candidate file `most_likely/<sport>_<date>.json` from the grid it already builds (one hook line in `book_grid_artifact.py`, claimed by lane bet-slip) and web skips any grid over 20 MB. Until that worker change loads, NBA rows will not show on the page.
