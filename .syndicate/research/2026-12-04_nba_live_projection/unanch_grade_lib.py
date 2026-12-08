"""Shared helpers lifted from unanch_grade.py (read-only research)."""
import json, math, os, statistics as st, sys, time, urllib.request, collections
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import datetime, timezone
from syndicate.features.shared.odds_book_quotes import iter_book_quotes
from syndicate.features.shared.prop_projections import _norm_name

STAT = {"player_points": "PTS", "player_rebounds": "REB", "player_assists": "AST", "player_threes": "3PM",
        "player_steals": "STL", "player_blocks": "BLK", "player_points_rebounds_assists": "PRA"}
CACHE = "/home/amyn/tmp_kot/espn_box"; os.makedirs(CACHE, exist_ok=True)


def fetch(url, path):
    if os.path.exists(path):
        return json.load(open(path))
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client"}), timeout=30) as r:
                d = json.load(r)
            json.dump(d, open(path, "w")); return d
        except Exception:
            time.sleep(2 + 3 * i)
    return None


def boxes(date):
    """norm player name -> {stat: value} for every NBA game ESPN files under `date` and the next day (UTC tips)."""
    out = {}
    for d in (date, (datetime.fromisoformat(date).date().fromordinal(datetime.fromisoformat(date).date().toordinal() + 1)).isoformat()):
        sb = fetch(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d.replace('-', '')}",
                   f"{CACHE}/sb_{d}.json") or {}
        for ev in sb.get("events", []):
            if not ev.get("status", {}).get("type", {}).get("completed"):
                continue
            sm = fetch(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={ev['id']}",
                       f"{CACHE}/sum_{ev['id']}.json") or {}
            for team in (sm.get("boxscore") or {}).get("players", []):
                for block in team.get("statistics", []):
                    labels = block.get("labels") or block.get("names") or []
                    for a in block.get("athletes", []):
                        vals = a.get("stats") or []
                        if not vals or a.get("didNotPlay"):
                            continue
                        row = dict(zip(labels, vals))
                        try:
                            pts, reb, ast = float(row["PTS"]), float(row["REB"]), float(row["AST"])
                            tpm = float(str(row.get("3PT", "0-0")).split("-")[0])
                            rec = {"PTS": pts, "REB": reb, "AST": ast, "3PM": tpm, "STL": float(row.get("STL", 0)),
                                   "BLK": float(row.get("BLK", 0)), "PRA": pts + reb + ast}
                        except (KeyError, ValueError):
                            continue
                        out[_norm_name(a["athlete"]["displayName"])] = rec
    return out


def book_rows(date):
    last = {}
    for q in iter_book_quotes("nba", date):
        if q.get("kind") != "prop" or q.get("market") not in STAT or str(q.get("segment") or "full") != "full":
            continue
        ts, ct = str(q.get("snapshot_ts") or q.get("captured_at") or ""), str(q.get("commence_time") or "")
        if not ts or not ct or ts.replace("Z", "+00:00") >= ct.replace("Z", "+00:00"):
            continue  # pregame only
        k = (q["event_id"], q["market"], q["player_name"], float(q["line"]), q["bookmaker"], q["selection"])
        if k not in last or ts > last[k][0]:
            last[k] = (ts, q)
    groups = collections.defaultdict(lambda: {"books": set(), "over": [], "under": [], "q": None})
    for (ev, m, pl, line, bk, sel), (ts, q) in last.items():
        g = groups[(ev, m, pl, line)]
        g["books"].add(bk); g["q"] = q
        if sel in ("over", "under"):
            g[sel].append(float(q["price"]))
    rows = []
    for (ev, m, pl, line), g in groups.items():
        q = g["q"]
        # median of IMPLIED probability, back to American: a median of American prices is wrong across the -100/+100
        # gap ([-110, +105] -> -2.5 -> p 0.024), which planted ~1% impossible consensus prices in the first pass.
        cons = {s: _p_to_amer(st.median(amer(p) for p in g[s])) for s in ("over", "under") if g[s]}
        rows.append({"kind": "prop", "sport": "nba", "event_id": ev, "market": m, "segment": "full", "line": line,
                     "player_name": pl, "home_team": q["home_team"], "away_team": q["away_team"],
                     "commence_time": q["commence_time"], "sides": ["over", "under"],
                     "books_quoting": len(g["books"]), "consensus": cons})
    return rows




def _p_to_amer(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -100 * p / (1 - p) if p >= 0.5 else 100 * (1 - p) / p


def amer(a):
    a = float(a)
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)
