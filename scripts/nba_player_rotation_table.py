#!/usr/bin/env python3
"""NBA per-player rotation table (shrunk toward role) and its out-of-sample check against the current Ask model.

Rules: .syndicate/prereg_2026-12-26_nba_rotation_table.md. Input rows from scripts/nba_player_rotation_rows.py.

  python scripts/nba_player_rotation_table.py --rows rows.csv.gz --eval --out result.json
  python scripts/nba_player_rotation_table.py --rows rows.csv.gz --table table.csv        (table fit on ALL games, for use)
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
from collections import defaultdict

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
HOME = os.path.expanduser("~")
K_MIN, K_BUCKET, K_FOUL, K_PPM = 8.0, 6.0, 5.0, 60.0
BUCKETS = (("close", 0, 8), ("mid", 8, 14), ("blow", 14, 1000))


def role_of(avg_min: float) -> str:
    return "starter" if avg_min >= 28 else ("rotation" if avg_min >= 16 else "bench")


def bucket_of(m: float) -> str:
    m = abs(m)
    return "close" if m <= 8 else ("mid" if m <= 14 else "blow")


def shrink(n, x, k, prior):
    return (n * x + k * prior) / (n + k) if n + k > 0 else prior


def parse_ev(s: str):
    """'420o;300i' -> [(420, 'o'), (300, 'i')] clock seconds left, o = leaves, i = enters."""
    out = []
    for t in str(s).split(";") if isinstance(s, str) else []:
        if t:
            out.append((float(t[:-1]), t[-1]))
    return out


def sit_return(evs):
    """(sat?, clock of first exit, clock of first return after it)."""
    ex = [c for c, k in evs if k == "o"]
    if not ex:
        return 0, np.nan, np.nan
    c0 = ex[0]
    ret = [c for c, k in evs if k == "i" and c < c0]
    return 1, c0, (ret[0] if ret else np.nan)


def prep(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["mp3"] = df[["min_q1", "min_q2", "min_q3"]].sum(axis=1)
    df["pts3"] = df[["pts_q1", "pts_q2", "pts_q3"]].sum(axis=1)
    df["bucket"] = df.margin_q3.map(bucket_of)
    for q in (2, 4):
        r = df[f"q{q}_events"].map(lambda s: sit_return(parse_ev(s)))
        df[f"sat_q{q}"] = r.map(lambda x: x[0])
        df[f"exit_q{q}"] = r.map(lambda x: x[1])
        df[f"ret_q{q}"] = r.map(lambda x: x[2])
    return df


class Table:
    """Everything is computed from the rows given (the fit games)."""

    def __init__(self, fit: pd.DataFrame):
        d = fit.copy()
        d["tot"] = d[[f"min_q{q}" for q in range(1, 5)]].sum(axis=1)
        g = d.groupby("pid")
        self.avg_min = (g.tot.mean())
        self.n_games = g.size()
        d["role"] = d.pid.map(self.avg_min).map(role_of)
        self.role_of_pid = d.groupby("pid").role.first()
        self.name = g.name.last()
        self.team = g.team.last()
        self.fit = d
        self.role_q = {r: {q: d[d.role == r][f"min_q{q}"].mean() for q in range(1, 5)} for r in ("starter", "rotation", "bench")}
        self.role_bucket = {(r, b): d[(d.role == r) & (d.bucket == b)].min_q4.mean() for r in ("starter", "rotation", "bench") for b, _, _ in BUCKETS}
        self.role_ppm = {r: {q: d[d.role == r][f"pts_q{q}"].sum() / max(d[d.role == r][f"min_q{q}"].sum(), 1.0) for q in range(1, 5)} for r in ("starter", "rotation", "bench")}
        self.role_ppm123 = {r: d[d.role == r][["pts_q1", "pts_q2", "pts_q3"]].sum().sum() / max(d[d.role == r][["min_q1", "min_q2", "min_q3"]].sum().sum(), 1.0)
                            for r in ("starter", "rotation", "bench")}
        self.pace = {}
        for r in ("starter", "rotation", "bench"):
            for close in (True, False):
                s = d[(d.role == r) & ((d.margin_q3.abs() <= 8) == close)]
                p4 = s.pts_q4.sum() / max(s.min_q4.sum(), 1.0)
                p123 = s[["pts_q1", "pts_q2", "pts_q3"]].sum().sum() / max(s[["min_q1", "min_q2", "min_q3"]].sum().sum(), 1.0)
                self.pace[(r, close)] = p4 / p123 if p123 > 0 else 1.0
        # per-player quantities
        self.p_bucket = {}
        for (pid, b), s in d.groupby(["pid", "bucket"]):
            role = self.role_of_pid[pid]
            self.p_bucket[(pid, b)] = (len(s), shrink(len(s), s.min_q4.mean(), K_BUCKET, self.role_bucket[(role, b)]))
        self.p_ppm = {}
        for pid, s in d.groupby("pid"):
            role = self.role_of_pid[pid]
            self.p_ppm[pid] = shrink(s[["min_q1", "min_q2", "min_q3"]].sum().sum(), s[["pts_q1", "pts_q2", "pts_q3"]].sum().sum() /
                                     max(s[["min_q1", "min_q2", "min_q3"]].sum().sum(), 1e-9), K_PPM, self.role_ppm123[role])
        # foul-loss ratios: actual Q4 minutes over the table's own expectation, role level
        d["exp_q4"] = [self.minutes_q4(p, b, r_m) for p, b, r_m in zip(d.pid, d.bucket, d.mp3)]
        self.foul_ratio_role = {}
        for r in ("starter", "rotation", "bench"):
            s = d[(d.role == r) & (d.fouls_q3 >= 4) & (d.fouls_q3 < 6)]
            self.foul_ratio_role[r] = (s.min_q4.sum() / max(s.exp_q4.sum(), 1e-9)) if len(s) >= 10 else 1.0
        self.d = d

    def role_for(self, pid, mp3):
        if pid in self.role_of_pid.index:
            return self.role_of_pid[pid]
        return role_of(mp3 * 48.0 / 36.0)

    def minutes_q4(self, pid, bucket, mp3):
        role = self.role_for(pid, mp3)
        if (pid, bucket) in self.p_bucket:
            return self.p_bucket[(pid, bucket)][1]
        return self.role_bucket[(role, bucket)]

    def ppm123(self, pid, mp3):
        return self.p_ppm.get(pid, self.role_ppm123[self.role_for(pid, mp3)])

    def ppm_q4(self, pid, mp3):
        role = self.role_for(pid, mp3)
        s = self.fit[self.fit.pid == pid] if pid in self.role_of_pid.index else None
        if s is None or not len(s):
            return self.role_ppm[role][4]
        return shrink(s.min_q4.sum(), s.pts_q4.sum() / max(s.min_q4.sum(), 1e-9), K_PPM, self.role_ppm[role][4])

    def frame(self) -> pd.DataFrame:
        rows = []
        d = self.d
        for pid, s in d.groupby("pid"):
            role = self.role_of_pid[pid]
            n = len(s)
            r = {"espn_id": pid, "name": self.name[pid], "team": self.team[pid], "role": role, "games": n, "avg_min": round(float(self.avg_min[pid]), 2)}
            for q in range(1, 5):
                r[f"min_q{q}"] = round(shrink(n, s[f"min_q{q}"].mean(), K_MIN, self.role_q[role][q]), 2)
            for q in (2, 4):
                ss = s[s[f"sat_q{q}"] == 1]
                role_rate = d[d.role == role][f"sat_q{q}"].mean()
                r[f"sit_rate_q{q}"] = round(shrink(n, s[f"sat_q{q}"].mean(), K_MIN, role_rate), 3)
                r[f"n_sit_q{q}"] = len(ss)
                r[f"exit_clock_q{q}"] = round(float(ss[f"exit_q{q}"].median()), 0) if len(ss) else ""
                r[f"return_clock_q{q}"] = round(float(ss[f"ret_q{q}"].median()), 0) if ss[f"ret_q{q}"].notna().any() else ""
            for b, _, _ in BUCKETS:
                nb = int((s.bucket == b).sum())
                r[f"q4min_{b}"] = round(self.p_bucket[(pid, b)][1], 2) if (pid, b) in self.p_bucket else round(self.role_bucket[(role, b)], 2)
                r[f"n_{b}"] = nb
            f4 = s[(s.fouls_q3 >= 4) & (s.fouls_q3 < 6)]
            tab_exp = f4.exp_q4.sum()
            r["n_4fouls_q3"] = len(f4)
            r["q4min_ratio_with_4plus_fouls"] = round(shrink(len(f4), f4.min_q4.sum() / tab_exp if tab_exp > 0 else self.foul_ratio_role[role], K_FOUL,
                                                             self.foul_ratio_role[role]), 3)
            f3 = s[s.fouls_q2 >= 3]
            exp34 = (s.min_q3.mean() + s.min_q4.mean()) * len(f3)
            r["n_3fouls_half"] = len(f3)
            r["second_half_min_ratio_with_3plus_fouls"] = round(shrink(len(f3), (f3.min_q3.sum() + f3.min_q4.sum()) / exp34 if exp34 > 0 else 1.0, K_FOUL, 0.93), 3)
            mins = {q: s[f"min_q{q}"].sum() for q in range(1, 5)}
            for q in range(1, 5):
                r[f"ppm_q{q}"] = round(shrink(mins[q], s[f"pts_q{q}"].sum() / max(mins[q], 1e-9), K_PPM, self.role_ppm[role][q]), 3)
            r["minutes_observed"] = round(sum(mins.values()), 0)
            rows.append(r)
        return pd.DataFrame(rows).sort_values(["team", "avg_min"], ascending=[True, False])


def trailing_pts(box_dir):
    hist = defaultdict(list)
    for f in sorted(glob.glob(os.path.join(box_dir, "box_*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    pid = str(int(float(r["player_id"])))
                    mins, pts = float(r["min"]), float(r["pts"] or 0)
                except (ValueError, KeyError):
                    continue
                if mins > 0:
                    hist[pid].append((r["date"], pts))
    for v in hist.values():
        v.sort()
    return hist


def model_a(row, recent):
    from syndicate.features.scenario import live_nba_talk as t
    mp, act, pf, margin = row.mp3, row.pts3, int(row.fouls_q3), int(round(row.margin_q3))
    if pf >= 6:
        return 0.0, [0.0] * 4
    share = min(max(mp / 36.0, 0.2), 0.95)
    M = share * 12.0 * t.foul_factor(pf, 3, 12.0) * min(t.blowout_factor(margin, 12.0), t.q4_minutes_factor(3, 12.0, margin))
    prior, k = (recent / 30.0, 12.0) if recent else (None, 12.0)
    if prior is None and row.starter:
        prior, k = t.PTS_RATE_STARTER, t.PTS_SHRINK_MIN
    rate = (act + (prior * k if prior is not None else 0.0)) / (mp + (k if prior is not None else 0.0))
    mu = rate * M * t.PTS_Q4_SCALE[0 if abs(margin) <= 8 else 1]
    mu = max(mu, 0.02)
    return M, [min(max(t.p_at_least(mu, n, "pts"), 0.01), 0.99) for n in (2, 3, 4, 5)]


def probs(mu):
    from syndicate.features.scenario import live_nba_talk as t
    mu = max(mu, 0.02)
    return [min(max(t.p_at_least(mu, n, "pts"), 0.01), 0.99) for n in (2, 3, 4, 5)]


def evaluate(df, tb: Table, hist):
    out = []
    for row in df.itertuples():
        recent = None
        prior = [x[1] for x in hist.get(row.pid, []) if x[0] < row.date][-10:]
        if len(prior) >= 5:
            recent = float(np.mean(prior))
        M_a, pa = model_a(row, recent)
        pid, mp, margin, pf = row.pid, row.mp3, row.margin_q3, int(row.fouls_q3)
        role = tb.role_for(pid, mp)
        M_b = tb.minutes_q4(pid, bucket_of(margin), mp)
        M_c = 0.0 if pf >= 6 else M_b * (tb.foul_ratio_role[role] if pf >= 4 else 1.0)
        close = abs(margin) <= 8
        mu_b = tb.ppm_q4(pid, mp) * M_c
        rate = (row.pts3 + 12.0 * tb.ppm123(pid, mp)) / (mp + 12.0)
        mu_c = rate * tb.pace[(role, close)] * M_c
        M_d = 0.5 * (M_a + M_c)
        mu_d = rate * tb.pace[(role, close)] * M_d
        pb, pc, pd_ = probs(mu_b), probs(mu_c), probs(mu_d)
        y = [float(row.pts_q4 >= n) for n in (2, 3, 4, 5)]
        out.append({"gid": row.game_id, "starter": row.starter, "q4min": row.min_q4, "M_a": M_a, "M_b": M_c if False else M_b, "M_c": M_c, "M_d": M_d,
                    **{f"{m}_{n}": (p[i] - y[i]) ** 2 for m, p in (("a", pa), ("b", pb), ("c", pc), ("d", pd_)) for i, n in enumerate((2, 3, 4, 5))}})
    return pd.DataFrame(out)


def boot_diff(x, gids, n=2000, seed=3):
    x, gids = np.asarray(x, float), np.asarray(gids)
    ug = np.unique(gids)
    idx = {g: np.where(gids == g)[0] for g in ug}
    rng = np.random.default_rng(seed)
    bs = [x[np.concatenate([idx[g] for g in rng.choice(ug, len(ug))])].mean() for _ in range(n)]
    return float(x.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True)
    ap.add_argument("--eval", action="store_true")
    ap.add_argument("--out", default="nba_rotation_table_result.json")
    ap.add_argument("--table", default=None)
    a = ap.parse_args()
    df = prep(pd.read_csv(a.rows, dtype={"game_id": str, "pid": str}))
    df = df[df.ot == 0]
    if a.table:
        tb = Table(df)
        t = tb.frame()
        t.to_csv(a.table, index=False)
        print({"players": len(t), "games": int(df.game_id.nunique()), "columns": list(t.columns)})
    if a.eval:
        dates = sorted(df.date.unique())
        games_by_date = df.groupby("game_id").date.first().sort_values(kind="stable")
        cut = int(len(games_by_date) * 0.7)
        fit_ids, test_ids = set(games_by_date.index[:cut]), set(games_by_date.index[cut:])
        fit, test = df[df.game_id.isin(fit_ids)], df[df.game_id.isin(test_ids)]
        tb = Table(fit)
        hist = trailing_pts(f"{HOME}/espn_nba_box")
        res = {"fit_games": len(fit_ids), "test_games": len(test_ids), "fit_until": games_by_date.iloc[cut - 1], "test_from": games_by_date.iloc[cut],
               "foul_ratio_role": {k: round(v, 3) for k, v in tb.foul_ratio_role.items()}}
        te = test[test.mp3 >= 6.0]
        ev = evaluate(te, tb, hist)
        for name, sub in (("all", ev), ("starters", ev[ev.starter == 1])):
            blk = {"player_games": int(len(sub)), "games": int(sub.gid.nunique())}
            for m in "abcd":
                blk[f"brier_{m}"] = round(float(np.mean([sub[f"{m}_{n}"].mean() for n in (2, 3, 4, 5)])), 5)
                blk[f"q4_min_mae_{m}"] = round(float((sub[f"M_{m}"] - sub.q4min).abs().mean()), 3)
                blk[f"q4_min_bias_{m}"] = round(float((sub[f"M_{m}"] - sub.q4min).mean()), 3)
            for m in "bcd":
                diff = np.mean([sub[f"a_{n}"] - sub[f"{m}_{n}"] for n in (2, 3, 4, 5)], axis=0)
                mean, lo, hi = boot_diff(diff, sub.gid.values)
                blk[f"brier_gain_a_minus_{m}"] = {"mean": round(mean, 5), "lo": round(lo, 5), "hi": round(hi, 5)}
            res[name] = blk
        keep = all(res[p]["q4_min_mae_c"] < res[p]["q4_min_mae_a"] and res[p]["brier_gain_a_minus_c"]["lo"] > 0 for p in ("all", "starters"))
        part = any(res[p]["q4_min_mae_c"] < res[p]["q4_min_mae_a"] and res[p]["brier_gain_a_minus_c"]["lo"] > 0 for p in ("all", "starters"))
        res["verdict"] = "KEEP" if keep else ("PARTIAL (one population only)" if part else "NOT KEPT")
        json.dump(res, open(a.out, "w"), indent=1)
        print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
