#!/usr/bin/env python3
"""Matched-player tables for the Ask ticket conversation (NFL). Offline, one-off; the page reads only the small JSON it writes.

For each count/yard stat and position group: every player-game (regular season, 2018 on) with at least 3 earlier games in the history gets
`pre` = his mean of that stat over his previous 6 games (earlier games only, any season). Rows are cut into quantile bins of `pre`; each bin keeps
an even 300-value sample of what happened next. P(stat >= line) for a player is the share of his bin's sample at or above the line (the players
with a similar pre-game average). Held out: tables fitted on seasons up to 2024, scored on 2025 (reliability by predicted-chance band).
Also written: pair correlations of what each stat did against its own pre-game average (QB attempts vs receiver catches, carries vs attempts,
game total vs player), used to join legs of one ticket.  Usage: python scripts/build_ticket_tables.py [--pack ~/nfl_history_pack] [--out FILE]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import unicodedata

import numpy as np
import pandas as pd

STATS = {"rec": "receptions", "rec_yds": "receiving_yards", "car": "carries", "rush_yds": "rushing_yards",
         "att": "attempts", "pass_yds": "passing_yards", "pass_td": "passing_tds"}
POS_FOR = {"rec": ("WR", "TE", "RB"), "rec_yds": ("WR", "TE", "RB"), "car": ("RB", "QB", "WR"), "rush_yds": ("RB", "QB", "WR"),
           "att": ("QB",), "pass_yds": ("QB",), "pass_td": ("QB",)}
MIN_PRE = {"rec": 0.8, "rec_yds": 8, "car": 2.0, "rush_yds": 8, "att": 12, "pass_yds": 100, "pass_td": 0.3}
N_BINS, SAMPLE, PRIOR_GAMES, MIN_PRIOR = 12, 300, 6, 3


def nk(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()


def load(pack: str) -> pd.DataFrame:
    cols = ["player_id", "player_display_name", "position", "season", "week", "season_type", "team", "opponent_team", *STATS.values()]
    st = pd.concat([pd.read_csv(f, usecols=lambda c: c in cols) for f in sorted(glob.glob(f"{pack}/stats_player/stats_player_week_*.csv.gz"))], ignore_index=True)
    st = st[(st.season_type == "REG") & (st.season >= 2018)].copy()
    st = st.sort_values(["player_id", "season", "week"]).reset_index(drop=True)
    sch = pd.read_csv(f"{pack}/schedules/schedules_games.csv.gz", usecols=["season", "week", "home_team", "away_team", "total", "game_type"])
    sch = sch[sch.game_type == "REG"]
    g = pd.concat([sch.rename(columns={"home_team": "team"})[["season", "week", "team", "total"]], sch.rename(columns={"away_team": "team"})[["season", "week", "team", "total"]]])
    return st.merge(g, on=["season", "week", "team"], how="left")


def add_pre(st: pd.DataFrame, col: str) -> pd.DataFrame:
    g = st.groupby("player_id")[col]
    st[f"pre_{col}"] = g.transform(lambda s: s.shift().rolling(PRIOR_GAMES, min_periods=MIN_PRIOR).mean())
    return st


def sample(v: np.ndarray) -> list[float]:
    v = np.sort(v)
    return [round(float(x), 1) for x in np.quantile(v, (np.arange(SAMPLE) + 0.5) / SAMPLE)]


def fit_tables(st: pd.DataFrame, stat: str, col: str, through: int | None = None) -> dict:
    d = st[st.position.isin(POS_FOR[stat]) & st[f"pre_{col}"].notna() & (st[f"pre_{col}"] >= MIN_PRE[stat])]
    if through:
        d = d[d.season <= through]
    out = {}
    for pos in POS_FOR[stat]:
        x = d[d.position == pos]
        if len(x) < 400:
            continue
        edges = np.unique(np.quantile(x[f"pre_{col}"], np.linspace(0, 1, N_BINS + 1)))
        idx = np.clip(np.searchsorted(edges, x[f"pre_{col}"], side="right") - 1, 0, len(edges) - 2)
        bins = []
        for b in range(len(edges) - 1):
            y = x[col].to_numpy()[idx == b]
            if len(y) >= 60:
                bins.append({"lo": round(float(edges[b]), 3), "hi": round(float(edges[b + 1]), 3), "n": int(len(y)), "sample": sample(y)})
        out[pos] = {"edges": [round(float(e), 3) for e in edges], "bins": bins}
    return out


def p_at_least(tab: dict, pos: str, pre: float, line: float) -> tuple[float, int] | None:
    t = tab.get(pos)
    if not t or not t["bins"]:
        return None
    b = min(t["bins"], key=lambda b: 0 if b["lo"] <= pre <= b["hi"] else min(abs(pre - b["lo"]), abs(pre - b["hi"])))
    s = np.array(b["sample"])
    return float((s >= line).mean()), b["n"]


def held_out(st: pd.DataFrame) -> dict:
    res = {}
    for stat, col in STATS.items():
        tab = fit_tables(st, stat, col, through=2024)
        d = st[(st.season == 2025) & st.position.isin(POS_FOR[stat]) & st[f"pre_{col}"].notna() & (st[f"pre_{col}"] >= MIN_PRE[stat])]
        rows = []
        for r in d.itertuples():
            pre = getattr(r, f"pre_{col}")
            for line in {round(pre), max(1, round(pre * 0.7)), round(pre * 1.3)}:     # lines around his usual number
                p = p_at_least(tab, r.position, pre, line - 0.5 + 0.5)
                if p:
                    rows.append((p[0], float(getattr(r, col) >= line)))
        if not rows:
            continue
        a = np.array(rows)
        bands = []
        for lo, hi in ((0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.01)):
            m = (a[:, 0] >= lo) & (a[:, 0] < hi)
            if m.sum() >= 50:
                bands.append({"band": f"{int(lo*100)}-{min(int(hi*100),100)}%", "n": int(m.sum()), "said": round(float(a[m, 0].mean()), 3), "hit": round(float(a[m, 1].mean()), 3)})
        res[stat] = {"n": int(len(a)), "brier": round(float(((a[:, 0] - a[:, 1]) ** 2).mean()), 4), "bands": bands,
                     "max_gap": round(max((abs(b["said"] - b["hit"]) for b in bands), default=0), 3)}
    return res


def correlations(st: pd.DataFrame) -> dict:
    """Correlation of (result minus his own pre-game average) between roles of the same team-game."""
    for stat, col in STATS.items():
        st[f"r_{stat}"] = st[col] - st[f"pre_{col}"]
    key = ["season", "week", "team"]
    qb = st[(st.position == "QB") & st.pre_attempts.ge(15)].sort_values("attempts", ascending=False).drop_duplicates(key)[key + ["r_att", "r_pass_yds", "r_car"]].rename(columns={"r_att": "q_att", "r_pass_yds": "q_yds", "r_car": "q_car"})
    rb = st[(st.position == "RB") & st.pre_carries.ge(5)].sort_values("carries", ascending=False).drop_duplicates(key)[key + ["r_car", "r_rush_yds"]].rename(columns={"r_car": "b_car", "r_rush_yds": "b_yds"})
    wr = st[(st.position.isin(["WR", "TE"])) & st.pre_receptions.ge(2)]
    out = {}
    def c(a, b):
        m = a.notna() & b.notna()
        return round(float(np.corrcoef(a[m], b[m])[0, 1]), 3) if m.sum() > 200 else None
    j = wr.merge(qb, on=key)
    out["qb_att__rec"] = c(j.q_att, j.r_rec); out["qb_yds__rec_yds"] = c(j.q_yds, j.r_rec_yds)
    j = st[(st.position == "RB") & st.pre_carries.ge(5)].merge(qb, on=key)
    out["qb_att__car"] = c(j.q_att, j.r_car)
    j = wr.merge(rb, on=key); out["car__rec"] = c(j.b_car, j.r_rec)
    j2 = wr.merge(wr, on=key, suffixes=("", "_2")); j2 = j2[j2.player_id != j2.player_id_2]
    out["rec__rec_same_team"] = c(j2.r_rec, j2.r_rec_2)
    # player result vs the game's total points (the total is what the game did, not what was priced)
    wr2 = wr.dropna(subset=["total"]); out["game_total__rec"] = c(wr2.total, wr2.r_rec)
    q2 = st[(st.position == "QB") & st.pre_attempts.ge(15)].dropna(subset=["total"]); out["game_total__att"] = c(q2.total, q2.r_att)
    r2 = st[(st.position == "RB") & st.pre_carries.ge(5)].dropna(subset=["total"]); out["game_total__car"] = c(r2.total, r2.r_car)
    return out


def player_form(st: pd.DataFrame) -> dict:
    """Last-6-games mean and raw values per player still active (a game in the last 3 weeks of data). Refresh weekly with the stats files."""
    last_key = (int(st.season.max()), int(st.loc[st.season == st.season.max(), "week"].max()))
    out = {}
    for pid, g in st.groupby("player_id"):
        g = g.sort_values(["season", "week"])
        k = (int(g.season.iloc[-1]), int(g.week.iloc[-1]))
        if k[0] != last_key[0] or k[1] < last_key[1] - 2 or g.position.iloc[-1] not in ("QB", "RB", "WR", "TE"):
            continue
        t = g.tail(PRIOR_GAMES)
        out[nk(g.player_display_name.iloc[-1])] = {"name": g.player_display_name.iloc[-1], "team": g.team.iloc[-1], "pos": g.position.iloc[-1], "games": int(len(t)),
                                                    "thru": f"{k[0]} wk {k[1]}",
                                                    "pre": {stat: round(float(t[col].mean()), 2) for stat, col in STATS.items()},
                                                    "last": {stat: [float(x) for x in t[col].tolist()] for stat, col in STATS.items()}}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--pack", default=os.path.expanduser("~/nfl_history_pack"))
    ap.add_argument("--out", default="syndicate/features/scenario/data/ticket_tables_nfl.json"); a = ap.parse_args()
    st = load(a.pack)
    for col in STATS.values():
        st = add_pre(st, col)
    tables = {stat: fit_tables(st, stat, col) for stat, col in STATS.items()}
    rep = held_out(st)
    corr = correlations(st)
    doc = {"built": pd.Timestamp.now(tz="UTC").isoformat(), "seasons": [int(st.season.min()), int(st.season.max())], "min_prior_games": MIN_PRIOR, "prior_games": PRIOR_GAMES,
           "note": "P(stat >= line) = share of matched players' next games (similar pre-game average, same position) at or above the line. Conditional on the player playing.",
           "tables": tables, "held_out_2025": rep, "correlations": corr}
    form = player_form(st)
    with open(os.path.join(os.path.dirname(a.out), "nfl_player_form.json"), "w") as fh:
        json.dump({"built": doc["built"], "thru": f"{int(st.season.max())} wk {int(st.loc[st.season == st.season.max(), 'week'].max())}", "players": form}, fh, separators=(",", ":"))
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    print(os.path.getsize(a.out), "bytes")
    print(json.dumps({k: {"n": v["n"], "brier": v["brier"], "max_gap": v["max_gap"], "bands": v["bands"]} for k, v in rep.items()}, indent=0)[:3000])
    print(corr)


if __name__ == "__main__":
    main()
