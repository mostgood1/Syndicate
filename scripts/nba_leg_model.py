"""NBA player-stat distribution model (our data only, NO price). Every feature for a player-game uses only games BEFORE that game's date,
except the explicitly named LEAKY columns (`leak_*`), which exist only to measure how much a late-scratch leak would flatter a test.
Pieces: load_box -> features (one row per player-game) -> fit mean model per stat (HistGradientBoosting, least squares) -> spread from binned
out-of-fold residuals -> P(stat clears a line). New inputs plug in through EXTRA_FEATURES (a function returning a dict per player-game).
"""
from __future__ import annotations
import glob, math, os, re, unicodedata
from collections import defaultdict
import numpy as np, pandas as pd

BASE = ["pts", "reb", "ast", "threes", "stl", "blk", "tov"]
COMBO = {"pra": ("pts", "reb", "ast"), "pr": ("pts", "reb"), "pa": ("pts", "ast"), "ra": ("reb", "ast")}


def nk(name):
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()


def load_box(d):
    fs = sorted(glob.glob(os.path.join(d, "box_*.csv")))
    df = pd.concat([pd.read_csv(f) for f in fs if os.path.getsize(f) > 100], ignore_index=True)
    df = df[df["dnp"] == 0].copy()
    df["key"] = df["player_name"].map(nk)
    df = df[df["min"] > 0].sort_values(["date", "game_id"]).reset_index(drop=True)
    for k, cols in COMBO.items():
        df[k] = df[list(cols)].sum(axis=1)
    return df


def _roll(a, n):
    return float(np.mean(a[-n:])) if len(a) else np.nan


def features(df, extra=None):
    """One row per player-game. Prior-game features only (plus named leak_ columns)."""
    df = df.sort_values(["date", "game_id"]).reset_index(drop=True)
    # team-level priors: what each team allowed, pace, by date (used as-of the game date)
    tg = df.groupby(["date", "game_id", "team"], as_index=False).agg(opp=("opp", "first"), tp=("team_pts", "first"), op=("opp_pts", "first"),
        **{f"allow_{s}": (s, "sum") for s in BASE})
    # what a team's opponent scored, per stat, = allowed. Need opponent totals: swap
    tot = df.groupby(["date", "game_id", "team"])[BASE].sum().reset_index()
    allowed = defaultdict(list); paces = defaultdict(list); lastgame = {}
    lg_hist = {s: [] for s in BASE}
    byg = {gid: g for gid, g in tot.groupby("game_id")}
    teams_in = df.groupby("game_id")["team"].unique().to_dict()
    game_meta = df.groupby("game_id").agg(date=("date", "first"), tp=("team_pts", "max"), op=("opp_pts", "max"), offs=("officials", "first")).to_dict("index")
    # chronological sweep
    hist = defaultdict(list)       # player -> list of dict rows
    team_games = defaultdict(list)  # team -> [(date, set(player keys that played), {key: min})]
    ref_fta = defaultdict(list)
    out = []
    for gid, g in df.groupby("game_id", sort=False):
        date = g["date"].iloc[0]
        offs = [o for o in str(g["officials"].iloc[0]).split("|") if o]
        crew_fta = np.nanmean([np.mean(ref_fta[o][-30:]) for o in offs if len(ref_fta[o]) >= 5] or [np.nan])
        game_total_fta = g["fta"].sum()
        for team, tdf in g.groupby("team"):
            opp = tdf["opp"].iloc[0]
            prev = team_games[team][-1] if team_games[team] else None
            allow = {s: _roll([x for x in allowed[opp]] and [a[s] for a in allowed[opp]], 20) for s in BASE}
            pace = _roll(paces[team], 15); opp_pace = _roll(paces[opp], 15)
            last_players = prev[1] if prev else set()
            # key teammates (avg min >= 22 over last 10) that missed the team's previous game; (prior info only)
            key_out_prev = 0.0
            for r in tdf.itertuples():
                pass
            avg_min = {}
            for k in {x for tg_ in team_games[team][-10:] for x in tg_[2]}:
                ms = [tg_[2][k] for tg_ in team_games[team][-10:] if k in tg_[2]]
                avg_min[k] = np.mean(ms)
            core = {k for k, m in avg_min.items() if m >= 22 and len([1 for tg_ in team_games[team][-10:] if k in tg_[2]]) >= 4}
            key_out_prev = float(len(core - last_players)) if prev else 0.0
            played_now = set(tdf["key"])
            leak_out_now = float(len(core - played_now))   # LEAKY: uses who actually played this game
            leak_out_min = float(sum(avg_min[k] for k in core - played_now))
            for r in tdf.itertuples():
                h = hist[r.key]
                row = {"game_id": gid, "date": date, "key": r.key, "team": team, "opp": opp, "home": r.home, "starter_now": r.starter}
                if len(h) >= 8:
                    mins = np.array([x["min"] for x in h])
                    row.update({"n_prior": len(h), "min5": _roll(mins, 5), "min10": _roll(mins, 10), "min20": _roll(mins, 20), "minall": float(mins.mean()),
                                "min_sd10": float(np.std(mins[-10:])), "starts5": float(np.mean([x["starter"] for x in h[-5:]])),
                                "starts_all": float(np.mean([x["starter"] for x in h])),
                                "rest": (pd.Timestamp(date) - pd.Timestamp(h[-1]["date"])).days, "key_out_prev": key_out_prev,
                                "fga10": _roll([x["fga"] for x in h], 10), "fta10": _roll([x["fta"] for x in h], 10), "tov10": _roll([x["tov"] for x in h], 10),
                                "pf10": _roll([x["pf"] for x in h], 10), "oreb10": _roll([x["oreb"] for x in h], 10),
                                "team_pace15": pace, "opp_pace15": opp_pace, "crew_fta": crew_fta})
                    for s in BASE + list(COMBO):
                        v = np.array([x[s] for x in h])
                        row[f"{s}_5"] = _roll(v, 5); row[f"{s}_10"] = _roll(v, 10); row[f"{s}_20"] = _roll(v, 20); row[f"{s}_all"] = float(v.mean())
                        row[f"{s}_sd20"] = float(np.std(v[-20:])); row[f"{s}_pm"] = float(v[-20:].sum() / max(mins[-20:].sum(), 1))
                    for s in BASE:
                        row[f"allow_{s}"] = allow[s]
                    row["leak_out_now"] = leak_out_now; row["leak_out_min"] = leak_out_min
                    if extra:
                        row.update(extra(r, h, date) or {})
                for s in BASE + list(COMBO):
                    row[f"y_{s}"] = getattr(r, s)
                row["min_now"] = r.min
                out.append(row)
        # update histories AFTER the game
        for team, tdf in g.groupby("team"):
            for r in tdf.itertuples():
                hist[r.key].append({"date": date, "min": r.min, "starter": r.starter, "fga": r.fga, "fta": r.fta, "tov": r.tov, "pf": r.pf, "oreb": r.oreb,
                                    **{s: getattr(r, s) for s in BASE + list(COMBO)}})
            team_games[team].append((date, set(tdf["key"]), dict(zip(tdf["key"], tdf["min"]))))
            opp = tdf["opp"].iloc[0]
            otdf = g[g["team"] == opp]
            allowed[team]  # the opponent's stats against `team`
            # what `opp` allowed = this team's totals
            allowed[opp].append({s: float(tdf[s].sum()) for s in BASE})
            paces[team].append(float(tdf["team_pts"].iloc[0] + tdf["opp_pts"].iloc[0]))
            if not np.isnan(tdf["fta"].sum()):
                for o in offs:
                    ref_fta[o].append(float(g["fta"].sum()))
    return pd.DataFrame(out)
