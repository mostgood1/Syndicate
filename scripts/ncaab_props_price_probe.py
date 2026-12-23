"""One-day NCAAB player-prop PRICE PROBE (lane ncaab-props-owner). NOT scheduled; never imported by the fleet.

Question it answers: which player-prop markets do DraftKings and Fanatics actually post for college basketball,
for how many games, and how many credits does that cost -- before anyone commits to a standing pull.

COST (OddsAPI v4 docs): GET /sports/{sport}/events is FREE. GET /events/{id}/odds costs
[unique markets RETURNED] x [regions]; a `bookmakers` list counts as one region per 10 books. Markets a game does not
offer are not returned, so they are not charged. Worst case here = events x markets x 1 region.

SAFETY: dry run by default (makes only the free /events call, prints the worst-case credit count). `--live` needs an
explicit `--max-credits`; it stops before any call whose worst-case cost would pass the cap, and reads
`x-requests-last` after every call so the cap holds against the real charge.
Writes only to --out-dir (default: scratch). Pass the date as the US date the games tip.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import requests

API = "https://api.the-odds-api.com/v4"
SPORT = "basketball_ncaab"
BOOKS = "draftkings,fanatics"
# Every player market the feed lists for NCAAB (betting-markets page), full game. Alternates are excluded on purpose.
MARKETS = [
    "player_points", "player_rebounds", "player_assists", "player_threes",
    "player_points_rebounds_assists", "player_points_rebounds", "player_points_assists",
    "player_rebounds_assists", "player_steals", "player_blocks", "player_turnovers",
    "player_double_double",
]


def _events(key: str, date: str) -> list[dict]:
    try:
        r = requests.get(f"{API}/sports/{SPORT}/events", params={
            "apiKey": key, "dateFormat": "iso",
            "commenceTimeFrom": f"{date}T10:00:00Z", "commenceTimeTo": f"{_next(date)}T09:59:59Z"}, timeout=45)
    except requests.RequestException as exc:  # exception text carries the URL (and the key): print the type only
        raise SystemExit(f"ERROR: /events request failed ({type(exc).__name__})")
    if r.status_code != 200:  # never raise_for_status: the exception text carries the URL, and the URL carries the key
        raise SystemExit(f"ERROR: /events returned HTTP {r.status_code} (key rejected or quota)")
    return r.json()


def _next(date: str) -> str:
    from datetime import date as d, timedelta
    return (d.fromisoformat(date) + timedelta(days=1)).isoformat()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True, help="YYYY-MM-DD, games from 10:00Z that day to 09:59Z next day")
    ap.add_argument("--live", action="store_true", help="make the paid per-event calls (default is a dry run)")
    ap.add_argument("--max-credits", type=int, default=0, help="hard cap; required with --live")
    ap.add_argument("--max-events", type=int, default=0, help="optional: only the first N events (0 = all)")
    ap.add_argument("--out-dir", default="")
    args = ap.parse_args()
    key = os.environ.get("ODDS_API_KEY", "").strip()
    if not key:
        print("ERROR: set ODDS_API_KEY"); return 2
    if args.live and args.max_credits <= 0:
        print("ERROR: --live needs --max-credits > 0"); return 2
    events = _events(key, args.date)
    if args.max_events:
        events = events[: args.max_events]
    per_event = len(MARKETS) * 1  # 1 region-equivalent (2 books <= 10)
    print(f"events={len(events)} markets_requested={len(MARKETS)} worst_case_credits={len(events) * per_event} "
          f"(books={BOOKS}; real cost is lower: only markets a game offers are charged)")
    if not args.live:
        print("DRY RUN: no paid calls made."); return 0
    out = Path(args.out_dir or f"ncaab_props_probe_{args.date}"); out.mkdir(parents=True, exist_ok=True)
    spent = 0
    last_remaining = None
    summary: dict[str, dict] = {}
    for ev in events:
        if spent + per_event > args.max_credits:
            print(f"STOP: next call worst case {per_event} would pass cap {args.max_credits} (spent {spent})"); break
        try:
            r = requests.get(f"{API}/sports/{SPORT}/events/{ev['id']}/odds", params={
                "apiKey": key, "regions": "us", "bookmakers": BOOKS, "markets": ",".join(MARKETS),
                "oddsFormat": "american"}, timeout=45)
        except requests.RequestException as exc:
            print(f"{ev['id']} request failed ({type(exc).__name__})"); spent += per_event; continue
        last = r.headers.get("x-requests-last")
        last_remaining = r.headers.get("x-requests-remaining")
        spent += int(last) if last and last.isdigit() else per_event
        if r.status_code != 200:
            print(f"{ev['id']} HTTP {r.status_code}"); continue
        body = r.json()
        (out / f"{ev['id']}.json").write_text(json.dumps(body), encoding="utf-8")
        for bm in body.get("bookmakers", []):
            for m in bm.get("markets", []):
                s = summary.setdefault(f"{bm['key']}|{m['key']}", {"games": 0, "outcomes": 0})
                s["games"] += 1; s["outcomes"] += len(m.get("outcomes", []))
    print(f"spent_credits={spent} remaining={last_remaining}")
    for k, v in sorted(summary.items()):
        print(f"{k}: games={v['games']} outcomes={v['outcomes']}")
    (out / "summary.json").write_text(json.dumps({"spent": spent, "summary": summary}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
