#!/bin/bash
# Run ONCE as the login that owns the collector schedule (syndicate-dev): installs the reason-data collectors.
#   sudo -u syndicate-dev bash add_reasons_collectors.sh <commit>
# What changes: copies 13 small files into ~/data_collectors (a wrapper, two collectors, the PP/SH report parser, the
# freshness check, the daily tables job and its five builders), each checked against the sha256 recorded in this script, and adds FIVE crontab lines (nfl twice a
# day, nhl twice a day, the written-reasons tables twice a day, the decision engine's paper logger every 30 minutes, a freshness check every 3 hours). It reads free public sites only, writes only into
# ~/nfl_history_pack, ~/nhl_history, ~/reasons_inputs and ~/data_collectors/collected (tables read the live data read-only over the syndicate-ro login), and touches no worker, no live data file, no bet.
# Dry run (checks hashes, changes nothing): DRY=1 bash add_reasons_collectors.sh <commit>. Safe by construction: saves the crontab first, adds only missing lines, checks the line count and restores on a miss.
# Undo (one line):  crontab -l | grep -v '# reasons-collect' | crontab -
set -u
[ "$(id -un)" = "syndicate-dev" ] || { echo "STOP: run as syndicate-dev; nothing changed."; exit 1; }
COMMIT="${1:-}"; [ -n "$COMMIT" ] || { echo "usage: $0 <commit>"; exit 2; }
REPO="${REPO:-/home/syndicate-dev/wt-shot}"
DC="${DC:-/home/syndicate-dev/data_collectors}"
PYV="${PYV:-/home/syndicate-dev/venv/bin/python}"
CT="${CRONTAB_CMD:-crontab}"
declare -A SHA=(
  [scripts/run_reasons_collectors.sh]=5322434c9c524967deff30fff26a3cb04ec4d0b95531c259d8032bcbbe7d4fcb
  [scripts/collect_nflverse_history_pack.py]=b36e5c47cc82e374d8cc57bc369c389b427392122208acc8f8b27eec21267644
  [scripts/collect_nhl_pp_toi_history.py]=a0d09efcb8223e05b0b86fa4e1646de185c46229f062e73f2a36f02f465c9ddc
  [scripts/reasons_feeds_check.py]=b5edd80e40c9f7321a0c2aa372801fc13eb7fe7cd29424e9d7db227f872996c9
  [syndicate/features/nhl/sim_engine/hockeysim/ingestion/nhl_html_toi.py]=4baeed458b28e1289c9dfb50d0e67c5d65b8c92dfd05e59e212bccc7f8e5cc89
  [scripts/reasons_tables.sh]=87b62360324947c1dc3a60f10292f6a29fb5000ada9f075a8cf0e46b8568bb2d
  [scripts/export_tonight.py]=42acd71c219e39302397f91a36378255d5cb77a47c18fb06e5790bcc108cbbfe
  [scripts/export_nba_minutes_known.py]=9cfd6d92c593f774a416f838c63cadba5317539489e55d86bb382462c5df6605
  [scripts/build_share_of_work.py]=d761c77e176142085cf677a9528e2930aacd290dffd8182e3a20c93446571171
  [scripts/build_with_without.py]=09b54dec27ccab7690e999479f6a15c8050c1b7ddee0e5a70eb2e871600c9704
  [scripts/build_rest_travel.py]=18a5631c4456dcefd9f70565a26d1e9093207690e7023091f88965d28f153cc1
  [scripts/build_blowout_risk.py]=9fa7384bc1c6da3499c089c577439e0942ff1f713a0397b75b7a66242e0e70e5
  [scripts/README_tonight.md]=589ab8d20a9a4602179c079aab90b0a7fbdbe123aa3f0aa76143d8bf05521350
)
# one file pinned to ANOTHER commit: the decision engine's paper logger (PR 654), standard library only, read-only over ssh, writes only ~/syndicate_private/paper
LOGGER_COMMIT=662179c3f3478e5f3d49ad441e8742f9815258d9
LOGGER_SHA=ab95e5552d47d57829f75ef5e06951e4b93fcf64bdc71307d6a8d97e49568573
STAGE="$(mktemp -d)"
for f in "${!SHA[@]}"; do
  mkdir -p "$STAGE/$(dirname "$f")"
  git -C "$REPO" show "$COMMIT:$f" > "$STAGE/$f" 2>/dev/null || { echo "STOP: $f is not in commit $COMMIT; nothing changed."; exit 1; }
  got="$(sha256sum "$STAGE/$f" | cut -d' ' -f1)"
  [ "$got" = "${SHA[$f]}" ] || { echo "STOP: $f hash $got != recorded ${SHA[$f]}; nothing changed."; exit 1; }
done
mkdir -p "$STAGE/logger"
git -C "$REPO" show "$LOGGER_COMMIT:scripts/line_history_paper_logger.py" > "$STAGE/logger/line_history_paper_logger.py" 2>/dev/null || { echo "STOP: paper logger not in commit $LOGGER_COMMIT; nothing changed."; exit 1; }
got="$(sha256sum "$STAGE/logger/line_history_paper_logger.py" | cut -d' ' -f1)"
[ "$got" = "$LOGGER_SHA" ] || { echo "STOP: paper logger hash $got != recorded $LOGGER_SHA; nothing changed."; exit 1; }
echo "all $(( ${#SHA[@]} + 1 )) files match the recorded hashes (13th = paper logger at $LOGGER_COMMIT)"
if [ "${DRY:-0}" = 1 ]; then
  echo "DRY RUN: hashes verified. Would copy 13 files into $DC (tables builders into $DC/tables_scripts) and add these cron lines (undo: crontab -l | grep -v '# reasons-collect' | crontab -):"
  printf '  %s\n' "40 9,21 * * * ... run_reasons_collectors.sh nfl" "30 7,13 * * * ... nhl" "20 14,20 * * * ... tables" "*/30 * * * * $PYV -I $DC/line_history_paper_logger.py ..." "5 */3 * * * ... check"
  exit 0
fi
mkdir -p "$DC/parser_root/syndicate/features/nhl/sim_engine/hockeysim/ingestion" "$DC/collected"
for d in syndicate syndicate/features syndicate/features/nhl syndicate/features/nhl/sim_engine syndicate/features/nhl/sim_engine/hockeysim syndicate/features/nhl/sim_engine/hockeysim/ingestion; do : > "$DC/parser_root/$d/__init__.py"; done
cp "$STAGE/syndicate/features/nhl/sim_engine/hockeysim/ingestion/nhl_html_toi.py" "$DC/parser_root/syndicate/features/nhl/sim_engine/hockeysim/ingestion/"
for f in run_reasons_collectors.sh collect_nflverse_history_pack.py collect_nhl_pp_toi_history.py reasons_feeds_check.py reasons_tables.sh; do cp "$STAGE/scripts/$f" "$DC/$f"; done
mkdir -p "$DC/tables_scripts"
for f in export_tonight.py export_nba_minutes_known.py build_share_of_work.py build_with_without.py build_rest_travel.py build_blowout_risk.py README_tonight.md; do cp "$STAGE/scripts/$f" "$DC/tables_scripts/$f"; done
cp "$STAGE/logger/line_history_paper_logger.py" "$DC/line_history_paper_logger.py"
chmod +x "$DC/run_reasons_collectors.sh" "$DC/reasons_tables.sh"
LINES=(
"40 9,21 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh nfl # reasons-collect"
"30 7,13 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh nhl # reasons-collect"
"20 14,20 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh tables # reasons-collect"
"*/30 * * * * $PYV -I $DC/line_history_paper_logger.py >> $DC/collected/paper_logger.log 2>&1 # reasons-collect"
"5 */3 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh check # reasons-collect"
)
BACKUP="/home/syndicate-dev/crontab.before_reasons_collectors.$(date -u +%Y%m%dT%H%M%SZ)"
if ! old="$($CT -l 2>/dev/null)"; then
  if $CT -l 2>&1 | grep -qi "no crontab"; then old=""; else echo "STOP: cannot read the schedule; files copied, no schedule change."; exit 1; fi
fi
printf '%s\n' "$old" > "$BACKUP" || { echo "STOP: cannot save a backup."; exit 1; }
old_n=$(printf '%s\n' "$old" | grep -c '[^[:space:]]'); new="$old"; added=0
for l in "${LINES[@]}"; do
  if printf '%s\n' "$old" | grep -qF -- "$l"; then echo "already present: $l"; else new="$new"$'\n'"$l"; added=$((added+1)); fi
done
[ "$added" = 0 ] && { echo "nothing to add."; exit 0; }
printf '%s\n' "$new" | $CT - || { echo "install failed; restoring"; $CT "$BACKUP"; exit 1; }
now_n=$($CT -l | grep -c '[^[:space:]]')
[ "$now_n" = $((old_n + added)) ] || { echo "COUNT OFF (was $old_n, added $added, now $now_n); restoring"; $CT "$BACKUP"; exit 1; }
echo "ok: $old_n lines before, $now_n now. Backup: $BACKUP"
echo "First NHL run backfills the season (~1 hour, 2 s pauses). Check later: tail $DC/collected/reasons_run.log ; cat $DC/collected/FRESHNESS.json"
