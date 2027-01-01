"""Fit the registered NBA `history` kinds (docs/ai_context/sport_reason_fitting_plan.md, section "NBA `history` kind"). Training file only.
usage: python -I scripts/sport_reason_fit_history_nba.py <facts_props_nba.csv.gz> <features.csv from sport_reason_history_features_nba.py>"""
import importlib.util, sys
from pathlib import Path
import numpy as np
import pandas as pd

spec = importlib.util.spec_from_file_location("fitnba", Path(__file__).parent / "sport_reason_fit_nba.py")
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
SEED = 20270101
FIRE = 0.25
KINDS = {"history_l5": "z5", "history_l10": "z10", "history_l20": "z20", "history_opp": "z_opp"}


def main(facts, feats):
    d = F.load(facts)
    f = pd.read_csv(feats, low_memory=False)
    f["player_id"] = f["player_id"].astype(float)
    d["player_id"] = d["player_id"].astype(float)
    d = d.merge(f[["game_id", "market", "player_id"] + list(KINDS.values())], on=["game_id", "market", "player_id"], how="left")
    d = d[d.slate >= "2026-10-20"].reset_index(drop=True)
    print(f"plays {len(d)} games {d.game_id.nunique()} slates {d.slate.min()}..{d.slate.max()}")
    x = {k: pd.Series(np.where(d[c].abs() >= FIRE, np.sign(d[c]), 0.0), index=d.index) for k, c in KINDS.items()}
    fr = F.side_frame(d, x, list(KINDS))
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
    t = pd.DataFrame(rows)
    t["holm_p"] = F.holm(t["p"].to_numpy())
    t["verdict"] = np.where((t.holm_p < 0.05) & (t.fires >= 300) & (t.games >= 100) & (np.sign(t.half1) == np.sign(t.half2)) & (t.added > 0), "PASS",
                            np.where(t.hi < 1.0, "FAIL (interval excludes +1.0)", "CAN'T TELL"))
    pd.set_option("display.width", 250); pd.set_option("display.float_format", lambda v: f"{v:.3f}")
    print(t.to_string(index=False))


if __name__ == "__main__":
    main(*sys.argv[1:3])
