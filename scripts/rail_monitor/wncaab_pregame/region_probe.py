"""Read-only H4 probe (lane wncaab-pregame-anchor-capture): ONE OddsAPI request, basketball_wncaab spreads, regions
us,us2,eu,uk (~4 credits), at one instant. Which UPCOMING WNCAAB events carry a full-game spread, and in which region,
versus the 'us' region our capture uses. The key is read from the fleet env layer and never printed."""
import json
import os
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone

env = json.load(open(os.path.expanduser("~/syndicate-prod/fleet_env/live-odds-worker.json")))
if isinstance(env, dict) and "ODDS_API_KEY" not in env:
    env = env.get("values") or env
key = env["ODDS_API_KEY"] if isinstance(env, dict) else None
if not key:
    raise SystemExit("no key")
REGION_OF = {}
url = ("https://api.the-odds-api.com/v4/sports/basketball_wncaab/odds?regions=us,us2,eu,uk&markets=spreads"
       "&oddsFormat=american&apiKey=" + key)
req = urllib.request.Request(url, headers={"User-Agent": "syndicate-diagnostic"})
with urllib.request.urlopen(req, timeout=30) as resp:
    body = json.loads(resp.read().decode("utf-8"))
    hdr = {k: resp.headers.get(k) for k in ("x-requests-last", "x-requests-used")}
now = datetime.now(timezone.utc)
print("read_at", now.strftime("%Y-%m-%dT%H:%M:%SZ"), "credits this call", hdr.get("x-requests-last"))

# OddsAPI region membership of the books seen (from its bookmaker list; unknown books are reported as such)
US = {"betonlineag", "betmgm", "betrivers", "betus", "bovada", "williamhill_us", "draftkings", "fanatics", "fanduel",
      "lowvig", "mybookieag", "ballybet", "betanysports", "betparx", "espnbet", "fliff", "hardrockbet", "windcreek",
      "rebet", "betopenly", "novig", "prophetx", "kalshi", "polymarket", "circasports"}
EU = {"pinnacle", "betfair_ex_eu", "betsson", "marathonbet", "onexbet", "sport888", "nordicbet", "coolbet",
      "everygame", "gtbets", "unibet_fr", "unibet_it", "unibet_nl", "unibet_se", "williamhill", "matchbook",
      "betclic_fr", "tipico_de", "suprabets", "parionssport_fr", "winamax_fr", "winamax_de", "codere_it", "leovegas_se"}
UK = {"betfair_ex_uk", "betfair_sb_uk", "betvictor", "betway", "boylesports", "casumo", "coral", "grosvenor",
      "ladbrokes_uk", "leovegas", "livescorebet", "matchbook", "paddypower", "skybet", "smarkets", "unibet_uk",
      "virginbet", "williamhill"}

upcoming = [e for e in body if datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) > now]
print("events listed", len(body), "upcoming", len(upcoming))
cover = Counter()
only_non_us = []
book_events = defaultdict(set)
for e in upcoming:
    regions = set()
    for b in e.get("bookmakers") or []:
        if not any(m.get("key") == "spreads" for m in b.get("markets") or []):
            continue
        k = b.get("key")
        book_events[k].add(e["id"])
        if k in US:
            regions.add("us")
        if k in EU:
            regions.add("eu")
        if k in UK:
            regions.add("uk")
        if k not in US and k not in EU and k not in UK:
            regions.add("other:" + k)
    for r in regions:
        cover[r] += 1
    if regions and "us" not in regions:
        only_non_us.append((e["commence_time"], f"{e['away_team']} @ {e['home_team']}", sorted(regions)))
    if not regions:
        cover["no_spread"] += 1
print("upcoming events with a spread, by region (an event counts once per region):", dict(cover))
print("books -> upcoming events with a spread:", {k: len(v) for k, v in sorted(book_events.items(), key=lambda kv: -len(kv[1]))})
print(f"upcoming events with a spread ONLY outside 'us': {len(only_non_us)}")
for row in sorted(only_non_us)[:40]:
    print("   ", *row)
