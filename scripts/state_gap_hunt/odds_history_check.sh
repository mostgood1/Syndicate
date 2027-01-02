#!/usr/bin/env bash
# One 10-credit check: are IN-PLAY NFL totals in The Odds API's history?  Run as the laptop user (the one that owns ~/inplay/.env):
#   bash odds_history_check.sh
# It (1) checks odds_history_check.py against the pinned SHA-256, (2) reads ODDS_API_KEY from the env file, never printing it,
# (3) asks you to type exactly: YES 10, (4) runs the Python file once (one free balance read, one 10-credit snapshot).
set -eu
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$HERE/odds_history_check.py"
PINNED="e244ff73c94d32efd0684565d239d6c0c90a810d7b2ce56d645d7d91fec077a0"
SRC_ENV="${SRC_ENV:-$HOME/inplay/.env}"
[ -f "$PY" ] || { echo "missing $PY"; exit 1; }
GOT="$(sha256sum "$PY" | cut -d' ' -f1)"
[ "$GOT" = "$PINNED" ] || { echo "HASH MISMATCH: $GOT (expected $PINNED). Not running."; exit 1; }
echo "Python file hash OK."
[ -f "$SRC_ENV" ] || { echo "no $SRC_ENV: set SRC_ENV=/path/to/env"; exit 1; }
KEY="$(grep -m1 '^ODDS_API_KEY=' "$SRC_ENV" | cut -d= -f2- | tr -d '"'"'"' \r')"
[ -n "$KEY" ] || { echo "no ODDS_API_KEY line in $SRC_ENV"; exit 1; }
echo "This makes ONE paid snapshot call of The Odds API: 10 credits (NFL totals, US region, 2026-11-01 20:00Z). Nothing else is bought."
printf 'Type exactly  YES 10  to go ahead: '
read -r ANS
[ "$ANS" = "YES 10" ] || { echo "Not confirmed. Nothing sent."; exit 1; }
ODDS_API_KEY="$KEY" nice -n 15 python3 "$PY" --yes 2>&1 | sed "s/$KEY/***/g"
