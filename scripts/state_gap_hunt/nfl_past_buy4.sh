#!/usr/bin/env bash
# Past-season NFL live-total purchase for the four OLDER seasons (2021-2024), one typed YES for the whole batch. Run as the laptop user that owns ~/inplay/.env:
#   bash nfl_past_buy4.sh plan     # prints each season's exact snapshots and credits; spends nothing; needs no key
#   bash nfl_past_buy4.sh buy      # checks the pinned hashes, reads the key (never printed), asks you to type YES <total>, buys (resumable)
# Newest season first. Each season has its own hard cap equal to its own exact cost (so the total can never exceed the typed amount).
# Optional: SEASONS="2024 2023" to buy fewer (the typed amount then changes to match). Pass marks: .syndicate/prereg_2027-01-01_nfl_past_four_seasons.md
set -eu
MODE="${1:-plan}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$HERE/nfl_past_buy.py"
PIN_PY="5cc69f48dcc4a891c070bc32cc204b7e6c58833a36b2c8113f83f438d48d2843"
declare -A PIN=( [2024]=756e4daa76c1e543c6e13488d861f15564bf6b7fc45fa5ef0489cea81aef694f [2023]=dfb7030077a211fdbcf623ba1b14fe9e937e9349cd03bfc83f1cd4673848aedb [2022]=fdf0ed8f902d303cf9fd83a14d05744bdbe397d50ee78ac63f03b44303ca35c8 [2021]=9a0e5057646f4d64f6d03d5e3a10ac95d2e320820931da0251b452d763ec0848 )
SEASONS="${SEASONS:-2024 2023 2022 2021}"
[ "$(sha256sum "$PY" | cut -d' ' -f1)" = "$PIN_PY" ] || { echo "HASH MISMATCH on nfl_past_buy.py. Not running."; exit 1; }
for Y in $SEASONS; do
  [ -n "${PIN[$Y]:-}" ] || { echo "season $Y not allowed"; exit 1; }
  [ "$(sha256sum "$HERE/nfl_triggers_$Y.json" | cut -d' ' -f1)" = "${PIN[$Y]}" ] || { echo "HASH MISMATCH on nfl_triggers_$Y.json. Not running."; exit 1; }
done
echo "Hashes OK."
export RESERVE="${RESERVE:-4000000}"
TOTAL=0; declare -A COSTS
for Y in $SEASONS; do
  P="$(CAP=99999999 python3 "$PY" "$Y" plan)"; echo "$P" | head -1
  C="$(echo "$P" | sed -n 's/^COST=//p')"; COSTS[$Y]="$C"; TOTAL=$((TOTAL + C))
done
echo "COST=$TOTAL"
[ "$MODE" = plan ] && { echo "plan only: nothing spent."; exit 0; }
[ "$TOTAL" -gt 0 ] || { echo "Nothing left to buy."; exit 0; }
[ "$TOTAL" -le 8260 ] || { echo "Total $TOTAL is over the hard cap 8260. Not running."; exit 1; }
SRC_ENV="${SRC_ENV:-$HOME/inplay/.env}"
[ -f "$SRC_ENV" ] || { echo "no $SRC_ENV: set SRC_ENV=/path/to/env"; exit 1; }
KEY="$(grep -m1 '^ODDS_API_KEY=' "$SRC_ENV" | cut -d= -f2- | tr -d '"'"'"' \r')"
[ -n "$KEY" ] || { echo "no ODDS_API_KEY line in $SRC_ENV"; exit 1; }
printf 'Type exactly  YES %s  to buy: ' "$TOTAL"; read -r ANS
[ "$ANS" = "YES $TOTAL" ] || { echo "Not confirmed. Nothing bought."; exit 1; }
for Y in $SEASONS; do
  [ "${COSTS[$Y]}" -gt 0 ] || continue
  # cap = this season's exact remaining cost plus anything the ledger already shows spent, so it can never exceed the plan
  SP="$(python3 - "$Y" <<'PYEOF'
import json,os,sys
p=os.path.expanduser(f'~/syndicate-prod/data/reports/intelligence/nfl_past_{sys.argv[1]}/credits_ledger.json')
print(sum(int(c.get('last') or 0) for c in json.load(open(p))['calls']) if os.path.exists(p) else 0)
PYEOF
)"
  ODDS_API_KEY="$KEY" CAP=$((SP + ${COSTS[$Y]})) nice -n 15 python3 "$PY" "$Y" buy 2>&1 | sed "s/$KEY/***/g"
done
