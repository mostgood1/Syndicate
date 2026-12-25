"""Pull past NBA box scores from ESPN's public JSON (free, no account) for model training. Resumable: one CSV per date, skips dates already saved.
Polite: one request at a time, 0.6 s apart, identifies as a generic client. Usage: python pull_espn_nba_boxscores.py OUT_DIR START END (YYYY-MM-DD)"""
import csv, json, os, sys, time, urllib.request
from datetime import date, timedelta

B = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
H = {"User-Agent": "research-client/1.0"}
COLS = ["date", "game_id", "team", "opp", "home", "player_id", "player_name", "starter", "min", "pts", "reb", "ast", "threes", "stl", "blk", "tov", "fgm", "fga", "pf", "pm", "team_pts", "opp_pts", "dnp", "fta", "ftm", "oreb", "dreb", "officials", "attendance"]


def get(u, tries=4):
    for i in range(tries):
        try:
            time.sleep(0.6)
            return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=30))
        except Exception:
            time.sleep(3 * (i + 1))
    return None


def num(x):
    try:
        return float(str(x).split("-")[0])
    except Exception:
        return 0.0


def one_day(d, out):
    sb = get(B + f"scoreboard?dates={d.strftime('%Y%m%d')}&limit=50")
    rows = []
    for e in (sb or {}).get("events", []):
        if e["status"]["type"]["name"] != "STATUS_FINAL":
            continue
        s = get(B + f"summary?event={e['id']}")
        if not s:
            continue
        comp = {c["homeAway"]: c for c in e["competitions"][0]["competitors"]}
        pts = {c["team"]["abbreviation"]: float(c.get("score") or 0) for c in comp.values()}
        gi = s.get("gameInfo") or {}
        offs = "|".join(o.get("displayName", "") for o in gi.get("officials") or [])
        for t in s["boxscore"]["players"]:
            ab = t["team"]["abbreviation"]; opp = [k for k in pts if k != ab]
            home = int(comp["home"]["team"]["abbreviation"] == ab)
            for st in t["statistics"]:
                keys = st["keys"]
                for a in st["athletes"]:
                    v = dict(zip(keys, a.get("stats") or []))
                    dnp = int(not a.get("stats"))
                    rows.append([d.isoformat(), e["id"], ab, opp[0] if opp else "", home, a["athlete"]["id"], a["athlete"]["displayName"], int(bool(a.get("starter"))),
                                 num(v.get("minutes")), num(v.get("points")), num(v.get("rebounds")), num(v.get("assists")),
                                 num(v.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted")), num(v.get("steals")), num(v.get("blocks")),
                                 num(v.get("turnovers")), num(v.get("fieldGoalsMade-fieldGoalsAttempted")),
                                 float(str(v.get("fieldGoalsMade-fieldGoalsAttempted", "0-0")).split("-")[-1] or 0), num(v.get("fouls")), num(v.get("plusMinus")),
                                 pts.get(ab, 0), pts.get(opp[0], 0) if opp else 0, dnp,
                                 float(str(v.get("freeThrowsMade-freeThrowsAttempted", "0-0")).split("-")[-1] or 0), num(v.get("freeThrowsMade-freeThrowsAttempted")),
                                 num(v.get("offensiveRebounds")), num(v.get("defensiveRebounds")), offs, gi.get("attendance", "")])
    with open(out + ".tmp", "w", newline="") as f:
        w = csv.writer(f); w.writerow(COLS); w.writerows(rows)
    os.replace(out + ".tmp", out)


if __name__ == "__main__":
    od, a, b = sys.argv[1], date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3])
    os.makedirs(od, exist_ok=True); d = a
    while d <= b:
        p = os.path.join(od, f"box_{d}.csv")
        if not os.path.exists(p):
            one_day(d, p); print("saved", d, flush=True)
        d += timedelta(days=1)
    print("DONE", flush=True)
