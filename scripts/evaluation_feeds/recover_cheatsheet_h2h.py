"""Cheat-sheet moneyline probabilities stamped with the sheet's generated_at: game_lines[] h2h rows, check.p_model (the served model probability for that side).
usage: fetch_cs_h2h.py SPORT -> cs_<sport>_h2h.json"""
import subprocess, json, sys, os
sport = sys.argv[1]; R = f"/home/mostgood/syndicate-prod/data/cheatsheets/{sport}"
ls = subprocess.run(["ssh", "syndicate-ro", f"ls {R}"], capture_output=True, text=True).stdout.split()
days = sorted(x[:-5] for x in ls if len(x) == 15 and x.endswith(".json"))
out = json.load(open(f"cs_{sport}_h2h.json")) if os.path.exists(f"cs_{sport}_h2h.json") else {}
for d in days:
    if d in out: continue
    r = subprocess.run(["ssh", "syndicate-ro", f"cat {R}/{d}.json"], capture_output=True, text=True)
    try: j = json.loads(r.stdout)
    except ValueError: out[d] = None; continue
    games = {g["event_id"]: g for g in j.get("games", [])}; rows = []
    for x in j.get("game_lines", []):
        if x.get("market") != "h2h" or not (x.get("check") or {}).get("p_model"): continue
        g = games.get(x["event_id"], {})
        rows.append(dict(ev=x["event_id"], side=x["side"], side_name=x.get("side_name"), p_model=x["check"]["p_model"], p_market=x["check"].get("p_market"), basis=x.get("projection_basis"), commence=x.get("commence_time"), home=g.get("home_team"), away=g.get("away_team")))
    out[d] = dict(generated_at=j.get("generated_at"), rows=rows)
json.dump(out, open(f"cs_{sport}_h2h.json", "w")); print(sport, len(days), "days", sum(1 for v in out.values() if v))
