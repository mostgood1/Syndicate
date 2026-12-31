#!/bin/bash
# Daily collectors for the written reasons behind suggested plays (share of work, rest and weather, PP/SH minutes).
# OFF unless a crontab line runs it (see add_reasons_collectors.sh). Free public sources, no keys, no AI calls, generic
# client name "research-collector/1.0", 2 s between requests, each collector stops itself when a site refuses.
# Nothing here writes to the live app's data folder, restarts a worker or changes a bet: outputs stay in this account's
# own folders (~/nfl_history_pack, ~/nhl_history, ~/data_collectors/collected).
#
#   run_reasons_collectors.sh nfl     refresh the current season of the nflverse pack (snap counts, player stats,
#                                     injuries, depth charts, PFR advanced, participation, FTN charting, NGS, schedule)
#   run_reasons_collectors.sh nhl     add newly finished games to the PP/SH-minutes file (about 3 requests a game)
#   run_reasons_collectors.sh tables  rebuild share of work, with/without, rest/travel and blowout tables and tonight's slate
#                                     export (reasons_tables.sh; reads the live data read-only over ssh, writes collected/tables)
#   run_reasons_collectors.sh check   freshness check; writes ALERT_* files and runs ~/data_collectors/alert_cmd if present
#
# A flock per job keeps two runs from overlapping (the first NHL run backfills the whole season and can take an hour).
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${COLLECT_PYTHON:-python3}"
OUT="${COLLECT_OUT:-$HERE/collected}"
PACK="${NFL_PACK:-$HOME/nfl_history_pack}"
NHL="${NHL_OUT:-$HOME/nhl_history}"
mkdir -p "$OUT"
job="${1:-}"
exec 9>"$OUT/.lock_${job:-none}"
flock -n 9 || { echo "$(date -u +%FT%TZ) $job already running" >> "$OUT/reasons_run.log"; exit 0; }
log() { echo "$(date -u +%FT%TZ) $*" >> "$OUT/reasons_run.log"; }
month=$(date -u +%-m); year=$(date -u +%Y)
# nflverse labels the season by the year it starts: Jan/Feb belongs to the season that began the previous Sept
if [ "$month" -ge 8 ]; then season=$year; else season=$((year-1)); fi
case "$job" in
  nfl)
    log "start nfl season=$season"
    if "$PY" "$HERE/collect_nflverse_history_pack.py" --seasons "$season" --force --out-dir "$PACK" \
        --feeds snap_counts,stats_player,injuries,depth_charts,pfr_pass,pfr_rush,pfr_rec,pfr_def,participation,ftn_charting,ngs_passing,ngs_receiving,ngs_rushing,schedule >> "$OUT/reasons_nfl.log" 2>&1
    then log "ok nfl"; else log "FAILED nfl"; exit 1; fi ;;
  nhl)
    log "start nhl season=$((month>=8 ? year : year-1))"
    s=$((month>=8 ? year : year-1))
    if "$PY" "$HERE/collect_nhl_pp_toi_history.py" --seasons "$s" --out-dir "$NHL" --cache-dir "$NHL/cache" \
        --parser-root "$HERE/parser_root" --stop-after-unplayed 25 >> "$OUT/reasons_nhl.log" 2>&1
    then log "ok nhl"; else rc=$?; log "FAILED nhl (exit $rc)"; exit 1; fi ;;
  tables)
    log "start tables"
    if "$HERE/reasons_tables.sh" >> "$OUT/reasons_tables_run.log" 2>&1; then log "ok tables"; else log "FAILED tables"; exit 1; fi ;;
  check)
    notify=""; [ -x "$HERE/alert_cmd" ] && notify="--notify-cmd $HERE/alert_cmd"
    "$PY" "$HERE/reasons_feeds_check.py" --farm "$OUT" --nfl-pack "$PACK" --nhl "$NHL" $notify >> "$OUT/reasons_check.log" 2>&1
    rc=$?; log "check exit $rc"; exit $rc ;;
  *) echo "usage: $0 nfl|nhl|tables|check"; exit 2 ;;
esac
