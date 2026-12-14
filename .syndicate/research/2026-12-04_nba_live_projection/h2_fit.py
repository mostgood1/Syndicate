"""READ-ONLY: NBA SECOND-HALF (incl. OT) total and margin vs the market-implied h2 mean (closing full-game minus
closing h1, from h1_fit.jsonl); full finals from ESPN (scoreboard final includes OT). Writes h2_fit.jsonl."""
import json, sys
sys.path.insert(0, "/mnt/c/tmp/oversight_nba_live")
import lea
fin = lea.EspnFinals(cache_dir="/mnt/c/tmp/oversight_nba_live/espn")
out = open("/mnt/c/tmp/oversight_nba_live/h2_fit.jsonl", "w"); n = miss = 0
for line in open("/mnt/c/tmp/oversight_nba_live/h1_fit.jsonl"):
    r = json.loads(line)
    pair, why = fin.score({"sport": "nba", "home_team": r["home"], "away_team": r["away"], "date": r["date"], "segment": "full"})
    if pair is None: miss += 1; continue
    r["fh"], r["fa"] = pair
    out.write(json.dumps(r) + "\n"); n += 1
print("games", n, "missing", miss)
