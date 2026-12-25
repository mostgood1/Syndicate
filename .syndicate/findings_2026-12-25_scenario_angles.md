# Scenario angles: do pregame angles move the total beyond the line? (2026-12-25, lane scenario-engine)

Question (Amyn): teams, setting, people, game shape should matter; show every one, learn the weights, one fitted model.
Hypothesis written before fitting: setting angles (night, prime time, short rest) and people angles (referee, coach) move the total a
little, mostly already priced into the closing line; live they might matter more once the game leaves script.

Pregame fit (`scripts/fit_scenario_angles.py`): 5,423 REG games 2006-2026, target = final total minus closing total line,
ridge, leave-one-season-out. 21 angles, 6 penalties, 27 models. Held-out MSE: market alone 177.254, market + all angles 176.343.
Passing the "matters" bar (added value > 0.05 and helped >= 60% of seasons): wind, division game, new starting QB, level of the
total, each about 0.3-0.5 points per standard deviation. Night, Thursday, Monday, Sunday night, holiday, short rest, bye, dome,
turf, cold, referee, coach history, team over-tendency: no gain beyond the line.

Live fit (`scripts/fit_scenario_angles_live.py`): 2,639 games 2016-2025 x 5 clock checkpoints, target = points still to come,
baseline = pregame total x time left, pace so far, margin x time left; angles x time left. Leave-one-season-out, 28 models.
Held-out MSE 93.490 (baseline) vs 93.523 (with angles, penalty at its maximum). No angle helps in a majority of seasons except
cold (7/10, +0.10) and late season (7/10, +0.08), both below any useful size.

Not tested: play-caller/coach behaviour when ahead or behind (needs per-coach drive data), on-field combinations and matchups
(participation data now at ~/nfl_history_pack/participation), tonight's drive efficiency (no 2016+ live feed to train on).
Caveat: game_context temp/wind are actuals not forecasts; the schedule file's wind/temp are also actuals, so the wind angle
at fit time used the weather that happened. Its tonight value needs a forecast.
Angles tried in total: 21 pregame x 2 targets, 55 models fitted.
