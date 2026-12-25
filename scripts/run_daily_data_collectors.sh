#!/bin/bash
# One wrapper for the off-by-default daily data collectors: ESPN injury snapshot, NFL kickoff weather forecast,
# college postseason kickoff weather forecast. Free public sources, no keys, no AI calls; about 3 minutes, <100 MB.
#
# Runs the Python files sitting NEXT TO this script, so the cron entry can point at a stable copy of the folder
# and never depends on which git branch a checkout happens to be on. Output goes under $OUT (default: a folder
# named collected/ beside this script). Every run appends to $OUT/run.log. After a run:
#   $OUT/LAST_OK        exists and holds the UTC time of the last run in which every step succeeded
#   $OUT/FAILED_<time>  exists if any step failed (cleared by the next fully successful run); run.log says which
#
# cron example (twice a day):  15 10,22 * * * /path/to/run_daily_data_collectors.sh
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${COLLECT_OUT:-$HERE/collected}"
PY="${COLLECT_PYTHON:-python3}"
mkdir -p "$OUT/injuries" "$OUT/weather"
fail=0
step() {  # step <name> <command...>
  local name="$1"; shift
  echo "$(date -u +%FT%TZ) start $name" >> "$OUT/run.log"
  if "$@" >> "$OUT/run.log" 2>&1; then echo "$(date -u +%FT%TZ) ok $name" >> "$OUT/run.log"
  else echo "$(date -u +%FT%TZ) FAILED $name" >> "$OUT/run.log"; fail=1; fi
}
step injuries   "$PY" "$HERE/collect_espn_injury_snapshot.py" --sports nhl,nfl,nba,cfb --out-dir "$OUT/injuries"
step nfl_weather "$PY" "$HERE/collect_nfl_weather_forecast.py" --days 8 --out-dir "$OUT/weather"
step cfb_weather "$PY" "$HERE/collect_cfb_weather_forecast.py" --days 8 --out-dir "$OUT/weather"
if [ "$fail" = 0 ]; then rm -f "$OUT"/FAILED_*; date -u +%FT%TZ > "$OUT/LAST_OK"
else touch "$OUT/FAILED_$(date -u +%Y%m%dT%H%M%SZ)"; fi
exit $fail
