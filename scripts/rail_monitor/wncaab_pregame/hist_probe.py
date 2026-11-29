"""Read-only H4 probe (lane wncaab-pregame-anchor-capture): OddsAPI HISTORICAL snapshot(s) of basketball_wncaab spreads,
regions us,us2,eu,uk (10 credits per region per market per snapshot), at given UTC instants. For each WNCAAB event that
had not yet started at the instant, which regions/books carried a full-game spread. Key read from the fleet env layer,
never printed. Usage: python3 hist_probe.py 2026-11-28T16:55:00Z [more instants...]"""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime

env = json.load(open(os.path.expanduser("~/syndicate-prod/fleet_env/live-odds-worker.json")))["values"]
key = env["ODDS_API_KEY"]
US = {"betonlineag", "betmgm", "betrivers", "betus", "bovada", "williamhill_us", "draftkings", "fanatics", "fanduel",
      "lowvig", "mybookieag", "kalshi", "polymarket", "circasports"}
US2 = {"ballybet", "betanysports", "betparx", "espnbet", "fliff", "hardrockbet", "windcreek", "rebet"}
for instant in sys.argv[1:]:
    url = ("https://api.the-odds-api.com/v4/historical/sports/basketball_wncaab/odds?regions=us,us2,eu,uk"
           "&markets=spreads&oddsFormat=american&date=" + instant + "&apiKey=" + key)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "syndicate-diagnostic"}),
                                    timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            last = resp.headers.get("x-requests-last")
    except urllib.error.HTTPError as exc:
        print(instant, "HTTP", exc.code, exc.read().decode("utf-8", "replace")[:200])
        continue
    snap = datetime.fromisoformat(body["timestamp"].replace("Z", "+00:00"))
    data = body.get("data") or []
    print(f"== asked {instant} snapshot {body.get('timestamp')} credits {last} events {len(data)}")
    for e in sorted(data, key=lambda e: e["commence_time"]):
        tip = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
        books = []
        for b in e.get("bookmakers") or []:
            for m in b.get("markets") or []:
                if m.get("key") == "spreads":
                    home = [o for o in m.get("outcomes") or [] if o.get("name") == e["home_team"]]
                    tag = "us" if b["key"] in US else "us2" if b["key"] in US2 else "eu/uk"
                    books.append(f"{b['key']}[{tag}] {home[0].get('point') if home else '?'}")
        state = "PRE" if tip > snap else "live"
        print(f"  {state} {tip:%m-%d %H:%M}Z {e['away_team']} @ {e['home_team']}: {', '.join(books) or 'no spread'}")
