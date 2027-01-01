#!/usr/bin/env bash
# Past-season NFL live-total purchase (2025 only), behind a typed YES <exact cost>. Run as the laptop user that owns ~/inplay/.env:
#   bash nfl_past_buy.sh plan      # prints the exact snapshot count and credits; spends nothing; needs no key
#   bash nfl_past_buy.sh buy       # checks both pinned hashes, reads the key (never printed), asks you to type YES <cost>, buys (resumable, hard cap)
# Test plan, pass mark and what "clean" means: .syndicate/prereg_2027-01-01_nfl_past_season_proof.md (written before any data arrives).
set -eu
MODE="${1:-plan}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$HERE/nfl_past_buy.py"; TR="$HERE/nfl_triggers_2025.json"
PIN_PY="48287f27a1750b04825dafb91a9a481bd9a748749adf32805b2384a5b7fdd134"; PIN_TR="5e5fc04cbf4bd5904200f26d16d1562612e5e36bdf16d7bfcfbfb5b7f13d3578"
[ "$(sha256sum "$PY" | cut -d' ' -f1)" = "$PIN_PY" ] || { echo "HASH MISMATCH on nfl_past_buy.py. Not running."; exit 1; }
[ "$(sha256sum "$TR" | cut -d' ' -f1)" = "$PIN_TR" ] || { echo "HASH MISMATCH on nfl_triggers_2025.json. Not running."; exit 1; }
echo "Hashes OK."
export CAP="${CAP:-2200}" RESERVE="${RESERVE:-4000000}"
if [ "$MODE" = plan ]; then python3 "$PY" 2025 plan; exit 0; fi
SRC_ENV="${SRC_ENV:-$HOME/inplay/.env}"
[ -f "$SRC_ENV" ] || { echo "no $SRC_ENV: set SRC_ENV=/path/to/env"; exit 1; }
KEY="$(grep -m1 '^ODDS_API_KEY=' "$SRC_ENV" | cut -d= -f2- | tr -d '"'"'"' \r')"
[ -n "$KEY" ] || { echo "no ODDS_API_KEY line in $SRC_ENV"; exit 1; }
PLAN="$(python3 "$PY" 2025 plan)"; echo "$PLAN"
COST="$(echo "$PLAN" | sed -n 's/^COST=//p')"
[ "${COST:-0}" -gt 0 ] || { echo "Nothing left to buy."; exit 0; }
[ "$COST" -le "$CAP" ] || { echo "Cost $COST is over the cap $CAP. Not running."; exit 1; }
printf 'Type exactly  YES %s  to buy: ' "$COST"; read -r ANS
[ "$ANS" = "YES $COST" ] || { echo "Not confirmed. Nothing bought."; exit 1; }
ODDS_API_KEY="$KEY" nice -n 15 python3 "$PY" 2025 buy 2>&1 | sed "s/$KEY/***/g"
