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

## Player history rebuilt (2026-12-25)
Old gate kept a player-game only if his FINAL reached the role minimum, and the receiving series existed only for completions, so
zero-catch games were absent ("over 0.5 receptions" read ~100%, parlay thread saw 99% vs 47% at the books). New gate
(`scripts/build_scenario_nfl_player_index.py`): in the sample for a team game if he reached the role minimum in 2+ of the team's
previous 4 games; the game is kept as a zero series if he touched a play (passer, rusher, intended receiver) in it, since books void
players who do not play. Zero-final rate: receptions 12.4% (was 0.0%), pass yards 1.1%, rush yards 3.2%.
Pregame vs 2,002 recorded 2025 lines: log loss market 0.6858, model 0.7357 (old index 0.7879 on 1,926 lines). By stat (new): receptions
0.705 vs market 0.679; receiving yards 0.730 vs 0.693; rushing yards 0.825 vs 0.689 (held off page); passing yards 0.774 vs 0.690.
Props still never lean. Not redone: the in-game calibration map (props_calibration.json) was fitted on the old index.

## Unit matchups (2026-12-25, follow-up PR)
`scripts/build_scenario_matchup_table.py` + `scripts/fit_scenario_matchup_angles.py`: per team-game epa per pass / rush / red zone and
pressure rate (sack or QB hit per dropback), 2016-2026, rolling last 8 games as-of kickoff (shrunk, league-centred), each offense
joined with the defense it faces. 6 angles (pass, rush, red zone, pass protection vs pass rush, pass defenses alone, pass offenses
alone), 2,559 games 2017-2025, leave-one-season-out, 11 models. Held-out error 175.767 market alone vs 175.743 with all six:
nothing beyond the closing total (pressure_matchup the only one that helped in 7 of 10 seasons, +0.04). Not tested: participation-based
on-field combinations, individual receiver-vs-corner matchups (needs coverage assignments the free data does not have).

## Prop angles vs recorded 2025 lines (2026-12-25; rule in `scripts/test_prop_angles_vs_market.py` docstring, written before the run)
2,022 (player, stat, week) rows. Extension of the market chance by (a) how much the opposing defense has allowed of that stat over its last
8 games, league-centred, and (b) a top-2 teammate / QB1 listed Out or Doubtful on the pregame injury report (flag fires on 17% of rows;
a first version using "no stats that week" fired on 60% and was discarded as unreadable). Leave-one-week-out held-out log loss gain, 10 fits:
defense-allowed: pooled -0.0013, by stat -0.0012 / -0.0009 / -0.0013 / +0.0023 (rec yds, rec, rush yds, pass yds); teammate-out: pooled -0.0001,
by stat +0.0002 / -0.0007 / -0.0018 / -0.0105. None passes the bar (>= +0.001 and better in >= 60% of weeks). Neither moves prop chances
beyond the market. Not tested: live props (no recorded live prop outcomes to grade against), position-specific allowed (WR vs CB assignments).
