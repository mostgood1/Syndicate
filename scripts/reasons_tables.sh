#!/bin/bash
# Daily rebuild of the written-reasons tables (share of work, with/without a teammate, rest and travel, blowout risk) and
# tonight's slate export. OFF unless a crontab line runs it (run_reasons_collectors.sh tables, see add_reasons_collectors.sh).
# Reads the live app's data READ-ONLY through `ssh syndicate-ro "cat <file>"` (the allowed read-only login; no write, no
# restart), caches copies under ~/reasons_inputs, and writes only under $OUT/tables (default ~/data_collectors/collected/tables).
# No key is read, no AI call, no outside site. Builders nice 19, one at a time, each well under 1 GB.
#   tables/history/   share_of_work_*, with_without_*, rest_travel_*, blowout_*   (full history, rebuilt each run)
#   tables/tonight/   tonight_*.csv + README_tonight.md                           (what cheat sheets read)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${COLLECT_PYTHON:-python3}"
OUT="${COLLECT_OUT:-$HERE/collected}"
IN="${REASONS_INPUTS:-$HOME/reasons_inputs}"
PACK="${NFL_PACK:-$HOME/nfl_history_pack}"
NHL="${NHL_OUT:-$HOME/nhl_history}"
R="${FLEET_DATA:-/home/mostgood/syndicate-prod/data}"
SSH="${FLEET_SSH:-ssh -o BatchMode=yes -o ConnectTimeout=20 syndicate-ro}"
B="${TABLES_SCRIPTS:-$HERE/tables_scripts}"
T="$OUT/tables"; H="$T/history"; TN="$T/tonight"
today=$(TZ=America/Chicago date +%F)
mkdir -p "$IN/closing" "$IN/nhlbox" "$IN/college" "$H" "$TN"
log() { echo "$(date -u +%FT%TZ) tables: $*" >> "$OUT/reasons_run.log"; }
nice_py() { nice -n 19 "$PY" "$@"; }
fetch() {  # fetch <remote path> <local file>; keep the old copy when the read fails or comes back empty
  $SSH "cat $1" > "$2.tmp" 2>/dev/null && [ -s "$2.tmp" ] && mv "$2.tmp" "$2" || { rm -f "$2.tmp"; return 1; }
}
log "start $today"
fetch "$R/nba_source/data/processed/player_logs.csv" "$IN/nba_player_logs.csv" || log "WARN nba player_logs not refreshed"
fetch "$R/nhl_source/source_artifacts/data/raw/player_game_stats.csv" "$IN/nhl_player_game_stats.csv" || log "WARN nhl player stats not refreshed"
fetch "$R/ncaab_source/data/processed/player_game_box_2027.csv" "$IN/college/ncaab_player_box.csv" || log "WARN ncaab player box not refreshed"
fetch "$R/ncaab_source/data/processed/team_game_box_2027.csv" "$IN/college/ncaab_team_box.csv" || log "WARN ncaab team box not refreshed"
# closing lines: one file a day; the last 3 days are refetched (they change while the day is live), older ones once
for f in $($SSH "ls $R/settlement_inputs" 2>/dev/null | grep '^closing_lines_20[0-9-]*\.csv$'); do
  d=${f#closing_lines_}; d=${d%.csv}
  if [ ! -s "$IN/closing/$f" ] || [ "$d" \> "$(date -u -d '3 days ago' +%F)" ]; then fetch "$R/settlement_inputs/$f" "$IN/closing/$f" || log "WARN $f not fetched"; fi
done
for f in $($SSH "ls $R/nhl_source/data/ingestion_cache" 2>/dev/null | grep '^boxscore_[0-9]*\.json$'); do
  [ -s "$IN/nhlbox/$f" ] || fetch "$R/nhl_source/data/ingestion_cache/$f" "$IN/nhlbox/$f" || true
done
[ -s "$IN/nba_player_logs.csv" ] && [ -s "$IN/nhl_player_game_stats.csv" ] && [ -s "$PACK/schedules/schedules_games.csv.gz" ] || { log "FAILED missing inputs"; exit 1; }

month=$(date -u +%-m); year=$(date -u +%Y)
if [ "$month" -ge 8 ]; then season=$year; else season=$((year-1)); fi
PPF=(); [ -s "$NHL/nhl_pp_toi_$season.csv.gz" ] && PPF=(--nhl-pp "$NHL/nhl_pp_toi_$season.csv.gz")
FC="$OUT/weather/nfl_weather_forecast_*.csv"
rc=0
run() { "$@" >> "$OUT/reasons_tables.log" 2>&1 || { log "FAILED: $*"; rc=1; }; }
run nice_py "$B/build_share_of_work.py" --sport nba --nba-log "$IN/nba_player_logs.csv" --out-dir "$H"
run nice_py "$B/build_share_of_work.py" --sport nhl --nhl-stats "$IN/nhl_player_game_stats.csv" "${PPF[@]}" --out-dir "$H"
run nice_py "$B/build_share_of_work.py" --sport nfl --nfl-stats "$PACK/stats_player/stats_player_week_$season.csv.gz" --nfl-snaps "$PACK/snap_counts/snap_counts_$season.csv.gz" --out-dir "$H"
run nice_py "$B/build_with_without.py" --sport nba --log "$IN/nba_player_logs.csv" --out-dir "$H"
run nice_py "$B/build_with_without.py" --sport nhl --log "$IN/nhl_player_game_stats.csv" --out-dir "$H"
run nice_py "$B/build_blowout_risk.py" --sport nba --closing-dir "$IN/closing" --player-log "$IN/nba_player_logs.csv" --out-dir "$H"
run nice_py "$B/build_blowout_risk.py" --sport nhl --closing-dir "$IN/closing" --player-log "$IN/nhl_player_game_stats.csv" --out-dir "$H"
run nice_py "$B/build_blowout_risk.py" --sport nfl --nfl-pack "$PACK" --out-dir "$H"
run nice_py "$B/build_blowout_risk.py" --sport ncaab --closing-dir "$IN/closing" --player-log "$IN/college/ncaab_player_box.csv" --team-box "$IN/college/ncaab_team_box.csv" --out-dir "$H"
# rest and travel: the slate's games go in as extra games so tonight's rest is read today. Pass 1 lists the slate.
run nice_py "$B/export_tonight.py" --date "$today" --tables-dir "$H" --closing-dir "$IN/closing" --injuries-dir "$OUT/injuries" --minutes-dir "$OUT/minutes" --nfl-schedule "$PACK/schedules/schedules_games.csv.gz" --out-dir "$TN"
for sp in nba nhl; do
  "$PY" - "$TN/tonight_games.csv" "$sp" "$H/extra_$sp.csv" <<'PYEOF'
import sys, pandas as pd
g = pd.read_csv(sys.argv[1]); x = g[g.sport == sys.argv[2]]
pd.DataFrame({"date": x.date, "home": x.home_abbr, "away": x.away_abbr}).to_csv(sys.argv[3], index=False)
PYEOF
done
run nice_py "$B/build_rest_travel.py" --sport nba --nba-log "$IN/nba_player_logs.csv" --extra-games "$H/extra_nba.csv" --out-dir "$H"
run nice_py "$B/build_rest_travel.py" --sport nhl --nhl-box-dir "$IN/nhlbox" --extra-games "$H/extra_nhl.csv" --out-dir "$H"
run nice_py "$B/build_rest_travel.py" --sport nfl --nfl-schedule "$PACK/schedules/schedules_games.csv.gz" --forecast "$FC" --out-dir "$H"
run nice_py "$B/build_rest_travel.py" --sport ncaab --college-box "$IN/college/ncaab_team_box.csv" --out-dir "$H"
run nice_py "$B/export_tonight.py" --date "$today" --tables-dir "$H" --rest-dir "$H" --closing-dir "$IN/closing" --injuries-dir "$OUT/injuries" --minutes-dir "$OUT/minutes" --nfl-schedule "$PACK/schedules/schedules_games.csv.gz" --out-dir "$TN"
run nice_py "$B/export_nba_minutes_known.py" --nba-log "$IN/nba_player_logs.csv" --as-of "$today" --out-dir "$T/nba_minutes_known"
[ -f "$B/README_tonight.md" ] && cp "$B/README_tonight.md" "$TN/"
if [ "$rc" = 0 ]; then log "ok"; date -u +%FT%TZ > "$T/LAST_OK"; else log "finished with failures"; fi
exit $rc
