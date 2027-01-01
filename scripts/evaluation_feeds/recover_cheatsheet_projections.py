"""Recover as-published pregame projections from the daily cheat-sheet builds (game_lines[].projected with the sheet's generated_at). Usage: fetch_cs.py SPORT  -> cs_<sport>.json"""
import subprocess, json, sys, os
sport = sys.argv[1]; R = f"/home/mostgood/syndicate-prod/data/cheatsheets/{sport}"
ls = subprocess.run(["ssh", "syndicate-ro", f"ls {R}"], capture_output=True, text=True).stdout.split()
days = sorted(x[:-5] for x in ls if len(x) == 15 and x.endswith(".json"))
out = {}
if os.path.exists(f"cs_{sport}.json"): out = json.load(open(f"cs_{sport}.json"))
for d in days:
    if d in out: continue
    r = subprocess.run(["ssh", "syndicate-ro", f"cat {R}/{d}.json"], capture_output=True, text=True)
    try: j = json.loads(r.stdout)
    except ValueError: out[d] = None; continue
    games = {g["event_id"]: g for g in j.get("games", [])}
    rows = []
    for x in j.get("game_lines", []):
        if x.get("projected") is None or x["market"] not in ("spreads", "totals"): continue
        g = games.get(x["event_id"], {})
        rows.append(dict(ev=x["event_id"], market=x["market"], side=x["side"], side_name=x.get("side_name"), line=x["line"], proj=x["projected"], proj_side=x.get("projection_side"), commence=x.get("commence_time"), home=g.get("home_team"), away=g.get("away_team")))
    out[d] = dict(generated_at=j.get("generated_at"), rows=rows, n_games=len(games))
json.dump(out, open(f"cs_{sport}.json", "w"))
print(sport, len(days), "days", sum(1 for v in out.values() if v), "read")
