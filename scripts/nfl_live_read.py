"""Read-only live read of one NFL game from ESPN's public summary: score, clock, and every player's box line so far (passing, rushing, receiving).
Usage: python nfl_live_read.py <espn_event_id> [name,name,...]"""
import json
import sys
import urllib.request

eid = sys.argv[1]
want = {n.strip().lower() for n in sys.argv[2].split(",")} if len(sys.argv) > 2 else None
d = json.load(urllib.request.urlopen(f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={eid}", timeout=30))
c = d["header"]["competitions"][0]
print(c["status"]["type"]["description"], "Q%s" % c["status"].get("period"), c["status"].get("displayClock"), [(t["team"]["abbreviation"], t.get("score")) for t in c["competitors"]])
for team in d.get("boxscore", {}).get("players", []):
    ab = team["team"]["abbreviation"]
    for grp in team.get("statistics", []):
        labels = grp.get("labels", [])
        for a in grp.get("athletes", []):
            nm = a["athlete"]["displayName"]
            if want and nm.lower() not in want:
                continue
            print(ab, grp["name"], nm, dict(zip(labels, a.get("stats", []))))
print("teams:", [(t["team"]["abbreviation"], {s["name"]: s["displayValue"] for s in t.get("statistics", []) if s["name"] in ("totalPlays", "possessionTime", "totalYards", "netPassingYards", "rushingAttempts", "rushingYards", "sacksYardsLost", "thirdDownEff")}) for t in d.get("boxscore", {}).get("teams", [])])
