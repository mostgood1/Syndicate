"""READ-ONLY: is the NBA sim's role-player under-projection a minutes problem? (basketball owner 2026-12-08)
Per team-game 11-21..12-07: players in the sim vs players who logged minutes; sim minutes (means) vs box MIN for
players who played, split by sim-minute band; minutes the sim gives to players who did NOT play."""
import os, sys, collections, statistics as st, json
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta
import unanch_grade_lib as U
from syndicate.features.shared.nba_projections import load_nba_prop_projections, nba_processed_file
from syndicate.features.shared.prop_projections import _norm_name

CACHE = "/home/amyn/tmp_kot/espn_box"
shown = False
pairs = []; dnp_min = []; team_rows = []
d = date(2026, 11, 21)
while d <= date(2026, 12, 7):
    ds = d.isoformat(); d += timedelta(days=1)
    f = nba_processed_file(f"cards_sim_detail_{ds}.json")
    if not f or not os.path.exists(f):
        continue
    # box minutes
    bmin = {}
    for dd in (ds, (date.fromisoformat(ds) + timedelta(days=1)).isoformat()):
        sb = U.fetch(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={dd.replace('-', '')}", f"{CACHE}/sb_{dd}.json") or {}
        for ev in sb.get("events", []):
            sm = U.fetch(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={ev['id']}", f"{CACHE}/sum_{ev['id']}.json") or {}
            for team in (sm.get("boxscore") or {}).get("players", []):
                for block in team.get("statistics", []):
                    labels = block.get("labels") or []
                    for a in block.get("athletes", []):
                        vals = a.get("stats") or []
                        row = dict(zip(labels, vals))
                        try:
                            m = float(str(row.get("MIN", "0")).split(":")[0] or 0)
                        except ValueError:
                            m = 0.0
                        bmin[_norm_name(a["athlete"]["displayName"])] = 0.0 if (a.get("didNotPlay") or not vals) else m
    per_team = collections.defaultdict(list)
    raw = json.load(open(f))
    for g in raw.get("games", []):
        sim = g.get("sim") or {}
        for side in ("home", "away"):
            team = g.get(f"{side}_tri")
            for p in (sim.get("players") or {}).get(side, []) or []:
                n = _norm_name(p.get("player_name") or "")
                if p.get("min_mean") is None or n not in bmin:
                    continue
                per_team[(ds, team)].append((float(p["min_mean"]), bmin[n], float(p.get("pts_mean") or 0)))
    for k, v in per_team.items():
        team_rows.append((sum(x[0] for x in v), sum(x[1] for x in v), len(v), sum(1 for x in v if x[1] > 0)))
        for s, b, _p in v:
            if b > 0:
                pairs.append((s, b))
            else:
                dnp_min.append(s)
print("team-games", len(team_rows), "sim min sum %.1f box min sum %.1f | players simmed %.1f played %.1f" % (
    st.mean(r[0] for r in team_rows), st.mean(r[1] for r in team_rows), st.mean(r[2] for r in team_rows), st.mean(r[3] for r in team_rows)))
print("players who played: n %d sim min %.2f box min %.2f" % (len(pairs), st.mean(s for s, _ in pairs), st.mean(b for _, b in pairs)))
for lo, hi in ((0, 10), (10, 20), (20, 28), (28, 34), (34, 48)):
    b = [(s, a) for s, a in pairs if lo <= s < hi]
    if b:
        print(f"  sim min {lo}-{hi}: n {len(b):5d} sim {st.mean(s for s, _ in b):5.1f} box {st.mean(a for _, a in b):5.1f}")
print("sim minutes given to players who did NOT play: n %d, mean %.2f, total per team-game %.1f" % (
    len(dnp_min), st.mean(dnp_min) if dnp_min else 0, sum(dnp_min) / max(1, len(team_rows))))
