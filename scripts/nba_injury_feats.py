"""Pregame injury inputs for the NBA model, joined by PLAYER and DATE (team codes differ between sources).
2025-26: the pack's reports (`nba_injury_reports_2025_26.csv.gz`, last report published >= 30 min before tip). 2026-27: the fleet's daily snapshot (`raw/injuries.csv`), whose
`date` semantics are checked by `leak_check` (does a player listed OUT on date D play on D?). Features per team-game: how many of the team's regulars (>= 22 min over the last
10 team games, in >= 4 of them) are listed OUT, their summed minutes, and any-listed count (questionable/doubtful/probable included)."""
import glob, gzip
import numpy as np, pandas as pd
import nba_leg_model as m

OUTS = {"OUT"}
FLAG = {"OUT", "DOUBTFUL", "QUESTIONABLE", "PROBABLE", "DAY-TO-DAY"}


def load_status(rep_path, snap_path, snap_offset_days=0):
    a = pd.read_csv(rep_path, usecols=["date", "player", "status"]); a["status"] = a.status.str.upper()
    b = pd.read_csv(snap_path, usecols=["date", "player", "status"]); b["status"] = b.status.str.upper()
    b["date"] = (pd.to_datetime(b.date) + pd.Timedelta(days=snap_offset_days)).dt.strftime("%Y-%m-%d")
    s = pd.concat([a, b]); s["key"] = s.player.map(m.nk)
    return s[s.status.isin(FLAG)].drop_duplicates(["date", "key"], keep="last")[["date", "key", "status"]]


def team_features(box, status):
    box = box.sort_values(["date", "game_id"]); st = {(r.date, r.key): r.status for r in status.itertuples()}
    hist = {}; rows = []
    for (date, team), g in box.groupby(["date", "team"], sort=True):
        h = hist.setdefault(team, [])[-10:]
        cnt, mins = {}, {}
        for d, mm in h:
            for k, v in mm.items():
                cnt[k] = cnt.get(k, 0) + 1; mins[k] = mins.get(k, 0) + v
        core = {k for k in cnt if cnt[k] >= 4 and mins[k] / cnt[k] >= 22}
        out = [k for k in core if st.get((date, k)) in OUTS]
        anyl = [k for k in core if (date, k) in st]
        rows.append({"date": date, "team": team, "inj_core_out_n": len(out), "inj_core_out_min": sum(mins[k] / cnt[k] for k in out), "inj_core_listed_n": len(anyl),
                     "inj_team_out_n": sum(1 for (d, k), s in st.items() if d == date and s in OUTS and k in {x for x in cnt})})
        hist[team].append((date, dict(zip(g.key, g["min"]))))
    return pd.DataFrame(rows)


def leak_check(box, status, offsets=(-1, 0, 1)):
    """Share of players listed OUT at (snapshot date + offset) who then logged minutes that day (should be ~0 for a pregame-valid join)."""
    played = {(r.date, r.key) for r in box.itertuples()}
    out = status[status.status == "OUT"]
    res = {}
    for o in offsets:
        d = (pd.to_datetime(out.date) + pd.Timedelta(days=o)).dt.strftime("%Y-%m-%d")
        both = [(a, k) for a, k in zip(d, out.key)]
        in_box_days = set(box.date)
        use = [(a, k) for a, k in both if a in in_box_days]
        res[o] = (len(use), float(np.mean([(a, k) in played for a, k in use])) if use else None)
    return res
