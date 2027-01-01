"""Fit the registered NHL/NFL `history` kinds (docs/ai_context/sport_reason_fitting_plan.md, section "NHL and NFL `history` kind"). Training file only.
usage: python -I scripts/sport_reason_fit_history_nhl_nfl.py nhl|nfl <facts_props_<sport>.csv.gz>
Prints the fire counts first (no outcome), then the outcomes."""
import importlib.util, sys
from pathlib import Path
import numpy as np
import pandas as pd

SEED = 20270101
FIRE, K, MIN_N = 0.25, 10.0, 5
MIN_SEASON = {"nhl": 8, "nfl": 4}


def features(d, sport):
    s = np.where(d.games_prior_season >= MIN_SEASON[sport], d.stat_season, d.stat_l10)
    sd = d.stat_std_l10.fillna(0.25).clip(lower=0.25)
    out = {}
    for n, col in ((5, "stat_l5"), (10, "stat_l10")):
        k = np.minimum(n, d.games_prior_total)
        m = (k * d[col] + K * s) / (k + K)
        z = (m - d.line) / sd
        z = z.where(k >= MIN_N)
        out[f"history_l{n}"] = pd.Series(np.where(z.abs() >= FIRE, np.sign(z), 0.0), index=d.index)
    return out


def main(sport, facts):
    spec = importlib.util.spec_from_file_location("fit", Path(__file__).parent / f"sport_reason_fit_{sport}.py")
    F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
    d = F.load(facts)
    x = features(d, sport)
    print(f"{sport}: plays {len(d)} games {d.game_id.nunique()} slates {d.slate.min()}..{d.slate.max()}")
    for k, v in x.items():
        print(f"  fires (features only) {k}: {int((v != 0).sum())}")
    fr = F.side_frame(d, x, list(x))
    bias = float((d.y_over - d.base_over).mean())
    print(f"side bias: overs finish {bias * 100:+.2f} points against the no-vig chance")
    mid = d.slate.sort_values().iloc[len(d) // 2]
    rows = []
    for k, df in fr.items():
        pt, lo, hi, p = F.boot(df, "add", seed=SEED)
        h1, h2 = df[df.slate < mid]["add"].mean(), df[df.slate >= mid]["add"].mean()
        dk = df.ret_dk.dropna()
        rows.append(dict(kind=k, fires=len(df), games=df.game.nunique(), win=df.y.mean(), added=pt * 100, lo=lo * 100, hi=hi * 100, p=p, half1=h1 * 100, half2=h2 * 100,
                         ret_dk=dk.mean() * 100 if len(dk) else np.nan, ret_best=df.ret_best.mean() * 100))
        for nm in ("over", "under"):
            m = (x[k] == (1 if nm == "over" else -1))
            y = d.y_over[m] if nm == "over" else 1 - d.y_over[m]
            base = d.base_over[m] if nm == "over" else 1 - d.base_over[m]
            add = (y - base) * 100
            adj = add - (bias * 100 if nm == "over" else -bias * 100)
            print(f"  {k} {nm}: {m.sum()} fires, added {add.mean():+.2f}, bias-adjusted {adj.mean():+.2f}")
    # AUDIT (added after the registered result was read; not part of the pass rule): the fires against plays on the same side, market, line and
    # 5-point chance bucket that did NOT fire for that kind
    for k in x:
        sg = np.sign(x[k]).to_numpy()
        side_base = np.where(sg > 0, d.base_over, 1 - d.base_over); side_y = np.where(sg > 0, d.y_over, 1 - d.y_over)
        side = np.where(sg == 0, np.where(d.base_over >= 0.5, 1, -1), sg)   # non-fires are compared on the side the book leans
        cell = pd.DataFrame({"m": d.market, "line": d.line, "sg": side, "b": (np.where(side > 0, d.base_over, 1 - d.base_over) * 20).round() / 20,
                             "add": np.where(side > 0, d.y_over - d.base_over, (1 - d.y_over) - (1 - d.base_over)), "fire": sg != 0, "game": d.game_id})
        ref = cell[~cell.fire].groupby(["m", "line", "sg", "b"])["add"].mean().rename("ref")
        tp = cell[cell.fire].join(ref, on=["m", "line", "sg", "b"]).dropna(subset=["ref"])
        tp = tp.assign(addm=tp["add"] - tp["ref"])
        if len(tp):
            ptm, lom, him, pm_p = F.boot(tp, "addm", seed=SEED)
            print(f"AUDIT price-matched {k}: {len(tp)} of {int((sg != 0).sum())} fires have a same-cell comparison; added {ptm * 100:+.2f} [{lom * 100:+.2f}, {him * 100:+.2f}] one-sided p {pm_p:.3f}")
    t = pd.DataFrame(rows)
    t["holm_p"] = F.holm(t["p"].to_numpy())
    t["verdict"] = np.where((t.holm_p < 0.05) & (t.fires >= 300) & (t.games >= 100) & (np.sign(t.half1) == np.sign(t.half2)) & (t.added > 0), "PASS",
                            np.where(t.hi < 1.0, "FAIL (interval excludes +1.0)", "CAN'T TELL"))
    pd.set_option("display.width", 250); pd.set_option("display.float_format", lambda v: f"{v:.3f}")
    print(t.to_string(index=False))


if __name__ == "__main__":
    main(*sys.argv[1:3])
