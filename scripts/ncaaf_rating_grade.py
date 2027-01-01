"""Walk-forward grade of the NCAAF rating lab (see ncaaf_rating_lab.py).

    PYTHONPATH=. ~/venv/bin/python scripts/ncaaf_rating_grade.py --data DIR --eval 2024 2025

Prints coverage first, then paired MAE gaps with game-clustered bootstrap CIs,
overall and in the slices Amyn asked about. Nothing is written to the app.
"""

from __future__ import annotations

import argparse
import itertools
from pathlib import Path

import numpy as np

from scripts.ncaaf_rating_lab import (
    POWER, Game, Obs, drive_side_values, ep_table, fit_ridge, load_drives, load_games,
    load_sp, norm, predict_points,
)

MIN_WEEK = 4


def load_polls(path: Path) -> dict[int, list[tuple[str, dict[int, int]]]]:
    """AP poll by season: sorted [(poll_date, {team_id: rank})]. A game uses the latest
    poll dated BEFORE its kickoff."""
    import csv

    by: dict[int, dict[str, dict[int, int]]] = {}
    for r in csv.DictReader(open(path)):
        if r["poll"] != "AP":
            continue
        by.setdefault(int(r["season"]), {}).setdefault(r["poll_date"], {})[int(r["team_id"])] = int(r["rank"])
    return {y: sorted(d.items()) for y, d in by.items()}


def ranks_before(lab, g: Game) -> dict[int, int]:
    best = {}
    for date, m in lab.polls.get(g.season, []):
        if date < g.date.replace(".000Z", "Z"):
            best = m
    return best


class Lab:
    def __init__(self, data: Path, seasons, ep_seasons=(2023,), polls=None):
        self.games = load_games(data, seasons)
        self.drives = load_drives(data, seasons)
        self.sp = {y: load_sp(data, y) for y in seasons}
        gids = {g.gid for g in self.games if g.season in ep_seasons}
        self.table = ep_table(self.drives, gids) if self.drives else None
        self.teams = sorted({g.home for g in self.games} | {g.away for g in self.games})
        self.confs = sorted({g.hconf for g in self.games} | {g.aconf for g in self.games})
        self.mu_pts = float(np.mean([g.hp + g.ap for g in self.games])) / 2.0
        # drive-based per team-game values
        self.dv: dict[int, dict] = {}
        if self.drives:
            ndr = []
            for g in self.games:
                if g.gid in self.drives:
                    v = drive_side_values(self.drives[g.gid], self.table)
                    self.dv[g.gid] = v
                    ndr += [x[1] for x in v.values()]
            self.dpg = float(np.mean(ndr)) if ndr else 10.0
        self.polls = load_polls(Path(polls)) if polls else {}
        self.first_elo: dict[tuple[int, str], float] = {}
        for g in self.games:
            if g.helo is not None:
                self.first_elo.setdefault((g.season, g.home), g.helo)
                self.first_elo.setdefault((g.season, g.away), g.aelo)

    # -- observations ---------------------------------------------------------
    def target(self, g: Game, side: str, kind: str, mix: float = 0.5) -> float | None:
        pts = g.hp if side == "h" else g.ap
        if kind == "pts":
            return float(pts)
        v = self.dv.get(g.gid, {}).get(g.home if side == "h" else g.away)
        if v is None:
            return None
        drv = self.mu_pts + v[0] * self.dpg
        return drv if kind == "drv" else mix * pts + (1 - mix) * drv

    def history(self, Y: int, w: int, kind: str, rho: float, mix: float = 0.5) -> list[Obs]:
        out: list[Obs] = []
        for g in self.games:
            if (g.season, g.week) >= (Y, w) or g.season < Y - 1:
                continue
            wt = 1.0 if g.season == Y else rho
            if wt <= 0:
                continue
            for side in ("h", "a"):
                y = self.target(g, side, kind, mix)
                if y is None:
                    continue
                home = side == "h"
                off, dfn = (g.home, g.away) if home else (g.away, g.home)
                oc, dc = (g.hconf, g.aconf) if home else (g.aconf, g.hconf)
                out.append(Obs(g.season, g.week, off, dfn, y, home, g.neutral, wt, oc, dc))
        return out

    # -- elo prior ------------------------------------------------------------
    def elo_slope(self, Y: int) -> float:
        xs, ys = [], []
        for g in self.games:
            if g.season >= Y or g.helo is None:
                continue
            xs.append(g.helo - g.aelo + (0 if g.neutral else 60.0))
            ys.append(g.margin)
        if len(xs) < 200:
            return 0.04
        x, yv = np.array(xs), np.array(ys)
        return float((x @ yv) / (x @ x))

    def prior(self, Y: int, w: int, fade_weeks: float, scale: float):
        fade = max(0.0, 1.0 - w / fade_weeks) if fade_weeks > 0 else 0.0
        if fade == 0 or scale == 0:
            return None, None
        slope = self.elo_slope(Y)
        e = {t: v for (s, t), v in self.first_elo.items() if s == Y}
        m = float(np.mean(list(e.values())))
        po = {t: 0.5 * scale * slope * (v - m) * fade for t, v in e.items()}
        pd = {t: -0.5 * scale * slope * (v - m) * fade for t, v in e.items()}
        return po, pd


# ----------------------------------------------------------------------------
# models: return {gid: (margin, total)}
# ----------------------------------------------------------------------------


def run_ridge(lab: Lab, Y: int, cfg: dict) -> dict[int, tuple[float, float]]:
    out = {}
    for w in sorted({g.week for g in lab.games if g.season == Y and g.week >= MIN_WEEK}):
        obs = lab.history(Y, w, cfg["kind"], cfg.get("rho", 0.0), cfg.get("mix", 0.5))
        po, pd = lab.prior(Y, w, cfg.get("fade", 0), cfg.get("pscale", 0.0))
        m = fit_ridge(obs, lab.teams, lab.confs, cfg["lam"], cfg.get("lam_conf", 50.0), po, pd,
                      cfg.get("conf", False))
        for g in lab.games:
            if g.season != Y or g.week != w:
                continue
            h = predict_points(m, g.home, g.away, True, g.neutral, g.hconf, g.aconf)
            a = predict_points(m, g.away, g.home, False, g.neutral, g.aconf, g.hconf)
            out[g.gid] = (h - a, h + a)
    return out


def run_b0(lab: Lab, Y: int):
    out = {}
    for w in sorted({g.week for g in lab.games if g.season == Y and g.week >= MIN_WEEK}):
        prev = [g for g in lab.games if (g.season, g.week) < (Y, w)]
        hfa = np.mean([g.margin for g in prev if not g.neutral])
        tot = np.mean([g.total for g in prev])
        for g in lab.games:
            if g.season == Y and g.week == w:
                out[g.gid] = (0.0 if g.neutral else hfa, tot)
    return out


def run_b1(lab: Lab, Y: int):
    out = {}
    for w in sorted({g.week for g in lab.games if g.season == Y and g.week >= MIN_WEEK}):
        prev = [g for g in lab.games if (g.season, g.week) < (Y, w) and g.helo is not None]
        X = np.array([[1.0, g.helo - g.aelo, 0.0 if g.neutral else 1.0] for g in prev])
        b = np.linalg.lstsq(X, np.array([g.margin for g in prev]), rcond=None)[0]
        tot = np.mean([g.total for g in prev])
        for g in lab.games:
            if g.season == Y and g.week == w:
                out[g.gid] = (b @ [1.0, g.helo - g.aelo, 0.0 if g.neutral else 1.0], tot)
    return out


def run_b2(lab: Lab, Y: int):
    """Prior-season SP+ only (preseason information). Needs sp_{s-1} for each season s."""
    out = {}

    def feats(g: Game):
        sp = lab.sp.get(g.season - 1) or {}
        h, a = sp.get(norm(g.home)), sp.get(norm(g.away))
        if not h or not a:
            return None
        return [1.0, (h[0] - h[1]) - (a[0] - a[1]), 0.0 if g.neutral else 1.0], [1.0, h[0] + h[1] + a[0] + a[1]]

    for w in sorted({g.week for g in lab.games if g.season == Y and g.week >= MIN_WEEK}):
        prev = [(g, feats(g)) for g in lab.games if (g.season, g.week) < (Y, w) and g.season >= 2024]
        prev = [(g, f) for g, f in prev if f]
        if len(prev) < 150:
            continue
        bm = np.linalg.lstsq(np.array([f[0] for _, f in prev]), np.array([g.margin for g, _ in prev]), rcond=None)[0]
        bt = np.linalg.lstsq(np.array([f[1] for _, f in prev]), np.array([g.total for g, _ in prev]), rcond=None)[0]
        for g in lab.games:
            if g.season == Y and g.week == w:
                f = feats(g)
                if f:
                    out[g.gid] = (bm @ f[0], bt @ f[1])
    return out


# ----------------------------------------------------------------------------
# slices and scoring
# ----------------------------------------------------------------------------


def slices(lab: Lab) -> dict[int, set[str]]:
    tags: dict[int, set[str]] = {}
    latest: dict[str, float] = {}
    mar: dict[tuple[int, str], list[float]] = {}
    byweek: dict[tuple[int, int], list[Game]] = {}
    for g in lab.games:
        byweek.setdefault((g.season, g.week), []).append(g)
    for key in sorted(byweek):
        # elo as of the start of this week
        for g in byweek[key]:
            if g.helo is not None:
                latest[g.home], latest[g.away] = g.helo, g.aelo
        ranked = sorted(latest, key=lambda t: -latest[t])
        top = set(ranked[:25])
        for g in byweek[key]:
            t = set()
            hp, ap = g.hconf in POWER, g.aconf in POWER
            if hp and ap:
                t.add("power_vs_power")
            if not hp and not ap:
                t.add("neither_power")
            if g.home in top and g.away in top:
                t.add("both_top25_elo")
            if lab.polls:
                rk = ranks_before(lab, g)
                if g.hid in rk and g.aid in rk:
                    t.add("both_ranked_ap")
            for team in (g.home, g.away):
                ms = mar.get((g.season, team), [])
                if len(ms) >= 3 and np.mean(ms) >= 14:
                    t.add("winning_big")
            tags[g.gid] = t
        for g in byweek[key]:
            mar.setdefault((g.season, g.home), []).append(g.margin)
            mar.setdefault((g.season, g.away), []).append(-g.margin)
    return tags


def boot_ci(d: np.ndarray, n=2000, seed=7):
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(n, len(d)))
    m = d[idx].mean(axis=1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def mae_gap(lab, preds_a, preds_b, gids, what):
    """Mean (|err_a| - |err_b|): positive means A is worse."""
    gm = {g.gid: g for g in lab.games}
    d = []
    for i in gids:
        g = gm[i]
        t = g.margin if what == "margin" else g.total
        k = 0 if what == "margin" else 1
        d.append(abs(preds_a[i][k] - t) - abs(preds_b[i][k] - t))
    d = np.array(d)
    lo, hi = boot_ci(d) if len(d) > 5 else (float("nan"), float("nan"))
    return len(d), float(d.mean()) if len(d) else float("nan"), lo, hi


def report(lab, preds: dict[str, dict], names: list[tuple[str, str]], tags, eval_years, what=("margin", "total")):
    """names: list of (model, baseline) pairs; prints gaps model minus baseline (negative = model better)."""
    common = set.intersection(*[set(p) for p in preds.values()])
    gm = {g.gid: g for g in lab.games}
    common = {i for i in common if gm[i].season in eval_years}
    print(f"coverage: {len(common)} games in common across {sorted(preds)}; seasons {sorted(eval_years)}")
    for a, b in names:
        for wh in what:
            print(f"\n{a} minus {b}, {wh} MAE (points; negative = {a} better)")
            for sl in [None, "both_ranked_ap", "both_top25_elo", "power_vs_power", "winning_big", "neither_power"]:
                ids = [i for i in common if sl is None or sl in tags.get(i, set())]
                n, m, lo, hi = mae_gap(lab, preds[a], preds[b], ids, wh)
                print(f"  {sl or 'all':16s} n={n:5d} {m:+.3f} [{lo:+.3f},{hi:+.3f}]")


def abs_mae(lab, preds, gids, what):
    gm = {g.gid: g for g in lab.games}
    k = 0 if what == "margin" else 1
    return float(np.mean([abs(preds[i][k] - (gm[i].margin if what == "margin" else gm[i].total)) for i in gids]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--eval", type=int, nargs="+", default=[2024, 2025])
    ap.add_argument("--seasons", type=int, nargs="+", default=[2023, 2024, 2025])
    a = ap.parse_args()
    lab = Lab(Path(a.data), a.seasons)
    tags = slices(lab)
    print(f"games {len(lab.games)}, drives for {len(lab.drives)} games, teams {len(lab.teams)}, dpg {getattr(lab,'dpg',None)}")
    preds = {"b0": {}, "b1": {}, "b2": {}}
    for Y in a.eval:
        preds["b0"].update(run_b0(lab, Y))
        preds["b1"].update(run_b1(lab, Y))
        preds["b2"].update(run_b2(lab, Y))
    base = {"kind": "pts", "lam": 20, "rho": 0.0}
    preds["a0"] = {}
    for Y in a.eval:
        preds["a0"].update(run_ridge(lab, Y, base))
    report(lab, preds, [("a0", "b0"), ("a0", "b1"), ("b1", "b0")], tags, set(a.eval))


if __name__ == "__main__":
    main()
