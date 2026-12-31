# Signal-score rule rows: contract (2026-12-31, Bet scoring owner)

File: `<data root>/signal_score/rules.json`, written by `scripts/run_signal_score_rules.py` (a separate job from a crontab, not a worker; no restart; no betting path).
Default off: `signal_score/rules_switch.json` {"on": true} or `SYNDICATE_SIGNAL_SCORE_RULES=on`. Reads only `scenario/live_box_*.json` and `live_total_lines_*.json`, and calls the same
`blowout.flag` / `flag_women` the Ask page and alerts use. `counts.json` never includes rule games (a page may add `rules.json` counts to it; the two are disjoint by construction and a test pins that).

Stages: watch (`getting_close`, `line_or_price_fails`, `unproven_record`), opportunity, place. Evidence is `past_record` until a registered forward test passes
(`signal_score/rule_forward_status.json` {"records": {"men_fanatics_30": {"state": "passed", "games": 41}}}); Place needs that. Pass mark (prereg_2026-12-30_blowout_under_forward_test.md):
lower 95% game-clustered bound > 0 and return >= +5% at the executable entry; minimum games Fanatics 30+ 40, Fanatics 20-29 60, Other 30+ 60, Other 20-29 100; stop rule: <= -20% over the first 30 games.

Headline return = price 45 seconds after the trigger (data_2026-12-30_rebuild_ncaab_blowout_45s.txt / _wncaab_blowout.txt, this season): men's Fanatics 30+ +17.1% [+2.4, +30.8] 122 games;
Fanatics 20-29 +11.4% [-0.9, +23.8] 151 (Watch: lower bound below 0); other books 30+ +30.3% [+21.1, +39.5] 242; 20-29 +25.2% [+17.2, +32.8] 338; women's 30+ +46.5% [+35.3, +58.2] 118; women's 20-29 +11.4% [-5.8, +28.9] 75 (Watch).
Women's figures were shaped on the same season (development result). Trigger-price figures are not used.

Row keys: game_key, bet_key (= game_key|market|segment|side|player), market, segment, side, player (null for game lines), box_game_id, rule_id, sport, league (ncaamb | ncaaw), stage, watch_kind, state, label, away, home, away_pts, home_pts, clock, lead, left_s, bet, record, evidence, sport_reason {text, facts, missing, general},
needs {opportunity, place}, why_not_place, plan_size_display_only, headline, check, updated_at. `game_key` uses the UTC date of the write; `box_game_id` is the reliable join.
Sport reason: stored facts only (pace so far vs the pace the line needs, fouls and bonus, free-throw rate); substitutions and the last few minutes' pace are named as missing.

Stale-row fix in the lists builder (`ListsBuilder(now=...)`): a quote's age is judged against now (`ba` + time since `t`); stale quotes and prices of -1000 or shorter stay out of the top lists (game files keep them, flagged).
