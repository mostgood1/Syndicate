#!/usr/bin/env bash
# Daily surface-consistency reading, Linux version (laptop `syndicate-box`, 2026-12-22; todo #861, area `surfaces`,
# owner lane `surface-consistency-oversight`). The PC's twin is scripts/surface_consistency_daily.ps1. READ-ONLY on the
# fleet: GETs and the two Ask questions against http://127.0.0.1:10000, plus the two fleet-side readers (nice 19).
#
#   bash scripts/surface_consistency_daily.sh            # run from the repo checkout that should be measured
#
# Env (all optional): SURFACE_ROOT (default ~/surface_consistency), SYNDICATE_PYTHON (default python3),
#                     SURFACE_TIMEOUT_S (default 600).
# Writes $SURFACE_ROOT/latest.txt, latest.json, latest.err and appends one line to history.jsonl.
# Any rc other than 0 queues ONE alert email through scripts/surface_consistency_alert.py -> scripts/alert_mailer.py
# (the fleet's outbox, rate limit and ~/syndicate-prod/alerts.env). Prints HEAD, the date, the reading and `RC=<n>` last.
# Exit: the check's own code (0 clean / 1 any OVER / 2 incomplete), 3 on a timeout.
set -u
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="${SURFACE_ROOT:-$HOME/surface_consistency}"
PY="${SYNDICATE_PYTHON:-python3}"
LIMIT="${SURFACE_TIMEOUT_S:-600}"
mkdir -p "$ROOT"
DAY="$(TZ=America/Chicago date +%F)"
echo "checkout HEAD=$(git -C "$REPO" rev-parse --short=9 HEAD 2>/dev/null || echo unknown) date=$DAY started $(TZ=America/Chicago date '+%-I:%M %p') CT"
cd "$REPO" || exit 3
timeout "$LIMIT" nice -n 19 "$PY" scripts/surface_consistency_check.py --date "$DAY" \
    --write "$ROOT/latest.json" --history "$ROOT/history.jsonl" >"$ROOT/latest.txt" 2>"$ROOT/latest.err"
code=$?
if [ "$code" -eq 124 ]; then
    echo "TIMEOUT after $LIMIT s: no reading"
    rc=TIMEOUT
    exit_code=3
else
    grep -av 'HTTP_COMPRESSION' "$ROOT/latest.txt"
    errtail="$(grep -av 'HTTP_COMPRESSION' "$ROOT/latest.err" | grep -a '[^[:space:]]' | tail -8)"
    if [ -n "$errtail" ]; then echo '--- stderr (tail) ---'; echo "$errtail"; fi
    rc="$code"
    exit_code="$code"
fi
if [ "$rc" != "0" ]; then
    "$PY" scripts/surface_consistency_alert.py --rc "$rc" --root "$ROOT" || echo "ALERT FAILED (rc $?)"
fi
echo "RC=$rc"
exit "$exit_code"
