# Tonight's reasons tables (as of 2026-12-31 ~22:50Z) - files only, nothing live reads them

All rows: history is games finished before the slate; injuries are ESPN's list collected 10:15Z today (column `asof` = when the file was written).
Team codes: NBA = NBA stats codes (SAS, NYK, NOP, GSW), NHL = NHL codes (TBL, LAK, SJS, VGK, WSH), NFL = nflverse (LA, LAC, WAS, JAX).
`_l5` / `_l10` = mean of the player's last 5 / 10 games this season, `_season` = season mean. NFL has no with/without table yet.

| file | grain | key columns |
|---|---|---|
| tonight_games.csv | one row per game | sport, date, home, away, home_abbr, away_abbr, spread_home (negative = home favoured), total, p_home (no-vig moneyline), source |
| tonight_share_of_work_nba.csv | one row per player on a team playing | player_key (NBA id), player, team, opponent_tonight, games_season, last_game_date, minutes_l5/l10/season, min_share_*, usage_*, fga_share_*, pts_share_*, injury_status/type/return_date, minutes_projection_sim (our sim's projection) |
| tonight_share_of_work_nhl.csv | same | minutes_*, toi_share_*, shot_share_*, pp_toi_min_*, pp_share_*, sh_toi_min_* (power-play/short-handed minutes are filled for only about 1 player in 8 (the NHL time-on-ice feed is loaded through the 2025 season plus part of this one)) |
| tonight_share_of_work_nfl.csv | player on a team playing this slate (Dec 31 to Jan 3) | snap_pct_*, carry_share_*, target_share_calc_*, air_yard_share_calc_* (game-level shares from play-by-play and nflverse snap counts) |
| tonight_with_without_nba.csv / _nhl.csv | player x teammate pairs where the teammate is on tonight's injury list | player, teammate, teammate_status, n_with, n_without, minutes_with, minutes_without, minutes_diff (NBA also usage_*, pts_*, reb_*, ast_*; NHL shots_*), ready (3+ games both ways) |
| tonight_rest_travel.csv | one row per team-game | rest_days (full days off), back_to_back, games_in_4, games_in_6, travel_km, tz_shift_h, away_streak, home_stand, opp_rest_days, rest_adv; NFL: short_week, after_bye, roof, temp_f, wind_mph, weather_source (observed / forecast / indoor) |
| tonight_blowout_games.csv | one row per game | spread_home, total, p_home, bucket (spread size), blowout_threshold, favourite_games_in_bucket, favourite_win_rate, blowout_rate, regulars_change_mean_fav (mean change in the regulars' minutes/snaps when the favourite is in that bucket) |
| tonight_blowout_players.csv | one row per regular on a team playing | mean_blowout_win / mean_blowout_loss / mean_close (mean change in minutes or snaps vs own prior-5 average), count_*, n_blowouts, ready (3+ blowouts) |

Caveats: NBA/NHL blowout tables rest on this season's closing lines only (small samples: read `ready` and counts). College is built but not part of tonight's export.
NFL roof is blank for a few stadiums (ARI, ATL): treat blank roof as unknown. NFL spread/total come from nflverse's schedule lines, not our market feed.
