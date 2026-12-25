"""Walk-forward (expanding) scoring of the NBA distribution model on priced sheet legs dated BEFORE the final test window (< 2026-12-11).
The mean model is retrained at each cut using only box scores before the cut; legs in the following block are scored out-of-sample. Then: does
(our mean - line) / spread move the result away from the no-vig price (logistic with the price as a fixed offset), leave-one-block-out?
Usage: python -W ignore nba_walk_forward.py F.pkl SHEET_DIR RECON_DIR OUT.csv"""
import sys, numpy as np, pandas as pd
import nba_leg_model as m, study_prop_inputs as sp, fit_nba_distribution as fd

CUTS = [("2026-11-08", "2026-11-22"), ("2026-11-22", "2026-12-06"), ("2026-12-06", "2026-12-11")]


def main():
    F = pd.read_pickle(sys.argv[1])
    rows = [r for r in sp.build(sys.argv[2], sys.argv[3]) if "2026-11-08" <= r["date"] < "2026-12-11"]
    S = pd.DataFrame([{"date": r["date"], "key": r["who"], "stat": r["stat"], "side": r["side"], "line": r["line"], "y": r["y"], "pm": r["pm"]} for r in rows])
    S = S[S.line % 1 == 0.5].merge(F, on=["date", "key"], how="inner"); S = S[S["min10"].notna()]
    cols = fd.featcols(F, False, None); outs = []
    for a, b in CUTS:
        fd.TRAIN_END = a
        Fa = F[F["date"] < a]
        blk = S[(S.date >= a) & (S.date < b)].copy()
        for s in blk.stat.unique():
            sel = blk.stat == s
            mdl, qs, resid = fd.fit_stat(Fa, s, cols)
            X = blk.loc[sel, cols]; mu = mdl.predict(X); bi = np.digitize(mu, qs)
            sd = np.array([resid[i].std() for i in bi]); po = np.array([np.mean(np.maximum(mu_ + resid[i], 0) > l) for mu_, i, l in zip(mu, bi, blk.loc[sel, "line"])])
            sg = np.where(blk.loc[sel, "side"] == "over", 1, -1)
            blk.loc[sel, "mu"] = mu; blk.loc[sel, "sd"] = sd; blk.loc[sel, "p_ours"] = np.where(sg == 1, po, 1 - po); blk.loc[sel, "z"] = sg * (mu - blk.loc[sel, "line"]) / sd
        blk["block"] = a; outs.append(blk[["date", "key", "stat", "side", "line", "y", "pm", "mu", "sd", "p_ours", "z", "block", "min10", "starts5", "rest", "key_out_prev"]])
        print("block", a, len(blk), flush=True)
    pd.concat(outs).to_csv(sys.argv[4], index=False)

if __name__ == "__main__": main()
