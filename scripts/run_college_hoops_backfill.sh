#!/bin/bash
# Walk the college-basketball history backfill, women's seasons newest first, then men's, and survive restarts:
# every step is resumable (the collector keeps _done_events.txt / _done_dates.txt), a finished season-league leaves
# $OUT/<league>_<season>.done, and a lock file makes a second copy exit at once, so cron may call this every run.
#   COLLECT_PYTHON=~/venv/bin/python ./run_college_hoops_backfill.sh      (OUT defaults to ~/college_hoops_history)
# Stops (leaving no .done) when the collector stops: 1 = ten failures in a row, 2 = ESPN refused. Both leave a line in
# $OUT/backfill.log and a $OUT/STOPPED file holding the reason, which a later call clears before trying again after
# 6 hours (so a refusal is never hammered).
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${COLLECT_OUT_HOOPS:-$HOME/college_hoops_history}"
PY="${COLLECT_PYTHON:-python3}"
SEASONS="${HOOPS_SEASONS:-2024_25 2023_24 2022_23 2021_22}"
LEAGUES="${HOOPS_LEAGUES:-ncaaw ncaam}"   # women's seasons first (strategy request 2026-12-25), then men's
mkdir -p "$OUT"
exec 9>"$OUT/.lock"
flock -n 9 || exit 0
if [ -f "$OUT/STOPPED" ] && [ -z "$(find "$OUT/STOPPED" -mmin +360 2>/dev/null)" ]; then exit 0; fi
rm -f "$OUT/STOPPED"
for league in $LEAGUES; do
  for season in $SEASONS; do
    [ -f "$OUT/${league}_${season}.done" ] && continue
    echo "$(date -u +%FT%TZ) start $league $season" >> "$OUT/backfill.log"
    "$PY" "$HERE/collect_espn_college_hoops_history.py" --league "$league" --season "$season" --out-dir "$OUT" >> "$OUT/backfill.log" 2>&1
    rc=$?
    if [ "$rc" = 0 ]; then
      date -u +%FT%TZ > "$OUT/${league}_${season}.done"
      echo "$(date -u +%FT%TZ) done $league $season" >> "$OUT/backfill.log"
    else
      echo "$(date -u +%FT%TZ) STOPPED $league $season rc=$rc" >> "$OUT/backfill.log"
      echo "rc=$rc $league $season $(date -u +%FT%TZ)" > "$OUT/STOPPED"
      exit "$rc"
    fi
  done
done
