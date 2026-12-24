# NBA pregame win probability vs a coin and vs the market, 2026-10-03..12-23 -- area `nba-games`
508-509 games (predictions_<date>.csv joined to official finals `rotation_stints/games_<date>.csv` and the pregame consensus in `game_odds_<date>.csv`;
the odds file is the last pregame snapshot, not a confirmed close). CIs: bootstrap over games.

## Two different numbers
1. The FILE `predictions_<date>.csv` `home_win_prob` (the old regression model). Brier .2864 [.266, .307] over 509; by month Oct .293, Nov .300, Dec .260; 12-15..23 .261 (72 games here; 92 in PR 394).
   Worse than a coin (.25) by +.037 [+.018, +.058]. Not swapped (1-p scores .324). Cause: overconfidence with almost no signal. Calibration slope 0.14 (p in 0.7+ bin: mean 0.82, hit 0.54);
   elo_diff alone scores .2596; shrinking the model's logit x0.1 gives .2485. Fit on Oct-Nov (slope .09), Dec held-out: raw .2606 -> shrunk .2476 (coin .25). The fix removes the harm; it adds no skill.
   Who reads it: `live_tick` pregame prior (`predictions_<date>.csv`, tick.py:5001/5331) and `edge_win` in the file; NOT the /nba/cards pregame probability.
2. The probability the CARDS serve: `_margin_win_prob(smart-sim margin_mean, scale 6.5)` (nba/cards.py:2243). Brier .231 vs market .217: +0.014 [+0.004, +0.024]; vs coin -0.019 [-0.025, -0.013].
   Underconfident (calibration slope 2.6). The sim's margin blends with the market line (market_anchor margin_w up to 0.95 in Dec), so it is mostly the market; beyond the line it adds a blend weight of 0.19 [-0.02, +0.39].

## Spreads / totals vs the line (predictions-file numbers; line = pregame consensus)
MAE margin: model 13.71, line 11.16. Blend weight on the model's margin 0.007 [-0.107, +0.121] (nothing beyond the line). Totals: MAE model 15.56, line 14.41; weight 0.175 [+0.011, +0.328].
The SERVED sim margin: MAE 11.84 vs line 11.17, weight 0.187 [-0.022, +0.385]. Served totals not graded here.

## Verdict
No evidence a pregame NBA game-line edge is real. Pages that show it: cheat sheets (spreads / moneyline / totals rows) and /nba/cards ML / ATS / total signals. Both labelled "Not proven yet" (display only, on by default, off keys SYNDICATE_CHEATSHEET_NBA_GAME_LINE_LABEL and SYNDICATE_NBA_GAME_LINE_UNPROVEN_LABEL).
Fix off by default: `SYNDICATE_NBA_WIN_PROB_SHRINK` (see PR).

## Live prior replay (live_resim_history ticks 10-20..12-23, 452 games, 22,192 ticks)
The /nba/cards client builds its live ML signal as (1-w)*prior + w*scoreProb, w = elapsed/48 (cards_source.js ~1826), prior = predictions-file win prob (0.75 file + 0.25 logistic(margin/6) in tick.py).
At tip the file prior is 100% of the number. Brier of that signal minus a same-blend signal whose prior is the pregame consensus (a STATIC proxy for the live market, not the logged live quote), by game minute, CI by game:
 minute 0-12:  file +0.061 [+0.039,+0.081]; file shrunk x0.1 +0.035 [+0.022,+0.047]; served smart-sim +0.018 [+0.009,+0.027]
 minute 12-24: file +0.037; shrunk +0.026; served +0.015. minute 24-36: file +0.019; shrunk +0.015; served +0.009. minute 36-48: +0.004 / +0.004 / +0.003.
Check half (games >= 12-01, 149 games, nothing fitted for 'served'; k=0.1 fit on Oct-Nov): minute 0-12 file +0.026 [+0.001,+0.053], shrunk +0.017 [-0.004,+0.039], served +0.010 [-0.005,+0.024].
Readers of the prior: only the client-side live-lens signals and the tick's pregame prior; `edge_win` (the file's edge column) has NO reader in the repo outside the file writer. Bet slip / picks / orders: no server reader of these signals traced.
Fix (default off): SYNDICATE_NBA_LIVE_PRIOR_SERVED=1 uses the served margin/probability as the prior. It overlaps the 01-03 test only in that games from 12-24 on are not used here.
