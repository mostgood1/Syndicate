#!/bin/bash
# Removes ONLY the crontab lines tagged '# reasons-collect' (installed by add_reasons_collectors.sh). Safe edit: saves the current crontab
# to a dated backup (stops if it cannot be read), builds the new schedule in a second file, checks every untagged line is still there,
# only then loads it, and restores the backup if the load or the read-back disagrees. Files in ~/data_collectors are left in place.
set -u
CT="${CRONTAB_CMD:-crontab}"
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

safe_edit remove
