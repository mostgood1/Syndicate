"""Fit/test the sport_reason kinds on the NFL past-games fact table (copy of the NHL script; snap share stands in for minutes; teammates_out untestable). Written to docs/ai_context/sport_reason_fitting_plan.md.

usage: python -I scripts/sport_reason_fit_nba.py <facts_props_nba.csv.gz> [--weights json]
Never pass the holdout file until the weights are frozen. Reads only columns known before the game; result_* only for the outcome."""
import json, sys
import numpy as np
import pandas as pd

SEED = 20261231
STAT = {"player_points": ("pts",), "player_rebounds": ("reb",), "player_assists": ("ast",), "player_points_rebounds": ("pts", "reb"),
        "player_points_assists": ("pts", "ast"), "player_rebounds_assists": ("reb", "ast"), "player_points_rebounds_assists": ("pts", "reb", "ast")}
KINDS = ["role", "matchup", "script", "rest_travel", "line_history"]
START = {"role": 1.0, "matchup": 1.0, "line_history": 0.75, "script": 0.75, "history": 0.5, "rest_travel": 0.5}


def load(path):
    d = pd.read_csv(path, low_memory=False)
    d = d[d.result_over_t3h_line.isin(["over", "under"])].copy()
    d["line"] = d.line_t3h
    d["y_over"] = (d.result_over_t3h_line == "over").astype(float)
    d["base_over"] = d.p_over_t3h
    return d.sort_values(["slate", "game_id"]).reset_index(drop=True)


def stances(d):
    """x[kind] = +1 supports the over, -1 supports the under, 0 none/unknown (NaN data = 0)."""
    x = {}
    line = d.line
    ms, m5 = d.snap_pct_season, d.snap_pct_l5
    rate = d.stat_season / ms.replace(0, np.nan)
    e5, es = rate * m5, d.stat_season
    goalie = pd.Series(False, index=d.index)
    up = (e5 >= 1.15 * line) & (es >= 1.15 * line) & ((m5 - ms) >= 0.03) & ~goalie
    dn = (e5 <= 0.85 * line) & (es <= 0.85 * line) & ((m5 - ms) <= -0.03) & ~goalie
    x["role"] = up.astype(int) - dn.astype(int)
    wk = pd.to_datetime(d.slate).dt.isocalendar().week.astype(int)
    pct = d.assign(_wk=wk).groupby(["_wk", "market"]).opp_team_allowed_stat_season.rank(pct=True)
    x["matchup"] = (pct >= 0.75).astype(int) - (pct <= 0.25).astype(int)
    x["teammates_out"] = pd.Series(0, index=d.index)   # untestable: with/without filled on 2.6% of rows
    fav = d.team_spread_t3h < 0
    chg = np.where(fav, d.minutes_change_blowout_win_mean, d.minutes_change_blowout_loss_mean)
    n = np.where(fav, d.n_prior_blowout_win, d.n_prior_blowout_loss)
    shift = d.bucket_blowout_rate_asof * (chg - d.minutes_change_close_mean.fillna(0))
    okb = pd.Series(n >= 3, index=d.index) & shift.notna()
    x["script"] = (okb & (shift >= 3.0)).astype(int) - (okb & (shift <= -3.0)).astype(int)
    b2b = d.back_to_back.astype(str).str.lower().isin(["true", "1", "1.0"])
    tired = b2b | (d.rest_adv <= -1) | (d.short_week.astype(str).str.lower().isin(["true", "1", "1.0"]))
    rested = (~b2b) & (d.rest_adv >= 1)
    x["rest_travel"] = rested.astype(int) - tired.astype(int)
    # line history: median of the player's previous five consensus lines for the market (strictly earlier slates)
    lh = np.zeros(len(d), dtype=int)
    for (_, _), g in d.groupby(["player_id", "market"]):
        g = g.sort_values("slate")
        lines, slates, idx = g.line.to_numpy(), g.slate.to_numpy(), g.index.to_numpy()
        for i in range(len(g)):
            prior = [lines[j] for j in range(i) if slates[j] < slates[i]][-5:]
            if len(prior) >= 2:
                med = float(np.median(prior)); big = max(0.5, 0.25 * med)
                lh[idx[i]] = 1 if lines[i] <= med - big else -1 if lines[i] >= med + big else 0
    x["line_history"] = pd.Series(lh, index=d.index)
    x["history"] = (d.hit_over_l10_at_line >= 0.7).astype(int) - (d.hit_over_l10_at_line <= 0.3).astype(int)
    return x


def side_frame(d, x, kinds):
    """For each kind-firing: the supported side, its outcome minus baseline, returns at DK and best price."""
    out = {}
    pay = lambda p: np.where(p > 0, p / 100.0, np.where(p < 0, 100.0 / -p, np.nan))
    for k in kinds:
        s = x[k]
        for sign, nm in ((1, "over"), (-1, "under")):
            m = s == sign
            if not m.any():
                continue
            yo = d.y_over[m]
            y = yo if sign == 1 else 1 - yo
            base = d.base_over[m] if sign == 1 else 1 - d.base_over[m]
            dk = d["draftkings_over_at_dec_line" if sign == 1 else "draftkings_under_at_dec_line"][m]
            bp = d["best_over_price_t3h" if sign == 1 else "best_under_price_t3h"][m]
            ret = lambda p: np.where(y == 1, pay(p), -1.0)
            out.setdefault(k, []).append(pd.DataFrame({"game": d.game_id[m], "player": d.player_id[m], "slate": d.slate[m], "y": y, "add": y - base,
                                                      "ret_dk": np.where(dk.notna(), ret(dk.fillna(0)), np.nan), "ret_best": ret(bp)}))
    return {k: pd.concat(v) for k, v in out.items()}


def boot(df, col, B=2000, cluster="game", seed=SEED):
    g = df.groupby(cluster)[col].agg(["sum", "count"]) if not df[col].isna().any() else df.dropna(subset=[col]).groupby(cluster)[col].agg(["sum", "count"])
    s, c = g["sum"].to_numpy(), g["count"].to_numpy()
    rng = np.random.default_rng(seed)
    w = rng.multinomial(len(s), np.ones(len(s)) / len(s), size=B)
    est = (w @ s) / np.maximum(w @ c, 1)
    pt = s.sum() / c.sum()
    return pt, np.percentile(est, 2.5), np.percentile(est, 97.5), float((est <= 0).mean())


def holm(ps):
    order = np.argsort(ps); adj = np.empty(len(ps)); run = 0.0
    for r, i in enumerate(order):
        run = max(run, (len(ps) - r) * ps[i]); adj[i] = min(1.0, run)
    return adj


def main(path):
    d = load(path); x = stances(d)
    print(f"rows {len(d)} games {d.game_id.nunique()} slates {d.slate.min()}..{d.slate.max()} base over rate {d.y_over.mean():.3f} mean p_over {d.base_over.mean():.3f}")
    steady = ((d.snap_pct_l5 - d.snap_pct_season).abs() <= 0.03)
    x["lh_under_steady"] = ((x["line_history"] == -1) & steady).astype(int) * -1
    x["lh_over_steady"] = ((x["line_history"] == 1) & steady).astype(int)
    fr = side_frame(d, x, KINDS + ["history", "lh_under_steady", "lh_over_steady"])
    mid = d.slate.sort_values().iloc[len(d) // 2]
    rows = []
    for k, df in fr.items():
        pt, lo, hi, p = boot(df, "add"); _, plo, phi, _ = boot(df, "add", cluster="player")
        h1, h2 = df[df.slate < mid]["add"].mean(), df[df.slate >= mid]["add"].mean()
        dk = df.ret_dk.dropna(); bs = df.ret_best
        rows.append(dict(kind=k, fires=len(df), games=df.game.nunique(), win=df.y.mean(), added=pt, lo=lo, hi=hi, p=p, player_lo=plo, player_hi=phi, half1=h1, half2=h2,
                         ret_dk=dk.mean() if len(dk) else np.nan, n_dk=len(dk), ret_best=bs.mean()))
    t = pd.DataFrame(rows)
    fam = t.kind.isin(KINDS + ["lh_under_steady", "lh_over_steady"])
    t.loc[fam, "holm_p"] = holm(t.loc[fam, "p"].to_numpy())
    t["pass"] = fam & (t.holm_p < 0.05) & (t.fires >= 300) & (t.games >= 100) & (np.sign(t.half1) == np.sign(t.half2)) & (t.added > 0)
    pd.set_option("display.width", 250); pd.set_option("display.float_format", lambda v: f"{v:.4f}")
    print(t.to_string(index=False))
    t.to_csv("/tmp/claude-1002/tn/nba_fit_marginal.csv", index=False)
    # joint OLS, game-clustered
    X = pd.DataFrame({k: x[k] for k in KINDS + ["history"]}).astype(float)
    yv = d.y_over - d.base_over
    Xm = np.column_stack([np.ones(len(d)), X.to_numpy()]); b = np.linalg.lstsq(Xm, yv.to_numpy(), rcond=None)[0]
    res = yv.to_numpy() - Xm @ b; XtXi = np.linalg.pinv(Xm.T @ Xm)
    meat = np.zeros((Xm.shape[1],) * 2)
    for _, ix in d.groupby("game_id").indices.items():
        sc = Xm[ix].T @ res[ix]; meat += np.outer(sc, sc)
    se = np.sqrt(np.diag(XtXi @ meat @ XtXi))
    print("\njoint OLS (added over-rate per unit of stance, game-clustered SE):")
    for n_, bb, s_ in zip(["const"] + list(X.columns), b, se):
        print(f"  {n_:14s} {bb:+.4f}  se {s_:.4f}  t {bb / s_:+.2f}")
    json.dump({"joint": dict(zip(["const"] + list(X.columns), map(float, b)))}, open("/tmp/claude-1002/tn/nba_fit_joint.json", "w"))
    # score levels with the STARTING weights
    W = START; S = sum(W[k] * x[k] for k in W)
    guard_over = ~((x["role"] < 0) | (x["matchup"] < 0)); guard_under = ~((x["role"] > 0) | (x["matchup"] > 0))
    lv = {}
    for name, thr in (("watch", 1.0), ("opportunity", 2.0)):
        for sign, g in ((1, guard_over), (-1, guard_under)):
            m = (S * sign >= thr) & g
            y = d.y_over[m] if sign == 1 else 1 - d.y_over[m]; base = d.base_over[m] if sign == 1 else 1 - d.base_over[m]
            dk = d["draftkings_over_at_dec_line" if sign == 1 else "draftkings_under_at_dec_line"][m]; bp = d["best_over_price_t3h" if sign == 1 else "best_under_price_t3h"][m]
            pay = lambda p: np.where(p > 0, p / 100.0, np.where(p < 0, 100.0 / -p, np.nan))
            lv.setdefault(name, []).append(pd.DataFrame({"game": d.game_id[m], "player": d.player_id[m], "y": y, "add": y - base,
                                                         "ret_dk": np.where(dk.notna(), np.where(y == 1, pay(dk.fillna(0)), -1.0), np.nan), "ret_best": np.where(y == 1, pay(bp), -1.0)}))
    print("\nscore levels, starting weights:")
    for name, parts in lv.items():
        df = pd.concat(parts); pt, lo, hi, p = boot(df, "add")
        print(f"  {name:12s} plays {len(df)} games {df.game.nunique()} win {df.y.mean():.3f} added {pt:+.4f} [{lo:+.4f},{hi:+.4f}] p {p:.3f} ret_dk {df.ret_dk.mean():+.4f} ret_best {df.ret_best.mean():+.4f}")


if __name__ == "__main__":
    main(sys.argv[1])
