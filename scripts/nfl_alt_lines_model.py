"""How far past results landed from the consensus main line, to price ALTERNATE lines when the book's alternate prices are not available.
Player yards: past cheat sheets (rows priced near 50%, 0.44-0.56) with the graded actual value (production's reconciler). Game total and spread: nflverse schedules (closing lines, scores),
regular season 2015+. P(stat below an alternate line) = empirical share of past results below it, with the main line as the centre (residual centred on the sample median).
Calibration check = fit on the earlier part of the dates/seasons, score on the later part.
Usage: python nfl_alt_lines_model.py <resid.pkl> <schedules.csv.gz>"""
from __future__ import annotations

import sys
import numpy as np
import pandas as pd


def cdf_fn(rel: np.ndarray):
    r = np.sort(rel - np.median(rel))
    return lambda x: float(np.searchsorted(r, x, side="left")) / len(r)


def main(resid, sched) -> None:
    D = pd.read_pickle(resid)
    D = D[((D.mkt == "Passing Yards") | (D.line >= 25))].copy()
    D["rel"] = (D.v - D.line) / D.line
    out = {}
    for mkt in ("Passing Yards", "Receiving Yards"):
        g = D[D.mkt == mkt].sort_values("d")
        days = sorted(g.d.unique())
        cut = days[len(days) // 2]
        fit, test = g[g.d < cut], g[g.d >= cut]
        f = cdf_fn(fit.rel.values)
        print(f"{mkt}: n={len(g)} (fit {len(fit)}, test {len(test)}), relative sd {g.rel.std():.3f}, median centre {g.rel.median():+.3f}")
        # alt thresholds as multiples of the main line: under line*(1+k) for k in -0.4..+0.4
        res = []
        for k in np.arange(-0.4, 0.41, 0.05):
            pred = f(k)
            hit = float(((test.v < test.line * (1 + k + np.median(fit.rel))) .mean()))
            res.append((round(k, 2), round(pred, 3), round(hit, 3)))
        for a, b in ((0.0, 0.5), (0.5, 0.65), (0.65, 0.8), (0.8, 1.01)):
            sel = [x for x in res if a <= x[1] < b]
            if sel:
                print(f"   called {a:.2f}-{b:.2f}: pred mean {np.mean([x[1] for x in sel]):.3f} actual on later dates {np.mean([x[2] for x in sel]):.3f} ({len(sel)} thresholds)")
        out[mkt] = cdf_fn(g.rel.values)
    S = pd.read_csv(sched)
    S = S[(S.season >= 2015) & (S.game_type == "REG") & S.home_score.notna() & S.total_line.notna() & S.spread_line.notna()].copy()
    S["tot"] = S.home_score + S.away_score
    S["tres"] = S.tot - S.total_line
    S["mres"] = (S.home_score - S.away_score) - S.spread_line  # result minus home-favoured spread: >0 means home beat the line
    fit, test = S[S.season <= 2022], S[S.season >= 2023]
    for name, col, scale in (("Game total", "tres", 1), ("Spread", "mres", 1)):
        f = cdf_fn(fit[col].values)
        print(f"{name}: n={len(S)} (fit {len(fit)} through 2022, test {len(test)}), sd {S[col].std():.2f}")
        res = []
        for k in np.arange(-14, 14.1, 1.0):
            res.append((k, f(k), float((test[col] - fit[col].median() < k).mean())))
        for a, b in ((0.0, 0.5), (0.5, 0.65), (0.65, 0.8), (0.8, 1.01)):
            sel = [x for x in res if a <= x[1] < b]
            if sel:
                print(f"   called {a:.2f}-{b:.2f}: pred {np.mean([x[1] for x in sel]):.3f} actual {np.mean([x[2] for x in sel]):.3f}")
        out[name] = (f, S[col].values)
    import pickle
    pickle.dump({"pass": D[D.mkt == "Passing Yards"].rel.values, "rec": D[D.mkt == "Receiving Yards"].rel.values, "tres": S.tres.values, "mres": S.mres.values}, open("/home/syndicate-dev/ml_run/nfl_alt_resid.pkl", "wb"))


if __name__ == "__main__":
    main(*sys.argv[1:3])
