"""Fit the registered NBA position-level matchup kind (plan doc, section "NBA `matchup_pos`"). Training file only.
usage: python -I scripts/sport_reason_fit_matchup_pos_nba.py <facts_props_nba.csv.gz> <features.csv from sport_reason_matchup_pos_features_nba.py>"""
import importlib.util, sys
from pathlib import Path
import numpy as np
import pandas as pd

spec = importlib.util.spec_from_file_location("fitnba", Path(__file__).parent / "sport_reason_fit_nba.py")
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
SEED = 20270101


def main(facts, feats):
    d = F.load(facts)
    f = pd.read_csv(feats, low_memory=False)
    for df in (d, f):
        df["player_id"] = pd.to_numeric(df["player_id"], errors="coerce")
    d = d.merge(f[["game_id", "market", "player_id", "mp_dir"]].drop_duplicates(["game_id", "market", "player_id"]), on=["game_id", "market", "player_id"], how="left")
    d = d[d.slate >= "2026-10-20"].reset_index(drop=True)
    x = {"matchup_pos": d.mp_dir.fillna(0.0)}
    fr = F.side_frame(d, x, ["matchup_pos"])["matchup_pos"]
    bias = float((d.y_over - d.base_over).mean())
    mid = d.slate.sort_values().iloc[len(d) // 2]
    pt, lo, hi, p = F.boot(fr, "add", seed=SEED)
    h1, h2 = fr[fr.slate < mid]["add"].mean() * 100, fr[fr.slate >= mid]["add"].mean() * 100
    print(f"plays {len(d)} games {d.game_id.nunique()}; side bias overs {bias * 100:+.2f}")
    print(f"matchup_pos: fires {len(fr)} games {fr.game.nunique()} win {fr.y.mean():.3f} added {pt * 100:+.2f} [{lo * 100:+.2f}, {hi * 100:+.2f}] one-sided p {p:.3f} halves {h1:+.2f} / {h2:+.2f}"
          f" ret_dk {fr.ret_dk.mean() * 100:+.1f}% ret_best {fr.ret_best.mean() * 100:+.1f}%")
    for nm, sign in (("over (soft)", 1), ("under (tough)", -1)):
        m = x["matchup_pos"] == sign
        y = d.y_over[m] if sign == 1 else 1 - d.y_over[m]
        base = d.base_over[m] if sign == 1 else 1 - d.base_over[m]
        add = (y - base) * 100
        print(f"  {nm}: {m.sum()} fires, added {add.mean():+.2f}, bias-adjusted {add.mean() - (bias * 100 if sign == 1 else -bias * 100):+.2f}")
    v = "PASS" if (p < 0.05 and len(fr) >= 300 and fr.game.nunique() >= 100 and np.sign(h1) == np.sign(h2) and pt > 0) else ("FAIL (interval excludes +1.0)" if hi * 100 < 1.0 else "CAN'T TELL")
    print("verdict:", v)


if __name__ == "__main__":
    main(*sys.argv[1:3])
