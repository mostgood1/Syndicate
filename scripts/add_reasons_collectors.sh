#!/bin/bash
# Run ONCE as the login that owns the collector schedule (syndicate-dev): installs the reason-data collectors.
#   sudo -u syndicate-dev bash add_reasons_collectors.sh <commit>
# What changes: copies 5 small files into ~/data_collectors (a wrapper, two collectors, the PP/SH report parser, the
# freshness check), each checked against the sha256 recorded in this script, and adds THREE crontab lines (nfl twice a
# day, nhl twice a day, a freshness check every 3 hours). It reads free public sites only, writes only into
# ~/nfl_history_pack, ~/nhl_history and ~/data_collectors/collected, and touches no worker, no live data file, no bet.
# Safe by construction: saves the crontab first, adds only missing lines, checks the line count and restores on a miss.
# Undo (one line):  crontab -l | grep -v '# reasons-collect' | crontab -
set -u
[ "$(id -un)" = "syndicate-dev" ] || { echo "STOP: run as syndicate-dev; nothing changed."; exit 1; }
COMMIT="${1:-}"; [ -n "$COMMIT" ] || { echo "usage: $0 <commit>"; exit 2; }
REPO="${REPO:-/home/syndicate-dev/wt-shot}"
DC="${DC:-/home/syndicate-dev/data_collectors}"
PYV="${PYV:-/home/syndicate-dev/venv/bin/python}"
CT="${CRONTAB_CMD:-crontab}"
declare -A SHA=(
  [scripts/run_reasons_collectors.sh]=9dd8f287b5d68c7ca81e179c12aaf96e6c938007184830c8868099f74f84d32a
  [scripts/collect_nflverse_history_pack.py]=b36e5c47cc82e374d8cc57bc369c389b427392122208acc8f8b27eec21267644
  [scripts/collect_nhl_pp_toi_history.py]=a0d09efcb8223e05b0b86fa4e1646de185c46229f062e73f2a36f02f465c9ddc
  [scripts/reasons_feeds_check.py]=55064609ae53ff5496aa70762744abd342d7a43a53974f2c35b1ff0be4c7ff2d
  [syndicate/features/nhl/sim_engine/hockeysim/ingestion/nhl_html_toi.py]=4baeed458b28e1289c9dfb50d0e67c5d65b8c92dfd05e59e212bccc7f8e5cc89
)
STAGE="$(mktemp -d)"
for f in "${!SHA[@]}"; do
  mkdir -p "$STAGE/$(dirname "$f")"
  git -C "$REPO" show "$COMMIT:$f" > "$STAGE/$f" 2>/dev/null || { echo "STOP: $f is not in commit $COMMIT; nothing changed."; exit 1; }
  got="$(sha256sum "$STAGE/$f" | cut -d' ' -f1)"
  [ "$got" = "${SHA[$f]}" ] || { echo "STOP: $f hash $got != recorded ${SHA[$f]}; nothing changed."; exit 1; }
done
echo "all 5 files match the recorded hashes"
mkdir -p "$DC/parser_root/syndicate/features/nhl/sim_engine/hockeysim/ingestion" "$DC/collected"
for d in syndicate syndicate/features syndicate/features/nhl syndicate/features/nhl/sim_engine syndicate/features/nhl/sim_engine/hockeysim syndicate/features/nhl/sim_engine/hockeysim/ingestion; do : > "$DC/parser_root/$d/__init__.py"; done
cp "$STAGE/syndicate/features/nhl/sim_engine/hockeysim/ingestion/nhl_html_toi.py" "$DC/parser_root/syndicate/features/nhl/sim_engine/hockeysim/ingestion/"
for f in run_reasons_collectors.sh collect_nflverse_history_pack.py collect_nhl_pp_toi_history.py reasons_feeds_check.py; do cp "$STAGE/scripts/$f" "$DC/$f"; done
chmod +x "$DC/run_reasons_collectors.sh"
LINES=(
"40 9,21 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh nfl # reasons-collect"
"30 7,13 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh nhl # reasons-collect"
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
