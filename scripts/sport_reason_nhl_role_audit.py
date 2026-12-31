"""Audit of the NHL role finding (checks 1-5 requested 2026-12-31). Same data, no new hypotheses."""
import sys
sys.path.insert(0, "scripts")
import numpy as np, pandas as pd
import sport_reason_fit_nhl as f

pay = lambda p: np.where(p > 0, p / 100.0, np.where(p < 0, 100.0 / -p, np.nan))


def role_frame(path, hold_from=None, raw_path=None):
    d = f.load(path)
    x = f.stances(d)
    d["role"] = x["role"]
    d["side"] = np.where(d.role == 1, "over", np.where(d.role == -1, "under", ""))
    if hold_from:
        d = d[d.slate >= hold_from].copy() if hold_from != "pre" else d
    return d


def prep(d):
    over = d.role == 1
    d["y"] = np.where(over, d.y_over, 1 - d.y_over)
    d["base"] = np.where(over, d.base_over, 1 - d.base_over)
    d["best"] = np.where(over, d.best_over_price_t3h, d.best_under_price_t3h)
    d["dk"] = np.where(over, d.draftkings_over_at_dec_line, d.draftkings_under_at_dec_line)
    return d


def matched(d_all, label):
    """Price control: within market x side x line x base-chance bucket, role plays vs non-role plays that bet the SAME side."""
    rows = []
    for sgn, nm in ((1, "over"), (-1, "under")):
        s = d_all.copy()
        s["yy"] = s.y_over if sgn == 1 else 1 - s.y_over
        s["bb"] = s.base_over if sgn == 1 else 1 - s.base_over
        s["is_role"] = (s.role == sgn)
        s["is_nonrole"] = (s.role == 0)
        s["bucket"] = s.market + "|" + s.line.astype(str) + "|" + (s.bb / 0.05).round().astype(int).astype(str)
        g = s[s.is_role | s.is_nonrole]
        rows.append(g.assign(side_=nm))
    S = pd.concat(rows)
    # per stratum: mean outcome of role vs non-role; effect weighted by role count
    agg = S.groupby(["side_", "bucket"]).apply(lambda t: pd.Series({"nr": t.is_role.sum(), "nn": t.is_nonrole.sum(),
                                                                    "yr": t.yy[t.is_role].mean(), "yn": t.yy[t.is_nonrole].mean()}), include_groups=False)
    agg = agg[(agg.nr > 0) & (agg.nn >= 5)]
    eff = ((agg.yr - agg.yn) * agg.nr).sum() / agg.nr.sum()
    # game bootstrap of the matched effect
    games = S[S.is_role].game_id.unique(); rng = np.random.default_rng(f.SEED)
    keyed = S.groupby("game_id")
    parts = {g_: t for g_, t in keyed}
    ests = []
    for _ in range(300):
        pick = rng.choice(list(parts), size=len(parts), replace=True)
        T = pd.concat([parts[p] for p in pick])
        a = T.groupby(["side_", "bucket"]).apply(lambda t: pd.Series({"nr": t.is_role.sum(), "nn": t.is_nonrole.sum(), "yr": t.yy[t.is_role].mean(), "yn": t.yy[t.is_nonrole].mean()}), include_groups=False)
        a = a[(a.nr > 0) & (a.nn >= 5)]
        ests.append(((a.yr - a.yn) * a.nr).sum() / a.nr.sum())
    print(f"[{label}] price-matched: role plays {int(agg.nr.sum())} in {len(agg)} strata; role win minus non-role win at the same market/side/line/price bucket {eff:+.4f}  95% [{np.percentile(ests, 2.5):+.4f}, {np.percentile(ests, 97.5):+.4f}]")


def main():
    for label, path, frm in (("train", "/tmp/claude-1002/tn/facts_props_nhl.csv.gz", None), ("holdout", "/tmp/claude-1002/tn/_allnhl.csv.gz", "2026-12-14")):
        d = role_frame(path)
        if frm:
            d = d[d.slate >= frm].copy()  # load() is slate-sorted; prior history stays in `_allnhl` for the stances
        R = prep(d[d.role != 0].copy())
        print(f"\n===== {label}: role plays {len(R)} games {R.game_id.nunique()} players {R.player_id.nunique()}")
        add = R.y - R.base
        print(f"added overall {add.mean():+.4f}; over {add[R.side=='over'].mean():+.4f} ({(R.side=='over').sum()}), under {add[R.side=='under'].mean():+.4f} ({(R.side=='under').sum()})")
        print("by market:", {m: (len(g), round(float((g.y - g.base).mean()), 4)) for m, g in R.groupby("market")})
        matched(d, label)
        # 3 real prices
        both = R.best_over_price_t3h.notna() & R.best_under_price_t3h.notna()
        age = R.draftkings_age_min_t3h
        ok = both & (R.n_books_on_line_t3h.fillna(0) >= 3) & ((age.isna()) | (age <= 360))
        for nm, m in (("all", pd.Series(True, index=R.index)), ("both sides quoted, >=3 books on line, DK quote <= 6 h old", ok)):
            g = R[m]
            rb = np.where(g.y == 1, pay(g.best), -1.0); dk = g[g.dk.notna()]; rd = np.where(dk.y == 1, pay(dk.dk), -1.0)
            print(f"  {nm}: plays {len(g)} added {(g.y - g.base).mean():+.4f} ret_best {rb.mean():+.4f} ret_dk {rd.mean():+.4f} (n_dk {len(dk)})")
        print("  quote age min at 3h (DK): median", R.draftkings_age_min_t3h.median(), "share > 360 min", round(float((R.draftkings_age_min_t3h > 360).mean()), 3), "books on line median", R.n_books_on_line_t3h.median())
        # best price minus consensus: does 'best' look implausibly good?
        imp = lambda p: np.where(p < 0, -p / (-p + 100), 100 / (p + 100))
        print("  best price implied chance minus consensus chance, mean:", round(float((imp(R.best.to_numpy(float)) - R.base).mean()), 4))
        # 4 voids
        d0 = pd.read_csv(path, low_memory=False)
        d0 = d0[d0.slate >= frm] if frm else d0
        print("  results in file:", d0.result_over_t3h_line.value_counts(dropna=False).to_dict(), "(void and blank are dropped, never counted as under wins)")
        # 5 concentration
        pl = R.assign(add=R.y - R.base).groupby("player_id")["add"].agg(["sum", "count"]).sort_values("sum", ascending=False)
        top = pl.head(10).index
        print(f"  players {len(pl)}; top 10 players carry {pl.head(10)['sum'].sum() / pl['sum'].sum():.0%} of the summed edge; added without them {R[~R.player_id.isin(top)].pipe(lambda g: (g.y - g.base).mean()):+.4f}")
        te = R.assign(add=R.y - R.base).groupby("team")["add"].mean()
        print(f"  by team: {int((te > 0).sum())} of {len(te)} teams positive; best/worst {te.max():+.3f}/{te.min():+.3f}")
        R["add"] = R.y - R.base
        for cl in ("game_id", "player_id", "slate"):
            pt, lo, hi, p = f.boot(R.assign(game=R[cl].values), "add", cluster="game")
            print(f"  cluster {cl}: {pt:+.4f} [{lo:+.4f}, {hi:+.4f}] p {p:.3f}")


main()
