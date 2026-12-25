"""THE CLOSED NBA FINAL TEST, run once: legs dated 2026-12-11..2026-12-24 (all priced main lines, both sides, 2+ books), mean model trained on box scores before 2026-12-11 only,
two variants: clean and + pregame injury inputs (nba_injury_feats). Writes the scored legs; analysis is a separate step under the rule written beforehand.
Usage: python -W ignore nba_final_test.py BOX_DIR QUOTE_DIR OUT.csv"""
import os, sys
import numpy as np, pandas as pd
import nba_leg_model as m, fit_nba_distribution as fd, nba_universe as nu, nba_injury_feats as inj

FINAL = ("2026-12-11", "2026-12-25")


def main():
    box = m.load_box(sys.argv[1]); F = m.features(box)
    st = inj.load_status(os.path.expanduser("~/nba_history/nba_injury_reports_2025_26.csv.gz"), "/tmp/claude-1002/scr/injuries_2627.csv")
    tf = inj.team_features(box, st); F = F.merge(tf, on=["date", "team"], how="left")
    S = nu.universe(sys.argv[2]); S = S[(S.date >= FINAL[0]) & (S.date < FINAL[1])]
    ycols = [f"y_{s}" for s in m.BASE + list(m.COMBO)]
    clean = fd.featcols(F, False, None); clean = [c for c in clean if not c.startswith("inj_")]; withi = clean + [c for c in F.columns if c.startswith("inj_")]
    Fd = F.drop_duplicates(["date", "key"], keep=False)
    S = S.merge(Fd[["date", "key"] + sorted(set(withi)) + ycols], on=["date", "key"], how="inner"); S = S[S.min10.notna()].copy()
    S["act"] = [getattr(r, "y_" + r.stat) for r in S.itertuples()]; S = S[S.act != S.line]
    S["y"] = np.where(S.side == "over", S.act > S.line, S.act < S.line).astype(float)
    fd.TRAIN_END = FINAL[0]
    for name, cols in (("clean", clean), ("inj", withi)):
        S[f"z_{name}"] = np.nan; S[f"p_{name}"] = np.nan
        for s in S.stat.unique():
            sel = S.stat == s; mdl, qs, resid = fd.fit_stat(F, s, cols)
            mu = mdl.predict(S.loc[sel, cols]); bi = np.digitize(mu, qs); sd = np.array([resid[i].std() for i in bi])
            po = np.array([np.mean(np.maximum(mu_ + resid[i], 0) > l) for mu_, i, l in zip(mu, bi, S.loc[sel, "line"])])
            sg = np.where(S.loc[sel, "side"] == "over", 1, -1)
            S.loc[sel, f"p_{name}"] = np.where(sg == 1, po, 1 - po); S.loc[sel, f"z_{name}"] = sg * (mu - S.loc[sel, "line"]) / sd
        print("done", name, flush=True)
    S[["date", "key", "stat", "line", "side", "pm", "books", "best", "event", "y", "act", "p_clean", "z_clean", "p_inj", "z_inj", "inj_core_out_n", "inj_core_out_min"]].to_csv(sys.argv[3], index=False)

if __name__ == "__main__": main()
