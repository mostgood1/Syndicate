#!/usr/bin/env python3
"""NBA scouting-note combinations, pass 2, run exactly as docs/ai_context/scouting_nba_combos_2026-12-25/PREREG_PASS2.md.

Offline analysis of laptop-built history files. Fit 2019-20..2022-23, choose 2023-24, secondary 2024-25 (seen), primary test 2025-26 (fresh).
'Out' = a player in the team's top-4 by trailing-10 minutes (>= 20) who has no minutes in the game (box-score absence, assumed known before tip).
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HIST = os.path.expanduser("~/nba_history")
SEASONS = ["2019_20", "2020_21", "2021_22", "2022_23", "2023_24", "2024_25", "2025_26"]
FIT = ["2019_20", "2020_21", "2021_22", "2022_23"]
CHOOSE = ["2023_24"]
SEEN = ["2024_25"]
FRESH = ["2025_26"]
ESPN_REG_END = pd.Timestamp("2026-04-12")


def load_season(s, dates):
    flags = pd.read_csv(f"{HIST}/stints_bulk/game_flags_{s}.csv")
    ok = set(flags.loc[flags.lineup_ok.astype(str) == "True", "game_id"])
    st = pd.read_csv(f"{HIST}/stints_bulk/stints_{s}.csv.gz", usecols=["game_id", "team", "side", "dur_sec", "lineup", "pts_for"])
    st = st[st.game_id.isin(ok)]
    dd = pd.to_datetime(dates[dates.season == s].set_index("game_id").date)
    if s == "2025_26":
        st = st[st.game_id.map(dd) <= ESPN_REG_END]
    else:
        st = st[st.game_id // 1_000_000 == 22]
    pts = st.groupby(["game_id", "team", "side"], as_index=False).pts_for.sum()
    ex = st.assign(player_id=st.lineup.str.split(";")).explode("player_id")
    ex["player_id"] = ex.player_id.astype(int)
    m = ex.groupby(["game_id", "team", "side", "player_id"], as_index=False).dur_sec.sum()
    m["minutes"] = m.dur_sec / 60.0
    sp = pd.read_csv(f"{HIST}/stints_bulk/stint_player_{s}.csv.gz", usecols=["game_id", "team", "player_id", "fgm", "fg3m", "ftm", "reb", "ast"])
    sp = sp.groupby(["game_id", "team", "player_id"], as_index=False).sum()
    sp["points"] = 2 * (sp.fgm - sp.fg3m) + 3 * sp.fg3m + sp.ftm
    m = m.merge(sp[["game_id", "team", "player_id", "points", "reb", "ast"]], on=["game_id", "team", "player_id"], how="left")
    if s == "2025_26":
        m["ast"] = np.nan
    m["season"] = s
    m["date"] = pd.to_datetime(m.game_id.map(dd))
    pts["season"] = s
    pts["date"] = pd.to_datetime(pts.game_id.map(dd))
    return m.drop(columns="dur_sec"), pts


def add_priors(m):
    m = m.sort_values(["season", "player_id", "date", "game_id"]).copy()
    g = m.groupby(["season", "player_id"], sort=False)
    m["n_prior"] = g.cumcount()
    for c in ("minutes", "points", "reb", "ast"):
        m["base_" + c] = g[c].transform(lambda x: x.shift(1).rolling(10, min_periods=5).mean())
    m["mean10_incl"] = g.minutes.transform(lambda x: x.rolling(10, min_periods=5).mean())
    return m


def team_flags(m):
    """Per team-game: top-4 (trailing minutes known before the game, mean >= 20) players absent from the box score."""
    rows = {}
    present = m.groupby(["game_id", "team"]).player_id.apply(set)
    for (season, team), d in m.sort_values(["date", "game_id"]).groupby(["season", "team"]):
        last = {}
        for gid, g in d.groupby("game_id", sort=False):
            ranked = sorted(last.items(), key=lambda kv: -kv[1])[:4]
            here = present[(gid, team)]
            absent = [(p, v) for p, v in ranked if v >= 20 and p not in here]
            top2 = {p for p, _ in ranked[:2]}
            rows[(gid, team)] = (len(absent), int(any(p in top2 for p, _ in absent)))
            for r in g[g.mean10_incl.notna()].itertuples():
                last[r.player_id] = r.mean10_incl
    f = pd.DataFrame([(k[0], k[1], v[0], v[1]) for k, v in rows.items()], columns=["game_id", "team", "n_out_top4", "out_top2"])
    return f


def lines_table(dates):
    L = pd.read_csv(f"{HIST}/pbp/nba_game_lines_2019_20_to_2024_25.csv.gz", dtype={"game_id": str}).dropna(subset=["game_id"])
    L["game_id"] = L.game_id.astype(int)
    L = L[["game_id", "close_total", "home_expected_margin"]].drop_duplicates("game_id")
    E = pd.read_csv(f"{HIST}/pbp/nba_espn_closing_lines_2025_27.csv", usecols=["event_id", "close_total", "home_spread_close"])
    E = E.rename(columns={"event_id": "game_id"})
    E["home_expected_margin"] = -E.home_spread_close
    E = E[["game_id", "close_total", "home_expected_margin"]].drop_duplicates("game_id")
    return pd.concat([L, E], ignore_index=True)


def build():
    dates = pd.read_csv(f"{HIST}/stints_bulk/game_dates.csv")
    parts, tp = [], []
    for s in SEASONS:
        a, b = load_season(s, dates)
        parts.append(a)
        tp.append(b)
    m = add_priors(pd.concat(parts, ignore_index=True))
    tg = pd.concat(tp, ignore_index=True)
    # back-to-back from the dates themselves
    tg = tg.sort_values(["season", "team", "date", "game_id"])
    tg["b2b"] = ((tg.date - tg.groupby(["season", "team"]).date.shift(1)).dt.days == 1).astype(int)
    tf = team_flags(m)
    tg = tg.merge(tf, on=["game_id", "team"], how="left")
    L = lines_table(dates)
    home = tg[tg.side == "home"].merge(L, on="game_id", how="left")
    # team-side expected margin
    tg = tg.merge(L, on="game_id", how="left")
    tg["exp_margin"] = np.where(tg.side == "home", tg.home_expected_margin, -tg.home_expected_margin)
    co = pd.read_csv(f"{HIST}/coaching/nba_coaching_team_game.csv.gz", usecols=["game_id", "team", "prior_blowout_pull_sec", "n_prior_games"])
    tg = tg.merge(co, on=["game_id", "team"], how="left")
    m = m.merge(tg[["game_id", "team", "b2b", "n_out_top4", "out_top2", "exp_margin", "prior_blowout_pull_sec", "n_prior_games"]], on=["game_id", "team"], how="left")
    # game-level table
    h = tg[tg.side == "home"].set_index("game_id")
    a = tg[tg.side == "away"].set_index("game_id")
    g = pd.DataFrame({"season": h.season, "date": h.date, "home_pts": h.pts_for, "away_pts": a.pts_for, "home_out2": h.out_top2, "away_out2": a.out_top2,
                      "close_total": h.close_total, "home_expected_margin": h.home_expected_margin}).dropna()
    g["total_resid"] = g.home_pts + g.away_pts - g.close_total
    g["margin_resid"] = g.home_pts - g.away_pts - g.home_expected_margin
    return m, g.reset_index()


def holm(p):
    p = np.asarray(p, float)
    o = np.argsort(p)
    adj = np.empty_like(p)
    run = 0.0
    for rank, i in enumerate(o):
        run = max(run, (len(p) - rank) * p[i])
        adj[i] = min(1.0, run)
    return adj


def ridge(X, y, a):
    P = np.eye(X.shape[1]) * a
    P[0, 0] = 0
    return np.linalg.solve(X.T @ X + P, X.T @ y)


def boot(num, den, gids, seed=7):
    ug, inv = np.unique(gids, return_inverse=True)
    sn = np.bincount(inv, num)
    sd = np.bincount(inv, den)
    rng = np.random.default_rng(seed)
    out = np.empty(1000)
    for i in range(1000):
        k = rng.integers(0, len(ug), len(ug))
        out[i] = 1 - sn[k].sum() / sd[k].sum()
    return np.percentile(out, 2.5), float((out <= 0).mean())


def player_combo(m, name, singles, comb, outcome, restrict):
    d = m[(m.base_minutes >= 15) & (m.n_prior >= 5)]
    d = restrict(d).copy()
    res = []
    for oc in ("minutes", "points", "reb", "ast"):
        b = d["base_" + oc]
        x = d[b.notna() & d[oc].notna()].copy()
        x["resid"] = x[oc] - x["base_" + oc]

        def X(df, with_c):
            cols = [np.ones(len(df))] + [df[c].values.astype(float) for c in singles]
            if with_c:
                cols.append(df[comb].values.astype(float))
            return np.column_stack(cols)

        sets = {k: x[x.season.isin(v)] for k, v in (("fit", FIT), ("choose", CHOOSE), ("seen", SEEN), ("fresh", FRESH))}
        aff = {k: v[v[comb] == 1] for k, v in sets.items()}
        row = {"combo": name, "outcome": oc, "primary": oc == outcome, **{f"n_{k}": len(v) for k, v in aff.items()}, "games_fresh": aff["fresh"].game_id.nunique()}
        if min(len(aff["fit"]), len(aff["choose"]), len(aff["seen"]), len(aff["fresh"])) < 5:
            row["improvement"] = np.nan
            res.append(row)
            continue
        best = None
        for al in (0.0, 1.0, 10.0, 100.0, 1000.0):
            wc = ridge(X(sets["fit"], True), sets["fit"].resid.values, al)
            ws = ridge(X(sets["fit"], False), sets["fit"].resid.values, al)
            e = np.abs(aff["choose"].resid.values - X(aff["choose"], True) @ wc).mean()
            if best is None or e < best[0]:
                best = (e, al, wc, ws)
        _, al, wc, ws = best

        def errs(df):
            return np.abs(df.resid.values - X(df, True) @ wc), np.abs(df.resid.values - X(df, False) @ ws)

        for k in ("fresh", "seen"):
            ec, es = errs(aff[k])
            row[f"mae_single_{k}"] = es.mean()
            row[f"mae_combo_{k}"] = ec.mean()
            row[f"mae_base_{k}"] = np.abs(aff[k].resid.values).mean()
            row[f"improvement_{k}"] = 1 - ec.mean() / es.mean()
            if k == "fresh":
                row["lo"], row["p"] = boot(ec, es, aff[k].game_id.values)
        row["improvement"] = row["improvement_fresh"]
        res.append(row)
    return res


def team_combo(g, name, flag, outcome):
    g = g.copy()
    g["f"] = flag(g).astype(int)
    fit = g[g.season.isin(FIT + CHOOSE)]
    sh = fit[fit.f == 1][outcome]
    shift = sh.mean() * len(sh) / (len(sh) + 30) if len(sh) else 0.0
    out = {"combo": name, "outcome": outcome, "primary": True, "n_fit": len(sh), "shift": shift}
    for k, ss in (("fresh", FRESH), ("seen", SEEN)):
        t = g[g.season.isin(ss) & (g.f == 1)]
        out[f"n_{k}"] = len(t)
        if len(t) < 5:
            out[f"improvement_{k}"] = np.nan
            continue
        e0 = t[outcome].values ** 2
        e1 = (t[outcome].values - shift) ** 2
        out[f"improvement_{k}"] = 1 - e1.mean() / e0.mean()
        out[f"mse_line_{k}"] = e0.mean()
        if k == "fresh":
            out["lo"], out["p"] = boot(e1, e0, t.game_id.values)
    out["games_fresh"] = out["n_fresh"]
    out["improvement"] = out.get("improvement_fresh", np.nan)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    log = open(os.path.join(a.out_dir, "run_log_pass2.txt"), "w")

    def say(*x):
        s = " ".join(str(i) for i in x)
        print(s, flush=True)
        log.write(s + "\n")

    m, g = build()
    say("player-game rows", len(m), "games with line + result", len(g), g.groupby("season").size().to_dict())
    fitrows = m[m.season.isin(FIT)].drop_duplicates(["game_id", "team"])
    pull_cut = fitrows[fitrows.n_prior_games >= 10].prior_blowout_pull_sec.quantile(1 / 3)
    say("early-pull cutoff from fit seasons (seconds):", round(pull_cut, 1))
    m["two_out"] = (m.n_out_top4 >= 2).astype(int)
    m["b2b_out2"] = ((m.out_top2 == 1) & (m.b2b == 1)).astype(int)
    m["fav10"] = (m.exp_margin >= 10).astype(int)
    m["fav_b2b"] = ((m.fav10 == 1) & (m.b2b == 1)).astype(int)
    m["early_pull"] = (m.prior_blowout_pull_sec <= pull_cut).astype(int)
    m["pull_fav"] = ((m.early_pull == 1) & (m.fav10 == 1)).astype(int)
    allrows = lambda d: d
    starters = lambda d: d[d.base_minutes >= 28]
    rows = []
    rows += player_combo(m, "1 two or more top-4 teammates out", ["n_out_top4"], "two_out", "points", allrows)
    rows += player_combo(m, "2 top-2 teammate out x back-to-back", ["out_top2", "b2b"], "b2b_out2", "minutes", allrows)
    rows += player_combo(m, "3 big favourite x back-to-back (starters)", ["fav10", "b2b"], "fav_b2b", "minutes", starters)
    rows += player_combo(m, "4 early-pull coach x big favourite (starters)", ["early_pull", "fav10"], "pull_fav", "minutes", starters)
    t5 = team_combo(g, "5 both teams missing a top-2 player: total vs closing total", lambda d: (d.home_out2 == 1) & (d.away_out2 == 1), "total_resid")
    t6 = team_combo(g, "6 home missing top-2, away not: margin vs closing margin", lambda d: (d.home_out2 == 1) & (d.away_out2 == 0), "margin_resid")
    df = pd.DataFrame(rows + [t5, t6])
    # secondary outcomes for 5 and 6 (shown, not graded)
    sec = [dict(team_combo(g, "5 both missing: margin (secondary)", lambda d: (d.home_out2 == 1) & (d.away_out2 == 1), "margin_resid"), primary=False),
           dict(team_combo(g, "6 home missing: total (secondary)", lambda d: (d.home_out2 == 1) & (d.away_out2 == 0), "total_resid"), primary=False)]
    df = pd.concat([df, pd.DataFrame(sec)], ignore_index=True)
    prim = df.primary & df.p.notna()
    df["p_holm"] = np.nan
    df.loc[prim, "p_holm"] = holm(df.loc[prim, "p"].values)
    verdict = []
    for r in df.itertuples():
        if not r.primary:
            verdict.append("secondary (not graded)")
            continue
        team = r.combo[0] in "56"
        need_n, need_g = (150, 150) if team else (500, 150)
        if pd.isna(r.improvement) or r.n_fresh < need_n or r.games_fresh < need_g:
            verdict.append("THIN")
        elif r.improvement >= 0.02 and r.lo > 0 and r.p_holm < 0.05 and r.improvement_seen > 0:
            verdict.append("PASS")
        else:
            verdict.append("FAIL")
    df["verdict"] = verdict
    df.to_csv(os.path.join(a.out_dir, "combos_pass2.csv"), index=False)
    pd.set_option("display.width", 250)
    say(df[["combo", "outcome", "primary", "n_fit", "n_fresh", "games_fresh", "improvement_fresh", "improvement_seen", "lo", "p_holm", "verdict"]].to_string())
    log.close()


if __name__ == "__main__":
    sys.exit(main())
