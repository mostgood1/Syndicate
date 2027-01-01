"""The registered combined reason score (docs/ai_context/sport_reason_fitting_plan.md, section "ONE combined score per sport"). Training file only.
usage: python -I scripts/sport_reason_combined.py nba|nhl|nfl <facts_props_<sport>.csv.gz> [history_features.csv matchup_pos_features.csv]   (the two extras are NBA only)"""
import importlib.util, json, sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import nnls

SEED = 20270101
LAMBDAS = [10, 30, 100, 300, 1000, 3000]          # per 1,000 plays
FOLDS = 5
NBA_KINDS = ["role", "matchup", "teammates_out", "script", "rest_travel", "line_history", "history_hit", "history_l10", "history_opp", "matchup_pos"]
KINDS = {"nba": NBA_KINDS, "nhl": ["role", "matchup", "script", "rest_travel", "line_history", "history_hit"], "nfl": ["role", "matchup", "script", "rest_travel", "line_history", "history_hit"]}


def module(sport):
    spec = importlib.util.spec_from_file_location(f"fit_{sport}", Path(__file__).parent / f"sport_reason_fit_{sport}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def design(sport, m, path, extras):
    d = m.load(path)
    x = m.stances(d)
    x["history_hit"] = x["history"]
    if sport == "nba":
        hf, mf = (pd.read_csv(p, low_memory=False) for p in extras)
        for df in (d, hf, mf):
            df["player_id"] = pd.to_numeric(df["player_id"], errors="coerce")
        d = d.merge(hf[["game_id", "market", "player_id", "z10", "z_opp"]].drop_duplicates(["game_id", "market", "player_id"]), on=["game_id", "market", "player_id"], how="left")
        d = d.merge(mf[["game_id", "market", "player_id", "mp_dir"]].drop_duplicates(["game_id", "market", "player_id"]), on=["game_id", "market", "player_id"], how="left")
        keep = d.slate >= "2026-10-20"
        # the stances were computed on the unmerged frame: recompute on the merged one (same order/index after the merge)
        x = m.stances(d)
        x["history_hit"] = x["history"]
        x["history_l10"] = pd.Series(np.where(d.z10.abs() >= 0.25, np.sign(d.z10), 0.0), index=d.index)
        x["history_opp"] = pd.Series(np.where(d.z_opp.abs() >= 0.25, np.sign(d.z_opp), 0.0), index=d.index)
        x["matchup_pos"] = d.mp_dir.fillna(0.0)
        d = d[keep].reset_index(drop=True)
        x = {k: v[keep.to_numpy()].reset_index(drop=True) for k, v in x.items()}
    return d, x


def fit_w(X, y, lam_per_1000):
    n = len(y)
    xm, ym = X.mean(axis=0), y.mean()
    Xc, yc = X - xm, y - ym
    lam = lam_per_1000 * n / 1000.0
    A = np.vstack([Xc, np.sqrt(lam) * np.eye(X.shape[1])]); b = np.concatenate([yc, np.zeros(X.shape[1])])
    w, _ = nnls(A, b)
    return w


def blocks(d):
    slates = np.sort(d.slate.unique())
    edges = np.array_split(slates, FOLDS)
    return np.array([[i for i, e in enumerate(edges) if s in set(e)][0] for s in d.slate])


def run(sport, m, d, x, kinds, label):
    X = np.column_stack([x[k].to_numpy(float) for k in kinds]); y = (d.y_over - d.base_over).to_numpy(float)
    fold = blocks(d)
    cv = {}
    for lam in LAMBDAS:
        err = np.zeros(len(y))
        for f in range(FOLDS):
            tr, te = fold != f, fold == f
            w = fit_w(X[tr], y[tr], lam)
            icp = (y[tr] - X[tr] @ w).mean()
            err[te] = (y[te] - (icp + X[te] @ w)) ** 2
        per = np.array([err[fold == f].mean() for f in range(FOLDS)])
        cv[lam] = (err.mean(), per.std(ddof=1) / np.sqrt(FOLDS))
    best = min(cv, key=lambda k: cv[k][0]); lim = cv[best][0] + cv[best][1]
    lam = max(l for l in LAMBDAS if cv[l][0] <= lim)
    print(f"[{label}] CV mse by lambda:", {l: round(v[0] * 1e4, 3) for l, v in cv.items()}, f"best {best}, one-SE choice {lam}")
    oof = np.zeros(len(y))
    for f in range(FOLDS):
        tr, te = fold != f, fold == f
        oof[te] = X[te] @ fit_w(X[tr], y[tr], lam)
    wfull = fit_w(X, y, lam)
    print(f"[{label}] weights (all training):", {k: round(float(v), 4) for k, v in zip(kinds, wfull)})
    a = np.abs(oof); nz = a > 1e-12
    cut = np.quantile(a[nz], 0.8) if nz.sum() else np.inf
    top = nz & (a >= cut)
    sign = pd.Series(np.where(top, np.sign(oof), 0.0), index=d.index)
    fr = m.side_frame(d, {"top": sign}, ["top"])["top"]
    pt, lo, hi, p = m.boot(fr, "add", seed=SEED)
    mid = d.slate.sort_values().iloc[len(d) // 2]
    h1, h2 = fr[fr.slate < mid]["add"].mean() * 100, fr[fr.slate >= mid]["add"].mean() * 100
    bias = float((d.y_over - d.base_over).mean())
    print(f"[{label}] top fifth: {len(fr)} plays over {fr.game.nunique()} games, win {fr.y.mean():.3f}, added {pt * 100:+.2f} [{lo * 100:+.2f}, {hi * 100:+.2f}] one-sided p {p:.3f}, halves {h1:+.2f} / {h2:+.2f}, "
          f"return DK {fr.ret_dk.mean() * 100:+.1f}% best {fr.ret_best.mean() * 100:+.1f}%")
    for nm, sg in (("over", 1), ("under", -1)):
        mm = sign == sg
        yy = d.y_over[mm] if sg == 1 else 1 - d.y_over[mm]; bb = d.base_over[mm] if sg == 1 else 1 - d.base_over[mm]
        add = (yy - bb) * 100
        print(f"    {nm}: {mm.sum()} plays, added {add.mean():+.2f}, bias-adjusted {add.mean() - (bias * 100 if sg == 1 else -bias * 100):+.2f}")
    # AUDIT (not part of the registered pass rule): the same plays against plays on the same side in the same market, line and 5-point chance bucket that are NOT in the top fifth
    side_base = np.where(sign > 0, d.base_over, 1 - d.base_over); side_y = np.where(sign > 0, d.y_over, 1 - d.y_over)
    cell = pd.DataFrame({"m": d.market, "line": d.line, "sg": np.sign(oof), "b": (side_base * 20).round() / 20, "add": side_y - side_base, "top": top, "game": d.game_id, "nz": nz})
    cell = cell[cell.nz]
    ref = cell[~cell.top].groupby(["m", "line", "sg", "b"])["add"].mean().rename("ref")
    tp = cell[cell.top].join(ref, on=["m", "line", "sg", "b"]).dropna(subset=["ref"])
    pm = tp.assign(diff=tp["add"] - tp["ref"])
    ptm, lom, him, pm_p = m.boot(pm.rename(columns={"diff": "addm"}), "addm", seed=SEED) if len(pm) else (np.nan,) * 4
    print(f"[{label}] AUDIT price-matched: {len(pm)} of {len(fr)} plays have a same-cell comparison; added over them {ptm * 100:+.2f} [{lom * 100:+.2f}, {him * 100:+.2f}] one-sided p {pm_p:.3f}")
    need = 100 if sport == "nfl" else 300
    games_need = 40 if sport == "nfl" else 100
    verdict = "PASS" if (p < 0.05 and len(fr) >= need and fr.game.nunique() >= games_need and np.sign(h1) == np.sign(h2) and pt > 0) else ("FAIL (interval excludes +1.0)" if hi * 100 < 1.0 else "CAN'T TELL")
    print(f"[{label}] verdict: {verdict}")
    return dict(weights=dict(zip(kinds, map(float, wfull))), lam=lam, top_index=set(np.flatnonzero(top)), plays=len(fr), added=pt * 100, lo=lo * 100, hi=hi * 100, p=p, verdict=verdict)


def main(sport, path, *extras):
    m = module(sport)
    d, x = design(sport, m, path, extras)
    kinds = KINDS[sport]
    print(f"{sport}: plays {len(d)} games {d.game_id.nunique()} slates {d.slate.min()}..{d.slate.max()}; fires per input:", {k: int((x[k] != 0).sum()) for k in kinds})
    full = run(sport, m, d, x, kinds, "all inputs")
    nl = run(sport, m, d, x, [k for k in kinds if k != "line_history"], "without line_history")
    inter = len(full["top_index"] & nl["top_index"])
    print(f"overlap of the two top fifths: {inter} plays ({inter / max(1, len(full['top_index'])):.0%} of the full one)")
    json.dump({"sport": sport, "kinds": kinds, "weights_all": full["weights"], "weights_without_line_history": nl["weights"], "lambda": [full["lam"], nl["lam"]]}, open(f"{Path.home()}/syndicate_private/history/combined_{sport}.json", "w"))


if __name__ == "__main__":
    main(*sys.argv[1:])
