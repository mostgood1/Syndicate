#!/bin/bash
# Run ONCE as the login that owns the collector schedule (syndicate-dev): installs the projection-snapshot job.
#   sudo -H -u syndicate-dev bash add_projection_snapshots.sh          (install; DRY=1 first to check only)
#   sudo -H -u syndicate-dev bash add_projection_snapshots.sh undo     (remove the cron line; the snapshots stay)
# What changes: copies ONE file (snapshot_projections.py, checked against the sha256 recorded here) into ~/data_collectors and adds ONE crontab line, every 30
# minutes. The job READS the fleet's data folder read-only over the syndicate-ro login (find, stat, cat only), and writes only ~/projection_snapshots
# (gzip, capped at 4 GB, oldest days pruned first). It touches no worker, no live data file, no bet, no service.
# Safe by construction: saves the crontab first, adds only a missing line, checks every untagged line survives, restores on a miss.
set -u
[ "$(id -un)" = "syndicate-dev" ] || { echo "STOP: run as syndicate-dev; nothing changed."; exit 1; }
MODE="${1:-install}"
DC="${DC:-/home/syndicate-dev/data_collectors}"
PYV="${PYV:-/home/syndicate-dev/venv/bin/python}"
CT="${CRONTAB_CMD:-crontab}"
SRC="${SNAP_SRC:-/home/syndicate-dev/scout/snapshot_projections.py}"
SNAP_SHA=ba12f9199653320a4f979165f9a8b5a617fe02e697e91931d25b3b65a7a063d1
CRON_LINES=(
"*/30 * * * * $PYV -I $DC/snapshot_projections.py --since-minutes 90 --cron >> $DC/collected/snapshot_projections.log 2>&1 # proj-snapshot"
)
TAG='# proj-snapshot'
safe_edit() {  # safe_edit add|remove   (add uses the CRON_LINES array)
  local mode="$1" ts err rc l n_old_untag n_new_untag added=0 BACKUP NEWF AFTER
  ts="$(date -u +%Y%m%dT%H%M%SZ)"
  BACKUP="$HOME/crontab.before_projection_snapshots.$ts"; NEWF="$HOME/crontab.new_projection_snapshots.$ts"; AFTER="$HOME/crontab.after_projection_snapshots.$ts"
  err="$($CT -l 2>&1 >"$BACKUP.read")"; rc=$?
  if [ $rc -ne 0 ]; then
    if printf '%s' "$err" | grep -qi "no crontab"; then : > "$BACKUP.read"; else rm -f "$BACKUP.read"; echo "STOP: cannot read the current crontab ($err); nothing changed."; return 1; fi
  fi
  mv "$BACKUP.read" "$BACKUP" || { echo "STOP: cannot save the backup; nothing changed."; return 1; }
  # a second read must agree with the first, or the schedule is being changed by someone else right now
  $CT -l > "$AFTER" 2>/dev/null
  if ! cmp -s "$BACKUP" "$AFTER"; then rm -f "$AFTER"; echo "STOP: a second read of the crontab disagrees with the first; nothing changed."; return 1; fi
  cp "$BACKUP" "$NEWF" || { echo "STOP: cannot write the new file; nothing changed."; return 1; }
  [ -s "$NEWF" ] && [ -n "$(tail -c1 "$NEWF")" ] && echo >> "$NEWF"
  if [ "$mode" = add ]; then
    for l in "${CRON_LINES[@]}"; do
      if grep -qxF -- "$l" "$BACKUP"; then echo "already present: $l"; else printf '%s\n' "$l" >> "$NEWF"; added=$((added+1)); fi
    done
    [ "$added" = 0 ] && { echo "nothing to add. Backup: $BACKUP"; rm -f "$NEWF" "$AFTER"; return 0; }
  else
    grep -vF -- "$TAG" "$BACKUP" > "$NEWF" || true
    [ "$(grep -cF -- "$TAG" "$BACKUP")" = 0 ] && { echo "no tagged lines to remove. Backup: $BACKUP"; rm -f "$NEWF" "$AFTER"; return 0; }
  fi
  # every untagged line of the old crontab must still be there, in the new file
  n_old_untag="$(grep -vF -- "$TAG" "$BACKUP" | grep -c '[^[:space:]]')"
  n_new_untag="$(grep -vF -- "$TAG" "$NEWF" | grep -c '[^[:space:]]')"
  [ "$n_old_untag" = "$n_new_untag" ] || { echo "STOP: untagged lines $n_old_untag before, $n_new_untag in the new file; nothing loaded."; return 1; }
  while IFS= read -r l; do
    [ -z "${l//[[:space:]]/}" ] && continue
    case "$l" in *"$TAG") continue;; esac
    grep -qxF -- "$l" "$NEWF" || { echo "STOP: this line would be lost: $l ; nothing loaded."; return 1; }
  done < "$BACKUP"
  if ! $CT "$NEWF"; then
    echo "load failed; restoring the backup"; if [ -s "$BACKUP" ]; then $CT "$BACKUP"; else $CT -r 2>/dev/null; fi; return 1
  fi
  $CT -l > "$AFTER" 2>/dev/null
  # older vixie cron adds a three-line "DO NOT EDIT" header when it loads a file: ignore only that header in the comparison
  if ! cmp -s <(grep -v -e '^# DO NOT EDIT' -e '^# (.* installed on' -e '^# (Cron version' "$NEWF") <(grep -v -e '^# DO NOT EDIT' -e '^# (.* installed on' -e '^# (Cron version' "$AFTER"); then
    echo "the loaded crontab differs from the checked file; restoring the backup"; if [ -s "$BACKUP" ]; then $CT "$BACKUP"; else $CT -r 2>/dev/null; fi; return 1
  fi
  echo "ok: untagged lines kept: $n_old_untag; tagged lines now: $(grep -cF -- "$TAG" "$AFTER"). Backup: $BACKUP"
  rm -f "$NEWF" "$AFTER"
}

if [ "$MODE" = undo ]; then safe_edit remove || exit 1; echo "Removed the cron line. Snapshots in ~/projection_snapshots are kept."; exit 0; fi
got="$(sha256sum "$SRC" 2>/dev/null | cut -d' ' -f1)"
[ "$got" = "$SNAP_SHA" ] || { echo "STOP: $SRC hash $got != recorded $SNAP_SHA; nothing changed."; exit 1; }
echo "snapshot_projections.py matches the recorded hash"
if [ "${DRY:-0}" = 1 ]; then echo "DRY RUN: would copy it to $DC and add: ${CRON_LINES[0]}"; exit 0; fi
mkdir -p "$DC/collected"
cp "$SRC" "$DC/snapshot_projections.py"
safe_edit add || exit 1
echo "First run copies the last 90 minutes of changed files; the first day's files were already taken by hand. Check later: tail $DC/collected/snapshot_projections.log ; du -sh ~/projection_snapshots"
echo "Undo: sudo -H -u syndicate-dev bash $0 undo"
