#!/bin/bash
# Hand-install of the fixed NHL live-total-lines writer, one command. Run as mostgood:
#   bash install_nhl_live_lines.sh --commit <sha on main> --sha256 <hash of scripts/write_live_total_lines_ncaab.py at that commit>
# 1) reads the writer's REAL path from the crontab line (the one with write_live_total_lines_ncaab.py and --nhl) and STOPS unless that is the folder expected
#    (default /home/mostgood/ml_refresh/scripts; override with --expect-dir), 2) reads the new file from the repo at the commit and checks its hash,
# 3) backs up the old file and installs the new one, 4) stops the running NHL loop by its EXACT pid (never pkill; only a pid whose command line is this script with --nhl),
# 5) waits for cron to start it again (cron runs every 5 minutes) and proves two passes that wrote games. Prints ONE last line: DONE or NOT DONE.
# Display only: this file only writes scenario/live_total_lines_nhl.json. No bets, keys or credits. Safe to run twice.
set -uo pipefail
COMMIT=""; SHA=""; EXPECT_DIR="/home/mostgood/ml_refresh/scripts"
while [ $# -gt 0 ]; do case "$1" in --commit) COMMIT=$2; shift 2;; --sha256) SHA=$2; shift 2;; --expect-dir) EXPECT_DIR=$2; shift 2;; *) echo "unknown argument $1"; exit 2;; esac; done
REPO=${NHL_LINES_REPO:-$HOME/Syndicate}
OUT=${NHL_LINES_OUT:-$HOME/syndicate-prod/data/scenario/live_total_lines_nhl.json}
CRONTAB_CMD=${NHL_LINES_CRONTAB_CMD:-crontab -l}
WAIT_S=${NHL_LINES_WAIT_S:-600}
RESULT="NOT DONE"
fin() { echo; echo "$RESULT"; }
trap fin EXIT
fail() { RESULT="NOT DONE: $1"; exit 1; }
[ -n "${SIT_TEST:-}" ] || [ "$(id -un)" = mostgood ] || fail "run this as mostgood"
[ -n "$COMMIT" ] && [ -n "$SHA" ] || fail "need --commit and --sha256"
TAB=$($CRONTAB_CMD 2>/dev/null) || fail "could not read the crontab"
LINES=$(printf '%s\n' "$TAB" | grep -v '^[[:space:]]*#' | grep 'write_live_total_lines_ncaab.py' | grep -e '--nhl' || true)
N=$(printf '%s' "$LINES" | grep -c . || true)
[ "$N" = 1 ] || fail "expected exactly one crontab line for the NHL writer, found $N (nothing was changed)"
TARGET=$(printf '%s\n' "$LINES" | grep -o '[^[:space:]]*write_live_total_lines_ncaab.py' | head -n 1)
[ "$TARGET" = "$EXPECT_DIR/write_live_total_lines_ncaab.py" ] || fail "the crontab runs $TARGET, not $EXPECT_DIR/write_live_total_lines_ncaab.py (nothing was changed)"
[ -f "$TARGET" ] || fail "$TARGET does not exist (nothing was changed)"
echo "crontab runs: $TARGET"
TMP=$(mktemp -d) || fail "no temp folder"
( cd "$REPO" && git show "$COMMIT:scripts/write_live_total_lines_ncaab.py" > "$TMP/new.py" ) || fail "could not read the file at $COMMIT in $REPO (fetch first)"
echo "$SHA  $TMP/new.py" | sha256sum -c - >/dev/null 2>&1 || fail "hash mismatch (nothing was changed)"
echo "hash OK"
cmp -s "$TMP/new.py" "$TARGET" && echo "the installed file already matches; only the restart proof runs" || {
  STAMP=$(date -u +%Y%m%dT%H%M%SZ)
  cp -p "$TARGET" "$TARGET.pre-$STAMP" || fail "could not back up"
  cp "$TMP/new.py" "$(dirname "$TARGET")/.write_live_total_lines.new" && chmod --reference="$TARGET" "$(dirname "$TARGET")/.write_live_total_lines.new" && mv "$(dirname "$TARGET")/.write_live_total_lines.new" "$TARGET" || fail "could not install (backup: $TARGET.pre-$STAMP)"
  echo "installed; backup $TARGET.pre-$STAMP"; }
# the exact pid(s): a process whose argument list has this script path and --nhl, and not the flock or shell wrappers around it
PIDS=""
for d in /proc/[0-9]*; do
  p=${d#/proc/}; [ -r "$d/cmdline" ] 2>/dev/null || continue
  cl=$(tr '\0' ' ' < "$d/cmdline" 2>/dev/null) || continue
  case "$cl" in *python*"$TARGET"*--nhl*) case "$cl" in *flock*|*bash*|*"sh -c"*) ;; *) [ "$(stat -c %U "$d" 2>/dev/null)" = "$(id -un)" ] && PIDS="$PIDS $p";; esac;; esac
done
PIDS=$(echo $PIDS)
if [ -n "$PIDS" ]; then
  [ "$(echo "$PIDS" | wc -w)" = 1 ] || fail "more than one NHL loop pid ($PIDS); stopped without killing anything (the new file is installed)"
  echo "stopping NHL loop pid $PIDS"; kill -TERM "$PIDS"
  for i in $(seq 1 20); do kill -0 "$PIDS" 2>/dev/null || break; sleep 1; done
  kill -0 "$PIDS" 2>/dev/null && fail "pid $PIDS did not stop after 20 s (the new file is installed; it will run at the next restart)"
else echo "no NHL loop running now (cron will start it)"; fi
# proof: a NEW pid, and the file written twice with games in it
START=$(date +%s); OLD="$PIDS"; NEWPID=""; W1=""; W2=""; LAST=""
while [ $(( $(date +%s) - START )) -lt "$WAIT_S" ]; do
  sleep 5
  if [ -z "$NEWPID" ]; then
    for d in /proc/[0-9]*; do p=${d#/proc/}; [ -r "$d/cmdline" ] || continue; cl=$(tr '\0' ' ' < "$d/cmdline" 2>/dev/null) || continue
      case "$cl" in *python*"$TARGET"*--nhl*) case "$cl" in *flock*|*bash*|*"sh -c"*) ;; *) [ "$p" != "$OLD" ] && NEWPID=$p;; esac;; esac; done
    [ -n "$NEWPID" ] && echo "restarted by cron: new pid $NEWPID after $(( $(date +%s) - START )) s"
  fi
  [ -n "$NEWPID" ] || continue
  M=$(stat -c %Y "$OUT" 2>/dev/null || echo 0)
  if [ "$M" -ge "$START" ] && [ "$M" != "$LAST" ]; then
    G=$(tr -d '\n ' < "$OUT" | grep -o '"games":{"' | wc -l)
    if [ "$G" -gt 0 ]; then
      [ -z "$W1" ] && { W1=$M; echo "pass 1 wrote games at $(date -d @$M +%T)"; } || { [ "$M" != "$W1" ] && W2=$M && echo "pass 2 wrote games at $(date -d @$M +%T)" && break; }
    else echo "a pass ran but the file has no games yet ($(date -d @$M +%T)); waiting (no live NHL game may be on)"; fi
    LAST=$M
  fi
done
[ -n "$NEWPID" ] || fail "cron did not start the loop within $WAIT_S s (the new file is installed; check the crontab line)"
[ -n "$W2" ] || fail "the loop is running (pid $NEWPID) but did not write games twice within $WAIT_S s; with no live NHL game that is expected: look at $OUT when a game is on"
RESULT="DONE: new writer installed at $TARGET, loop restarted (pid $NEWPID), two passes wrote games"
