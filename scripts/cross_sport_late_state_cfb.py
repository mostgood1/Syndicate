"""College football late-game state test (docs/ai_context/cross_sport_late_state.md). Reads points by quarter only; no prices.
usage: python -I scripts/cross_sport_late_state_cfb.py <dir with games_2023/2024/2025.json.gz>"""
import gzip, json, sys
from pathlib import Path
import numpy as np
import pandas as pd

SEED = 20270102


def load(d, year):
    rows = []
    for g in json.load(gzip.open(Path(d) / f"games_{year}.json.gz")):
        h, a = g.get("homeLineScores"), g.get("awayLineScores")
        if not (g.get("completed") and h and a and len(h) >= 4 and len(a) >= 4):
            continue
        if g.get("homeClassification") != "fbs" or g.get("awayClassification") != "fbs":
            continue
        h3, a3 = sum(h[:3]), sum(a[:3])
        rows.append(dict(id=g["id"], season=year, h3=h3, a3=a3, hq4=h[3], aq4=a[3]))
    return pd.DataFrame(rows)


def boot(x, B=2000, seed=SEED):
    rng = np.random.default_rng(seed)
    x = np.asarray(x, float)
    return float(x.mean()), np.percentile([rng.choice(x, len(x)).mean() for _ in range(B)], [2.5, 97.5])


def diff(a, b, B=2000, seed=SEED):
    rng = np.random.default_rng(seed)
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = [rng.choice(a, len(a)).mean() - rng.choice(b, len(b)).mean() for _ in range(B)]
    return float(a.mean() - b.mean()), np.percentile(d, [2.5, 97.5])


def main(d):
    df = pd.concat([load(d, y) for y in (2023, 2024, 2025)], ignore_index=True)
    m = (df.h3 - df.a3).abs()
    lead = np.where(df.h3 >= df.a3, 1, -1)
    df["margin"] = m
    df["q4tot"] = df.hq4 + df.aq4
    df["flat"] = (df.h3 + df.a3) / 3.0
    df["S"] = df.q4tot - df.flat
    lead_pts3 = np.where(lead > 0, df.h3, df.a3); trail_pts3 = np.where(lead > 0, df.a3, df.h3)
    lead_q4 = np.where(lead > 0, df.hq4, df.aq4); trail_q4 = np.where(lead > 0, df.aq4, df.hq4)
    df["lead_S"] = lead_q4 - lead_pts3 / 3.0
    df["trail_S"] = trail_q4 - trail_pts3 / 3.0
    for win, ys in (("choose (2023-24)", (2023, 2024)), ("judge (2025)", (2025,))):
        s = df[df.season.isin(ys)]
        A, C = s[s.margin >= 24], s[s.margin <= 9]
        t = s[(s.margin >= 1) & (s.margin <= 8)]
        print(f"[{win}] games {len(s)}; group sizes: lead>=24 {len(A)}, control margin<=9 {len(C)}, trailing 1-8 {len(t)}")
        print(f"   mean Q4 surprise: lead>=24 {A.S.mean():+.2f}, control {C.S.mean():+.2f}")
        pt, (lo, hi) = diff(A.S, C.S)
        print(f"   T1 (lead>=24 minus control): {pt:+.2f} [{lo:+.2f}, {hi:+.2f}]")
        pt, (lo, hi) = diff(t.trail_S, t.lead_S)
        print(f"   T2 (trailer minus leader, margin 1-8): {pt:+.2f} [{lo:+.2f}, {hi:+.2f}]   (trailer {t.trail_S.mean():+.2f}, leader {t.lead_S.mean():+.2f})")


if __name__ == "__main__":
    main(sys.argv[1])
