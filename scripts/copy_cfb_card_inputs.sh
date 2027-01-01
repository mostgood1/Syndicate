#!/usr/bin/env bash
# Copy the two college-football card inputs from the collector account's folder into the live data folder, once per run (cron runs it every 5 minutes):
#   injuries/cfb_official/cfb_availability_latest.csv  ->  <data>/scenario/cfb_availability_latest.csv      (the playoff's official report)
#   weather/cfb_weather_forecast_<today and tomorrow>.csv -> <data>/scenario/cfb_weather_latest.csv           (kickoff forecasts, one header)
# Each file is written to a temporary name and renamed, so the web app never reads half a file. A file that is missing, empty or has the wrong header is skipped and the old copy stays.
# It reads only the collector folder and writes only the two files above. Display only; it changes no bet.
set -u
SRC=${CFB_SRC:-/home/syndicate-dev/data_collectors/collected}
DATA=${CFB_DATA:-$HOME/syndicate-prod/data}
OUT=$DATA/scenario
mkdir -p "$OUT" || exit 1
put() {   # put <source file> <dest name> <expected first header column>
  local src=$1 dst=$2 col=$3 tmp
  [ -s "$src" ] || { echo "skip $dst: $src missing or empty"; return 0; }
  [ "$(head -1 "$src" | cut -d, -f1)" = "$col" ] || { echo "skip $dst: unexpected header"; return 0; }
  tmp=$(mktemp "$OUT/.$dst.XXXXXX") && cp "$src" "$tmp" && chmod 644 "$tmp" && mv -f "$tmp" "$OUT/$dst" && echo "ok $dst ($(wc -l < "$OUT/$dst") lines)"
}
put "$SRC/injuries/cfb_official/cfb_availability_latest.csv" cfb_availability_latest.csv game
d0=$(date -u +%F); d1=$(date -u -d "+1 day" +%F)
wtmp=$(mktemp); first=1
for d in "$d0" "$d1"; do
  f=$SRC/weather/cfb_weather_forecast_$d.csv
  [ -s "$f" ] || continue
  if [ $first = 1 ]; then cat "$f" >> "$wtmp"; first=0; else tail -n +2 "$f" >> "$wtmp"; fi
done
put "$wtmp" cfb_weather_latest.csv event_id
rm -f "$wtmp"
