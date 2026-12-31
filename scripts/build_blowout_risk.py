#!/usr/bin/env python3
"""Blowout risk: how often games are decided early, and what that does to a player's minutes, snaps or ice time. Offline, default off.

For every finished game it joins the PREGAME market (closing spread or moneyline, closing total) to the final margin and to what
the team's regular players actually played against their own previous 5 games. Three files go to ``--out-dir``:

  blowout_games_<sport>.csv.gz    team-game: closing spread (team's side, negative = favoured), win probability from the closing
                                  moneyline, total, final margin, blowout flag, mean minutes lost by the team's regulars
  blowout_buckets_<sport>.csv     by size of the pregame spread (NHL: win probability): games, blowout rate, regulars' minutes lost
  blowout_players_<sport>.csv.gz  per regular: games, blowouts, mean change vs his prior-5 average in blowouts he was winning,
                                  losing, and in close games; ``ready`` when he has 3 or more blowouts

A blowout is a final margin of 15+ points (NBA, men's college), 17+ (NFL) or 3+ goals (NHL). "Regulars" are players averaging
24+ minutes (NBA, college), 16+ minutes of ice time (NHL) or 70%+ of offensive snaps (NFL) over their prior 5 games. The change is actual minus the player's mean over his previous 5 games, so it never includes the game itself.

Sources (read from local copies): closing lines from ``settlement_inputs/closing_lines_<date>.csv`` (NBA, NHL, college), the NFL
schedule's own spread_line and scores with nflverse snap counts. NBA and NHL have only this season's closes, so their per-player
tables are small samples: read ``ready`` and n. Not a betting change; nothing in the app reads the output.

    ~/venv/bin/python scripts/build_blowout_risk.py --sport nba --closing-dir DIR --player-log player_logs.csv --out-dir OUT
    ~/venv/bin/python scripts/build_blowout_risk.py --sport nfl --nfl-pack ~/nfl_history_pack --out-dir OUT
"""
from __future__ import annotations

import argparse
import glob
import gzip
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

CFG = {
    "nba": dict(thr=15, regular=24.0), "ncaab": dict(thr=15, regular=24.0),
    "nhl": dict(thr=3, regular=16.0), "nfl": dict(thr=17, regular=0.7),
}


def nk(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z]", "", s)
    return "la" + s[len("losangeles"):] if s.startswith("losangeles") else s  # LA Clippers and Los Angeles Clippers are one team


def american_prob(price: float) -> float:
    return 100 / (price + 100) if price > 0 else -price / (-price + 100)


def main_lines(closing_dir: Path, sport: str) -> pd.DataFrame:
    """One row per event: the spread and total where the two sides are closest to even money, and the closing win probability."""
    frames = []
    for p in sorted(glob.glob(str(closing_dir / "closing_lines_*.csv"))):
        d = pd.read_csv(p, low_memory=False)
        d = d[(d["sport"] == sport) & (d["segment"] == "full") & d["market"].isin(["spreads", "totals", "h2h"])]
        frames.append(d[["date", "event_id", "home_team", "away_team", "market", "selection", "closing_line", "closing_price", "captured_at"]])
    if not frames:
        return pd.DataFrame()
    d = pd.concat(frames).sort_values("captured_at").drop_duplicates(["event_id", "market", "selection", "closing_line"], keep="last")
    out = {}
    for eid, g in d.groupby("event_id"):
        row = {"event_id": eid, "date": g["date"].iloc[0], "home_team": g["home_team"].iloc[0], "away_team": g["away_team"].iloc[0]}
        for mkt, (a, b) in (("spreads", ("home", "away")), ("totals", ("over", "under"))):
            m = g[g["market"] == mkt]
            best = None
            for line, sub in m[m["selection"] == a].groupby("closing_line"):
                other = m[(m["selection"] == b) & (m["closing_line"].sub(-line if mkt == "spreads" else line).abs() < 1e-9)]
                if other.empty:
                    continue
                pa, pb = american_prob(sub["closing_price"].iloc[0]), american_prob(other["closing_price"].iloc[0])
                gap = abs(pa / (pa + pb) - 0.5)
                if best is None or gap < best[0]:
                    best = (gap, line)
            if best:
                row["spread_home" if mkt == "spreads" else "total"] = best[1]
        h = g[g["market"] == "h2h"]
        ph, pa = h[h["selection"] == "home"]["closing_price"], h[h["selection"] == "away"]["closing_price"]
        if len(ph) and len(pa):
            a_, b_ = american_prob(ph.iloc[0]), american_prob(pa.iloc[0])
            row["p_home"] = a_ / (a_ + b_)
        out[eid] = row
    return pd.DataFrame(out.values())


def team_games_from_players(players: pd.DataFrame, score_col: str) -> pd.DataFrame:
    """players: game_id, game_date, team, team_name, opp_name, <score_col> per player -> one row per team-game with own and opponent score."""
    t = players.groupby(["game_id", "game_date", "team_name"], as_index=False)[score_col].sum().rename(columns={score_col: "pts"})
    o = t.rename(columns={"team_name": "opp_name", "pts": "opp_pts"})
    t = t.merge(o, on=["game_id", "game_date"])
    t = t[t["team_name"] != t["opp_name"]].copy()
    t["margin"] = t["pts"] - t["opp_pts"]
    return t


def prefix_map(lines: pd.DataFrame, known: set) -> dict:
    """College: the market writes 'Marquette Golden Eagles', the box score 'Marquette'. Map each market key to the longest box key it starts with."""
    out = {}
    for name in set(lines["home_team"]) | set(lines["away_team"]):
        k = nk(name)
        best = max((b for b in known if b and k.startswith(b)), key=len, default=None)
        if best:
            out[k] = best
    return out


def join_market(t: pd.DataFrame, lines: pd.DataFrame, home_names: dict) -> pd.DataFrame:
    """Attach spread (team's side), p_win and total by name and date (+-1 day, the market date is the slate's, not the clock's)."""
    L = lines.copy()
    L["hk"], L["ak"] = L["home_team"].map(nk), L["away_team"].map(nk)
    if home_names:  # college prefix map
        L["hk"], L["ak"] = L["hk"].map(lambda k: home_names.get(k, k)), L["ak"].map(lambda k: home_names.get(k, k))
    L["d"] = pd.to_datetime(L["date"])
    t = t.copy()
    t["tk"], t["ok"] = t["team_name"].map(nk), t["opp_name"].map(nk)
    t["d"] = pd.to_datetime(t["game_date"])
    rows = []
    lk = {(r.hk, r.ak): [] for r in L.itertuples()}
    for r in L.itertuples():
        lk[(r.hk, r.ak)].append(r)
    for r in t.itertuples():
        hit = None
        for key, is_home in (((r.tk, r.ok), True), ((r.ok, r.tk), False)):
            for c in lk.get(key, []):
                if abs((c.d - r.d).days) <= 1:
                    hit = (c, is_home)
        if hit:
            c, is_home = hit
            sp = getattr(c, "spread_home", np.nan)
            rows.append({"game_id": r.game_id, "team_name": r.team_name,
                         "spread_close": sp if is_home else -sp,
                         "p_win_close": getattr(c, "p_home", np.nan) if is_home else 1 - getattr(c, "p_home", np.nan),
                         "total_close": getattr(c, "total", np.nan), "is_home": is_home})
    return t.merge(pd.DataFrame(rows), on=["game_id", "team_name"], how="left")


def regulars_change(pl: pd.DataFrame, unit: str, regular: float) -> pd.DataFrame:
    """Per player-game: change = actual - mean of previous 5 games; a regular averaged ``regular`` or more over those games."""
    pl = pl.sort_values(["player_key", "game_date", "game_id"]).copy()
    pl["prior5"] = pl.groupby("player_key", sort=False)[unit].transform(lambda s: s.shift(1).rolling(5, min_periods=3).mean())
    pl["change"] = pl[unit] - pl["prior5"]
    pl["regular"] = pl["prior5"] >= regular
    return pl


def summarise(pl: pd.DataFrame, tg: pd.DataFrame, thr: int, sport: str):
    reg = pl[pl["regular"] & pl["change"].notna()]
    lost = reg.groupby(["game_id", "team_name"])["change"].mean().rename("regulars_change_mean").reset_index()
    tg = tg.merge(lost, on=["game_id", "team_name"], how="left")
    tg["blowout"] = tg["margin"].abs() >= thr
    tg["won"] = tg["margin"] > 0
    key = "p_win_close" if sport == "nhl" else "spread_close"
    v = tg[key].abs() if sport != "nhl" else (tg[key] - 0.5).abs()
    bins = [0, 3, 6, 9, 12, 100] if sport != "nhl" else [0, 0.05, 0.1, 0.15, 0.5]
    tg["bucket"] = pd.cut(v, bins, include_lowest=True).astype(str).where(v.notna())
    fav = tg[(tg["spread_close"] < 0) if sport != "nhl" else (tg["p_win_close"] > 0.5)]
    b = fav.groupby("bucket").agg(favourite_team_games=("margin", "size"), favourite_win_rate=("won", "mean"),
                                  blowout_rate=("blowout", "mean"), regulars_change_mean=("regulars_change_mean", "mean")).reset_index()
    b["blowout_rate"] = b["blowout_rate"].round(3)
    m = reg.merge(tg[["game_id", "team_name", "margin", "blowout"]], on=["game_id", "team_name"])
    m["state"] = np.where(~m["blowout"], "close", np.where(m["margin"] > 0, "blowout_win", "blowout_loss"))
    pv = m.pivot_table(index=["player_key", "player"], columns="state", values="change", aggfunc=["mean", "count"]).reset_index()
    pv.columns = ["_".join([str(x) for x in c if x]) for c in pv.columns.values]
    for c in ("mean_close", "mean_blowout_win", "mean_blowout_loss", "count_close", "count_blowout_win", "count_blowout_loss"):
        if c not in pv:
            pv[c] = np.nan
    pv["n_blowouts"] = pv["count_blowout_win"].fillna(0) + pv["count_blowout_loss"].fillna(0)
    pv["ready"] = pv["n_blowouts"] >= 3
    return tg, b, pv


def load_nba_like(log: Path, sport: str, team_box: Path = None):
    if sport == "nba":
        d = pd.read_csv(log).rename(columns={"GAME_ID": "game_id", "GAME_DATE": "game_date", "PLAYER_ID": "player_key", "PLAYER_NAME": "player",
                                             "TEAM_NAME": "team_name", "MIN": "min", "PTS": "pts"})
    else:
        d = pd.read_csv(log).rename(columns={"date": "game_date", "athlete_id": "player_key", "player_name": "player"})
        tb = pd.read_csv(team_box, usecols=["game_id", "team_id", "team"]).drop_duplicates(["game_id", "team_id"]).rename(columns={"team": "team_name"})
        d = d.merge(tb, on=["game_id", "team_id"], how="inner")
        d = d[d.get("dnp", 0).fillna(0) == 0] if "dnp" in d else d
    d["game_id"] = d["game_id"].astype(str)
    d["player_key"] = d["player_key"].astype(str)
    d["min"] = pd.to_numeric(d["min"], errors="coerce")
    d["pts"] = pd.to_numeric(d["pts"], errors="coerce").fillna(0)
    d = d[d["min"] > 0]
    return d[["game_id", "game_date", "team_name", "player_key", "player", "min", "pts"]]


def load_nhl(stats: Path):
    d = pd.read_csv(stats)
    d = d[d["role"] == "skater"].copy()
    d["game_id"], d["game_date"], d["team_name"] = d["gamePk"].astype(str), d["date"].str[:10], d["team"]
    d["player_key"] = d["player_id"].astype(str)
    d["player"] = d["player"].astype(str)
    d["min"] = d["timeOnIce"].map(lambda v: int(str(v).split(":")[0]) + int(str(v).split(":")[1]) / 60 if ":" in str(v) else np.nan)
    d["pts"] = pd.to_numeric(d["goals"], errors="coerce").fillna(0)
    return d[["game_id", "game_date", "team_name", "player_key", "player", "min", "pts"]].dropna(subset=["min"])


def run_nfl(pack: Path):
    sch = pd.read_csv(pack / "schedules" / "schedules_games.csv.gz", low_memory=False)
    sch = sch[(sch["game_type"] == "REG") & sch["home_score"].notna()]
    rows = []
    for r in sch.itertuples():
        for team, opp, own, oth, home in ((r.home_team, r.away_team, r.home_score, r.away_score, True), (r.away_team, r.home_team, r.away_score, r.home_score, False)):
            sp = r.spread_line if home else -r.spread_line  # nflverse: positive = home favoured
            rows.append({"game_id": r.game_id, "game_date": r.gameday, "team_name": team, "opp_name": opp, "pts": own, "opp_pts": oth,
                         "margin": own - oth, "spread_close": -sp if pd.notna(sp) else np.nan, "total_close": r.total_line, "is_home": home,
                         "season": r.season, "week": r.week})
    tg = pd.DataFrame(rows)
    frames = []
    for p in sorted(glob.glob(str(pack / "snap_counts" / "snap_counts_*.csv.gz"))):
        s = pd.read_csv(p)
        s = s[(s["game_type"] == "REG") & (s["position"].isin(["QB", "RB", "WR", "TE", "T", "G", "C", "OL"]))]
        frames.append(s)
    s = pd.concat(frames)
    s["game_id"] = s["game_id"].astype(str)
    s = s.rename(columns={"team": "team_name", "offense_pct": "snap_pct", "pfr_player_id": "player_key"})
    s = s.merge(tg[["game_id", "game_date"]].drop_duplicates(), on="game_id", how="inner")
    return tg, s[["game_id", "game_date", "team_name", "player_key", "player", "snap_pct"]]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", required=True, choices=list(CFG))
    ap.add_argument("--closing-dir", type=Path)
    ap.add_argument("--player-log", type=Path, help="nba: player_logs.csv; ncaab: player_game_box_2027.csv; nhl: player_game_stats.csv")
    ap.add_argument("--team-box", type=Path, help="ncaab: team_game_box_2027.csv (gives team names)")
    ap.add_argument("--nfl-pack", type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args()
    cfg = CFG[a.sport]
    if a.sport == "nfl":
        tg, pl = run_nfl(a.nfl_pack)
        unit = "snap_pct"
    else:
        pl = load_nhl(a.player_log) if a.sport == "nhl" else load_nba_like(a.player_log, a.sport, a.team_box)
        tg = team_games_from_players(pl, "pts")
        lines = main_lines(a.closing_dir, a.sport)
        known = {nk(n) for n in tg["team_name"].unique()} if a.sport == "ncaab" else set()
        tg = join_market(tg, lines, prefix_map(lines, known) if known else {})
        unit = "min"
    pl = regulars_change(pl, unit, cfg["regular"])
    tg, buckets, players = summarise(pl, tg, cfg["thr"], a.sport)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    tg.drop(columns=[c for c in ("tk", "ok", "d") if c in tg]).to_csv(a.out_dir / f"blowout_games_{a.sport}.csv.gz", index=False, compression="gzip")
    buckets.to_csv(a.out_dir / f"blowout_buckets_{a.sport}.csv", index=False)
    players.to_csv(a.out_dir / f"blowout_players_{a.sport}.csv.gz", index=False, compression="gzip")
    priced = tg["spread_close"].notna().mean() if "spread_close" in tg else float("nan")
    print(f"[ok] {a.sport} team-games={len(tg)} priced={priced:.2f} blowouts={int(tg['blowout'].sum())} players={len(players)} ready={int(players['ready'].sum())}")
    print(buckets.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
