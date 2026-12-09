# NCAAF bowls: the postseason gap and a first backtest (lane ncaaf-bowls, 2026-12-09)

## The gap (read-only, fleet + CFBD, 2026-12-09)
- The NCAAF pipeline is regular-season only: `generate_smartsim2_ncaaf_projections.load_cfbd_games` / `_cached_games`, `week_state.build_week_state` and the loader's games cache all keep `seasonType=regular` only.
- Fleet `ncaaf_week_state_2026.json` (13:46Z): last week 15 = 1 game (Army-Navy, 12-12 20:00Z). Last projection CSV wk15.
- CFBD `/games?year=2026&seasonType=postseason`: 40 FBS-v-FBS games, 12-15 22:30Z .. 01-03; 11 kick off before the 12-22 window ends. None gets a sim today. (CFP later rounds not yet listed.)
- NCAAF live re-sim reads ESPN + SP ratings, not the projection CSV, so live bowl pricing is today's behaviour either way.

## The fix (PR #261, default-off)
`SYNDICATE_NCAAF_POSTSEASON` off|display|on; bowls at virtual week = last regular week + 1 (2026: 16). display withholds every postseason row's edge on the board. on = a betting change.

## Backtest, 2025 bowls (read-only; C:\SyndicateProd\research\ncaaf_bowls\bowl_sim.py + grade_bowls.py)
Ratings = as-of in-season blend over regular weeks 1-15 (the L25 construction at week 16). 44 FBS-v-FBS final bowls simulated (2 unrated skipped). Close = CFBD /lines (DraftKings, else median of providers). Comparator = the same engine's 2025 regular-season L25 sims. 2024 bowls not run (no 2024 as-of PPA cache). CIs = bootstrap over games.

| arm | set | n | sim margin MAE | close MAE | gap | cover Brier at close | side win (sim vs close) |
|---|---|---|---|---|---|---|---|
| off (today) | bowls | 44 | 12.83 | 11.69 | +1.13 [-0.58, +2.79] | 0.280 [0.233, 0.329] | 0.523 [0.386, 0.659] |
| off | regular wk3-15 | 325 | 12.60 | 11.68 | +0.92 [+0.40, +1.42] | 0.269 | 0.487 |
| m2 (12-22 anchors) | bowls | 44 | 11.86 | 11.69 | +0.17 [-0.44, +0.75] | 0.253 [0.234, 0.271] | 0.523 |
| m2 | regular wk3-15 | 644 | 11.96 | 11.92 | +0.04 [-0.10, +0.18] | 0.249 | 0.522 |

gap(bowls) - gap(regular): off +0.22 [-1.53, +1.95]; m2 +0.12 [-0.49, +0.72].

Reading: on 44 bowls the sim behaves as it does in the regular season. It does NOT lose more to the close on bowls (falsification test MET for "bowls need special handling": the difference CI includes 0, wide at n=44). It also shows NO edge over the close on bowls: the off arm loses by ~1.1 pts of margin MAE, and the anchored arm ties it. So: display is safe and fills the every-game-has-a-sim gap; `on` would price bowls off a model that does not beat the close there, so it is NOT recommended for betting. Revisit `on` only with the 12-22 anchors loaded and a forward read.
