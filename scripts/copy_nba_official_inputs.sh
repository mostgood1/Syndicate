#!/usr/bin/env bash
# Copy what the collector account recorded from the NBA's official injury report into the live data folder, once per run (cron runs it every 5 minutes):
#   collected/lineups/nba/lineups_<today and yesterday, UTC>.csv  (only the official-report rows)  ->  <data>/scenario/nba_official_latest.csv
#   collected/lineups/poll_log.csv                                (only the official-report polls)  ->  <data>/scenario/nba_official_polls.csv
# Each file is written to a temporary name and renamed, so the web app never reads half a file. A source that is missing, empty or has the wrong header is skipped and the old copy stays.
# It reads only the collector folder and writes only the two files above. Display only; it changes no bet.
set -u
SRC=${NBA_SRC:-/home/syndicate-dev/data_collectors/collected/lineups}
DATA=${NBA_DATA:-$HOME/syndicate-prod/data}
OUT=$DATA/scenario
mkdir -p "$OUT" || exit 1
d0=$(date -u +%F); d1=$(date -u -d "-1 day" +%F)
put() {   # put <temp file holding header + rows> <dest name> <expected first header column>
  local tmp=$1 dst=$2 col=$3 t2
  [ -s "$tmp" ] && [ "$(head -1 "$tmp" | cut -d, -f1)" = "$col" ] || { echo "skip $dst: source missing, empty or unexpected header"; return 0; }
  t2=$(mktemp "$OUT/.$dst.XXXXXX") && cp "$tmp" "$t2" && chmod 644 "$t2" && mv -f "$t2" "$OUT/$dst" && echo "ok $dst ($(wc -l < "$OUT/$dst") lines)"
}
rows=$(mktemp); first=1
for d in "$d1" "$d0"; do
  f=$SRC/nba/lineups_$d.csv
  [ -s "$f" ] || continue
  [ $first = 1 ] && { head -1 "$f" > "$rows"; first=0; }
  grep ',nba_official_pdf,' "$f" >> "$rows"
done
put "$rows" nba_official_latest.csv first_seen_at
polls=$(mktemp)
if [ -s "$SRC/poll_log.csv" ]; then { head -1 "$SRC/poll_log.csv"; grep ',nba_official_pdf,' "$SRC/poll_log.csv" | tail -400; } > "$polls"; fi
put "$polls" nba_official_polls.csv captured_at
rm -f "$rows" "$polls"
