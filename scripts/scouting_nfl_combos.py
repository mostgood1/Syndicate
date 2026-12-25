#!/usr/bin/env python3
"""NFL scouting-note combinations, run exactly as docs/ai_context/scouting_nfl_combos_2026-12-25/PREREG.md.

Offline analysis of the nflverse pack on the laptop. Fit 2016-2021, choose 2022, secondary 2023-2025 (seen), primary test 2026 weeks 1-16 (fresh).
Out = final pregame injury report 'Out' (never actual inactives).
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

PACK = os.path.expanduser("~/nfl_history_pack")
YEARS = list(range(2016, 2027))
FIT = list(range(2016, 2022))
CHOOSE = [2022]
SEEN = [2023, 2024, 2025]
FRESH = [2026]
OL = {"OL", "T", "G", "C", "OT", "OG"}


def load_stats():
    cols = ["player_id", "player_display_name", "position", "season", "week", "season_type", "game_id", "team", "attempts", "sacks_suffered", "carries",
            "rushing_yards", "targets", "receiving_yards"]
    parts = []
    for y in YEARS:
        d = pd.read_csv(f"{PACK}/stats_player/stats_player_week_{y}.csv.gz", usecols=lambda c: c in cols + ["passing_yards"])
        d = d[d.season_type == "REG"]
        parts.append(d)
    d = pd.concat(parts, ignore_index=True)
    d = d[~((d.season == 2026) & (d.week > 16))]
    d = d.rename(columns={"attempts": "pass_att"})
    for c in ("pass_att", "sacks_suffered", "carries", "rushing_yards", "targets", "receiving_yards"):
        d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0)
    return d


def load_injuries():
    parts = []
    for y in YEARS:
        d = pd.read_csv(f"{PACK}/injuries/injuries_{y}.csv.gz", usecols=lambda c: c in ["season", "game_type", "team", "week", "gsis_id", "position", "report_status", "date_modified"])
        d = d[d.game_type == "REG"]
        if "date_modified" not in d:
            d["date_modified"] = ""
        parts.append(d)
    d = pd.concat(parts, ignore_index=True)
    d["date_modified"] = d.date_modified.fillna("").astype(str)
    d = d.sort_values(["season", "week", "team", "gsis_id", "date_modified"]).drop_duplicates(["season", "week", "team", "gsis_id"], keep="last")
    return d[d.report_status == "Out"]


def trailing(d, col, name):
    g = d.groupby(["season", "player_id"], sort=False)[col]
    d[name] = g.transform(lambda x: x.shift(1).rolling(6, min_periods=3).mean())
    d[name + "_incl"] = g.transform(lambda x: x.rolling(6, min_periods=3).mean())


def build():
    st = load_stats().sort_values(["season", "player_id", "week"]).reset_index(drop=True)
    for col, nm in (("targets", "tr_targets"), ("carries", "tr_carries"), ("pass_att", "tr_att"), ("receiving_yards", "tr_recy"), ("rushing_yards", "tr_rushy"), ("sacks_suffered", "tr_sacks")):
        trailing(st, col, nm)
    inj = load_injuries()
    out_by = {k: set(v) for k, v in inj.groupby(["season", "week", "team"]).gsis_id}
    ol_by = inj[inj.position.isin(OL)].groupby(["season", "week", "team"]).size().to_dict()
    sched = pd.read_csv(f"{PACK}/schedules/schedules_games.csv.gz", usecols=["game_id", "season", "week", "game_type", "home_team", "away_team", "home_score", "away_score", "spread_line", "total_line"])
    sched = sched[sched.game_type == "REG"]
    st = st.merge(sched[["game_id", "home_team", "away_team", "spread_line", "total_line"]], on="game_id", how="left")
    st["is_home"] = (st.team == st.home_team).astype(int)
    st["fav"] = np.where(st.is_home == 1, st.spread_line, -st.spread_line)
    # per team-week context from trailing numbers known before the week
    rows = []
    for (season, team), d in st.sort_values(["week"]).groupby(["season", "team"]):
        last = {}
        for wk, g in d.groupby("week", sort=True):
            out = out_by.get((season, wk, team), set())
            lst = pd.DataFrame([(p, v["pos"], v["t"], v["c"], v["a"]) for p, v in last.items()], columns=["pid", "pos", "t", "c", "a"])
            top5 = top2wr = rbs = []
            qb1 = None
            if len(lst):
                top5 = list(lst.sort_values("t", ascending=False).pid.head(5))
                wrte = lst[lst.pos.isin(["WR", "TE"])]
                top2wr = list(wrte.sort_values("t", ascending=False).pid.head(2))
                rbs = list(lst[lst.pos == "RB"].sort_values("c", ascending=False).pid.head(3))
                q = lst[lst.pos == "QB"].sort_values("a", ascending=False)
                qb1 = q.pid.iloc[0] if len(q) and q.a.iloc[0] > 5 else None
            rows.append(dict(season=season, week=wk, team=team, top5=top5, rb_rank=rbs, qb1=qb1,
                             n_out_top5=sum(p in out for p in top5), out_top2wr=int(sum(p in out for p in top2wr)),
                             out_top2wr_n=sum(p in out for p in top2wr), rb1_out=int(bool(rbs) and rbs[0] in out),
                             qb1_out=int(qb1 is not None and qb1 in out), n_ol_out=ol_by.get((season, wk, team), 0), has_hist=int(len(lst) > 0)))
            for r in g.itertuples():
                if pd.notna(r.tr_targets_incl) or pd.notna(r.tr_carries_incl) or pd.notna(r.tr_att_incl):
                    last[r.player_id] = dict(pos=r.position, t=r.tr_targets_incl if pd.notna(r.tr_targets_incl) else 0.0,
                                             c=r.tr_carries_incl if pd.notna(r.tr_carries_incl) else 0.0, a=r.tr_att_incl if pd.notna(r.tr_att_incl) else 0.0)
    tw = pd.DataFrame(rows)
    tw["out_top2wr_flag"] = (tw.out_top2wr_n >= 1).astype(int)
    st = st.merge(tw[["season", "week", "team", "top5", "rb_rank", "qb1", "n_out_top5", "out_top2wr_flag", "rb1_out", "n_ol_out", "has_hist"]], on=["season", "week", "team"], how="left")
    st["in_top5"] = [int(p in t) if isinstance(t, list) else 0 for p, t in zip(st.player_id, st.top5)]
    st["rb23"] = [int(isinstance(t, list) and len(t) > 1 and p in t[1:]) for p, t in zip(st.player_id, st.rb_rank)]
    st["is_qb1"] = (st.player_id == st.qb1).astype(int)
    st["two_out5"] = (st.n_out_top5 >= 2).astype(int)
    st["fav7"] = (st.fav >= 7).astype(int)
    st["dog7"] = (st.fav <= -7).astype(int)
    st["rb1_fav7"] = ((st.rb1_out == 1) & (st.fav7 == 1)).astype(int)
    st["wr_dog7"] = ((st.out_top2wr_flag == 1) & (st.dog7 == 1)).astype(int)
    st["two_ol"] = (st.n_ol_out >= 2).astype(int)
    # game table
    g = sched.merge(tw.rename(columns={"team": "home_team"})[["season", "week", "home_team", "out_top2wr_flag", "qb1_out"]].rename(columns={"out_top2wr_flag": "h_wr", "qb1_out": "h_qb"}), on=["season", "week", "home_team"], how="left")
    g = g.merge(tw.rename(columns={"team": "away_team"})[["season", "week", "away_team", "out_top2wr_flag", "qb1_out"]].rename(columns={"out_top2wr_flag": "a_wr", "qb1_out": "a_qb"}), on=["season", "week", "away_team"], how="left")
    g = g.dropna(subset=["home_score", "away_score", "spread_line", "total_line", "h_wr", "a_wr"])
    g = g[~((g.season == 2026) & (g.week > 16))]
    g["total_resid"] = g.home_score + g.away_score - g.total_line
    g["margin_resid"] = (g.home_score - g.away_score) - g.spread_line
    return st, g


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


def boot(num, den, gids):
    ug, inv = np.unique(gids, return_inverse=True)
    sn, sd = np.bincount(inv, num), np.bincount(inv, den)
    rng = np.random.default_rng(7)
    out = np.empty(1000)
    for i in range(1000):
        k = rng.integers(0, len(ug), len(ug))
        out[i] = 1 - sn[k].sum() / sd[k].sum()
    return np.percentile(out, 2.5), float((out <= 0).mean())


def player_combo(st, name, apply_col, singles, comb, outcome_cols):
    res = []
    for oc, base, primary in outcome_cols:
        x = st[(st[apply_col] == 1) & st[base].notna() & st.has_hist.notna()].copy()
        x["resid"] = x[oc] - x[base]
        X = lambda df, wc: np.column_stack([np.ones(len(df))] + [df[c].values.astype(float) for c in singles] + ([df[comb].values.astype(float)] if wc else []))
        sets = {k: x[x.season.isin(v)] for k, v in (("fit", FIT), ("choose", CHOOSE), ("seen", SEEN), ("fresh", FRESH))}
        aff = {k: v[v[comb] == 1] for k, v in sets.items()}
        row = {"combo": name, "outcome": oc, "primary": primary, **{f"n_{k}": len(v) for k, v in aff.items()}, "games_fresh": aff["fresh"].game_id.nunique()}
        if min(len(v) for v in aff.values()) < 5:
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
        for k in ("fresh", "seen"):
            df = aff[k]
            ec = np.abs(df.resid.values - X(df, True) @ wc)
            es = np.abs(df.resid.values - X(df, False) @ ws)
            row[f"mae_base_{k}"], row[f"mae_single_{k}"], row[f"mae_combo_{k}"] = np.abs(df.resid.values).mean(), es.mean(), ec.mean()
            row[f"improvement_{k}"] = 1 - ec.mean() / es.mean()
            if k == "fresh":
                row["lo"], row["p"] = boot(ec, es, df.game_id.values)
        row["improvement"] = row["improvement_fresh"]
        res.append(row)
    return res


def team_combo(g, name, flag, outcome, primary=True):
    g = g.copy()
    g["f"] = flag(g).astype(int)
    fit = g[g.season.isin(FIT + CHOOSE) & (g.f == 1)][outcome]
    shift = fit.mean() * len(fit) / (len(fit) + 30) if len(fit) else 0.0
    out = {"combo": name, "outcome": outcome, "primary": primary, "n_fit": len(fit), "shift": shift}
    for k, ss in (("fresh", FRESH), ("seen", SEEN)):
        t = g[g.season.isin(ss) & (g.f == 1)]
        out[f"n_{k}"] = len(t)
        if len(t) < 5:
            out[f"improvement_{k}"] = np.nan
            continue
        e0, e1 = t[outcome].values ** 2, (t[outcome].values - shift) ** 2
        out[f"improvement_{k}"] = 1 - e1.mean() / e0.mean()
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
    log = open(os.path.join(a.out_dir, "run_log.txt"), "w")

    def say(*x):
        s = " ".join(str(i) for i in x)
        print(s, flush=True)
        log.write(s + "\n")

    st, g = build()
    say("player-weeks", len(st), "games with lines+results+flags", len(g), g.groupby("season").size().to_dict())
    say("team-weeks with an Out row matched share (rb1_out/n_out_top5 > 0):", round(float((st.n_out_top5 > 0).mean()), 3))
    rows = []
    rows += player_combo(st, "1 two or more top-5 receivers out", "in_top5", ["n_out_top5"], "two_out5",
                         [("receiving_yards", "tr_recy", True), ("targets", "tr_targets", False)])
    rows += player_combo(st, "2 top RB out x favourite by 7+", "rb23", ["rb1_out", "fav7"], "rb1_fav7",
                         [("rushing_yards", "tr_rushy", True), ("carries", "tr_carries", False)])
    rows += player_combo(st, "3 top-2 WR/TE out x underdog by 7+", "is_qb1", ["out_top2wr_flag", "dog7"], "wr_dog7",
                         [("pass_att", "tr_att", True)])
    rows += player_combo(st, "6 two or more OL out", "is_qb1", ["n_ol_out"], "two_ol",
                         [("sacks_suffered", "tr_sacks", True)])
    rows.append(team_combo(g, "4 both teams missing a top-2 receiver: total vs closing total", lambda d: (d.h_wr == 1) & (d.a_wr == 1), "total_resid"))
    rows.append(team_combo(g, "5 home QB1 out, away not: margin vs closing spread", lambda d: (d.h_qb == 1) & (d.a_qb == 0), "margin_resid"))
    rows.append(team_combo(g, "4 both missing: margin (secondary)", lambda d: (d.h_wr == 1) & (d.a_wr == 1), "margin_resid", False))
    rows.append(team_combo(g, "5 home QB1 out: total (secondary)", lambda d: (d.h_qb == 1) & (d.a_qb == 0), "total_resid", False))
    df = pd.DataFrame(rows)
    prim = df.primary & df.p.notna()
    df["p_holm"] = np.nan
    df.loc[prim, "p_holm"] = holm(df.loc[prim, "p"].values)
    v = []
    for r in df.itertuples():
        if not r.primary:
            v.append("secondary (not graded)")
            continue
        team = r.combo[0] in "45"
        need_n, need_g = (60, 60) if team else (300, 100)
        if pd.isna(r.improvement) or r.n_fresh < need_n or r.games_fresh < need_g:
            v.append("THIN")
        elif r.improvement >= 0.02 and r.lo > 0 and r.p_holm < 0.05 and r.improvement_seen > 0:
            v.append("PASS")
        else:
            v.append("FAIL")
    df["verdict"] = v
    df.to_csv(os.path.join(a.out_dir, "combos.csv"), index=False)
    pd.set_option("display.width", 250)
    say(df[["combo", "outcome", "primary", "n_fit", "n_seen", "n_fresh", "games_fresh", "improvement_fresh", "improvement_seen", "lo", "p_holm", "verdict"]].to_string())
    log.close()


if __name__ == "__main__":
    sys.exit(main())
