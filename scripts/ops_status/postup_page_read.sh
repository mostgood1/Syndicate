#!/usr/bin/env bash
# Post-load page reading (surfaces lane). Moved from C:\tmp\so_postup_read.sh 2026-12-19 (C:\tmp is wiped).
# Run: wsl -d Ubuntu-24.04 -- bash /mnt/c/SyndicateProd/surface_consistency/checkout/scripts/ops_status/postup_page_read.sh
# Read-only: env markers on web/refresh-worker (allowlisted keys only), warm lines, 3 probes of the heavy pages, board constants, /nfl/props hold counts.
L=~/syndicate-prod/logs/web.log
echo "== env (web, then refresh-worker)"; for p in $(pgrep -f "gunicorn" | head -1) $(pgrep -f "refresh_worker\|refresh-worker" | head -1); do echo "-- pid $p"; tr '\0' '\n' < /proc/$p/environ | grep -E "^SYNDICATE_(WEB_WARM_PATHS|ODDS_JSONL_INCREMENTAL|NBA_CARDS_SHELL_READ_ONLY|BOARD_DISPLAY_MODEL_PROB|NFL_PROP_MODEL_HOLD|LIVE_EDGE_KICKOFF_FALLBACK|GIT_COMMIT|BOARD_ROW_WINDOW|BOARD_RENDER_COALESCE|SPORT_PAGE_PRICE_EDGE)=" ; done
echo "== warm lines"; grep -a "WEB_PAGE_WARM" $L | tail -15 | cut -c1-200
echo "== recycles"; grep -a "Booting worker" $L | tail -6 | cut -c1-24
echo "== probe x3"; for r in 1 2 3; do for p in /ncaaf /nfl /nfl/props /nba /nba/props /nfl/picks /nba/api/cards /ncaaf/api/cards; do curl -s -o /dev/null -w "$p %{http_code} %{time_total}\n" --max-time 40 http://127.0.0.1:10000$p; done; done | sort | awk '{a[$1]=a[$1]" "$3} END{for(k in a) print k, a[k]}' | sort
echo "== board constants"; curl -s --max-time 60 http://127.0.0.1:10000/ | grep -o "const BOARD_\(ROW_WINDOW\|RENDER_COALESCE\) = [^;]*"
echo "== /nfl/props rate-view hold"; NFLP="$(mktemp)"; curl -s --max-time 60 http://127.0.0.1:10000/nfl/props > "$NFLP"; echo "edge+ $(grep -o 'Rate edge +' "$NFLP" | wc -l) held $(grep -o 'Rate edge held' "$NFLP" | wc -l)"; rm -f "$NFLP"
