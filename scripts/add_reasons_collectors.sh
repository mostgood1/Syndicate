#!/bin/bash
# Run ONCE as the login that owns the collector schedule (syndicate-dev): installs the reason-data collectors.
#   sudo -u syndicate-dev bash add_reasons_collectors.sh <commit>
# What changes: copies 15 small files into ~/data_collectors (a wrapper, two collectors, the PP/SH report parser, the
# freshness check, the daily tables job and its five builders), each checked against the sha256 recorded in this script, and adds FIVE crontab lines (nfl twice a
# day, nhl twice a day, the written-reasons tables twice a day, the decision engine's paper logger every 30 minutes, a freshness check every 3 hours). It reads free public sites only (the paper logger also reads NHL start times from api-web.nhle.com), writes only into
# ~/nfl_history_pack, ~/nhl_history, ~/reasons_inputs and ~/data_collectors/collected (tables read the live data read-only over the syndicate-ro login), and touches no worker, no live data file, no bet.
# Dry run (checks hashes, changes nothing): DRY=1 bash add_reasons_collectors.sh <commit>. Safe by construction: saves the crontab first, adds only missing lines, checks the line count and restores on a miss.
# Undo:  bash ~/data_collectors/undo_reasons_collectors.sh  (same safe edit: backup, new file, check, load)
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
  [scripts/undo_reasons_collectors.sh]=dd5fc3917361a9c550be785d1fa922f29ea141cad1b13072f7e9a521eeaaa976
  [scripts/export_tonight.py]=42acd71c219e39302397f91a36378255d5cb77a47c18fb06e5790bcc108cbbfe
  [scripts/export_nba_minutes_known.py]=9cfd6d92c593f774a416f838c63cadba5317539489e55d86bb382462c5df6605
  [scripts/build_share_of_work.py]=d761c77e176142085cf677a9528e2930aacd290dffd8182e3a20c93446571171
  [scripts/build_with_without.py]=09b54dec27ccab7690e999479f6a15c8050c1b7ddee0e5a70eb2e871600c9704
  [scripts/build_rest_travel.py]=18a5631c4456dcefd9f70565a26d1e9093207690e7023091f88965d28f153cc1
  [scripts/build_blowout_risk.py]=9fa7384bc1c6da3499c089c577439e0942ff1f713a0397b75b7a66242e0e70e5
  [scripts/README_tonight.md]=589ab8d20a9a4602179c079aab90b0a7fbdbe123aa3f0aa76143d8bf05521350
)
# one file pinned to ANOTHER commit: the decision engine's paper logger (PR 654, NBA log plus the NHL role log), standard library only, read-only over ssh (cat/grep) plus the public NHL schedule at api-web.nhle.com for start times, writes only ~/syndicate_private/paper
LOGGER_COMMIT=71eaf5b4cb2c4018b333f5985020f69593c4a74b
LOGGER_SHA=86ff8b969667e0e91831ea891df77539589686bfa1857266e1b48ea2cc1e4559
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
echo "all $(( ${#SHA[@]} + 1 )) files match the recorded hashes (last = paper logger at $LOGGER_COMMIT)"
if [ "${DRY:-0}" = 1 ]; then
  echo "DRY RUN: hashes verified. Would copy 15 files into $DC (tables builders into $DC/tables_scripts) and add these cron lines (undo: bash $DC/undo_reasons_collectors.sh):"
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
cp "$STAGE/scripts/undo_reasons_collectors.sh" "$DC/undo_reasons_collectors.sh"
chmod +x "$DC/run_reasons_collectors.sh" "$DC/reasons_tables.sh"
LINES=(
"40 9,21 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh nfl # reasons-collect"
"30 7,13 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh nhl # reasons-collect"
"20 14,20 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh tables # reasons-collect"
"*/30 * * * * $PYV -I $DC/line_history_paper_logger.py >> $DC/collected/paper_logger.log 2>&1 # reasons-collect"
"5 */3 * * * COLLECT_PYTHON=$PYV $DC/run_reasons_collectors.sh check # reasons-collect"
)
# ---- safe crontab edit: back up first, build the new schedule in a SECOND file, check it, only then load it ----
TAG='# reasons-collect'
safe_edit() {  # safe_edit add|remove   (add uses the LINES array)
  local mode="$1" ts err rc l n_old_untag n_new_untag added=0 BACKUP NEWF AFTER
  ts="$(date -u +%Y%m%dT%H%M%SZ)"
  BACKUP="$HOME/crontab.before_reasons_collectors.$ts"; NEWF="$HOME/crontab.new_reasons_collectors.$ts"; AFTER="$HOME/crontab.after_reasons_collectors.$ts"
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
    for l in "${LINES[@]}"; do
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

safe_edit add || exit 1
echo "First NHL run backfills the season (~1 hour, 2 s pauses). Check later: tail $DC/collected/reasons_run.log ; cat $DC/collected/FRESHNESS.json"
echo "Undo: bash $DC/undo_reasons_collectors.sh   (backs up first; removes only lines tagged '# reasons-collect')"
