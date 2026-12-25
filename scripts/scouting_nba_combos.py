#!/usr/bin/env python3
"""NBA scouting-note combinations, run exactly as docs/ai_context/scouting_nba_combos_2026-12-25/PREREG.md (with Amendment 1).

Offline analysis of laptop-built history files; nothing here touches the live app. Reads small CSVs, one process, well under 1 GB.
Question per combination: does a product term of two pregame flags reduce the error of a player's minutes on the player-games where both
flags are on, compared with a model that has the two flags only added? Fit 2023-24, choose on 2024-25 before 2025-02-01, test 2025-02-01 on.
"""
import argparse
import os
import re
import sys

import numpy as np
import pandas as pd

HIST = os.path.expanduser("~/nba_history")
SEASONS = ["2023_24", "2024_25"]
CHOOSE_END = pd.Timestamp("2025-02-01")


def norm(name):
    s = re.sub(r"[^a-z ]", "", str(name).lower().replace(".", "").replace("-", " "))
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", s)
    return " ".join(s.split())


def load_minutes():
    dates = pd.read_csv(f"{HIST}/stints_bulk/game_dates.csv")
    dates["date"] = pd.to_datetime(dates["date"])
    rows = []
    for s in SEASONS:
        flags = pd.read_csv(f"{HIST}/stints_bulk/game_flags_{s}.csv")
        ok = set(flags.loc[flags.lineup_ok.astype(str) == "True", "game_id"])
        st = pd.read_csv(f"{HIST}/stints_bulk/stints_{s}.csv.gz", usecols=["game_id", "team", "side", "dur_sec", "lineup"])
        st = st[st.game_id.isin(ok) & (st.game_id // 1_000_000 == 22)]
        st = st.assign(player_id=st.lineup.str.split(";")).explode("player_id")
        st["player_id"] = st.player_id.astype(int)
        m = st.groupby(["game_id", "team", "side", "player_id"], as_index=False).dur_sec.sum()
        m["minutes"] = m.dur_sec / 60.0
        pf = pd.read_csv(f"{HIST}/stints_bulk/stint_player_{s}.csv.gz", usecols=["game_id", "team", "player_id", "pf"])
        pf = pf.groupby(["game_id", "team", "player_id"], as_index=False).pf.sum()
        m = m.merge(pf, on=["game_id", "team", "player_id"], how="left").fillna({"pf": 0})
        m["season"] = s
        rows.append(m)
    m = pd.concat(rows, ignore_index=True)
    m = m.merge(dates[["game_id", "date"]], on="game_id", how="left")
    return m[m.date.notna()].drop(columns="dur_sec")


def add_priors(m):
    m = m.sort_values(["season", "player_id", "date", "game_id"]).copy()
    g = m.groupby(["season", "player_id"], sort=False)
    m["n_prior"] = g.cumcount()
    m["base"] = g.minutes.transform(lambda x: x.shift(1).rolling(10, min_periods=5).mean())
    pfs = g.pf.transform(lambda x: x.shift(1).rolling(10, min_periods=5).sum())
    mins = g.minutes.transform(lambda x: x.shift(1).rolling(10, min_periods=5).sum())
    m["pf36"] = pfs / mins * 36
    return m


def team_context(m):
    """Top-3 players by trailing-10 minutes known BEFORE each team-game, whether or not they play in it (an absent star stays on the list)."""
    m = m.sort_values(["season", "player_id", "date", "game_id"]).copy()
    m["mean10_incl"] = m.groupby(["season", "player_id"], sort=False).minutes.transform(lambda x: x.rolling(10, min_periods=5).mean())
    top = {}
    for (season, team), d in m.sort_values(["date", "game_id"]).groupby(["season", "team"]):
        last = {}
        for gid, g in d.groupby("game_id", sort=False):
            ranked = sorted(last.items(), key=lambda kv: -kv[1])
            top[(gid, team)] = [p for p, _ in ranked[:4]]
            for r in g[g.mean10_incl.notna()].itertuples():
                last[r.player_id] = r.mean10_incl
    return top


def injuries(m):
    names = pd.concat([pd.read_csv(f"{HIST}/stints_bulk/player_names_{y}.csv") for y in (2023, 2024)]).drop_duplicates("player_id")
    names["key"] = names.player_name.map(norm)
    key2id = names.drop_duplicates("key").set_index("key").player_id
    out = []
    for s in SEASONS:
        d = pd.read_csv(f"{HIST}/nba_injury_reports_{s}.csv.gz")
        d = d[d.status.astype(str).str.upper() == "OUT"].copy()
        d["rep"] = pd.to_datetime(d.report_et).dt.tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
        d["tip"] = pd.to_datetime(d.tip_utc, utc=True)
        d = d[d.rep <= d.tip]
        out.append(d)
    inj_all = pd.concat(out, ignore_index=True)
    # the final report per team-date that was published before that team's tip
    last = inj_all.groupby(["date", "team"]).rep.transform("max")
    inj = inj_all[inj_all.rep == last].copy()
    inj["pid"] = inj.player.map(norm).map(key2id)
    rate = inj.pid.notna().mean()
    inj["date"] = pd.to_datetime(inj.date)
    return inj.dropna(subset=["pid"]).astype({"pid": int}), rate


def build():
    m = add_priors(load_minutes())
    top = team_context(m)
    inj, rate = injuries(m)
    out_set = {(r.date, r.team): set() for r in inj[["date", "team"]].drop_duplicates().itertuples()}
    for r in inj.itertuples():
        out_set[(r.date, r.team)].add(r.pid)
    # team-level facts
    co = pd.read_csv(f"{HIST}/coaching/nba_coaching_team_game.csv.gz", usecols=["game_id", "team", "prior_rotation_len_10min", "prior_blowout_pull_sec", "n_prior_games"])
    m = m.merge(co, on=["game_id", "team"], how="left")
    # rest / travel by (game, team full name): use home/away side mapping through the game index
    rest = pd.read_csv(f"{HIST}/nba_rest_travel.csv.gz", usecols=["game_id", "team", "is_home", "is_b2b", "tz_shift_hours", "road_trip_game"], dtype={"game_id": str})
    rest["gid"] = rest.game_id.astype(int)
    rest["side"] = np.where(rest.is_home == 1, "home", "away")
    m = m.merge(rest[["gid", "side", "is_b2b", "tz_shift_hours", "road_trip_game"]], left_on=["game_id", "side"], right_on=["gid", "side"], how="left")
    lines = pd.read_csv(f"{HIST}/pbp/nba_game_lines_2019_20_to_2024_25.csv.gz", dtype={"game_id": str})
    lines = lines.dropna(subset=["game_id"])
    lines["gid"] = lines.game_id.astype(int)
    m = m.merge(lines[["gid", "home_expected_margin"]].drop_duplicates("gid"), left_on="game_id", right_on="gid", how="left", suffixes=("", "_l"))
    m["exp_margin"] = np.where(m.side == "home", m.home_expected_margin, -m.home_expected_margin)
    # injury flag: any of the team's top-3 prior-minutes players (not self) listed OUT that date
    flag = []
    for r in m[["game_id", "team", "date", "player_id"]].itertuples(index=False):
        t = [p for p in top.get((r.game_id, r.team), [])[:4] if p != r.player_id][:3]
        s = out_set.get((r.date, r.team), set())
        flag.append(int(any(p in s for p in t)))
    m["mate_out"] = flag
    m["has_report_day"] = [int((d, t) in out_set) for d, t in zip(m.date, m.team)]
    return m, rate


def holm(p):
    p = np.asarray(p, float)
    o = np.argsort(p)
    adj = np.empty_like(p)
    run = 0.0
    for rank, i in enumerate(o):
        run = max(run, (len(p) - rank) * p[i])
        adj[i] = min(1.0, run)
    return adj


def design(d, fa, fb, combo):
    cols = [np.ones(len(d)), d[fa].values.astype(float), d[fb].values.astype(float)]
    if combo:
        cols.append(d[fa].values.astype(float) * d[fb].values.astype(float))
    return np.column_stack(cols)


def ridge(X, y, a):
    P = np.eye(X.shape[1]) * a
    P[0, 0] = 0
    return np.linalg.solve(X.T @ X + P, X.T @ y)


def run_combo(name, d, fa, fb, extra_rows=None):
    d = d[(d.base >= 15) & (d.n_prior >= 5)].copy()
    if extra_rows is not None:
        d = d[extra_rows(d)]
    d["resid"] = d.minutes - d.base
    fit = d[d.season == "2023_24"]
    ch = d[(d.season == "2024_25") & (d.date < CHOOSE_END)]
    te = d[(d.season == "2024_25") & (d.date >= CHOOSE_END)]
    both = lambda x: x[(x[fa] == 1) & (x[fb] == 1)]
    res = {"combo": name, "n_fit": len(both(fit)), "n_choose": len(both(ch)), "n_test": len(both(te)), "games_test": both(te).game_id.nunique()}
    if min(len(both(fit)), len(both(ch)), len(both(te))) < 5:
        res.update(verdict="THIN", improvement=np.nan, lo=np.nan, p=np.nan)
        return res
    best = None
    for a in (0.0, 1.0, 10.0, 100.0, 1000.0):
        wc = ridge(design(fit, fa, fb, True), fit.resid.values, a)
        ws = ridge(design(fit, fa, fb, False), fit.resid.values, a)
        b = both(ch)
        e = np.abs(b.resid.values - design(b, fa, fb, True) @ wc).mean()
        if best is None or e < best[0]:
            best = (e, a, wc, ws)
    _, a, wc, ws = best
    t = both(te)
    ec = np.abs(t.resid.values - design(t, fa, fb, True) @ wc)
    es = np.abs(t.resid.values - design(t, fa, fb, False) @ ws)
    rel = 1 - ec.mean() / es.mean()
    rng = np.random.default_rng(7)
    gids = t.game_id.values
    ug, inv = np.unique(gids, return_inverse=True)
    sc = np.bincount(inv, ec)
    ss = np.bincount(inv, es)
    cnt = np.bincount(inv)
    draws = []
    for _ in range(1000):
        k = rng.integers(0, len(ug), len(ug))
        draws.append(1 - sc[k].sum() / ss[k].sum())
    draws = np.array(draws)
    # also the choose split's sign
    b = both(ch)
    ch_rel = 1 - np.abs(b.resid.values - design(b, fa, fb, True) @ wc).mean() / np.abs(b.resid.values - design(b, fa, fb, False) @ ws).mean()
    res.update(alpha=a, improvement=rel, lo=float(np.percentile(draws, 2.5)), p=float((draws <= 0).mean()), choose_improvement=ch_rel,
               mae_single=es.mean(), mae_combo=ec.mean(), mae_base=np.abs(t.resid.values).mean())
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    log = open(os.path.join(a.out_dir, "run_log.txt"), "w")

    def say(*x):
        s = " ".join(str(i) for i in x)
        print(s, flush=True)
        log.write(s + "\n")

    m, rate = build()
    say("rows", len(m), "injury name match rate", round(rate, 3))
    rot = m[(m.base >= 15) & (m.n_prior >= 5)]
    fit = rot[rot.season == "2023_24"]
    pull_cut = fit.drop_duplicates(["game_id", "team"]).query("n_prior_games >= 10").prior_blowout_pull_sec.quantile(1 / 3)
    pf_cut = fit.pf36.quantile(0.8)
    say("fixed cutoffs from 2023-24: early-pull third <=", round(pull_cut, 1), "s; foul-prone top quintile pf36 >=", round(pf_cut, 2))
    m["b2b"] = (m.is_b2b == 1).astype(int)
    m["close"] = (m.exp_margin.abs() <= 5).astype(int)
    m["short_rot"] = (m.prior_rotation_len_10min <= 8).astype(int)
    rot_cut = fit.drop_duplicates(["game_id", "team"]).query("n_prior_games >= 10").prior_rotation_len_10min.quantile(0.2)
    say("short-rotation cutoff as pre-registered: <= 8 minutes-players; 2023-24 bottom-quintile cutoff (amendment 2, exploratory) <=", round(rot_cut, 2))
    m["short_rot_q"] = (m.prior_rotation_len_10min <= rot_cut).astype(int)
    m["early_pull"] = (m.prior_blowout_pull_sec <= pull_cut).astype(int)
    m["fav10"] = (m.exp_margin >= 10).astype(int)
    m["dog10"] = (m.exp_margin <= -10).astype(int)
    m["foul_prone"] = (m.pf36 >= pf_cut).astype(int)
    m["travel"] = ((m.road_trip_game >= 3) | (m.tz_shift_hours.abs() >= 2)).astype(int)
    starters = lambda x: x.base >= 28
    valid_inj = lambda x: x.has_report_day == 1
    spec = [
        ("1 teammate out x back-to-back", "mate_out", "b2b", None),
        ("2 teammate out x close game", "mate_out", "close", None),
        ("3 short rotation x close game", "short_rot", "close", None),
        ("4 short rotation x back-to-back", "short_rot", "b2b", None),
        ("5 early-pull coach x big favourite (starters)", "early_pull", "fav10", starters),
        ("6 early-pull coach x big underdog (starters)", "early_pull", "dog10", starters),
        ("7 foul-prone x short rotation", "foul_prone", "short_rot", None),
        ("8 travel x back-to-back", "travel", "b2b", None),
        ("X3 short rotation (bottom quintile) x close game [amendment 2, exploratory]", "short_rot_q", "close", None),
        ("X4 short rotation (bottom quintile) x back-to-back [amendment 2, exploratory]", "short_rot_q", "b2b", None),
        ("X7 foul-prone x short rotation (bottom quintile) [amendment 2, exploratory]", "foul_prone", "short_rot_q", None),
    ]
    results = []
    for name, fa, fb, extra in spec:
        results.append(run_combo(name, m, fa, fb, extra))
    df = pd.DataFrame(results)
    df["p_holm"] = np.nan
    for fam in (df.combo.str.startswith("X"), ~df.combo.str.startswith("X")):
        ok = df.p.notna() & fam
        df.loc[ok, "p_holm"] = holm(df.loc[ok, "p"].values)
    verdict = []
    for r in df.itertuples():
        if pd.isna(r.improvement):
            verdict.append("THIN")
        elif r.n_test < 600 or r.games_test < 150:
            verdict.append("THIN")
        elif r.improvement >= 0.02 and r.lo > 0 and r.p_holm < 0.05 and r.choose_improvement > 0:
            verdict.append("PASS")
        else:
            verdict.append("FAIL")
    df["verdict"] = verdict
    df.to_csv(os.path.join(a.out_dir, "combos.csv"), index=False)
    say(df.drop(columns=[c for c in ["alpha"] if c in df]).to_string())
    log.close()


if __name__ == "__main__":
    sys.exit(main())
