import sys
sys.path.insert(0, "/home/amyn/tmp_kot")
from datetime import date, timedelta
import unanch_grade_lib as U
from syndicate.features.shared.prop_projections import _norm_name
CACHE = "/home/amyn/tmp_kot/espn_box"


def box_minutes(ds):
    out = {}
    for dd in (ds, (date.fromisoformat(ds) + timedelta(days=1)).isoformat()):
        sb = U.fetch(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={dd.replace('-', '')}", f"{CACHE}/sb_{dd}.json") or {}
        for ev in sb.get("events", []):
            sm = U.fetch(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={ev['id']}", f"{CACHE}/sum_{ev['id']}.json") or {}
            for team in (sm.get("boxscore") or {}).get("players", []):
                for block in team.get("statistics", []):
                    labels = block.get("labels") or []
                    for a in block.get("athletes", []):
                        vals = a.get("stats") or []
                        try:
                            m = float(str(dict(zip(labels, vals)).get("MIN", "0")).split(":")[0] or 0)
                        except ValueError:
                            m = 0.0
                        out[_norm_name(a["athlete"]["displayName"])] = 0.0 if (a.get("didNotPlay") or not vals) else m
    return out
