"""Price-matched AUDIT of the three gate leads (docs/ai_context/sport_reason_fitting_plan.md, "AUDIT of the three reasons that move a prop up").
usage: python -I scripts/sport_reason_audit_leads.py <sport> <facts_train.csv.gz> <facts_holdout.csv.gz> <tmp_concat.csv.gz>
The line-history stance is computed on training + holdout together, then split by slate (train <= 2026-12-13)."""
import importlib.util, sys
from pathlib import Path
import numpy as np
import pandas as pd

SEED = 20270101
TRAIN_END = "2026-12-13"


def fire_and_side(sport, d, x):
    if sport == "nhl":
        ok = d.market.isin(["player_goals", "player_assists", "player_points"])
        r = x["role"] * ok
        return r != 0, np.sign(r)
    if sport == "nfl":
        steady = (d.snap_pct_l5 - d.snap_pct_season).abs() <= 0.03
    else:
        steady = (d.minutes_l5 - d.minutes_season).abs() <= 1.0
    f = (x["line_history"] == -1) & steady
    return f, pd.Series(np.where(f, -1, 0), index=d.index)


def audit(F, d, fire, sg, label):
    res = []
    for side in (1, -1):
        base = d.base_over if side > 0 else 1 - d.base_over
        y = d.y_over if side > 0 else 1 - d.y_over
        cell = pd.DataFrame({"m": d.market, "line": d.line, "b": (base * 20).round() / 20, "add": y - base, "fire": fire & (sg == side), "other": ~(fire & (sg == side)) & ~fire, "game": d.game_id})
        cell["side"] = side
        res.append(cell)
    cell = pd.concat(res)
    ref = cell[cell.other].groupby(["side", "m", "line", "b"])["add"].mean().rename("ref")
    fr = cell[cell.fire]
    tp = fr.join(ref, on=["side", "m", "line", "b"]).dropna(subset=["ref"])
    tp = tp.assign(addm=tp["add"] - tp["ref"])
    un = fr.assign(addu=fr["add"])
    out = {}
    for nm, df, col in (("unmatched", un, "addu"), ("price-matched", tp, "addm")):
        if len(df) < 5:
            print(f"  [{label}] {nm}: {len(df)} fires, too few"); continue
        pt, lo, hi, p = F.boot(df.rename(columns={"game": "game"}), col, seed=SEED)
        out[nm] = pt * 100
        print(f"  [{label}] {nm}: {len(df)} fires over {df.game.nunique()} games, added {pt * 100:+.2f} [{lo * 100:+.2f}, {hi * 100:+.2f}] one-sided p {p:.3f}")
    return out


def main(sport, train, hold, tmp):
    spec = importlib.util.spec_from_file_location("fit", Path(__file__).parent / f"sport_reason_fit_{sport}.py")
    F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
    a, b = pd.read_csv(train, low_memory=False), pd.read_csv(hold, low_memory=False)
    pd.concat([a, b], ignore_index=True).to_csv(tmp, index=False)
    d = F.load(tmp)
    if sport == "nba":
        d = d  # stances below; training rows before 2026-10-20 are used only as line history
    x = F.stances(d)
    fire, sg = fire_and_side(sport, d, x)
    lo_slate = "2026-10-20" if sport == "nba" else "0000"
    tr = ((d.slate <= TRAIN_END) & (d.slate >= lo_slate)).to_numpy()
    ho = (d.slate > TRAIN_END).to_numpy()
    print(f"{sport}: plays train {tr.sum()} later {ho.sum()}; fires train {int(fire[tr].sum())} later {int(fire[ho].sum())}")
    for label, m in (("training", tr), ("later games", ho)):
        dd = d[m].reset_index(drop=True)
        audit(F, dd, fire[m].reset_index(drop=True), sg[m].reset_index(drop=True), label)


if __name__ == "__main__":
    main(*sys.argv[1:5])
