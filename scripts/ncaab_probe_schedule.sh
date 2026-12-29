#!/usr/bin/env bash
# Men's NCAAB per-book price probe: schedule all three nights (12-29, 12-30, 01-02) in one go. Run as the login that holds ~/inplay/.env.
#   bash ncaab_probe_schedule.sh check    # rehearsal: verifies files + hash, prints what it WOULD schedule. Starts nothing, calls no API.
#   bash ncaab_probe_schedule.sh go       # schedules the three nights (systemd user timers). Nothing runs until each start time.
#   bash ncaab_probe_schedule.sh cancel   # removes the timers and stops any running night. Recorded data is kept.
#   bash ncaab_probe_schedule.sh status
# Each night: hash-checked recorder, DraftKings + Fanatics + six other books, full-game h2h/spreads/totals, one poll per 30 s while an ESPN game is in play,
# hard cap 6,000 odds credits a night (the recorder stops polling at the cap), and systemd stops the whole run by itself (RuntimeMaxSec, and --until).
# Betting change no. It touches no app file, key, Redis or service; the key stays in ~/inplay/.env and is never printed.
set -u
RUNNER="${RUNNER:-$HOME/inplay_runner}"
ENVF="${ENVF:-$HOME/inplay/.env}"
OUT="${OUT:-$HOME/inplay/ncaab_probe}"
EXPECT_SHA=8c26c3b5c1d3ba3dad25a69c82f60d2b19eb45e34f5cc417609f4cbfef8b24ff   # scripts/inplay_recorder.py at main fa4438554 (full-game markets only)
BOOKS=draftkings,fanatics,fanduel,betmgm,williamhill_us,betrivers,bovada,espnbet
CAP=6000
POLL=30
# night  start (UTC, a few hours before the first tip; the recorder polls only while a game is in play)  stop (UTC, after the last game)
NIGHTS=("2026-12-29 15:00:00 2026-12-30T07:00:00Z"
        "2026-12-30 15:00:00 2026-12-31T07:00:00Z"
        "2027-01-02 15:00:00 2027-01-03T07:00:00Z")
SD="systemd-run --user"
mode="${1:-check}"

fail() { echo "STOP: $*" >&2; exit 1; }
check_files() {
  local rec="$RUNNER/scripts/inplay_recorder.py" got
  [ -f "$rec" ] || fail "recorder not found at $rec"
  got=$(sha256sum "$rec" | cut -d' ' -f1)
  [ "$got" = "$EXPECT_SHA" ] || fail "recorder hash $got does not match the expected $EXPECT_SHA (wrong copy of the file)"
  [ -x "$RUNNER/venv/bin/python" ] || fail "no python at $RUNNER/venv/bin/python"
  [ -f "$ENVF" ] || fail "no key file at $ENVF"
  grep -q '^ODDS_API_KEY=' "$ENVF" || fail "ODDS_API_KEY not in $ENVF (value not shown)"
  echo "ok: recorder hash matches, python present, key file present (value not shown)"
  command -v systemd-run >/dev/null || fail "systemd-run not available"
  if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != "yes" ]; then
    echo "WARN: user lingering is off, so timers will not fire while nobody is logged in. Fix: loginctl enable-linger $USER"
  fi
}
cmd_for() { # night until
  echo "$RUNNER/venv/bin/python $RUNNER/scripts/inplay_recorder.py --date $1 --sports ncaab --out $OUT/$1 --env $ENVF" \
       "--books-seconds $POLL --bookmakers $BOOKS --max-credits $CAP --no-discover --kalshi-seconds 3600 --fleet-seconds 3600 --until $2"
}
case "$mode" in
  check|go)
    check_files
    for n in "${NIGHTS[@]}"; do
      set -- $n; night=$1; start="$1 $2"; until=$3
      if [ "$mode" = go ]; then
        mkdir -p "$OUT/$night"
        $SD --unit="ncaab-probe-$night" --on-calendar="$start UTC" -p MemoryMax=300M -p CPUQuota=25% -p Nice=15 -p RuntimeMaxSec=61200 \
            $(cmd_for "$night" "$until") >/dev/null || fail "could not schedule $night"
        echo "scheduled $night: starts $start UTC, stops by $until UTC at the latest, cap $CAP credits"
      else
        echo "WOULD schedule $night: starts $start UTC, stops by $until UTC, cap $CAP credits"
        echo "   $(cmd_for "$night" "$until" | sed "s#$HOME#~#g")"
        command -v systemd-analyze >/dev/null && systemd-analyze calendar "$start UTC" 2>/dev/null | grep -E 'Normalized|Next' | sed 's/^/   /'
      fi
    done
    [ "$mode" = go ] && echo "Done. Total cap for the three nights: $((CAP*3)) credits. Stop everything: bash $0 cancel" ;;
  cancel)
    for n in "${NIGHTS[@]}"; do set -- $n; systemctl --user stop "ncaab-probe-$1.timer" "ncaab-probe-$1.service" 2>/dev/null; done
    echo "timers and runs stopped; data under $OUT kept" ;;
  status)
    systemctl --user list-timers 'ncaab-probe-*' --all --no-pager; systemctl --user list-units 'ncaab-probe-*' --no-pager ;;
  *) echo "usage: bash $0 check|go|cancel|status"; exit 2 ;;
esac
