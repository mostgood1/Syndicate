"""Walk-forward NCAAF total models (research). Compare on the same games:

  T0 league mean | T1 plain earlier-games average (shrunk) | T2 points ridge | T3 pace x efficiency.

    PYTHONPATH=. python scripts/ncaaf_total_lab.py --data DIR --eval 2024 2025
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from scripts.ncaaf_rating_grade import Lab, run_ridge, slices, report, abs_mae, MIN_WEEK


def _ridge(X, y, w, pen, mu0=None):
    A = (X * w[:, None]).T @ X + np.diag(pen)
    b = (X * w[:, None]).T @ y + (pen * mu0 if mu0 is not None else 0)
    return np.linalg.solve(A, b)


def run_totals(lab: Lab, Y: int, k_plain=4.0, rho=0.5, lam_p=8.0, lam_e=8.0):
    """Returns {name: {gid: total}}; only names with data."""
    teams = lab.teams
    ti = {t: i for i, t in enumerate(teams)}
    T = len(teams)
    out = {"t0": {}, "t1": {}, "t3": {}}
    weeks = sorted({g.week for g in lab.games if g.season == Y and g.week >= MIN_WEEK})
    for w in weeks:
        hist = [g for g in lab.games if (g.season, g.week) < (Y, w) and g.season >= Y - 1]
        wt = {id(g): (1.0 if g.season == Y else rho) for g in hist}
        lg_tot = np.average([g.total for g in hist], weights=[wt[id(g)] for g in hist])
        # T1: each team's weighted mean of points scored / allowed, shrunk to the league mean
        sc, al, n = np.zeros(T), np.zeros(T), np.zeros(T)
        for g in hist:
            for t, s, a in ((g.home, g.hp, g.ap), (g.away, g.ap, g.hp)):
                i = ti[t]; x = wt[id(g)]
                sc[i] += x * s; al[i] += x * a; n[i] += x
        m_sc = (sc + k_plain * lg_tot / 2) / (n + k_plain)
        m_al = (al + k_plain * lg_tot / 2) / (n + k_plain)
        # T3 pace x efficiency (games with drive data only)
        dg = [g for g in hist if g.gid in lab.drives]
        Xp = np.zeros((len(dg), 1 + T)); yp = np.zeros(len(dg)); wp = np.zeros(len(dg))
        Xe, ye, we = [], [], []
        for r, g in enumerate(dg):
            ds = lab.drives[g.gid]
            Xp[r, 0] = 1; Xp[r, 1 + ti[g.home]] = 1; Xp[r, 1 + ti[g.away]] = 1
            yp[r] = len(ds); wp[r] = wt[id(g)]
            for off, dfn, pts in ((g.home, g.away, g.hp), (g.away, g.home, g.ap)):
                nd = max(sum(1 for d in ds if d["offense"] == off), 1)
                row = np.zeros(2 + 2 * T); row[0] = 1; row[2 + ti[off]] = 1; row[2 + T + ti[dfn]] = 1
                row[1] = 1 if off == g.home and not g.neutral else (-1 if not g.neutral else 0)
                Xe.append(row); ye.append(pts / nd); we.append(wt[id(g)] * nd)
        have3 = len(dg) > 300
        if have3:
            penp = np.full(1 + T, lam_p); penp[0] = 1e-6
            bp = _ridge(Xp, yp, wp, penp)
            Xe, ye, we = np.array(Xe), np.array(ye), np.array(we)
            pene = np.full(2 + 2 * T, lam_e); pene[0] = 1e-6; pene[1] = 1e-3
            be = _ridge(Xe, ye, we, pene)
        for g in lab.games:
            if g.season != Y or g.week != w:
                continue
            i, j = ti[g.home], ti[g.away]
            out["t0"][g.gid] = lg_tot
            out["t1"][g.gid] = (m_sc[i] + m_al[j]) / 2 + (m_sc[j] + m_al[i]) / 2
            if have3:
                D = bp[0] + bp[1 + i] + bp[1 + j]
                hppd = be[0] + (0 if g.neutral else be[1]) + be[2 + i] + be[2 + T + j]
                appd = be[0] + (0 if g.neutral else -be[1]) + be[2 + j] + be[2 + T + i]
                out["t3"][g.gid] = D / 2 * (hppd + appd)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--eval", type=int, nargs="+", default=[2024, 2025])
    ap.add_argument("--polls")
    a = ap.parse_args()
    lab = Lab(Path(a.data), [2023, 2024, 2025], polls=a.polls)
    tags = slices(lab)
    P = {"t0": {}, "t1": {}, "t3": {}, "t2": {}}
    for Y in a.eval:
        o = run_totals(lab, Y)
        for k, v in o.items():
            P[k].update({i: (0.0, x) for i, x in v.items()})
        P["t2"].update(run_ridge(lab, Y, dict(kind="pts", lam=10, rho=0.5, conf=True, lam_conf=30, fade=12, pscale=1.0)))
    report(lab, P, [("t1", "t0"), ("t2", "t1"), ("t3", "t1"), ("t3", "t2")], tags, set(a.eval), what=("total",))
    gm = {g.gid: g for g in lab.games}
    ids = list(set.intersection(*[set(p) for p in P.values()]))
    y = np.array([gm[i].total for i in ids], float)
    for k in P:
        v = np.array([P[k][i][1] for i in ids])
        print(k, "MAE %.2f corr %.3f signed %+.2f" % (np.abs(v - y).mean(), np.corrcoef(v, y)[0, 1], (v - y).mean()))


if __name__ == "__main__":
    main()
