"""Unselected test: every priced NBA main-line prop (both sides, all books), not the sheet's pool. Scored walk-forward (mean model retrained at each cut,
box scores before the cut only). Quotes: one pregame quote per book/line/side (pull_nba_prop_quotes.py).
Per player-stat-game: the MAIN line = the half-point line whose consensus no-vig over chance is nearest 50%; pm = median over books of the de-vigged over
chance at that line (books quoting both sides). Rows for both sides are emitted. Usage: python -W ignore nba_universe.py F.pkl QUOTE_DIR OUT.csv [first_cut ...]"""
import glob, sys
import numpy as np, pandas as pd
import nba_leg_model as m, fit_nba_distribution as fd

MK = {"player_points": "pts", "player_rebounds": "reb", "player_assists": "ast", "player_threes": "threes", "player_points_rebounds_assists": "pra",
      "player_points_rebounds": "pr", "player_points_assists": "pa", "player_rebounds_assists": "ra"}
CUTS = [("2026-11-08", "2026-11-22"), ("2026-11-22", "2026-12-06"), ("2026-12-06", "2026-12-11")]


def dec(a): a = float(a); return 1 + a / 100 if a > 0 else 1 + 100 / -a


def universe(qdir):
    Q = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(qdir + "/quotes_*.csv")) if len(open(f).read(200)) > 100], ignore_index=True)
    Q = Q[Q.market.isin(MK) & Q.line.mod(1).eq(0.5)].copy()
    Q["stat"] = Q.market.map(MK); Q["key"] = Q.player.map(m.nk)
    o = Q[Q.side == "over"].rename(columns={"price": "p_over"}); u = Q[Q.side == "under"].rename(columns={"price": "p_under"})
    B = o.merge(u[["event_id", "player", "market", "line", "book", "p_under"]], on=["event_id", "player", "market", "line", "book"])
    io_, iu = 1 / B.p_over.map(dec), 1 / B.p_under.map(dec); B["fair_over"] = io_ / (io_ + iu)
    g = B.groupby(["date", "event_id", "key", "stat", "line"]).agg(pm=("fair_over", "median"), books=("book", "nunique"), best_over=("p_over", "max"),
                                                                    best_under=("p_under", "max")).reset_index()
    g["gap"] = (g.pm - 0.5).abs(); g = g[g.books >= 2]
    main = g.sort_values("gap").groupby(["date", "event_id", "key", "stat"], as_index=False).head(1)
    rows = []
    for r in main.itertuples():
        rows.append(dict(date=r.date, key=r.key, stat=r.stat, line=r.line, side="over", pm=r.pm, books=r.books, best=r.best_over, event=r.event_id))
        rows.append(dict(date=r.date, key=r.key, stat=r.stat, line=r.line, side="under", pm=1 - r.pm, books=r.books, best=r.best_under, event=r.event_id))
    return pd.DataFrame(rows)


def main():
    F = pd.read_pickle(sys.argv[1]); S = universe(sys.argv[2])
    ycols = [f"y_{s}" for s in m.BASE + list(m.COMBO)]
    cols = fd.featcols(F, False, None)
    Fd = F.drop_duplicates(["date", "key"], keep=False)
    S = S.merge(Fd[["date", "key"] + [c for c in cols if c not in ("min10", "starts5", "rest", "key_out_prev")] + ["min10", "starts5", "rest", "key_out_prev"] + ycols], on=["date", "key"], how="inner")
    S = S[S.min10.notna()].copy()
    S["act"] = [getattr(r, "y_" + r.stat) for r in S.itertuples()]
    S = S[S.act != S.line]; S["y"] = np.where(S.side == "over", S.act > S.line, S.act < S.line).astype(float)
    outs = []
    for a, b in CUTS:
        fd.TRAIN_END = a; Fa = F[F["date"] < a]; blk = S[(S.date >= a) & (S.date < b)].copy()
        for s in blk.stat.unique():
            sel = blk.stat == s; mdl, qs, resid = fd.fit_stat(Fa, s, cols)
            X = blk.loc[sel, cols]
            mu = mdl.predict(X); bi = np.digitize(mu, qs); sd = np.array([resid[i].std() for i in bi])
            po = np.array([np.mean(np.maximum(mu_ + resid[i], 0) > l) for mu_, i, l in zip(mu, bi, blk.loc[sel, "line"])])
            sg = np.where(blk.loc[sel, "side"] == "over", 1, -1)
            blk.loc[sel, "mu"] = mu; blk.loc[sel, "sd"] = sd; blk.loc[sel, "p_ours"] = np.where(sg == 1, po, 1 - po); blk.loc[sel, "z"] = sg * (mu - blk.loc[sel, "line"]) / sd
        blk["block"] = a; outs.append(blk); print("block", a, len(blk), flush=True)
    pd.concat(outs)[["date","key","stat","line","side","pm","books","best","event","y","act","mu","sd","p_ours","z","block","min10","starts5","rest","key_out_prev"]].to_csv(sys.argv[3], index=False)

if __name__ == "__main__": main()
