#!/bin/bash
# Read-only: per-game no_margin_anchor evidence for WNCAAB on 11-28 (any log line naming the refusal with a team or event).
for f in ~/syndicate-prod/logs/refresh-worker.log ~/syndicate-prod/logs/live-odds-worker.log; do
  echo "== $(basename $f)"
  nice -n 19 tail -n 2500000 "$f" | grep -a '^2026-11-28' | grep -a 'no_margin_anchor' | grep -a -i -v 'WNCAAB_LIVE_RESIM_TICK\|NCAAB_LIVE_RESIM_TICK' | cut -c1-260 | head -8
  echo "tick lines: $(nice -n 19 tail -n 2500000 "$f" | grep -a '^2026-11-28' | grep -a -c 'WNCAAB_LIVE_RESIM_TICK')"
done
ls ~/syndicate-prod/data/wncaab_source/ 2>/dev/null | head; find ~/syndicate-prod/data/wncaab_source -maxdepth 3 -newer ~/syndicate-prod/data/wncaab_source/tracking/book_quotes/2026-11-27.jsonl -name '*live*' 2>/dev/null | head -8
