# Live rail: how old the game state is, and whether young state does better (live-rail owner, 2026-12-24)

Betting change: no (display only, default off). Data: fleet ledgers 12-08..12-21 (ledger rows through 12-23 were NOT used for any outcome), flags from
`scripts/live_edge_accuracy.py` (first sightings, full game, edge >= 3 pp, quote <= 120 s), graded on ESPN finals, bootstrap by game (1,000 draws).
Script: `scripts/live_edge_state_age_split.py`. State age = `recorded_at` - `live_state_as_of`. **The young-vs-old split is post hoc; it is a lead, not a result.
The forward test is `live_edge_prereg_1224_spread_stateage.py`, graded on or after 01-05. No outcome from 12-22 on was read.**

## 1. How old the state is (every flagged row, not only greens)
Median state age is 60-80 s for NBA and NHL, ~110 s for college men's spreads and totals, ~120 s for college women's spreads. Share of flags on state >= 120 s old:
NBA 15-21%, NHL 18%, college men 32-44%, college women 31-50%. NFL has 48 flags (109 s median).

## 2. Which current greens lean on old state (price <= 30 s, first sightings, the rule's own gap)
| green | flags / games | share on state >= 120 s | hit - fair, young (< 120 s) | hit - fair, old |
|---|---|---|---|---|
| G1 NCAAB totals >= 10 | 187 / 95 | 55% | +18.3 [+4.8, +31.3] | +6.6 [-6.8, +19.6] |
| S2 NCAAB spreads >= 10 (all lines) | 456 / 184 | 52% | +19.0 [+12.7, +25.3] | +10.0 [+3.1, +17.6] |
| B1 WNCAAB totals >= 12 | 621 / 178 | 40% | +15.5 [+8.2, +22.6] | +13.6 [+5.2, +22.8] |
G5 NCAAF totals could not be graded here (every NCAAF flag failed the ESPN team join, 723 of 723). Over half of the college men's greens are drawn on old state.

## 3. Does the split show in each sport's cells (all flags >= 3 pp, young - old, pp)
NCAAB spreads +2.6 (both arms positive, CIs overlap), NCAAB totals +7.4 (young +7.6 [+4.3, +10.9], old +0.2 [-3.3, +4.1]), NCAAB h2h +3.8,
WNCAAB totals -0.6 (no split), WNCAAB spreads +8.1 (wide), WNCAAB h2h -11.9 (reverse). NBA and NHL h2h read +17 each but on 31 and 28 old-state games;
NBA spreads +2.5, NBA alt lines reverse. **Only NCAAB totals shows a clean split; the rest is noise or one-sided.** So the S2 split (+21.9 vs +7.6) is stronger
than the same idea reads on all NCAAB spreads (+6.1 vs +3.5): a reason for caution.
Time left is a confounder: in NCAAB totals the young-state edge is +18.3 [+13.8, +22.6] with under 20% of the game left but +1.0 [-4.8, +7.0] with 50% or more left, and old state reads +5.6 / -1.9
in the same buckets. In NCAAB spreads young is +11.2 vs old +1.5 under 20% left, and +5.0 vs +3.9 early. The time-left x state-age table is `--time-left` of the script; the whole of Amyn's
time-of-game question is the next item once the college owner's script is on main.

## 4. The change (default off): `SYNDICATE_LIVE_GREEN_STATE_AGE` = off | shadow | on, ceiling `..._MAX_S` (default 120)
Web-side, in `live_stale_hold.apply_state_age` (called from `apply_holds`, so no join edit). Stamps `live_state_age_s` on live NBA/NCAAB/WNCAAB/NFL re-sim rows.
shadow: a green's reason ends with "The score data our model used is N seconds old." on. a green on state older than the ceiling, or of unknown age, drops to yellow with a plain-English reason.
Unknown age is never permissive. Not wired to the Bet slip (that would be a betting change). Turning it on waits on the 01-05 read.

## Table 1 detail

# State age on live flags (edge >= 3.0, quote <= 120s, full game, first sightings)

| sport | market | flags | games | median age s | p90 s | share >= 60 s | share >= cut | unknown |
|---|---|---|---|---|---|---|---|---|
| nba | h2h | 165 | 95 | 70 | 150 | 60% | 21% | 0 |
| nba | spreads | 1882 | 93 | 63 | 133 | 53% | 17% | 0 |
| nba | spreads_alt | 3314 | 71 | 72 | 141 | 62% | 18% | 0 |
| nba | totals | 324 | 9 | 66 | 128 | 57% | 15% | 0 |
| nba | totals_alt | 1051 | 9 | 79 | 151 | 65% | 18% | 0 |
| ncaab | h2h | 775 | 441 | 78 | 235 | 65% | 32% | 0 |
| ncaab | spreads | 11449 | 524 | 106 | 255 | 74% | 44% | 0 |
| ncaab | totals | 5839 | 250 | 109 | 236 | 77% | 44% | 0 |
| nfl | h2h | 48 | 30 | 109 | 277 | 73% | 44% | 0 |
| nhl | h2h | 174 | 103 | 61 | 157 | 51% | 18% | 0 |
| wncaab | h2h | 204 | 120 | 92 | 172 | 69% | 31% | 0 |
| wncaab | spreads | 482 | 60 | 120 | 266 | 81% | 50% | 0 |
| wncaab | totals | 2093 | 212 | 113 | 239 | 82% | 46% | 0 |
