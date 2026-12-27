"""Check the NFL game-status file's listed statuses against who actually played (week of the games, finished ones only).

Read-only. For each finished game: the status each source listed BEFORE kickoff against whether the player took a snap (nflverse snap counts).
Pregame ESPN status: the last snapshot of ESPN's injury list taken before kickoff (collected by collect_espn_injury_snapshot.py, twice a day)
and, for game-day inactives, ESPN's inactive flag as it stands now (set when the inactives were announced ~90 minutes before kickoff, and kept).
nflverse report: the week's official report (filed by Friday; Thursday-night and Saturday statuses can change later, noted in the output).

    python scripts/nfl_status_proof.py --week 16 --snapshots DIR_with_espn_injuries_csv --out proof.csv
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

UA = "research-collector/1.0"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
NFLV = "https://github.com/nflverse/nflverse-data/releases/download"
TO_NV = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}


def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=90) as r:
        return r.read()


def nk(s):
    s = re.sub(r"[^a-z ]", "", str(s).lower().replace(".", "").replace("'", ""))
    return re.sub(r"\s+(jr|sr|ii|iii|iv|v)$", "", s).strip()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("--season", type=int, default=2026)
    ap.add_argument("--snapshots", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    sb = json.loads(get(f"{ESPN}/scoreboard?week={a.week}&seasontype=2"))
    games = []
    for e in sb["events"]:
        if e["status"]["type"]["name"] != "STATUS_FINAL":
            continue
        c = e["competitions"][0]
        tm = {t["homeAway"]: t["team"] for t in c["competitors"]}
        games.append((TO_NV.get(tm["home"]["abbreviation"], tm["home"]["abbreviation"]), TO_NV.get(tm["away"]["abbreviation"], tm["away"]["abbreviation"]),
                      datetime.fromisoformat(e["date"].replace("Z", "+00:00")), tm["home"]["displayName"], tm["away"]["displayName"]))
    snaps = list(csv.DictReader(io.StringIO(get(f"{NFLV}/snap_counts/snap_counts_{a.season}.csv").decode())))
    played = {(r["team"], nk(r["player"])) for r in snaps if int(r["week"]) == a.week and (float(r["offense_snaps"] or 0) + float(r["defense_snaps"] or 0) + float(r["st_snaps"] or 0)) > 0}
    teams_with_snaps = {r["team"] for r in snaps if int(r["week"]) == a.week}
    regulars = defaultdict(set)
    for r in snaps:
        if int(r["week"]) == a.week - 1 and (float(r["offense_pct"] or 0) >= 0.5 or float(r["defense_pct"] or 0) >= 0.5):
            regulars[r["team"]].add(nk(r["player"]))
    inj = list(csv.DictReader(io.StringIO(get(f"{NFLV}/injuries/injuries_{a.season}.csv").decode())))
    nv = {(r["team"], nk(r["full_name"])): r["report_status"] for r in inj if int(r["week"]) == a.week and r["report_status"]}
    feed = json.loads(get(f"{ESPN}/injuries"))
    ina = defaultdict(set)
    for t in feed["injuries"]:
        for x in t["injuries"]:
            if (((x.get("details") or {}).get("fantasyStatus") or {}).get("abbreviation") or "") == "INACTIVE":
                ina[t["displayName"]].add(nk(x["athlete"]["displayName"]))
    snapfiles = sorted(a.snapshots.glob("espn_injuries_*.csv"))
    rows = []
    for home, away, kick, hname, aname in games:
        for team, name in ((home, hname), (away, aname)):
            if team not in teams_with_snaps:
                continue
            kiso = kick.strftime("%Y-%m-%dT%H:%M:%SZ")
            pre = {}
            for f in snapfiles:
                for r in csv.DictReader(f.open(encoding="utf-8")):
                    if r["team_abbr"] and TO_NV.get(r["team_abbr"], r["team_abbr"]) == team and r["collected_at"] < kiso:
                        pre[nk(r["player"])] = (r["collected_at"], r["status"])
            latest = max((v[0] for v in pre.values()), default="")
            esp = {k: v[1] for k, v in pre.items() if v[0] == latest and v[1] in ("Out", "Doubtful", "Questionable", "Injured Reserve")}
            names = set(esp) | {k for (t, k) in nv if t == team} | ina[name]
            for k in sorted(names):
                n_s, e_s, i_f = nv.get((team, k)), esp.get(k), k in ina[name]
                rows.append(dict(team=team, week=a.week, player=k, nflverse=n_s or "", espn_pregame=e_s or "", espn_inactive_flag=int(i_f), played=int((team, k) in played), espn_snapshot=latest))
            listed = names
            for k in sorted(regulars[team] - {k for (t, k) in played if t == team} - listed):
                rows.append(dict(team=team, week=a.week, player=k, nflverse="", espn_pregame="", espn_inactive_flag=0, played=0, espn_snapshot=latest, note="regular last week, no snaps, not listed"))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    cols = ["team", "week", "player", "nflverse", "espn_pregame", "espn_inactive_flag", "played", "espn_snapshot", "note"]
    with a.out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(rows)
    # summary
    def rate(sel):
        sel = list(sel); n = len(sel)
        return f"{sum(r['played'] for r in sel)}/{n} played" if n else "none listed"
    print("teams checked:", sorted({r["team"] for r in rows}))
    for label, f in [("nflverse Out", lambda r: r["nflverse"] == "Out"), ("nflverse Doubtful", lambda r: r["nflverse"] == "Doubtful"), ("nflverse Questionable", lambda r: r["nflverse"] == "Questionable"),
                     ("ESPN pregame Out", lambda r: r["espn_pregame"] == "Out"), ("ESPN pregame Questionable", lambda r: r["espn_pregame"] == "Questionable"),
                     ("both Out (confirmed)", lambda r: r["nflverse"] == "Out" and r["espn_pregame"] == "Out"),
                     ("only one source Out", lambda r: (r["nflverse"] == "Out") != (r["espn_pregame"] == "Out")),
                     ("ESPN inactive flag", lambda r: r["espn_inactive_flag"] == 1)]:
        print(f"{label:28s} {rate(r for r in rows if f(r) and not r.get('note'))}")
    miss = [r for r in rows if r.get("note")]
    print(f"regulars (50%+ snaps last week) with no snaps and not listed anywhere: {len(miss)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
