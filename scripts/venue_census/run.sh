#!/bin/bash
# Daily venue order family census (lane portfolio-monitor), READ-ONLY: places, sizes and changes nothing.
# Moved off the Claude desktop task "venue-order-family-census-daily" 2026-12-14 (user approved the credit-cut
# table 17:06Z). Run by the Windows task "SyndicateVenueCensus" (9:00 AM CST).
# Census exit: 0 CLEAR, 1 ALERT (a family never builds, or a venue builds and never places), 2 INCONCLUSIVE.
# Any non-zero exit queues ONE alert email through scripts/alert_mailer.py (rate-limited, coalesced there).
# Outputs: ~/syndicate-prod/logs/venue_census.log (one line a run), /mnt/c/SyndicateProd/venue_census/latest.txt
# and history.jsonl. Overrides for a test run: NO_ALERT=1.
set -u
LOG=/home/amyn/syndicate-prod/logs/venue_census.log
REPO=/home/amyn/Syndicate
OUT=/mnt/c/SyndicateProd/venue_census
PY=/home/amyn/.venvs/syndicate/bin/python
log() { echo "$(date -u +%FT%TZ) [venue_census] $*" >> "$LOG"; }

cd "$REPO" || { log "VENUE_CENSUS error reason=no_checkout"; exit 97; }
COMMIT=$(git rev-parse --short HEAD 2>/dev/null)
START=$(date +%s)
nice -n 19 "$PY" scripts/venue_order_family_census.py --hours 24 > "$OUT/latest.tmp" 2>&1
CODE=$?
mv -f "$OUT/latest.tmp" "$OUT/latest.txt"
SECS=$(( $(date +%s) - START ))
case $CODE in 0) V=CLEAR;; 1) V=ALERT;; 2) V=INCONCLUSIVE;; *) V=ERROR;; esac
# While the live taker pause is on (SYNDICATE_LIVE_MAKER_ONLY, loaded 12-11) and the entry price band is on
# (10-23), a venue can build and place nothing by design. The census marks such a row `[designed-pause]` itself
# (every refusal is in its designed set AND `live_taker_paused` shows in the window); an ALERT whose every
# ALERT line carries that mark is the pause, not a defect: recorded PAUSED, no email. A family that never builds,
# any refusal outside the designed set, or a window with no `live_taker_paused` at all still alerts.
if [ "$CODE" -eq 1 ]; then
  REAL=$(grep -E '^ALERT ' "$OUT/latest.txt" | grep -v -F '[designed-pause]' | wc -l)
  [ "$REAL" -eq 0 ] && V=PAUSED
fi
log "VENUE_CENSUS verdict=$V exit=$CODE secs=$SECS commit=$COMMIT"
printf '{"at":"%s","verdict":"%s","exit":%d,"secs":%d,"commit":"%s"}\n' "$(date -u +%FT%TZ)" "$V" "$CODE" "$SECS" "$COMMIT" >> "$OUT/history.jsonl"

if [ "$CODE" -ne 0 ] && [ "$V" != "PAUSED" ] && [ "${NO_ALERT:-0}" != "1" ]; then
  "$PY" - "$V" "$CODE" "$OUT/latest.txt" <<'PY' >> "$LOG" 2>&1
import sys, datetime as dt
from pathlib import Path
sys.path.insert(0, "/home/amyn/Syndicate")
from scripts import alert_mailer as m, local_production as lp
verdict, code, path = sys.argv[1], sys.argv[2], Path(sys.argv[3])
body = path.read_text(encoding="utf-8", errors="replace")[-6000:]
now = dt.datetime.now(dt.timezone.utc)
s = m.deliver(lp.Settings(home=lp.default_home()), [{"kind": "alert",
    "subject": f"venue census {verdict} (exit {code}): a family never builds or a venue never places",
    "body": body + "\n\nFull report: C:\\SyndicateProd\\venue_census\\latest.txt"}], now)
print(f"{now.isoformat()} [venue_census] ALERT_QUEUED enabled={s.get('enabled')} sent={len(s.get('sent') or [])} failed={len(s.get('failed') or [])}")
PY
fi
[ "$V" = "PAUSED" ] && exit 0
exit $CODE
