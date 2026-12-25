"""NFL unselected test, same method as nba_universe.py: every priced NFL main-line prop (both sides, 2+ books), mean model retrained at each cut on games
before the cut, score = our P(side) vs the median de-vigged price. Splits fixed in writing: cuts below are PRE-TEST; games on/after 2026-12-04 stay closed.
Usage: python -W ignore nfl_universe.py NF.pkl QUOTE_DIR OUT.csv"""
import glob, sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
import nfl_leg_model as n

CUTS = [("2026-10-11", "2026-11-01"), ("2026-11-01", "2026-11-22"), ("2026-11-22", "2026-12-04")]
VOLC = {"receiving_yards": "targets_6", "receptions": "targets_6", "rushing_yards": "carries_6", "carries": "carries_6", "passing_yards": "attempts_6",
        "passing_tds": "attempts_6", "attempts": "attempts_6", "passing_interceptions": "attempts_6"}
ID = {"player_id", "key", "name", "pos", "season", "week", "date", "team", "opp"}


def dec(a): a = float(a); return 1 + a / 100 if a > 0 else 1 + 100 / -a


def universe(qdir):
    Q = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(qdir + "/nfl_quotes_*.csv")) if len(open(f).read(300)) > 120], ignore_index=True)
    Q = Q[Q.market.isin(n.STATS) & Q.line.notna() & Q.line.mod(1).eq(0.5)].copy()
    Q["stat"] = Q.market.map(n.STATS); Q["key"] = Q.player.map(n.nk)
    o = Q[Q.side.str.lower() == "over"].rename(columns={"price": "p_over"}); u = Q[Q.side.str.lower() == "under"].rename(columns={"price": "p_under"})
    B = o.merge(u[["event_id", "player", "market", "line", "book", "p_under"]], on=["event_id", "player", "market", "line", "book"])
    a, b = 1 / B.p_over.map(dec), 1 / B.p_under.map(dec); B["fair_over"] = a / (a + b)
    g = B.groupby(["date", "event_id", "key", "stat", "line"]).agg(pm=("fair_over", "median"), books=("book", "nunique"), best_over=("p_over", "max"), best_under=("p_under", "max")).reset_index()
    g = g[g.books >= 2]; g["gap"] = (g.pm - 0.5).abs()
    main = g.sort_values("gap").groupby(["date", "event_id", "key", "stat"], as_index=False).head(1)
    rows = []
    for r in main.itertuples():
        rows.append(dict(date=r.date, key=r.key, stat=r.stat, line=r.line, side="over", pm=r.pm, books=r.books, best=r.best_over, event=r.event_id))
        rows.append(dict(date=r.date, key=r.key, stat=r.stat, line=r.line, side="under", pm=1 - r.pm, books=r.books, best=r.best_under, event=r.event_id))
    return pd.DataFrame(rows)


def main():
    F = pd.read_pickle(sys.argv[1]); S = universe(sys.argv[2])
    F = F[F.pos_code < 4].copy(); F["gd"] = pd.to_datetime(F.date); S["qd"] = pd.to_datetime(S.date)
    M = S.merge(F, on="key", how="inner", suffixes=("", "_f")); M = M[(M.qd - M.gd).abs() <= pd.Timedelta(days=1)]
    M = M.drop_duplicates(["event", "key", "stat", "side", "line"])
    M["act"] = [getattr(r, "y_" + r.stat) for r in M.itertuples()]
    M = M[(M.act != M.line) & M.act.notna()]; M["y"] = np.where(M.side == "over", M.act > M.line, M.act < M.line).astype(float)
    cols = [c for c in F.columns if c not in ID and not c.startswith(("y_", "leak_", "gd"))]
    print("legs", len(M), "players-games", M.groupby(["event", "key"]).ngroups, flush=True)
    outs = []
    for a, b in CUTS:
        tr_all = F[F.date < a]; blk = M[(M.date_f >= a) & (M.date_f < b)].copy() if "date_f" in M else M[(M.date >= a) & (M.date < b)].copy()
        for s in blk.stat.unique():
            vc = VOLC[f"{s}"]; tr = tr_all[(tr_all[vc] > 0) & tr_all[f"y_{s}"].notna() & (tr_all.n_prior >= 3)]
            cut = sorted(tr.date.unique())[-60]; A_, B_ = tr[tr.date < cut], tr[tr.date >= cut]
            mk = lambda: HistGradientBoostingRegressor(max_depth=4, learning_rate=0.05, max_iter=300, min_samples_leaf=40, l2_regularization=2.0, early_stopping=True, validation_fraction=0.12, n_iter_no_change=20, random_state=0)
            g1 = mk().fit(A_[cols], A_[f"y_{s}"]); mu_b = g1.predict(B_[cols]); res = B_[f"y_{s}"].values - mu_b
            qs = np.quantile(mu_b, np.linspace(0, 1, 7)[1:-1]); resid = {i: res[np.digitize(mu_b, qs) == i] for i in range(len(qs) + 1)}
            full = mk().fit(tr[cols], tr[f"y_{s}"]); sel = blk.stat == s
            mu = full.predict(blk.loc[sel, cols]); bi = np.digitize(mu, qs); sd = np.array([resid[i].std() for i in bi])
            po = np.array([np.mean(np.maximum(m_ + resid[i], 0) > l) for m_, i, l in zip(mu, bi, blk.loc[sel, "line"])])
            sg = np.where(blk.loc[sel, "side"] == "over", 1, -1)
            blk.loc[sel, "mu"] = mu; blk.loc[sel, "p_ours"] = np.where(sg == 1, po, 1 - po); blk.loc[sel, "z"] = sg * (mu - blk.loc[sel, "line"]) / sd
        blk["block"] = a; outs.append(blk); print("block", a, len(blk), flush=True)
    pd.concat(outs)[["date", "key", "stat", "line", "side", "pm", "books", "best", "event", "y", "act", "mu", "p_ours", "z", "block", "pos", "inj", "dome"]].to_csv(sys.argv[3], index=False)

if __name__ == "__main__": main()
