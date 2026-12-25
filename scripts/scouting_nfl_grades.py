#!/usr/bin/env python3
"""NFL scouting-note grades, run exactly as written in .syndicate/scouting_nfl_prereg_2026-12-25.md (PR 453).

N1  coaching tendency: does a coach's own history (shrunk toward the league) beat BOTH the league average of that season
    and the team's own last 8 games, on pass rate, plays, fourth-down go rate by situation, and pace when leading by 8+?
    Grade B: does the implied points shift add to the closing total (leave-one-season-out, 2016-2025)?
N2  teammate absent: when a main teammate is Out on the final pregame report, does the without-teammate share of targets
    (or carries) beat the player's last-4 and season-to-date averages, with the ACTUAL team attempts in every arm?

Splits: shrinkage fitted on 2016-2020, chosen on 2021, tested on 2022-2025 with no refit; 2026 weeks 1-16 reported apart.
Reads ~/nfl_history_pack (nflverse files already on disk). No network, no AI. Writes a markdown report and a small CSV.
usage: python scripts/scouting_nfl_grades.py --pack ~/nfl_history_pack --out-dir <dir>
"""
import argparse, os, sys
import numpy as np
import pandas as pd

K_GRID = [1, 2, 4, 8, 16, 32, 64]
KN2_GRID = [25, 50, 100, 200, 400, 800, 1600]
FIT, CHOOSE, TEST = range(2016, 2021), [2021], range(2022, 2026)
LOG = []

def say(*a):
    s = " ".join(str(x) for x in a); LOG.append(s); print(s, flush=True)

# ---------------------------------------------------------------- loading
PBP_COLS = ["game_id", "play_id", "game_date", "season", "season_type", "week", "home_team", "away_team", "home_coach", "away_coach", "posteam",
            "posteam_type", "defteam", "down", "ydstogo", "yardline_100", "qtr", "game_seconds_remaining", "total_home_score", "total_away_score",
            "play_type", "qb_kneel", "qb_spike", "qb_scramble", "two_point_attempt", "receiver_player_id", "rusher_player_id", "receiver", "rusher"]

def load_pbp(pack, y):
    d = pd.read_csv(f"{pack}/pbp/play_by_play_{y}.csv.gz", usecols=lambda c: c in PBP_COLS, low_memory=False)
    d["season"] = y
    return d

def bucket4(d):
    dist = pd.cut(d.ydstogo, [-1, 1, 3, 6, 100], labels=["d1", "d2_3", "d4_6", "d7p"]).astype(str)
    zone = pd.cut(d.yardline_100, [-1, 20, 40, 50, 100], labels=["inside20", "opp40_21", "mid", "own"]).astype(str)
    return dist + "|" + zone

def team_tables(d):
    """per team-game outcomes and fourth-down situations for one season of plays"""
    d = d[(d.season_type == "REG")].copy()
    d["coach_p"] = np.where(d.posteam_type == "home", d.home_coach, d.away_coach)
    rp = d[d.posteam.notna() & d.play_type.isin(["pass", "run"]) & (d.qb_kneel != 1) & (d.qb_spike != 1) & (d.two_point_attempt != 1)]
    g = rp.groupby(["game_id", "posteam"]).agg(coach=("coach_p", "first"), date=("game_date", "first"), season=("season", "first"), week=("week", "first"),
                                                plays=("play_id", "size"), passes=("play_type", lambda s: (s == "pass").sum())).reset_index()
    g["pass_rate"] = g.passes / g.plays
    # lead-by-8+ pace: plays per minute while leading by 8 or more
    rows = []
    for gid, x in d.sort_values(["game_id", "play_id"]).groupby("game_id", sort=False):
        x = x[x.game_seconds_remaining.notna() & x.total_home_score.notna()]
        if len(x) < 20: continue
        gsr = x.game_seconds_remaining.values; dt = np.r_[gsr[:-1] - gsr[1:], np.nan]
        ok = (dt > 0) & (dt <= 90)
        lead_h = (x.total_home_score - x.total_away_score).values
        home, away = x.home_team.iloc[0], x.away_team.iloc[0]
        for team, lead in ((home, lead_h), (away, -lead_h)):
            ahead = lead >= 8
            mins = dt[ok & ahead].sum() / 60
            m = x[(x.posteam == team) & x.play_type.isin(["pass", "run"]) & (x.qb_kneel != 1) & (x.qb_spike != 1)]
            n = int(((m.total_home_score - m.total_away_score) * (1 if team == home else -1) >= 8).sum())
            rows.append((gid, team, mins, n))
    lead = pd.DataFrame(rows, columns=["game_id", "posteam", "lead8_min", "lead8_plays"])
    g = g.merge(lead, on=["game_id", "posteam"], how="left")
    g["pace_lead8"] = np.where(g.lead8_min >= 8, g.lead8_plays / g.lead8_min, np.nan)
    f = d[d.posteam.notna() & (d.down == 4) & d.play_type.isin(["pass", "run", "punt", "field_goal"]) & (d.qb_kneel != 1) & (d.qb_spike != 1)].copy()
    f["bucket"] = bucket4(f); f["go"] = f.play_type.isin(["pass", "run"]).astype(int)
    f = f[["game_id", "posteam", "coach_p", "game_date", "season", "bucket", "go"]].rename(columns={"coach_p": "coach", "game_date": "date"})
    return g, f

# ---------------------------------------------------------------- statistics helpers
def boot_improvement(d, cl, B=1000, seed=7):
    """d: per-row error difference (baseline minus claim); cl: cluster id. Returns mean, lower 2.5%, one-sided p (share <= 0)."""
    d = np.asarray(d, float); cl = np.asarray(cl)
    u, inv = np.unique(cl, return_inverse=True)
    s = np.bincount(inv, weights=d); n = np.bincount(inv).astype(float)
    rng = np.random.default_rng(seed); idx = rng.integers(0, len(u), size=(B, len(u)))
    means = s[idx].sum(1) / n[idx].sum(1)
    return d.mean(), float(np.percentile(means, 2.5)), float((means <= 0).mean())

def holm(ps, alpha=0.05):
    order = np.argsort(ps); m = len(ps); out = [None] * m; stop = False
    for rank, i in enumerate(order):
        thr = alpha / (m - rank)
        if stop or ps[i] > thr: stop = True; out[i] = False
        else: out[i] = True
    return out

def shrink_pred(m_coach, n, m_league, k):
    return (n * m_coach + k * m_league) / (n + k)

# ---------------------------------------------------------------- N1
def prior_stats(g, stat, min_prior=8):
    """expanding career mean and count of the coach's EARLIER-dated games (strictly earlier date), league expanding mean of earlier dates,
    team last-8 mean, league season mean. Row order is date-sorted; ties on date cannot occur for one coach."""
    g = g.sort_values(["date", "game_id", "posteam"]).reset_index(drop=True)
    v = g[stat]
    g["_v0"] = v.fillna(0); g["_ok"] = v.notna().astype(int)
    g["c_n_all"] = g.groupby("coach").cumcount()
    g["c_sum"] = g.groupby("coach")._v0.cumsum() - g._v0; g["c_n"] = g.groupby("coach")._ok.cumsum() - g._ok
    # league expanding mean over strictly earlier DATES
    by_date = g.groupby("date")[["_v0", "_ok"]].sum().sort_index(); cs = by_date.cumsum().shift(1).fillna(0)
    g["l_sum"] = g.date.map(cs._v0); g["l_n"] = g.date.map(cs._ok)
    g["league_prior"] = g.l_sum / g.l_n.replace(0, np.nan)
    g["coach_prior"] = g.c_sum / g.c_n.replace(0, np.nan)
    g["season_mean"] = g.groupby("season")[stat].transform("mean")
    g = g.sort_values(["posteam", "date"]); r = g.groupby("posteam")[stat].transform(lambda s: s.shift(1).rolling(8, min_periods=3).mean())
    g["last8"] = r
    return g

def run_n1(tg, fd, tot_close):
    res = {}; md = []
    stats = [("pass_rate", "1. pass rate", 1500), ("plays", "2. offensive plays", 1500), ("pace_lead8", "4. plays per minute leading by 8+", 800)]
    tables = {}
    for stat, label, nmin in stats:
        g = prior_stats(tg, stat)
        g = g[g.c_n_all >= 8]                               # fewer than 8 prior games as head coach: no note
        g = g[g[stat].notna() & g.coach_prior.notna() & g.league_prior.notna() & g.last8.notna() & g.season_mean.notna()].copy()
        def mae(df, k):
            pred = shrink_pred(df.coach_prior, df.c_n, df.league_prior, k); return (pred - df[stat]).abs().mean()
        fitm = {k: mae(g[g.season.isin(FIT)], k) for k in K_GRID}
        top3 = sorted(fitm, key=fitm.get)[:3]
        chm = {k: mae(g[g.season.isin(CHOOSE)], k) for k in top3}
        k = min(chm, key=chm.get)
        say(f"N1 {label}: fit MAE by k {dict((a, round(b, 4)) for a, b in fitm.items())}; top3 {top3}; 2021 MAE {dict((a, round(b, 4)) for a, b in chm.items())}; chosen k={k}")
        g["claim"] = shrink_pred(g.coach_prior, g.c_n, g.league_prior, k)
        g["err_claim"] = (g.claim - g[stat]).abs(); g["err_lg"] = (g.season_mean - g[stat]).abs(); g["err_l8"] = (g.last8 - g[stat]).abs()
        tables[stat] = (g, k)
        for name, sel in (("test 2022-2025", g.season.isin(TEST)), ("2026 wk1-16 (separate)", g.season == 2026), ("2021 (choose)", g.season.isin(CHOOSE)), ("2016-2020 (fit)", g.season.isin(FIT))):
            x = g[sel]
            if len(x) < 30: md.append(f"| {label} | {name} | {len(x)} | n/a |"); continue
            row = dict(stat=label, split=name, n=len(x), mae_claim=x.err_claim.mean(), mae_league=x.err_lg.mean(), mae_last8=x.err_l8.mean())
            for b, col in (("league", "err_lg"), ("last8", "err_l8")):
                m, lo, p = boot_improvement(x[col] - x.err_claim, x.game_id)
                row[f"rel_vs_{b}"] = m / x[col].mean(); row[f"lo_vs_{b}"] = lo; row[f"p_vs_{b}"] = p
            row["games"] = x.game_id.nunique(); res[(stat, name)] = row
    # stat 3: fourth-down go rate
    f = fd.sort_values(["date"]).copy()
    f["season"] = f.season.astype(int)
    # per coach-game-bucket counts
    cg = f.groupby(["coach", "game_id", "date", "season", "posteam", "bucket"]).go.agg(["sum", "count"]).reset_index().sort_values(["date"])
    # league expanding by bucket over strictly earlier dates
    lb = cg.groupby(["bucket", "date"])[["sum", "count"]].sum().groupby(level=0).cumsum()
    lb_prior = lb.groupby(level=0).shift(1)
    cg = cg.merge(lb_prior.reset_index().rename(columns={"sum": "ls", "count": "lc"}), on=["bucket", "date"], how="left")
    cg["ls"] = cg.ls.fillna(0); cg["lc"] = cg.lc.fillna(0)
    # careful: shift(1) within bucket gives the previous DATE row of that bucket only; recompute as cumulative strictly-before using date ordering
    allb = f.groupby(["bucket", "date"]).go.agg(["sum", "count"]).reset_index().sort_values(["bucket", "date"])
    allb["cs"] = allb.groupby("bucket")["sum"].cumsum() - allb["sum"]; allb["cc"] = allb.groupby("bucket")["count"].cumsum() - allb["count"]
    cg = cg.drop(columns=["ls", "lc"]).merge(allb[["bucket", "date", "cs", "cc"]], on=["bucket", "date"], how="left")
    cg = cg.sort_values(["coach", "bucket", "date"])
    cg["cs_c"] = cg.groupby(["coach", "bucket"])["sum"].cumsum() - cg["sum"]; cg["cc_c"] = cg.groupby(["coach", "bucket"])["count"].cumsum() - cg["count"]
    # team last 8 games: bucket counts of the team's previous 8 games
    games = f[["posteam", "game_id", "date"]].drop_duplicates().sort_values(["posteam", "date"])
    games["gi"] = games.groupby("posteam").cumcount()
    cg = cg.merge(games, on=["posteam", "game_id", "date"], how="left")
    pivot = cg.set_index(["posteam", "bucket", "gi"])[["sum", "count"]]
    last8 = {}
    for (team, b), x in cg.groupby(["posteam", "bucket"]):
        s = x.set_index("gi")[["sum", "count"]]
        for gi in games[games.posteam == team].gi:
            w = s[(s.index < gi) & (s.index >= gi - 8)]; last8[(team, b, gi)] = (w["sum"].sum(), w["count"].sum()) if gi >= 8 else (np.nan, np.nan)
    cg["l8s"] = [last8.get((t, b, g), (np.nan, np.nan))[0] for t, b, g in zip(cg.posteam, cg.bucket, cg.gi)]
    cg["l8c"] = [last8.get((t, b, g), (np.nan, np.nan))[1] for t, b, g in zip(cg.posteam, cg.bucket, cg.gi)]
    coach_games = cg.groupby("coach").game_id.transform("nunique")
    f2 = f.merge(cg[["coach", "game_id", "bucket", "cs", "cc", "cs_c", "cc_c", "l8s", "l8c", "gi"]], on=["coach", "game_id", "bucket"], how="left")
    seas = f.groupby(["season", "bucket"]).go.mean().rename("season_rate"); f2 = f2.merge(seas.reset_index(), on=["season", "bucket"], how="left")
    f2["lg_rate"] = (f2.cs / f2.cc.replace(0, np.nan))
    # coach eligibility: 8+ prior games as head coach in the data
    gcount = tg.sort_values("date").assign(cn=lambda x: x.groupby("coach").cumcount())[["game_id", "posteam", "cn"]]
    f2 = f2.merge(gcount, on=["game_id", "posteam"], how="left"); f2 = f2[(f2.cn >= 8) & f2.lg_rate.notna() & f2.l8c.notna() & f2.season_rate.notna()].copy()
    def ll(p, y): p = np.clip(p, 0.02, 0.98); return -(y * np.log(p) + (1 - y) * np.log(1 - p))
    def pred(df, k): return (df.cs_c + k * df.lg_rate) / (df.cc_c + k)
    fitl = {k: ll(pred(f2[f2.season.isin(FIT)], k), f2[f2.season.isin(FIT)].go).mean() for k in K_GRID}
    top3 = sorted(fitl, key=fitl.get)[:3]; chl = {k: ll(pred(f2[f2.season.isin(CHOOSE)], k), f2[f2.season.isin(CHOOSE)].go).mean() for k in top3}
    k = min(chl, key=chl.get)
    say(f"N1 3. fourth-down go: fit log loss by k {dict((a, round(b, 4)) for a, b in fitl.items())}; top3 {top3}; 2021 {dict((a, round(b, 4)) for a, b in chl.items())}; chosen k={k}")
    f2["p_claim"] = pred(f2, k); f2["p_lg"] = f2.season_rate; f2["p_l8"] = (f2.l8s + k * f2.lg_rate) / (f2.l8c + k)
    for c in ("claim", "lg", "l8"): f2[f"ll_{c}"] = ll(f2[f"p_{c}"], f2.go)
    for name, sel in (("test 2022-2025", f2.season.isin(TEST)), ("2026 wk1-16 (separate)", f2.season == 2026), ("2021 (choose)", f2.season.isin(CHOOSE)), ("2016-2020 (fit)", f2.season.isin(FIT))):
        x = f2[sel]
        if len(x) < 30: continue
        row = dict(stat="3. fourth-down go (log loss)", split=name, n=len(x), mae_claim=x.ll_claim.mean(), mae_league=x.ll_lg.mean(), mae_last8=x.ll_l8.mean())
        for b, col in (("league", "ll_lg"), ("last8", "ll_l8")):
            m, lo, p = boot_improvement(x[col] - x.ll_claim, x.game_id)
            row[f"rel_vs_{b}"] = m / x[col].mean(); row[f"lo_vs_{b}"] = lo; row[f"p_vs_{b}"] = p
        row["games"] = x.game_id.nunique(); res[("fourth", name)] = row
    return res, tables

def n1_verdict(res):
    out = []; ps = []; keys = []
    need = {"pass_rate": 1500, "plays": 1500, "pace_lead8": 800, "fourth": 3000}
    for stat, nmin in need.items():
        r = res.get((stat, "test 2022-2025"))
        if not r: continue
        p = max(r["p_vs_league"], r["p_vs_last8"]); ps.append(p); keys.append((stat, r, nmin))
    hol = holm(ps) if ps else []
    for (stat, r, nmin), h in zip(keys, hol):
        thr = 0.03 if stat != "fourth" else 0.0
        a = (r["rel_vs_league"] >= thr and r["rel_vs_last8"] >= thr and r["lo_vs_league"] > 0 and r["lo_vs_last8"] > 0 and r["n"] >= nmin and h)
        out.append((r["stat"], r["n"], r["rel_vs_league"], r["rel_vs_last8"], r["lo_vs_league"], r["lo_vs_last8"], max(r["p_vs_league"], r["p_vs_last8"]), "PASS" if a else ("THIN" if r["n"] < nmin else "FAIL")))
    return out

# grade B: closing total
def grade_b(tables, tg, sched):
    """points shift from the claimed pace and pass-rate effects, tested leave-one-season-out against the closing total"""
    gpl = tg.merge(sched[["game_id", "posteam", "pts"]], on=["game_id", "posteam"], how="left")
    gpl = gpl[gpl.season.isin(FIT)].dropna(subset=["pts"])
    ppp = gpl.pts.sum() / gpl.plays.sum(); b = np.polyfit(gpl.pass_rate, gpl.pts / gpl.plays, 1)[0]
    say(f"Grade B constants (fit 2016-2020): points per play {ppp:.3f} (pre-registered 0.37), slope of points/play on pass rate {b:.3f}")
    ppp = 0.37
    gp, _ = tables["pass_rate"]; gl, _ = tables["plays"]
    s = gp[["game_id", "posteam", "claim", "league_prior", "season"]].rename(columns={"claim": "pr_claim", "league_prior": "pr_lg"}).merge(
        gl[["game_id", "posteam", "claim", "league_prior"]].rename(columns={"claim": "pl_claim", "league_prior": "pl_lg"}), on=["game_id", "posteam"], how="inner")
    s["shift"] = (s.pl_claim - s.pl_lg) * ppp + s.pl_lg * b * (s.pr_claim - s.pr_lg)
    gs = s.groupby("game_id").agg(shift=("shift", "sum"), n_teams=("shift", "size"), season=("season", "first")).reset_index()
    gm = sched.drop_duplicates("game_id")[["game_id", "season", "total", "close_total"]].merge(gs[["game_id", "shift", "n_teams"]], on="game_id", how="left")
    gm["shift"] = gm["shift"].fillna(0.0); gm = gm.dropna(subset=["total", "close_total"])
    gm["resid"] = gm.total - gm.close_total
    rows = []
    for sn in sorted(gm.season.unique()):
        tr = gm[gm.season != sn]; te = gm[gm.season == sn]
        c = np.polyfit(tr["shift"], tr.resid, 1)[0] if tr["shift"].std() > 0 else 0.0
        e0 = (te.resid ** 2).mean(); e1 = ((te.resid - c * te["shift"]) ** 2).mean()
        rows.append((int(sn), len(te), int((te.n_teams > 0).sum()), c, e0, e1, e0 - e1))
    t = pd.DataFrame(rows, columns=["season", "games", "games_with_claim", "coef", "mse_close", "mse_close_plus_shift", "improve"])
    return t

# ---------------------------------------------------------------- N2
def build_player_games(pack, years):
    pg = []
    for y in years:
        p = pd.read_csv(f"{pack}/pbp/play_by_play_{y}.csv.gz", usecols=["game_id", "play_id", "posteam", "play_type", "receiver_player_id", "rusher_player_id", "qb_scramble",
                        "qb_kneel", "qb_spike", "two_point_attempt", "week", "season_type", "game_date"], low_memory=False)
        p = p[(p.season_type == "REG") & p.posteam.notna() & p.play_type.isin(["pass", "run"]) & (p.qb_kneel != 1) & (p.qb_spike != 1) & (p.two_point_attempt != 1)]
        p = p[~((p.play_type == "run") & (p.qb_scramble == 1))]
        team = p.groupby(["game_id", "posteam"]).agg(week=("week", "first"), date=("game_date", "first"), team_pass=("play_type", lambda s: (s == "pass").sum()),
                                                      team_rush=("play_type", lambda s: (s == "run").sum())).reset_index()
        tg = p.groupby(["game_id", "posteam", "receiver_player_id"]).size().rename("tgt").reset_index().rename(columns={"receiver_player_id": "pid"})
        cr = p[p.play_type == "run"].groupby(["game_id", "posteam", "rusher_player_id"]).size().rename("car").reset_index().rename(columns={"rusher_player_id": "pid"})
        q = None
        pp = f"{pack}/participation/pbp_participation_{y}.csv.gz"
        if os.path.exists(pp):
            q = pd.read_csv(pp, usecols=["nflverse_game_id", "play_id", "offense_players"], low_memory=False)
            m = p.merge(q, left_on=["game_id", "play_id"], right_on=["nflverse_game_id", "play_id"], how="left"); m = m[m.offense_players.notna()]
            m["pp"] = (m.play_type == "pass").astype(int); m["rp"] = 1 - m.pp
            lg = m[["game_id", "posteam", "pp", "rp", "offense_players"]].assign(pid=m.offense_players.str.split(";")).explode("pid")
            on = lg.groupby(["game_id", "posteam", "pid"])[["pp", "rp"]].sum().reset_index().rename(columns={"pp": "pp_on", "rp": "rp_on"})
            cov = m.groupby(["game_id", "posteam"]).size().rename("cov_plays").reset_index(); team = team.merge(cov, on=["game_id", "posteam"], how="left")
        else:
            on = pd.DataFrame(columns=["game_id", "posteam", "pid", "pp_on", "rp_on"]); team["cov_plays"] = np.nan
        x = on.merge(tg, on=["game_id", "posteam", "pid"], how="outer").merge(cr, on=["game_id", "posteam", "pid"], how="outer")
        x = x.merge(team, on=["game_id", "posteam"], how="left"); x["season"] = y; pg.append(x)
        say(f"player-games {y}: {len(x)}")
    d = pd.concat(pg, ignore_index=True)
    for c in ("pp_on", "rp_on", "tgt", "car"): d[c] = d[c].fillna(0)
    return d

def run_n2(pack, pg, min_wo_games=3, min_wo_plays=100, need_t=100, need_c=60):
    pos = []
    for y in range(2016, 2027):
        f = f"{pack}/stats_player/stats_player_week_{y}.csv.gz"
        if os.path.exists(f): pos.append(pd.read_csv(f, usecols=["player_id", "position"]))
    pos = pd.concat(pos).drop_duplicates("player_id").set_index("player_id").position.to_dict()
    inj = []
    for y in range(2016, 2027):
        f = f"{pack}/injuries/injuries_{y}.csv.gz"
        if os.path.exists(f): inj.append(pd.read_csv(f, usecols=lambda c: c in {"season", "week", "team", "gsis_id", "report_status", "date_modified", "game_type"}))
    inj = pd.concat(inj)
    if "date_modified" not in inj: inj["date_modified"] = np.nan
    inj = inj[(inj.game_type == "REG") & (inj.report_status == "Out")]
    out_set = {(r.season, r.week, r.team, r.gsis_id): r.date_modified for r in inj.itertuples()}
    pg = pg.sort_values(["posteam", "season", "date"]).copy(); pg["pos"] = pg.pid.map(pos)
    pg["played"] = (pg.pp_on + pg.rp_on > 0) | (pg.tgt + pg.car > 0)
    rows = []
    for (season, team), tg in pg.groupby(["season", "posteam"]):
        weeks = sorted(tg.week.unique()); gm = tg.drop_duplicates("game_id").set_index("week")
        by_week = {w: tg[tg.week == w] for w in weeks}
        for w in weeks:
            prior = tg[tg.week < w]
            if prior.game_id.nunique() < 3: continue
            cur = by_week[w]
            tm = prior.drop_duplicates("game_id")[["game_id", "team_pass", "team_rush"]]
            # main teammates by season-to-date shares
            att = tm.team_pass.sum(); rus = tm.team_rush.sum()
            ps = prior.groupby("pid").agg(t=("tgt", "sum"), c=("car", "sum"), pos=("pos", "first"))
            tmain = ps[ps.pos.isin(["WR", "TE", "RB"])].sort_values("t", ascending=False).head(3).index.tolist()
            cmain = ps[ps.pos.isin(["RB", "WR", "TE"])].sort_values("c", ascending=False).head(2).index.tolist()
            for kind, mains in (("target", tmain), ("carry", cmain)):
                out_main = [t for t in mains if (season, w, team, t) in out_set]
                if not out_main: continue
                T = out_main[0]
                tm_games_with = set(prior[(prior.pid == T) & prior.played].game_id); all_games = set(prior.game_id)
                wo_games = all_games - tm_games_with
                if len(wo_games) < min_wo_games: continue
                wo_plays = tm[tm.game_id.isin(wo_games)][["team_pass", "team_rush"]].sum().sum()
                if wo_plays < min_wo_plays: continue
                for x in cur.pid.dropna().unique():
                    if x == T or (season, w, team, x) in out_set: continue
                    cx = cur[cur.pid == x].iloc[0]
                    if not cx.played: continue
                    px = prior[prior.pid == x]
                    base_col, share_col, on_col = ("tgt", "team_pass", "pp_on") if kind == "target" else ("car", "team_rush", "rp_on")
                    pw = px[px.game_id.isin(wo_games)]; pwith = px[px.game_id.isin(tm_games_with)]
                    need = need_t if kind == "target" else need_c
                    if season == 2026:
                        continue
                    if pw[on_col].sum() < need or pwith[on_col].sum() < need: continue
                    att_wo = tm[tm.game_id.isin(wo_games)][share_col].sum(); att_w = tm[tm.game_id.isin(tm_games_with)][share_col].sum()
                    s_wo = pw[base_col].sum() / att_wo; s_w = pwith[base_col].sum() / att_w if att_w > 0 else np.nan
                    pgm = px[px.played].sort_values("date")
                    if len(pgm) < 4: continue
                    last4 = (pgm.tail(4)[base_col] / pgm.tail(4)[share_col]).mean(); season_avg = (pgm[base_col] / pgm[share_col]).mean()
                    actual = cx[base_col] / cx[share_col]
                    rows.append(dict(kind=kind, season=season, week=w, game_id=cx.game_id, team=team, pid=x, T=T, s_wo=s_wo, s_w=s_w, n_wo=att_wo, last4=last4, season_avg=season_avg,
                                     actual=actual, report_time=out_set[(season, w, team, T)], sample_wo_games=len(wo_games)))
    return pd.DataFrame(rows)

def grade_n2(t):
    res = []; md = []
    for kind in ("target", "carry"):
        x = t[t.kind == kind].copy(); x = x.dropna(subset=["s_w", "s_wo"])
        def pr(df, k): return (df.n_wo * df.s_wo + k * df.s_w) / (df.n_wo + k)
        def mae(df, k): return (pr(df, k) - df.actual).abs().mean()
        fit = x[x.season.isin(FIT)]; ch = x[x.season.isin(CHOOSE)]
        fm = {k: mae(fit, k) for k in KN2_GRID} if len(fit) else {}
        top3 = sorted(fm, key=fm.get)[:3] if fm else [KN2_GRID[2]]
        cm = {k: mae(ch, k) for k in top3} if len(ch) else {top3[0]: 0}
        k = min(cm, key=cm.get)
        say(f"N2 {kind}: rows fit {len(fit)}, choose {len(ch)}, test {int(x.season.isin(TEST).sum())}; fit MAE by k {dict((a, round(b, 4)) for a, b in fm.items())}; 2021 {dict((a, round(b, 4)) for a, b in cm.items())}; chosen k={k}")
        x["claim"] = pr(x, k)
        for c, col in (("claim", "claim"), ("last4", "last4"), ("season_avg", "season_avg")): x[f"e_{c}"] = (x[col] - x.actual).abs()
        for name, sel in (("test 2022-2025", x.season.isin(TEST)), ("2021 (choose)", x.season.isin(CHOOSE)), ("2016-2020 (fit)", x.season.isin(FIT))):
            z = x[sel]
            if len(z) < 20: res.append(dict(kind=kind, split=name, n=len(z))); continue
            r = dict(kind=kind, split=name, n=len(z), games=z.game_id.nunique(), mae_claim=z.e_claim.mean(), mae_last4=z.e_last4.mean(), mae_season=z.e_season_avg.mean())
            for b, col in (("last4", "e_last4"), ("season", "e_season_avg")):
                m, lo, p = boot_improvement(z[col] - z.e_claim, z.game_id)
                r[f"rel_vs_{b}"] = m / z[col].mean(); r[f"lo_vs_{b}"] = lo; r[f"p_vs_{b}"] = p
            res.append(r)
    return pd.DataFrame(res)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--pack", default=os.path.expanduser("~/nfl_history_pack")); ap.add_argument("--out-dir", required=True)
    ap.add_argument("--skip-n2", action="store_true"); a = ap.parse_args(); os.makedirs(a.out_dir, exist_ok=True)
    tgs, fds = [], []
    for y in range(2016, 2027):
        g, f = team_tables(load_pbp(a.pack, y)); tgs.append(g); fds.append(f); say(f"season {y}: team-games {len(g)}, fourth-down situations {len(f)}")
    tg = pd.concat(tgs, ignore_index=True); fd = pd.concat(fds, ignore_index=True)
    sc = pd.read_csv(f"{a.pack}/schedules/schedules_games.csv.gz", low_memory=False); sc = sc[(sc.game_type == "REG") & sc.season.between(2016, 2026)]
    sched = pd.concat([sc.rename(columns={"home_team": "posteam", "home_score": "pts"})[["game_id", "season", "posteam", "pts", "total", "total_line"]],
                       sc.rename(columns={"away_team": "posteam", "away_score": "pts"})[["game_id", "season", "posteam", "pts", "total", "total_line"]]]).rename(columns={"total_line": "close_total"})
    tg = tg.merge(sc[["game_id", "gameday"]].drop_duplicates(), on="game_id", how="left")
    tg["date"] = tg.date.fillna(tg.gameday)
    res, tables = run_n1(tg, fd, sched)
    verdict = n1_verdict(res)
    bt = grade_b(tables, tg, sched)
    pd.DataFrame(res.values()).to_csv(f"{a.out_dir}/n1_cuts.csv", index=False)
    bt.to_csv(f"{a.out_dir}/n1_grade_b.csv", index=False)
    if not a.skip_n2:
        pg = build_player_games(a.pack, range(2016, 2026))
        t = run_n2(a.pack, pg); t.to_csv(f"{a.out_dir}/n2_triggers.csv.gz", index=False)
        n2 = grade_n2(t); n2.to_csv(f"{a.out_dir}/n2_cuts.csv", index=False)
        say("N2 table (PRE-REGISTERED thresholds: 3+ games and 100+ plays without, 100 pass plays or 60 rush plays on each side):\n" + n2.round(4).to_string())
        t2 = run_n2(a.pack, pg, min_wo_games=1, min_wo_plays=30, need_t=40, need_c=25); t2.to_csv(f"{a.out_dir}/n2_triggers_relaxed.csv.gz", index=False)
        n2b = grade_n2(t2); n2b.to_csv(f"{a.out_dir}/n2_cuts_relaxed.csv", index=False)
        say("N2 table, RELAXED thresholds (1+ game and 30+ plays without, 40 pass plays or 25 rush plays each side). EXPLORATORY, NOT A GRADE, shown so the thin result can be read:\n" + n2b.round(4).to_string())
    say("N1 verdict rows (stat, n, rel vs league, rel vs last8, lo vs league, lo vs last8, max p, grade A):")
    for v in verdict: say(" ", tuple(round(x, 4) if isinstance(x, float) else x for x in v))
    say("N1 cuts:\n" + pd.DataFrame(res.values()).round(4).to_string())
    say("N1 grade B by season:\n" + bt.round(4).to_string())
    open(f"{a.out_dir}/run_log.txt", "w").write("\n".join(LOG))

if __name__ == "__main__":
    main()
