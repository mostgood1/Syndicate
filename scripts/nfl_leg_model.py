"""NFL player-stat distribution features (our data only, no price). One row per player-game from weekly stats 2018-2026; every feature uses games BEFORE
that game (earlier weeks, and earlier games of the same season), plus pregame-knowable items: home, rest, roof/surface, the player's injury-report status
for that week. The spread/total in the schedule file are CLOSING LINES and are NOT used. Temp/wind are actual weather and only enter as `leak_` columns."""
from __future__ import annotations
import glob, os, re, unicodedata
import numpy as np, pandas as pd

PACK = os.path.expanduser("~/nfl_history_pack")
STATS = {"Receiving Yards": "receiving_yards", "Receptions": "receptions", "Rushing Yards": "rushing_yards", "Passing Yards": "passing_yards",
         "Passing TDs": "passing_tds", "Rushing Attempts": "carries", "Passing Attempts": "attempts", "Interceptions": "passing_interceptions"}
VOL = ["targets", "carries", "attempts", "receptions", "receiving_yards", "rushing_yards", "passing_yards", "passing_tds", "passing_interceptions", "completions"]
INJ = {"out": 3, "doubtful": 2, "questionable": 1}


def nk(name):
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()


def load():
    st = pd.concat([pd.read_csv(f, usecols=lambda c: c in {"player_id", "player_display_name", "position", "season", "week", "season_type", "team", "opponent_team", "target_share", "air_yards_share", "wopr"} | set(VOL))
                    for f in sorted(glob.glob(f"{PACK}/stats_player/stats_player_week_*.csv.gz"))], ignore_index=True)
    st = st[st.season_type == "REG"].rename(columns={"player_display_name": "name"}); st["key"] = st["name"].map(nk)
    sc = pd.concat([pd.read_csv(f, usecols=["season", "week", "player", "team", "offense_pct"]) for f in sorted(glob.glob(f"{PACK}/snap_counts/snap_counts_*.csv.gz"))])
    sc["key"] = sc.player.map(nk); sc = sc.drop_duplicates(["season", "week", "key", "team"])
    st = st.merge(sc[["season", "week", "key", "team", "offense_pct"]], on=["season", "week", "key", "team"], how="left")
    sch = pd.read_csv(f"{PACK}/schedules/schedules_games.csv.gz", usecols=["season", "week", "gameday", "away_team", "home_team", "away_rest", "home_rest", "roof", "surface", "temp", "wind", "game_type", "away_qb_name", "home_qb_name"])
    sch = sch[(sch.game_type == "REG") & (sch.season >= 2018)]
    inj = pd.concat([pd.read_csv(f, usecols=["season", "week", "gsis_id", "report_status", "practice_status"]) for f in sorted(glob.glob(f"{PACK}/injuries/injuries_*.csv.gz"))])
    inj["inj"] = inj.report_status.str.lower().map(INJ).fillna(0); inj = inj.groupby(["season", "week", "gsis_id"], as_index=False).inj.max()
    return st, sch, inj


def features(st, sch, inj):
    home = sch.rename(columns={"home_team": "team", "away_team": "opp", "home_rest": "rest"}).assign(home=1)[["season", "week", "team", "opp", "gameday", "rest", "home", "roof", "surface", "temp", "wind"]]
    away = sch.rename(columns={"away_team": "team", "home_team": "opp", "away_rest": "rest"}).assign(home=0)[["season", "week", "team", "opp", "gameday", "rest", "home", "roof", "surface", "temp", "wind"]]
    g = pd.concat([home, away])
    st = st.merge(g, on=["season", "week", "team"], how="inner").merge(inj.rename(columns={"gsis_id": "player_id"}), on=["season", "week", "player_id"], how="left")
    st["inj"] = st.inj.fillna(0); st["dome"] = st.roof.isin(["dome", "closed"]).astype(int)
    st = st.sort_values(["player_id", "gameday"]).reset_index(drop=True)
    # team-level: what each defense allowed (per game) and each offense's volume, as of before the game
    tot = st.groupby(["season", "week", "gameday", "team", "opp"], as_index=False)[["passing_yards", "rushing_yards", "attempts", "carries", "receptions", "receiving_yards", "passing_tds", "targets"]].sum()
    tot = tot.sort_values("gameday")
    allow = {}; vol = {}
    for r in tot.itertuples():
        allow.setdefault(r.opp, []).append((r.gameday, r.passing_yards, r.rushing_yards, r.receptions, r.receiving_yards, r.passing_tds))   # opp's defence allowed r.team's totals... stored under the DEFENCE: r.opp
        vol.setdefault(r.team, []).append((r.gameday, r.attempts, r.carries))
    out = []
    for pid, grp in st.groupby("player_id", sort=False):
        grp = grp.sort_values("gameday"); hist = []
        for r in grp.itertuples():
            row = {"player_id": pid, "key": r.key, "name": r.name, "pos": r.position, "season": r.season, "week": r.week, "date": r.gameday, "team": r.team, "opp": r.opp,
                   "home": r.home, "rest": r.rest, "dome": r.dome, "inj": r.inj, "leak_temp": r.temp, "leak_wind": r.wind}
            prior = [h for h in hist if h["gameday"] < r.gameday]
            row["n_prior"] = len(prior)
            if len(prior) >= 3:
                for v in VOL:
                    a = np.array([h[v] for h in prior], float)
                    row[f"{v}_3"] = a[-3:].mean(); row[f"{v}_6"] = a[-6:].mean(); row[f"{v}_17"] = a[-17:].mean(); row[f"{v}_sd8"] = a[-8:].std()
                    cur = [h[v] for h in prior if h["season"] == r.season]; row[f"{v}_szn"] = float(np.mean(cur)) if cur else np.nan
                for v in ("target_share", "wopr", "air_yards_share", "offense_pct"):
                    a = np.array([h[v] for h in prior][-4:], float); row[f"{v}_4"] = np.nanmean(a) if np.isfinite(a).any() else np.nan
                row["games_missed_recent"] = float((pd.Timestamp(r.gameday) - pd.Timestamp(prior[-1]["gameday"])).days > 10)
                al = [x for x in allow.get(r.opp, []) if x[0] < r.gameday][-8:]
                if len(al) >= 3:
                    row.update({"opp_allow_pass": np.mean([x[1] for x in al]), "opp_allow_rush": np.mean([x[2] for x in al]), "opp_allow_rec": np.mean([x[3] for x in al]), "opp_allow_pyds": np.mean([x[4] for x in al]), "opp_allow_ptd": np.mean([x[5] for x in al])})
                vo = [x for x in vol.get(r.team, []) if x[0] < r.gameday][-6:]
                if len(vo) >= 3:
                    row.update({"team_att6": np.mean([x[1] for x in vo]), "team_car6": np.mean([x[2] for x in vo])})
            for s in STATS.values():
                row[f"y_{s}"] = getattr(r, s)
            out.append(row)
            hist.append({"gameday": r.gameday, "season": r.season, "target_share": r.target_share, "wopr": r.wopr, "air_yards_share": r.air_yards_share,
                         "offense_pct": r.offense_pct, **{v: getattr(r, v) for v in VOL}})
    F = pd.DataFrame(out)
    F["pos_code"] = F.pos.map({"QB": 0, "RB": 1, "WR": 2, "TE": 3}).fillna(4)
    return F
