# Funnel coverage table: what we hold per sport, games and props, pregame and live (2026-12-31, Bet scoring owner)

Method: file listings of the fleet data root on 12-31 (existence only; freshness and content NOT checked unless said), the repo's readers, and one real day of the funnel's own population (2026-12-30, 83,505 distinct lines; "sim" = the line carries our model chance; "2+" = two or more books quoting).
Rule for all of it: unproven data can put a bet in WATCH with its sport reason and an honest label; it cannot raise it to Opportunity or Place, which keep the evidence rules in `signal_rules_registry.json`.

## Funnel today, one day (12-30): lines / with a sim chance / 2+ books
| sport | game pregame | game live | prop pregame | prop live |
|---|---|---|---|---|
| NBA | 7,918 / 7,670 / 2,263 | 10,845 / 10,689 / 4,782 | 5,523 / 5,365 / 1,963 | 8,752 / 8,458 / 5,186 |
| NCAAB | 1,756 / 1,749 / 941 | 10,002 / **0** / 4,574 | none recorded | none |
| WNCAAB | 137 / 135 / 41 | 1,240 / **0** / 519 | none | none |
| NCAAF | 694 / 694 / 352 | 1,218 / **0** / 502 | 1,788 / 1,287 / 923 | 422 / **0** / 291 |
| NFL | 316 / 316 / 256 | none (no live in the population) | 4,897 / 3,683 / 2,295 | none |
| NHL | 285 / **28** / 173 | 405 / 29 / 253 | 1,405 / 1,336 / 543 | 1,363 / 1,326 / 715 |
| Soccer | 2,251 / 957 / 1,587 | 702 / 280 / 374 | 17,736 / 7,510 / 7,495 | 3,712 / 1,681 / 1,841 |
Bold = a gap that blocks the model path. MLB is off-season.

## Data held that could feed each sport (existence checked 12-31)
| data | NBA | NCAAB | WNCAAB | NCAAF | NFL | NHL | Soccer |
|---|---|---|---|---|---|---|---|
| similar past games | `nba_similar_game/index` | `ncaab_similar_first_half` | `wncaab_similar_game` | none seen | `nfl_similar_index` | none seen | none seen |
| team profiles / form | rotation facts | `ncaab_team_profiles`, `ncaab_totals_model` | none seen | schedule/recommendation csv | `nfl_team_form`, `nfl_angles_*` | source artifacts | per-league source dirs |
| live box (score, fouls, possessions, team box) | `live_box_nba` | `live_box_ncaab` | `live_box_wncaab` | live lens | `live_box_nfl`, live lens/resim | live lens | live lens |
| minutes / rotation / role | `nba_rotation_facts`, starter model, game logs | none | none | none | `nfl_role_matches`, `nfl_player_form` | none seen | none seen |
| injuries | `news/nba`, `nba_source/injuries.csv` | **none** | **none** | **none** | nflverse + ESPN game injuries | `news/nhl` | **none** |
| referees | `news/nba/referees` | none | none | none | none | none | none |
| weather | none | n/a | n/a | `live_refresh_loop` weather fetch | same file | n/a | none seen |
| line moves | recorder quote log, `interval_history` (all sports) |||||||
| cheat-sheet notes | `cheatsheets/<sport>` for nba, ncaab, ncaaf, nfl, nhl, soccer (no wncaab) |||||||
| sport reasons for suggested pregame bets | `scripts/sport_reasons.py` (built, default off): NBA, NHL, NFL, NCAAF, soccer |||||||

## Smallest step per cell, and the order I would connect them
1. **Live college chance into the funnel (NCAAB, WNCAAB, NCAAF live games: 12,460 lines, 0 with a sim).** The rail already has a live sim for these (the live game-line ledger); the population records carry none. Step: read the ledger's chance into the lists builder as a display field. Unproven, so those lines can reach Watch only. Biggest gap by lines.
2. **Pregame sport reasons onto rows (NBA, NHL, NFL, NCAAF, soccer; games and props).** `sport_reasons.py` already writes one plain reason per suggested bet from stored facts with dates (rest, role, minutes, injuries with two-source rule, game logs, goalie). Step: attach its text to funnel rows by event, player, market, side, line. Rows with a reason can show in Watch with the honest label; rows without one are labelled "No sport reason stored".
3. **NBA games: injuries, referees and rest.** Held (`news/nba`), not joined to NBA game lines. Step: add a game-level reason line (who is out, the crew, days of rest) to NBA pregame game rows.
4. **NHL game lines: 28 of 285 pregame lines have a sim.** A gap in the model path, not a data gap; the goalie and scratch facts exist in `sport_reasons`. Step: find why game lines are unpriced (population has props at 1,336 of 1,405) before any reason is attached.
5. **NFL and NCAAF: weather, injuries, angles.** Held; the cheat sheet and Ask already read the angles. Step: reuse the Ask/cheat-sheet readers for a one-line game reason on NFL games and props.
6. **Live props.** NBA, NHL and soccer live props already carry a sim; NCAAF live props and NFL live are absent from the population. NBA live-props forward test reads about 2027-01-20; keep Watch-only until then.
7. **Soccer and college injuries:** no source held. The label stays "injuries not checked: no source stored"; do not guess.

## Keeping Watch readable
Watch rows are ranked by the number of independent stored facts behind them, then books quoting, never by price; at most 3 per game, 10 per sport and phase on the page, the rest behind "show more". A row with no sport reason is labelled so and ranks last.
