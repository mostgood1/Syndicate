# Time of game x accuracy vs the market: NBA, NHL, NFL, 12-08..12-21 (live-rail owner, 2026-12-24)

Betting change: no. Read-only. Used the college owner's `scripts/live_time_accuracy.py` (PR 390 branch, registered rules: state <= 120 s, quote <= 30 s, BH q=0.10 in
discovery, confirmation on the second half of dates) on flags from `live_edge_accuracy.py --min-edge-pp 0`. Slates up to 12-21 only; 12-22+ outcomes (including the 12-23 NBA late-game ROI) not read.

**NBA: no time effect survives.** 3 discovery cells tested, 0 patterns. Last 10% of regulation (about the last 4.8 min): spread 0-4 min left +9.2 pp [se 6.6], 59 flags / 37 games,
ROI at fair +21%, but Brier skill -0.011 (the model was not the better forecast) and the adjacent 4-8 min block reads -5.6. Pooled first vs second half: spreads +3.9 vs +6.1 (z -0.3),
alt spreads -2.5 vs +0.6, totals -4.7 vs -13.1 (z +0.5). On 12-08..12-21 only 59 fresh-state fresh-quote flags sit in that last block, so the 12-23 reading (+30% ROI, 14 fresh-quote bets) cannot be
confirmed or refuted here; it needs the forward window. Alt lines are mostly negative in every block (alt spreads 24-28 min left -24 pp).
**NHL:** 54 fresh moneyline flags, 0 tested cells; second half +28.6 on 10 flags vs first half -5.3 on 44 (z -3.1) is the only signal and is far too thin. **NFL:** 0 qualifying flags (48 flags, none with state <= 120 s and quote <= 30 s).
**NCAAF and soccer: not gradable from this ledger** (NCAAF 723 of 723 failed the ESPN team join; soccer finals need `--soccer-finals`, not available here).
**College late-game totals: not read** (the college owner registers them on new games).

## Addendum 2026-12-24 (coordinator asked to close the gaps: attrition, NCAAF join, soccer finals, relaxed filters)
Same data, same script, slates 12-08..12-21 only. Rows removed by each filter of the registered population (full segment, graded first sightings; gap >= 3 pp, no OT, state <= 120 s, quote <= 30 s):
| sport | graded flags | games | gap < 3 | state > 120 s | quote > 30 s | kept |
|---|---|---|---|---|---|---|
| NBA | 6,736 | 95 | 0 | 1,192 | 4,051 | 1,481 |
| NHL | 183 | 104 | 1 | 22 | 106 | 54 |
| NFL | 49 | 30 | 0 | 15 | 21 | 13 |
| NCAAF | 716 | 10 | 0 | 251 | 229 | 236 |
| soccer | 2,033 | 148 | 0 | 1,031 | 601 | 401 |
**NHL / NFL are short on flags because of PRICING, not freshness.** Of ~1,200 NHL full-game ledger rows a night, most are withheld (e.g. 12-14: 664 `live_margin_published_for_display_only`,
371 `prob_interval_swamps_edge`, 65 `live_resim_published_no_distribution_for_this_market`); only moneyline is priced. NFL on 12-20: of 2,214 full rows 1,606 are `no_distribution_for_this_market`
(spreads/totals unpriced) and 321 `prob_interval_swamps_edge`; the NFL ledger has files on only a few Sundays. Loosening freshness does not create flags that were never priced.
What would need recording: priced NHL totals/puckline and NFL spreads/totals live rows over a full month of slates.
**NCAAF join: not a naming bug.** All 34 ledger team names resolve once `ncaaf_team_registry.csv` is present; my worktree (data/ excluded) lacked it, so every name failed `team_unresolved`. With the registry
(`SYNDICATE_NCAAF_SOURCE_ROOT`), 716 of 723 flags grade, but they cover only 10 games (bowls and playoff, 12-15..12-21, neutral sites included: Boise @ Texas resolved as scoreboard order). A script that grades from a checkout
without data/ should say "registry missing", not report 100% unresolved: worth a one-line guard in `population_outcomes_espn` (not done here).
**Soccer:** finals from `scripts/soccer_live_finals.py` (ESPN event id = ledger `game_pk`), 148 matches graded; the soccer ledger carries no state clock, 1,031 flags have a state age > 120 s or none.
**Relaxed (state <= 300 s, quote <= 120 s; exploratory):** NBA 22 discovery cells, 0 confirmed; NHL, NFL still thin; NCAAF 1 cell, 0; soccer 9 cells, 0 confirmed (soccer spreads read positive in nearly every block, +4 to +15, so no time shape).
**NBA late game:** under the strict filters the last block of spreads is +9.2 (se 6.6, n 59); relaxed it is +6.6 (se 4.3, n 227). The notable cell is ALT spreads in the last 4 minutes: +17.5 (se 5.3), Brier skill +0.115, ROI at fair +37.5%, n 133 / 35 games relaxed; the stale stratum
reads +18.3 in the same block, so it is not a freshness artifact. Alt spreads are negative in the blocks before it (8-12 min left -3.8, 4-8 min -2.9), and it did not pass BH + confirmation among 22 cells. A late-game NBA edge is consistent with the coordinator's 12-23 reading; the registered way to test it is a forward cell on NBA alt spreads with 4 minutes or less left.
The +30% ROI / 65 games / 703 bets reading was not found in the repo's findings; its source file is needed to reconcile (markets, price basis).
