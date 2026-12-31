#!/usr/bin/env python3
"""Stage 2 of the known-before-the-game fact table (NBA first): one row per player prop per game, built at a DECISION TIME.

Decision time = 3 hours before the start (Amyn bets hours before tip, not at the close). Every reason is read as of then:
games finished before the slate date, the schedule, the injury log as of the decision time, and the spread at that time.
Prices are shown at four readings (first seen, 3 h, 30 min, close) with the age of each quote. The result is attached last.

Inputs: stage-1 snapshots (``fact_snapshots.py``), the NBA player log, the share-of-work and rest/travel tables the other
builders write, and the fleet's timestamped injury log (``news/nba/injuries``, copied read-only).

Outputs in ``--out-dir`` (slates on or after ``--holdout-from`` go to ``*_holdout.csv.gz``; nothing in them is summarised here):
  facts_props_nba[_holdout].csv.gz   one row per (game, market, player) at the 3 h consensus line
  facts_lines_nba[_holdout].csv.gz   one row per game: spread, total, moneyline readings plus team-level reasons and the result
  quotes_long_nba[_holdout].csv.gz   every book's own main line and prices at each reading, one row per (prop, book, reading)
  SCHEMA_nba.md                      each column, its unit and which side of the decision time it comes from

Not a betting change; nothing in the app reads these files.

    ~/venv/bin/python scripts/build_fact_table.py --sport nba --snaps-dir ~/facts_work/snaps_nba --nba-log player_logs.csv \\
        --injuries-dir ~/bq/inj/nba --share-table share_of_work_nba.csv.gz --rest-table rest_travel_nba.csv.gz --out-dir OUT
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import glob
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_blowout_risk as bl  # noqa: E402
import build_share_of_work as sow  # noqa: E402
import build_with_without as bww  # noqa: E402
import export_tonight as ex  # noqa: E402

FMT = "%Y-%m-%dT%H:%M:%S"
SNAPS = ["first", "t3h", "t30m", "close"]
BOOKS_WIDE = ["fanatics", "draftkings"]
MARKET_STATS = {
    "player_points": ["PTS"], "player_rebounds": ["REB"], "player_assists": ["AST"], "player_threes": ["FG3M"],
    "player_points_rebounds": ["PTS", "REB"], "player_points_assists": ["PTS", "AST"], "player_rebounds_assists": ["REB", "AST"],
    "player_points_rebounds_assists": ["PTS", "REB", "AST"], "player_steals": ["STL"], "player_blocks": ["BLK"],
}
STATS = ["PTS", "REB", "AST", "FG3M", "STL", "BLK"]
NHL_MARKETS = {"player_points": ["POINTS"], "player_goals": ["GOALS"], "player_assists": ["ASSISTS"], "player_shots_on_goal": ["SHOTS"],
               "player_total_saves": ["SAVES"], "player_blocked_shots": ["BLOCKS"], "player_power_play_points": ["POINTS"]}
CFG = {
    "nba": dict(stats=STATS, markets=MARKET_STATS, share=["min_share", "usage", "fga_share", "pts_share"], share_season=["usage", "fga_share", "pts_share"],
                score="PTS", thr=15.0, usage="usage", ww=("minutes", "usage", "pts", "reb", "ast"), season="2026-27", key=bl.nk, bucket="spread"),
    "nhl": dict(stats=["GOALS", "ASSISTS", "POINTS", "SHOTS", "SAVES", "BLOCKS"], markets=NHL_MARKETS,
                share=["toi_share", "shot_share", "pp_toi_min", "pp_share", "sh_toi_min"], share_season=["toi_share", "shot_share", "pp_toi_min", "pp_share", "sh_toi_min"],
                score="GOALS", thr=3.0, usage="toi_share", ww=("minutes", "shots"), season="2026", key=ex.pkey, bucket="prob"),
}
NFL_NAMES = {"Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF", "Carolina Panthers": "CAR", "Chicago Bears": "CHI",
             "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL", "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
             "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX", "Kansas City Chiefs": "KC", "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC",
             "Los Angeles Rams": "LA", "Miami Dolphins": "MIA", "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
             "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "San Francisco 49ers": "SF", "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB",
             "Tennessee Titans": "TEN", "Washington Commanders": "WAS"}
NFL_MARKETS = {"Receiving Yards": ["REC_YDS"], "Receptions": ["REC"], "Rushing Yards": ["RUSH_YDS"], "Passing Yards": ["PASS_YDS"], "Passing TDs": ["PASS_TD"],
               "Rushing Attempts": ["RUSH_ATT"], "Passing Attempts": ["PASS_ATT"], "Interceptions": ["INT"]}
CFG["nfl"] = dict(stats=["PASS_YDS", "PASS_TD", "INT", "PASS_ATT", "REC", "REC_YDS", "RUSH_YDS", "RUSH_ATT", "TARGETS"], markets=NFL_MARKETS,
                  share=["snap_pct", "carry_share", "target_share_calc", "air_yard_share_calc"], share_season=["snap_pct", "carry_share", "target_share_calc", "air_yard_share_calc"],
                  score="PTS", thr=17.0, usage="snap_pct", ww=(), season="2026", key=bl.nk, bucket="spread", minutes_name="snap_pct")
for _k, _t in (("nba", ex.TEAMS["nba"]), ("nhl", ex.TEAMS["nhl"]), ("nfl", {bl.nk(k): v for k, v in NFL_NAMES.items()})):
    CFG[_k]["teams"] = _t
CFG["nba"]["out_status"] = {"Out"}
CFG["nhl"]["out_status"] = {"Out"}
CFG["nfl"]["out_status"] = {"Out", "Injured Reserve"}
for _k in ("nba", "nhl"):
    CFG[_k]["minutes_name"] = "minutes"
EXTRA: dict = {}
REST_COLS = ["rest_days", "back_to_back", "games_in_4", "games_in_6", "travel_km", "tz_shift_h", "away_streak", "home_stand", "opp_rest_days", "rest_adv"]
CFG["nfl"]["rest_extra"] = ["short_week", "after_bye", "roof", "temp_f", "wind_mph", "weather_source"]
C: dict = {}
SPORT = "nba"


def configure(sport: str):
    global SPORT
    SPORT = sport
    C.clear()
    C.update(CFG[sport])


def devig(a: float, b: float) -> float:
    pa = 100 / (a + 100) if a > 0 else -a / (-a + 100)
    pb = 100 / (b + 100) if b > 0 else -b / (-b + 100)
    return pa / (pa + pb)


# ---------------------------------------------------------------- quotes
def read_snaps(snaps_dir: Path, since: str | None) -> dict:
    out = {}
    for p in sorted(glob.glob(str(snaps_dir / "20*.csv.gz"))):
        day = Path(p).name[:10]
        if since and day < since:
            continue
        d = pd.read_csv(p, low_memory=False, keep_default_na=False, na_values=[""])
        d["player"] = d["player"].fillna("")
        if SPORT == "nhl":  # the log has used two spellings for the same markets
            d["market"] = d["market"].replace({"GOALS": "player_goals", "SOG": "player_shots_on_goal", "ASSISTS": "player_assists", "POINTS": "player_points", "SAVES": "player_total_saves"})
        d["line"] = pd.to_numeric(d["line"], errors="coerce")
        for c in d.columns:
            if c.endswith("_price"):
                d[c] = pd.to_numeric(d[c], errors="coerce")
        out[day] = d
    return out


def pair_frame(df: pd.DataFrame, snap: str) -> pd.DataFrame:
    """One row per (event, kind, market, player, book, pair_line) with both sides' price and age at this reading."""
    x = df[df[f"{snap}_price"].notna()].copy()
    com = pd.to_datetime(x["commence"])
    cut = {"first": None, "t3h": com - pd.Timedelta(hours=3), "t30m": com - pd.Timedelta(minutes=30), "close": com}[snap]
    ts = pd.to_datetime(x[f"{snap}_ts"])
    bu = pd.to_datetime(x[f"{snap}_bu"], errors="coerce")
    if cut is None:
        x["age_min"], x["book_age_min"] = np.nan, np.nan
    else:
        x["age_min"] = (cut - ts).dt.total_seconds() / 60
        x["book_age_min"] = (cut - bu).dt.total_seconds() / 60
    sel = x["selection"].str.lower()
    x["side"] = np.where(sel.isin(["over", "home"]), "A", np.where(sel.isin(["under", "away"]), "B", ""))
    x = x[x["side"] != ""].copy()
    neg = (x["kind"] == "game") & (x["market"] == "spreads") & (x["side"] == "B")
    x["pair_line"] = np.where(neg, -x["line"], x["line"])
    x.loc[x["market"] == "h2h", "pair_line"] = 0.0
    key = ["event_id", "kind", "market", "player", "book", "pair_line"]
    a = x[x["side"] == "A"].drop_duplicates(key, keep="last").set_index(key)[[f"{snap}_price", "age_min", "book_age_min"]]
    b = x[x["side"] == "B"].drop_duplicates(key, keep="last").set_index(key)[[f"{snap}_price", "age_min", "book_age_min"]]
    m = a.join(b, how="inner", lsuffix="_a", rsuffix="_b").reset_index()
    m = m.rename(columns={f"{snap}_price_a": "price_a", f"{snap}_price_b": "price_b"})
    m["p_a"] = [devig(u, v) for u, v in zip(m["price_a"], m["price_b"])]
    m["age_min"] = m[["age_min_a", "age_min_b"]].max(axis=1)
    m["book_age_min"] = m[["book_age_min_a", "book_age_min_b"]].max(axis=1)
    m["snap"] = snap
    return m[["event_id", "kind", "market", "player", "book", "pair_line", "price_a", "price_b", "p_a", "age_min", "book_age_min", "snap"]]


def book_main(m: pd.DataFrame) -> pd.DataFrame:
    """each book's own main line: the pair whose no-vig chance is closest to even."""
    m = m.assign(gap=(m["p_a"] - 0.5).abs())
    idx = m.groupby(["event_id", "kind", "market", "player", "book"])["gap"].idxmin()
    return m.loc[idx].drop(columns="gap")


def consensus(bm: pd.DataFrame) -> pd.DataFrame:
    """per (event, market, player): the quoted line nearest the median of the books' main lines (ties: the line more books chose, then the lower one)."""
    k = ["event_id", "kind", "market", "player"]
    med = bm.groupby(k)["pair_line"].median().rename("med").reset_index()
    cnt = bm.groupby(k + ["pair_line"]).size().rename("n_choose").reset_index().merge(med, on=k)
    cnt["d"] = (cnt["pair_line"] - cnt["med"]).abs().round(6)
    cnt = cnt.sort_values(k + ["d", "n_choose", "pair_line"], ascending=[True] * 4 + [True, False, True])
    pick = cnt.drop_duplicates(k)[k + ["pair_line"]].rename(columns={"pair_line": "cons_line"})
    n_all = bm.groupby(k)["book"].nunique().rename("n_books").reset_index()
    return pick.merge(n_all, on=k)


# ---------------------------------------------------------------- history
def load_log(sport: str, log: Path) -> pd.DataFrame:
    """player-game rows in one shape: PLAYER_ID, PLAYER_NAME, TEAM_ABBREVIATION, GAME_ID, GAME_DATE, SEASON, MIN + the sport's stats."""
    d = pd.read_csv(log, low_memory=False)
    if sport == "nfl":
        sch = pd.read_csv(EXTRA["schedule"], low_memory=False)
        sch = sch[sch["game_type"] == "REG"]
        gd = dict(zip(sch["game_id"], sch["gameday"].astype(str)))
        EXTRA["points"] = {}
        for r in sch[sch["home_score"].notna()].itertuples():
            EXTRA["points"][(r.game_id, r.home_team)], EXTRA["points"][(r.game_id, r.away_team)] = r.home_score, r.away_score
        d = d[d["season_type"] == "REG"].copy()
        d["PLAYER_ID"], d["PLAYER_NAME"], d["TEAM_ABBREVIATION"] = d["player_id"].astype(str), d["player_display_name"], d["team"]
        d["GAME_ID"], d["GAME_DATE"], d["SEASON"] = d["game_id"].astype(str), d["game_id"].map(gd), d["season"].astype(str)
        for src, dst in (("passing_yards", "PASS_YDS"), ("passing_tds", "PASS_TD"), ("passing_interceptions", "INT"), ("attempts", "PASS_ATT"), ("receptions", "REC"),
                         ("receiving_yards", "REC_YDS"), ("rushing_yards", "RUSH_YDS"), ("carries", "RUSH_ATT"), ("targets", "TARGETS")):
            d[dst] = pd.to_numeric(d[src], errors="coerce").fillna(0)
        d["MIN"] = 0.0  # replaced by the snap share once the share table is merged
        return d[d["GAME_DATE"].notna()]
    if sport == "nba":
        d["GAME_DATE"] = d["GAME_DATE"].astype(str).str[:10]
        return d
    d = d[d["role"].isin(["skater", "goalie"])].copy()
    d["PLAYER_ID"], d["GAME_ID"] = d["player_id"].astype(str), d["gamePk"].astype(str)
    # the log's date is the UTC start time; a 7 pm Pacific game starts after midnight UTC, so use the same slate day as the quotes (start - 12 h)
    d["GAME_DATE"] = (pd.to_datetime(d["date"], utc=True, errors="coerce") - pd.Timedelta(hours=12)).dt.strftime("%Y-%m-%d")
    d["SEASON"] = d["GAME_ID"].str[:4]
    d["PLAYER_NAME"] = d["player"].map(lambda v: sow._name(v))
    d["TEAM_ABBREVIATION"] = d["team"].map(lambda t: ex.TEAMS["nhl"].get(bl.nk(t), ""))
    d["MIN"] = d["timeOnIce"].map(sow._toi)
    for src, dst in (("goals", "GOALS"), ("assists", "ASSISTS"), ("shots", "SHOTS"), ("saves", "SAVES"), ("blocked", "BLOCKS")):
        d[dst] = pd.to_numeric(d[src], errors="coerce").fillna(0)
    d["POINTS"] = d["GOALS"] + d["ASSISTS"]
    d["MIN"] = pd.to_numeric(d["MIN"], errors="coerce").fillna(0)
    return d[d["TEAM_ABBREVIATION"] != ""]


class History:
    def __init__(self, log: Path, share_path: Path):
        d = load_log(SPORT, log)
        STATS_ = C["stats"]
        d["GAME_ID"] = d["GAME_ID"].astype(str)
        d["PLAYER_ID"] = d["PLAYER_ID"].astype(str)
        for c in STATS_ + ["MIN"]:
            d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0)
        d = d.sort_values(["PLAYER_ID", "GAME_DATE", "GAME_ID"])
        sh = pd.read_csv(share_path, low_memory=False)
        sh = sh[["game_id", "player_key"] + C["share"]]
        sh["game_id"], sh["player_key"] = sh["game_id"].astype(str), sh["player_key"].astype(str)
        d = d.merge(sh, left_on=["GAME_ID", "PLAYER_ID"], right_on=["game_id", "player_key"], how="left")
        if SPORT == "nfl":
            d["MIN"] = d["snap_pct"].fillna(0)
            d["PLAYED"] = ((d["MIN"] > 0) | (d[["PASS_ATT", "RUSH_ATT", "TARGETS"]].sum(axis=1) > 0)).astype(float)
        else:
            d["PLAYED"] = (d["MIN"] > 0).astype(float)
        self.log = d
        self.p = {}
        for pid, g in d.groupby("PLAYER_ID", sort=False):
            self.p[pid] = {"dates": g["GAME_DATE"].tolist(), "team": g["TEAM_ABBREVIATION"].tolist(), "season": g["SEASON"].tolist(),
                           "game_id": g["GAME_ID"].tolist(), "name": g["PLAYER_NAME"].iloc[-1],
                           "a": {c: g[c].to_numpy(float) for c in C["stats"] + ["MIN", "PLAYED"] + C["share"]}}
        self.names: dict = defaultdict(list)
        for pid, v in self.p.items():
            self.names[C["key"](v["name"])].append(pid)
        # team-game totals (what a team scored/allowed per stat) for the opponent column and the margin
        STATS = C["stats"]
        SC = C["score"]
        tg = d.groupby(["GAME_ID", "GAME_DATE", "TEAM_ABBREVIATION"])[STATS].sum().reset_index()
        if SC not in tg:  # NFL: the team's points come from the schedule, not the player rows
            tg[SC] = [EXTRA["points"].get((g_, t_), np.nan) for g_, t_ in zip(tg["GAME_ID"], tg["TEAM_ABBREVIATION"])]
        STATS = STATS + ([SC] if SC not in STATS else [])
        opp = tg.rename(columns={"TEAM_ABBREVIATION": "OPP", **{s: f"{s}_allowed" for s in STATS}}).drop(columns="GAME_DATE")
        tg = tg.merge(opp, on="GAME_ID")
        tg = tg[tg["TEAM_ABBREVIATION"] != tg["OPP"]]
        tg["margin"] = tg[C["score"]] - tg[f"{C['score']}_allowed"]
        self.tg = tg.sort_values(["TEAM_ABBREVIATION", "GAME_DATE"])
        self.team = {t: {"dates": g["GAME_DATE"].tolist(), "season": None, "a": {c: g[c].to_numpy(float) for c in [f"{s}_allowed" for s in STATS] + STATS + ["margin"]}}
                     for t, g in self.tg.groupby("TEAM_ABBREVIATION")}
        self.game_by_slate = {(r.GAME_DATE, r.TEAM_ABBREVIATION): r for r in self.tg.itertuples()}
        lastp = {}
        for pid, v in self.p.items():
            lastp[pid] = (v["dates"][-1], v["team"][-1])
        self.last = lastp

    def resolve(self, name: str, teams: tuple, date: str):
        """player id by normalised name; prefer a player whose team at that date is one of the two playing."""
        c = self.names.get(C["key"](name), [])
        best = None
        for pid in c:
            v = self.p[pid]
            i = bisect.bisect_left(v["dates"], date)
            team = v["team"][i - 1] if i else v["team"][0]
            if team in teams:
                return pid, team
            best = best or (pid, team)
        return (best if len(c) == 1 else (None, None)) if best else (None, None)

    def feats(self, pid: str, date: str, stat: list, line: float, season: str):
        v = self.p[pid]
        i = bisect.bisect_left(v["dates"], date)
        out = {"games_prior_total": i}
        a = v["a"]
        ses = [k for k in range(i) if v["season"][k] == season]
        n_s = len(ses)
        out["games_prior_season"] = n_s
        out["days_since_last_game"] = (dt.date.fromisoformat(date) - dt.date.fromisoformat(v["dates"][i - 1])).days if i else np.nan
        s_all = sum(a[c][:i] for c in stat) if i else np.array([])
        for w, lab in ((5, "l5"), (10, "l10")):
            lo = max(0, i - w)
            out[f"stat_{lab}"] = float(s_all[lo:i].mean()) if i - lo else np.nan
            out[f"hit_over_{lab}_at_line"] = float((s_all[lo:i] > line).mean()) if i - lo else np.nan
            for c, nm in [("MIN", C["minutes_name"])] + [(x_, x_) for x_ in C["share"] if x_ != C["minutes_name"]]:
                x = a[c][lo:i]
                out[f"{nm}_{lab}"] = float(np.nanmean(x)) if len(x) and not np.all(np.isnan(x)) else np.nan
        out["stat_std_l10"] = float(s_all[max(0, i - 10):i].std()) if i > 1 else np.nan
        if n_s:
            ss = s_all[ses]
            out["stat_season"] = float(ss.mean())
            out["hit_over_season_at_line"] = float((ss > line).mean())
            for c, nm in [("MIN", C["minutes_name"])] + [(x_, x_) for x_ in C["share_season"] if x_ != C["minutes_name"]]:
                x = a[c][ses]
                out[f"{nm}_season"] = float(np.nanmean(x)) if not np.all(np.isnan(x)) else np.nan
        return out

    def team_allowed(self, team: str, date: str, stat: list):
        t = self.team.get(team)
        if not t:
            return {}
        i = bisect.bisect_left(t["dates"], date)
        if not i:
            return {}
        v = sum(t["a"][f"{s}_allowed"] for s in stat)[:i]
        return {"opp_allowed_stat_l10": float(v[-10:].mean()), "opp_allowed_stat_season": float(v.mean())}


# ---------------------------------------------------------------- injuries as of a time
class Injuries:
    def __init__(self, folder: Path, sport: str = "nba"):
        keyf = C["key"]
        ev = []
        for p in sorted(glob.glob(str(folder / "20*.jsonl"))):
            for line in open(p, encoding="utf-8"):
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                ev.append(r)
        ev.sort(key=lambda r: r.get("captured_at", ""))
        self.first = ev[0]["captured_at"][:19] if ev else None
        tm = C["teams"]
        self.by: dict = defaultdict(list)  # (nk name, team abbr) -> [(ts, status)]
        for r in ev:
            ab = tm.get(bl.nk(r.get("team", "")), "")
            st = (r.get("status") or "") if r.get("event") != "cleared" else ""
            st = "" if st == "Active" else st
            self.by[(keyf(r["athlete"]), ab)].append((r["captured_at"][:19], st, r.get("comment", "") or ""))
        self.team_keys: dict = defaultdict(list)
        for (n, ab) in self.by:
            self.team_keys[ab].append(n)

    def status(self, nkname: str, team: str, ts: str):
        h = self.by.get((nkname, team))
        if not h:
            return ""
        j = bisect.bisect_right([x[0] for x in h], ts)
        return h[j - 1][1] if j else ""

    def team_status(self, team: str, ts: str) -> dict:
        out = {}
        for n in self.team_keys.get(team, []):
            s = self.status(n, team, ts)
            if s:
                out[n] = s
        return out


# ---------------------------------------------------------------- main
def snap_tables(df: pd.DataFrame):
    pf, bms = {}, {}
    for s in SNAPS:
        m = pair_frame(df, s)
        pf[s] = m
        bms[s] = book_main(m)
    return pf, bms


def wide_books(bm: pd.DataFrame, snap: str, keys: pd.DataFrame, prefix_books: list) -> pd.DataFrame:
    """fanatics and draftkings (own main line) as columns for each reading."""
    out = keys.copy()
    for b in prefix_books:
        x = bm[bm["book"] == b][["event_id", "kind", "market", "player", "pair_line", "price_a", "price_b", "age_min", "book_age_min"]]
        x = x.rename(columns={"pair_line": f"{b}_line_{snap}", "price_a": f"{b}_over_{snap}", "price_b": f"{b}_under_{snap}",
                              "age_min": f"{b}_age_min_{snap}", "book_age_min": f"{b}_book_age_min_{snap}"})
        out = out.merge(x, on=["event_id", "kind", "market", "player"], how="left")
    return out


def blowout_arrays(H: "History", thr: float = 15.0):
    thr = C.get("thr", thr)
    """per player, per game: was it a blowout, did his team win, and how his minutes moved against his previous-5 mean."""
    marg = {(r.GAME_ID, r.TEAM_ABBREVIATION): r.margin for r in H.tg.itertuples()}
    for pid, v in H.p.items():
        mins = v["a"]["MIN"]
        chg = np.full(len(mins), np.nan)
        for i in range(3, len(mins)):
            chg[i] = mins[i] - mins[max(0, i - 5):i].mean()
        m = np.array([marg.get((g, t), np.nan) for g, t in zip(v["game_id"], v["team"])])
        v["chg"], v["blow"], v["won"] = chg, np.abs(m) >= thr, m > 0


def player_blowout(v: dict, date: str) -> dict:
    i = bisect.bisect_left(v["dates"], date)
    chg, blow, won = v["chg"][:i], v["blow"][:i], v["won"][:i]
    ok = ~np.isnan(chg)
    out = {"n_prior_blowouts": int((blow & ok).sum())}
    for lab, mask in (("blowout_win", blow & won), ("blowout_loss", blow & ~won), ("close", ~blow)):
        mm = mask & ok
        out[f"minutes_change_{lab}_mean"] = float(chg[mm].mean()) if mm.sum() >= 3 else np.nan
        out[f"n_prior_{lab}"] = int(mm.sum())
    return out


def bucket_of(spread_abs: float) -> str:
    if spread_abs != spread_abs:
        return ""
    edges = ((0, 3, "0-3"), (3, 6, "3-6"), (6, 9, "6-9"), (9, 12, "9-12"), (12, 99, "12+")) if C["bucket"] == "spread" else ((0, 0.05, "p0-.05"), (0.05, 0.1, "p.05-.10"), (0.1, 0.15, "p.10-.15"), (0.15, 0.5, "p.15+"))
    for lo, hi, lab in edges:
        if lo <= spread_abs <= hi if lo == 0 else lo < spread_abs <= hi:
            return lab
    return ""


def bucket_rates(pool: list) -> dict:
    """as of the slate: favourite blowout rate and win rate by spread bucket, from games already played."""
    b: dict = defaultdict(lambda: [0, 0, 0])
    for sp, margin in pool:
        if sp != sp or margin != margin:
            continue
        if C["bucket"] == "spread":
            fav_margin, bk = (margin if sp < 0 else -margin), bucket_of(abs(sp))  # sp = home spread; home favoured when negative
        else:
            fav_margin, bk = (margin if sp > 0.5 else -margin), bucket_of(abs(sp - 0.5))  # sp = home win probability
        b[bk][0] += 1
        b[bk][1] += int(abs(margin) >= C["thr"])
        b[bk][2] += int(fav_margin > 0)
    return {k: {"n": v[0], "blowout_rate": v[1] / v[0], "fav_win_rate": v[2] / v[0]} for k, v in b.items() if v[0]}


def run(a, mod=None) -> int:
    since, until = a.since, a.until
    configure(a.sport)
    sp_ = a.sport
    EXTRA["schedule"] = getattr(a, "nfl_schedule", None)
    H = History(a.player_log, a.share_table)
    blowout_arrays(H)
    INJ = Injuries(a.injuries_dir, sp_)
    rest = pd.read_csv(a.rest_table, low_memory=False)
    rest["game_date"] = rest["game_date"].astype(str).str[:10]
    rest_ix = {(r.game_date, r.team): r._asdict() for r in rest.itertuples(index=False)}
    days = read_snaps(a.snaps_dir, None)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    ww_log = bww.load(sp_, a.player_log) if sp_ in ("nba", "nhl") else None
    pool: list = []  # (home spread at 3 h, home margin) of games before the slate
    outs = {"props": [], "lines": [], "long": []}
    n_by_day = {}
    for day in sorted(days):
        df = days[day]
        pool_today = []
        if (since and day < since) or (until and day > until):
            # keep the as-of pool honest even when a day is skipped from the output
            pass
        prev = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
        if ww_log is not None:
            _, ww = bww.build(sp_, ww_log, prev, 5, None)
            ww = ww[ww["ready"]] if len(ww) else ww
        else:
            ww = pd.DataFrame()
        wwi = {(r.player_key, r.teammate_key): r for r in ww[ww["season"] == C["season"]].itertuples(index=False)} if len(ww) else {}
        rates = bucket_rates(pool)
        pf, bms = snap_tables(df)
        k = ["event_id", "kind", "market", "player"]
        cons = {s: consensus(bms[s]) for s in SNAPS}
        if cons["t3h"].empty:
            continue
        base = cons["t3h"].rename(columns={"cons_line": "line_t3h", "n_books": "n_books_t3h"})
        for s in ("first", "t30m", "close"):
            base = base.merge(cons[s].rename(columns={"cons_line": f"line_{s}", "n_books": f"n_books_{s}"}), on=k, how="left")
        for s in SNAPS:
            m = pf[s].merge(cons[s][k + ["cons_line"]], on=k)
            m = m[(m["pair_line"] - m["cons_line"]).abs() < 1e-9]
            g = m.groupby(k).agg(p=("p_a", "mean"), bo=("price_a", "max"), bu=("price_b", "max"), nl=("book", "nunique")).reset_index()
            base = base.merge(g.rename(columns={"p": f"p_a_{s}", "bo": f"best_a_price_{s}", "bu": f"best_b_price_{s}", "nl": f"n_books_on_line_{s}"}), on=k, how="left")
            base = wide_books(bms[s], s, base, BOOKS_WIDE)
        m3 = pf["t3h"].merge(base[k + ["line_t3h"]], on=k)
        m3 = m3[(m3["pair_line"] - m3["line_t3h"]).abs() < 1e-9]
        for b in BOOKS_WIDE:
            x = m3[m3["book"] == b][k + ["price_a", "price_b", "age_min"]].rename(columns={"price_a": f"{b}_a_at_dec_line", "price_b": f"{b}_b_at_dec_line", "age_min": f"{b}_age_min_at_dec_line"})
            base = base.merge(x, on=k, how="left")
        ev = df.drop_duplicates("event_id").set_index("event_id")[["commence", "home", "away"]]
        base = base.join(ev, on="event_id")
        base["home_abbr"] = base["home"].map(lambda n: C["teams"].get(bl.nk(n), ""))
        base["away_abbr"] = base["away"].map(lambda n: C["teams"].get(bl.nk(n), ""))
        base["slate"] = day
        games = base[base["kind"] == "game"].copy()
        props = base[base["kind"] == "prop"].copy()

        # ---- game-level facts: spread, total, moneyline at each reading
        grows = {}
        for r in games.itertuples(index=False):
            if r.market not in ("spreads", "totals", "h2h"):
                continue
            g = grows.setdefault(r.event_id, {"game_id": r.event_id, "slate": day, "commence_utc": r.commence, "home": r.home_abbr, "away": r.away_abbr})
            nm = {"spreads": "spread_home", "totals": "total", "h2h": "moneyline"}.get(r.market)
            if not nm:
                continue
            pname = {"spread_home": "p_home_cover", "total": "p_over", "moneyline": "p_home_win"}[nm]
            for s in SNAPS:
                if nm != "moneyline":
                    g[f"{nm}_{s}"] = getattr(r, f"line_{s}")
                g[f"{nm}_{pname}_{s}"] = getattr(r, f"p_a_{s}")
                for b in BOOKS_WIDE:
                    for suf, out_ in (("line", "line"), ("over", "price_a"), ("under", "price_b"), ("age_min", "age_min")):
                        if nm == "moneyline" and suf == "line":
                            continue
                        col = f"{b}_{suf}_{s}"
                        if hasattr(r, col):
                            g[f"{nm}_{b}_{out_}_{s}"] = getattr(r, col)
        # ---- injuries as of the decision time, per team
        team_out: dict = {}
        def team_summary(team: str, ts: str, date: str):
            key = (team, ts)
            if key in team_out:
                return team_out[key]
            st = INJ.team_status(team, ts)
            outs_, dtd = [], []
            for n, s_ in st.items():
                pid = next((p for p in H.names.get(n, []) if H.last.get(p, ("", ""))[1] == team or True), None)
                cands = [p for p in H.names.get(n, []) if _team_at(H, p, date) == team]
                pid = cands[0] if cands else None
                f = H.feats(pid, date, [C["stats"][0]], 0.0, C["season"]) if pid else {}
                rec = {"pid": pid, "name": n, "min_l5": f.get(f"{C['minutes_name']}_l5", np.nan), "usage_l5": f.get(f"{C['usage']}_l5", np.nan), "pts_l5": f.get("stat_l5", np.nan)}
                if s_ in C["out_status"]:
                    outs_.append(rec)
                else:
                    dtd.append(rec)
            res = {"outs": outs_, "dtd": dtd,
                   "n_out": len(outs_), "out_min_l5_sum": float(np.nansum([r_["min_l5"] for r_ in outs_])) if outs_ else 0.0,
                   "out_usage_l5_sum": float(np.nansum([r_["usage_l5"] for r_ in outs_])) if outs_ else 0.0,
                   "out_pts_l5_sum": float(np.nansum([r_["pts_l5"] for r_ in outs_])) if outs_ else 0.0,
                   "n_dtd": len(dtd), "dtd_min_l5_sum": float(np.nansum([r_["min_l5"] for r_ in dtd])) if dtd else 0.0}
            team_out[key] = res
            return res

        glines = []
        for eid, g in grows.items():
            ts = (dt.datetime.strptime(g["commence_utc"][:19], FMT) - dt.timedelta(hours=3)).strftime(FMT)
            for side, team, opp in (("home", g["home"], g["away"]), ("away", g["away"], g["home"])):
                r = rest_ix.get((day, team), {})
                for c in REST_COLS + C.get("rest_extra", []):
                    g[f"{side}_{c}"] = r.get(c, np.nan)
                ts_ = team_summary(team, ts, day)
                g[f"{side}_n_out_t3h"], g[f"{side}_out_minutes_l5_sum"], g[f"{side}_out_{C['usage']}_l5_sum"] = ts_["n_out"], ts_["out_min_l5_sum"], ts_["out_usage_l5_sum"]
                g[f"{side}_n_dtd_t3h"], g[f"{side}_dtd_minutes_l5_sum"] = ts_["n_dtd"], ts_["dtd_min_l5_sum"]
                t = H.team.get(team)
                if t:
                    i = bisect.bisect_left(t["dates"], day)
                    g[f"{side}_pts_for_l10"] = float(t["a"][C["score"]][max(0, i - 10):i].mean()) if i else np.nan
                    g[f"{side}_pts_against_l10"] = float(t["a"][f"{C['score']}_allowed"][max(0, i - 10):i].mean()) if i else np.nan
                    g[f"{side}_margin_l10"] = float(t["a"]["margin"][max(0, i - 10):i].mean()) if i else np.nan
            bx = g.get("spread_home_t3h", np.nan) if C["bucket"] == "spread" else g.get("moneyline_p_home_win_t3h", np.nan)
            g["bucket_x"] = bx
            g["spread_bucket_t3h"] = (bucket_of(abs(bx)) if C["bucket"] == "spread" else bucket_of(abs(bx - 0.5))) if bx == bx else ""
            br = rates.get(g["spread_bucket_t3h"], {})
            g["bucket_prior_games"], g["bucket_blowout_rate_asof"], g["bucket_fav_win_rate_asof"] = br.get("n", 0), br.get("blowout_rate", np.nan), br.get("fav_win_rate", np.nan)
            res = H.game_by_slate.get((day, g["home"]))
            g["result_home_margin"] = res.margin if res is not None else np.nan
            g["result_total_points"] = (getattr(res, C["score"]) + getattr(res, f"{C['score']}_allowed")) if res is not None else np.nan
            g["result_known"] = int(res is not None)
            g["decision_time_utc"] = ts
            glines.append(g)
        gl = pd.DataFrame(glines)
        for g in glines:
            if g["result_known"]:
                pool_today.append((g.get("bucket_x", np.nan), g["result_home_margin"]))

        # ---- props
        rows = []
        for r in props.itertuples(index=False):
            home, away = r.home_abbr, r.away_abbr
            stat = C["markets"].get(r.market)
            if not stat or r.line_t3h != r.line_t3h:
                continue
            ts = (dt.datetime.strptime(r.commence[:19], FMT) - dt.timedelta(hours=3)).strftime(FMT)
            pid, team = H.resolve(r.player, (home, away), day)
            row = r._asdict()
            row.update({"decision_time_utc": ts, "player_name": r.player, "player_id": pid or "", "team": team or "", "game_id": r.event_id,
                        "player_game_id": f"{r.event_id}|{pid}", "bet_group_id": f"{r.event_id}|{r.market}|{pid or r.player}"})
            if pid:
                opp = away if team == home else home
                is_home = team == home
                row.update({"opponent": opp, "is_home": int(is_home)})
                row.update(H.feats(pid, day, stat, r.line_t3h, C["season"]))
                row.update(H.team_allowed(opp, day, stat))
                rr = rest_ix.get((day, team), {})
                for c in REST_COLS + C.get("rest_extra", []):
                    row[c] = rr.get(c, np.nan)
                row["self_injury_status_t3h"] = INJ.status(C["key"](H.p[pid]["name"]), team, ts)
                tsum = team_summary(team, ts, day)
                mates = [o for o in tsum["outs"] if o["pid"] != pid]
                row.update({"teammates_out_n_t3h": len(mates), "teammates_out_minutes_l5_sum": float(np.nansum([o["min_l5"] for o in mates])) if mates else 0.0,
                            f"teammates_out_{C['usage']}_l5_sum": float(np.nansum([o["usage_l5"] for o in mates])) if mates else 0.0,
                            "teammates_dtd_n_t3h": tsum["n_dtd"]})
                used = [wwi.get((pid, o["pid"])) for o in mates if o["pid"]]
                used = [u for u in used if u is not None]
                row["ww_pairs_ready_n"] = len(used)
                for c in C["ww"]:
                    row[f"ww_{c}_diff_sum"] = float(sum(getattr(u, f"{c}_diff") for u in used)) if used else np.nan
                spread_home = None
                g = grows.get(r.event_id, {})
                sp = g.get("spread_home_t3h", np.nan)
                team_sp = sp if is_home else -sp if sp == sp else np.nan
                row["team_spread_t3h"] = team_sp
                ph = g.get("moneyline_p_home_win_t3h", np.nan)
                row["team_win_prob_t3h"] = ph if is_home else (1 - ph if ph == ph else np.nan)
                row["total_t3h"] = g.get("total_t3h", np.nan)
                row["spread_bucket_t3h"] = g.get("spread_bucket_t3h", "")
                br = rates.get(row["spread_bucket_t3h"], {})
                row["bucket_blowout_rate_asof"], row["bucket_fav_win_rate_asof"] = br.get("blowout_rate", np.nan), br.get("fav_win_rate", np.nan)
                row.update(player_blowout(H.p[pid], day))
                row["injury_log_observed"] = int(bool(INJ.first) and INJ.first <= ts)
                # result
                v = H.p[pid]
                j = bisect.bisect_left(v["dates"], day)
                played = j < len(v["dates"]) and v["dates"][j] == day and v["a"]["PLAYED"][j] > 0
                if played:
                    act = float(sum(v["a"][c][j] for c in stat))
                    row["result_actual"], row["result_minutes"] = act, float(v["a"]["MIN"][j])
                    row["result_over_t3h_line"] = "over" if act > r.line_t3h else ("under" if act < r.line_t3h else "push")
                else:
                    row["result_actual"], row["result_minutes"], row["result_over_t3h_line"] = np.nan, 0.0, "void"
            rows.append(row)
        pdf = pd.DataFrame(rows)
        if not pdf.empty:
            pdf = pdf.rename(columns={"player": "player_label", "opp_allowed_stat_l10": "opp_team_allowed_stat_l10", "opp_allowed_stat_season": "opp_team_allowed_stat_season"})
            pdf.columns = [c.replace("p_a_", "p_over_").replace("best_a_price_", "best_over_price_").replace("best_b_price_", "best_under_price_").replace("_a_at_dec_line", "_over_at_dec_line").replace("_b_at_dec_line", "_under_at_dec_line") for c in pdf.columns]
            pdf = pdf.drop(columns=["kind", "home", "away"], errors="ignore")
        long = pd.concat([bms[s].assign(reading=s) for s in SNAPS], ignore_index=True)
        long = long[long["kind"] == "prop"].rename(columns={"price_a": "over_price", "price_b": "under_price", "p_a": "p_over_no_vig", "pair_line": "line"})
        long["slate"] = day
        pool.extend(pool_today)
        if (since and day < since) or (until and day > until):
            continue
        outs["props"].append(pdf)
        outs["lines"].append(gl)
        outs["long"].append(long)
        n_by_day[day] = (len(pdf), len(gl))
        print(f"[{day}] props={len(pdf)} games={len(gl)} long={len(long)}", flush=True)
    cols_by_file = {}
    for name, fn in (("props", f"facts_props_{sp_}"), ("lines", f"facts_lines_{sp_}"), ("long", f"quotes_long_{sp_}")):
        if not outs[name]:
            continue
        t = pd.concat(outs[name], ignore_index=True)
        cols_by_file[fn] = list(t.columns)
        hold = t["slate"] >= a.holdout_from
        t[~hold].to_csv(a.out_dir / f"{fn}.csv.gz", index=False, compression="gzip")
        t[hold].to_csv(a.out_dir / f"{fn}_holdout.csv.gz", index=False, compression="gzip")
        print(f"[ok] {fn}: train={int((~hold).sum())} holdout={int(hold.sum())} columns={t.shape[1]}")
    write_schema(cols_by_file, a.out_dir / f"SCHEMA_{sp_}.md", sp_)
    return 0


def _team_at(H: "History", pid: str, date: str) -> str:
    v = H.p[pid]
    i = bisect.bisect_left(v["dates"], date)
    return v["team"][i - 1] if i else v["team"][0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", default="nba", choices=["nba", "nhl", "nfl"])
    ap.add_argument("--nfl-schedule", type=Path, default=None)
    ap.add_argument("--snaps-dir", required=True, type=Path)
    ap.add_argument("--player-log", "--nba-log", dest="player_log", required=True, type=Path)
    ap.add_argument("--injuries-dir", required=True, type=Path)
    ap.add_argument("--share-table", required=True, type=Path)
    ap.add_argument("--rest-table", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--holdout-from", default="2026-12-14")
    ap.add_argument("--since", default=None)
    ap.add_argument("--until", default=None)
    return run(ap.parse_args())




# ---------------------------------------------------------------- schema
SCHEMA_RULES = [
    (r"^(game_id|player_id|player_game_id|bet_group_id|event_id)$", "ids", "game_id = the odds provider's event id; player_id = NBA stats id; player_game_id = game|player (all markets of one player in one game); bet_group_id = game|market|player (over and under, every alt line: one bet for counting)", "key"),
    (r"^(slate|commence|decision_time_utc|commence_utc)$", "time", "slate = start time minus 12 h as a date (a 7 pm Pacific game belongs to its own day); decision time = start minus 3 h, UTC", "key"),
    (r"^(home|away|home_abbr|away_abbr|team|opponent|is_home|player_name|player_label|market)$", "identity", "team codes are NBA stats codes (SAS, NYK, NOP)", "key"),
    (r"^line_(first|t3h|t30m|close)$", "line", "consensus line (the quoted line nearest the median of the books' own main lines) at that reading; stat units", "at that reading"),
    (r"^n_books(_on_line)?_", "count", "books quoting at that reading / on that exact line", "at that reading"),
    (r"^p_over_(first|t3h|t30m|close)$", "probability", "mean no-vig chance of the over across books on the consensus line", "at that reading"),
    (r"^best_(over|under)_price_", "american odds", "best price offered across books on the consensus line", "at that reading"),
    (r"^(fanatics|draftkings)_line_", "line", "that book's own main line at that reading (stat units)", "at that reading"),
    (r"^(fanatics|draftkings)_(over|under)_(first|t3h|t30m|close)$", "american odds", "that book's price on its own main line at that reading", "at that reading"),
    (r"^(fanatics|draftkings)_(over|under)_at_dec_line$", "american odds", "that book's price ON the 3 h consensus line (blank when it does not quote that exact line)", "t3h"),
    (r"^(fanatics|draftkings)_age_min_", "minutes", "minutes from our capture of that price to the reading; change-only log, so it means 'since the price last changed'", "at that reading"),
    (r"^(fanatics|draftkings)_book_age_min_", "minutes", "minutes from the book's own update time to the reading", "at that reading"),
    (r"^(games_prior_total|games_prior_season|n_prior_|ww_pairs_ready_n)", "count", "games before the slate (this season / all in the log)", "before slate"),
    (r"^days_since_last_game$", "days", "calendar days since the player's previous game", "before slate"),
    (r"^(minutes|min_share|usage|fga_share|pts_share)_(l5|l10|season)$", "minutes / share 0-1", "mean over the last 5 / 10 games (any season) or this season, games before the slate only", "before slate"),
    (r"^(toi_share|shot_share|pp_toi_min|pp_share|sh_toi_min|snap_pct|carry_share|target_share_calc|air_yard_share_calc)_(l5|l10|season)$", "minutes / share 0-1", "mean over the last 5 / 10 games or this season of this share of the team's work (NHL: ice-time and shot shares, power-play and short-handed minutes; NFL: offensive snap share, carry, target and air-yard shares), games before the slate only", "before slate"),
    (r"^(short_week|after_bye|roof|temp_f|wind_mph|weather_source)$", "text / F / mph", "NFL schedule and weather. weather_source = observed (game-time reading, NOT a forecast; weeks 1-4 only), forecast (issued before kickoff; only since 12-25) or indoor; blank = unknown, never filled in from after the game", "schedule / forecast"),
    (r"^stat_(l5|l10|season)$|^stat_std_l10$", "stat units", "the prop's stat (points, or the sum for combos) mean / std over prior games", "before slate"),
    (r"^hit_over_(l5|l10|season)_at_line$", "rate 0-1", "share of those prior games that went over the 3 h consensus line", "before slate + line at t3h"),
    (r"^opp_team_allowed_stat_", "stat units", "what the opposing TEAM allowed in total of that stat per game, last 10 / season (team level, not player)", "before slate"),
    (r"^(rest_days|back_to_back|games_in_4|games_in_6|travel_km|tz_shift_h|away_streak|home_stand|opp_rest_days|rest_adv)$", "days / km / hours", "from the schedule; rest_days = full days off", "schedule"),
    (r"^self_injury_status_t3h$", "text", "player's own ESPN status in the injury log as of the decision time (blank = not listed)", "t3h"),
    (r"^teammates_(out|dtd)_", "count / minutes / share", "teammates listed Out (or Day-To-Day) at the decision time and their summed prior-5 minutes / usage", "t3h + before slate"),
    (r"^ww_", "diff sums", "sum over out teammates of this player's with-vs-without change (minutes, usage share, points, rebounds, assists) from games before the slate; only pairs with 3+ games both ways", "before slate"),
    (r"^(team_spread_t3h|total_t3h)$", "points", "this player's team spread (negative = favoured) and the game total at the decision time", "t3h"),
    (r"^spread_bucket_t3h$|^bucket_", "text / rate", "absolute spread bucket at 3 h; blowout (15+) and favourite-win rate of earlier games in that bucket", "before slate"),
    (r"^minutes_change_", "minutes", "mean change in this player's minutes vs his previous-5 mean in earlier blowout wins / losses / close games (needs 3+)", "before slate"),
    (r"^injury_log_observed$", "0/1", "1 when the injury log already existed at the decision time", "t3h"),
    (r"^result_", "result", "AFTER the game: actual stat, minutes, over/under/push at the 3 h line (void = did not play); game rows: margin, total points", "after game"),
]


def write_schema(cols_by_file: dict, path: Path, sport: str = "nba"):
    import re
    lines = [f"# Fact table schema ({sport.upper()})", "", "Decision time = 3 hours before the start. Readings: `first` = earliest quote we saw, `t3h`, `t30m`, `close` = last quote captured at or before that time (our capture time, never the book's). `before slate` = games finished before the slate date. `result_*` columns exist only after the game: never use them as inputs.", ""]
    for f, cols in cols_by_file.items():
        lines += [f"## {f}", "", "| column | unit / kind | meaning | known when |", "|---|---|---|---|"]
        for c in cols:
            for pat, unit, desc, when in SCHEMA_RULES:
                if re.search(pat, c):
                    lines.append(f"| `{c}` | {unit} | {desc} | {when} |")
                    break
            else:
                lines.append(f"| `{c}` | | game-level column: `spread_home_*` = home spread, `total_*`, `moneyline_*`; `_price_a` = home side (spread, moneyline) or over (total), `_price_b` the other side; `home_*` / `away_*` = team-level reasons | see name |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
