"""NFL share table (registered 2026-12-27): rest-of-game receptions / carries from team attempts x player share by margin and quarter.

Compares it with Ask's similar_spot method on seasons after the fit. See .syndicate/prereg_2026-12-27_nfl_share_table.md.

    ~/venv/bin/python scripts/nfl_share_table.py --pbp-dir ~/nfl_history_pack/pbp --fit-check
    ~/venv/bin/python scripts/nfl_share_table.py --pbp-dir ~/nfl_history_pack/pbp --eval --out result.json --table table.csv
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario import props  # noqa: E402

CPS = (15, 30, 45)                  # grid indexes (60 s): end of Q1, Q2, Q3
BUCKETS = ("behind9", "behind1_8", "tied", "ahead1_8", "ahead9")
STATS = {"rec": ("pass", (1, 2, 3, 4)), "rush_att": ("rush", (2, 4, 6, 8))}
FIT_MAX_SEASON = 2024
PRIOR_W, SCALE_W, GAME_W = 100.0, 8.0, 20.0


def bucket(m):
    m = np.asarray(m, dtype=float)
    return np.select([m <= -9, m < 0, m == 0, m < 9], [0, 1, 2, 3], 4)


def team_counts(pbp_dir: str, seasons):
    """(game_id, side) -> {'pass': cum at CPS + final, 'rush': ...}."""
    out = {}
    cols = ["game_id", "season_type", "home_team", "posteam", "qtr", "game_seconds_remaining", "pass_attempt", "rush_attempt"]
    for s in seasons:
        df = pd.read_csv(Path(pbp_dir) / f"play_by_play_{s}.csv.gz", usecols=cols, low_memory=False)
        df = df[(df["season_type"] == "REG") & (df["qtr"] <= 4) & df["game_seconds_remaining"].notna() & df["posteam"].notna()]
        df["t"] = 3600.0 - df["game_seconds_remaining"]
        df["side"] = np.where(df["posteam"] == df["home_team"], 0, 1)
        for (gid, side), g in df.groupby(["game_id", "side"], sort=False):
            t = g["t"].to_numpy()
            rec = {}
            for kind, col in (("pass", "pass_attempt"), ("rush", "rush_attempt")):
                v = (g[col].fillna(0).to_numpy() == 1).astype(float)
                tt = t[v == 1]
                rec[kind] = [float((tt <= c * 60).sum()) for c in CPS] + [float(len(tt))]
            out[(str(gid), int(side))] = rec
    return out


def load_rows(pbp_dir: str):
    """Index rows (all seasons) with game ids and team counts joined; same filters as props.load."""
    from syndicate.features.scenario import answer
    npz, tot = Path("syndicate/features/scenario/data/nfl_player_index.npz"), Path("syndicate/features/scenario/data/nfl_similar_index.json")
    z = np.load(npz, allow_pickle=False)
    totals = answer._load_totals(str(tot), tot.stat().st_mtime)
    idx = props.load(str(npz), totals)
    row = {g: i for i, g in enumerate(totals.ids)}
    gids = z["game_id"]
    keep = np.array([g in row for g in gids])
    ok = keep & np.isfinite(z["prior"]) & (z["prior"] > 0)
    # props.load applied the same ok mask in the same order
    assert ok.sum() == len(idx.stat), (ok.sum(), len(idx.stat))
    gid = gids[ok]
    prior_n = z["prior_n"][ok]
    seasons = sorted({int(s) for s in idx.season})
    tc = team_counts(pbp_dir, seasons)
    return idx, gid, prior_n, tc


class Table:
    def __init__(self):
        self.p = {}

    def fit(self, idx, gid, prior_n, tc):
        for stat, (kind, _) in STATS.items():
            s = props.STATS.index(stat)
            m = (idx.stat == s) & (idx.season <= FIT_MAX_SEASON)
            rows = np.where(m)[0]
            prior = idx.prior[rows].astype(float)
            cuts = np.quantile(prior, [1 / 3, 2 / 3])
            tier = np.digitize(prior, cuts)
            tmean = np.array([prior[tier == k].mean() for k in range(3)])
            cell_y = np.zeros((3, 5, 3)); cell_n = np.zeros((3, 5, 3)); cell_rest = [[[] for _ in range(5)] for _ in CPS]
            fin = idx.cum[rows][:, -1].astype(float)
            used = []
            for j, r in enumerate(rows):
                tcg = tc.get((str(gid[r]), int(idx.side[r])))
                if tcg is None:
                    continue
                for ci, c in enumerate(CPS):
                    b = int(bucket(idx.margin[r, c]))
                    y = fin[j] - idx.cum[r, c]
                    nrest = tcg[kind][-1] - tcg[kind][ci]
                    cell_y[tier[j], b, ci] += y
                    cell_n[tier[j], b, ci] += nrest
                    cell_rest[ci][b].append(nrest)
                used.append(j)
            tier_all = cell_y.sum(axis=(1, 2)) / cell_n.sum(axis=(1, 2))
            rate = (cell_y + PRIOR_W * tier_all[:, None, None]) / (cell_n + PRIOR_W)
            nrest_mean = np.array([[np.mean(cell_rest[ci][b]) if cell_rest[ci][b] else np.nan for b in range(5)] for ci in range(3)])
            self.p[stat] = dict(cuts=cuts, tmean=tmean, rate=rate, nrest=nrest_mean, alpha=0.05, tier_all=tier_all)
            # dispersion from the fit rows
            mu_l, y_l = [], []
            for j, r in enumerate(rows):
                tcg = tc.get((str(gid[r]), int(idx.side[r])))
                if tcg is None:
                    continue
                for ci, c in enumerate(CPS):
                    mu_l.append(self.predict(stat, idx.prior[r], prior_n[r], idx.margin[r, c], ci, idx.cum[r, c], tcg[kind][ci], blend=True))
                    y_l.append(fin[j] - idx.cum[r, c])
            mu, y = np.array(mu_l), np.array(y_l)
            self.p[stat]["alpha"] = float(max(0.01, np.sum((y - mu) ** 2 - mu) / np.sum(mu ** 2)))
        return self

    def predict(self, stat, prior, n_prior, margin, ci, so_far, team_so_far, blend=True):
        P = self.p[stat]
        tier = int(np.digitize(prior, P["cuts"]))
        b = int(bucket(margin))
        scale = float(np.clip((n_prior * prior / P["tmean"][tier] + SCALE_W) / (n_prior + SCALE_W), 0.4, 2.5))
        r = P["rate"][tier, b, ci] * scale
        nrest = P["nrest"][ci, b]
        if not blend:
            return nrest * r
        share = (so_far + GAME_W * r) / (team_so_far + GAME_W) if team_so_far >= 0 else r
        return nrest * share


def nb_tail(mu, alpha, nmin):
    """P(Y >= nmin) for negative binomial mean mu, var mu + alpha mu^2."""
    from scipy.stats import nbinom
    r = 1.0 / alpha
    p = r / (r + mu)
    return nbinom.sf(nmin - 1, r, p)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbp-dir", required=True)
    ap.add_argument("--fit-check", action="store_true", help="coverage and fit-season sanity only; scores no test season")
    ap.add_argument("--eval", action="store_true")
    ap.add_argument("--out"); ap.add_argument("--table")
    a = ap.parse_args(argv)
    idx, gid, prior_n, tc = load_rows(a.pbp_dir)
    fit = idx.season <= FIT_MAX_SEASON
    print(f"rows {len(idx.stat)}  fit rows {int(fit.sum())}  test rows {int((~fit).sum())}  team-games {len(tc)}")
    tab = Table().fit(idx, gid, prior_n, tc)
    for stat, P in tab.p.items():
        print(stat, "alpha", round(P["alpha"], 3), "tier cuts", np.round(P["cuts"], 2), "tier all rate", np.round(P["tier_all"], 4))
        print(" team rest plays by cell (rows Q1..Q3, cols buckets)\n", np.round(P["nrest"], 1))
    if a.fit_check:
        test = ~fit
        miss = sum(1 for r in np.where(test)[0] if (str(gid[r]), int(idx.side[r])) not in tc)
        print("test rows without team counts:", miss)
        for stat in STATS:
            s = props.STATS.index(stat)
            print(stat, "test rows", int(((idx.stat == s) & test).sum()), "seasons", sorted({int(x) for x in idx.season[(idx.stat == s) & test]}))
        return 0
    if a.table:
        rows = []
        for stat, P in tab.p.items():
            for t in range(3):
                for ci, c in enumerate(CPS):
                    for b in range(5):
                        rows.append(dict(stat=stat, tier=t, quarter_done=ci + 1, margin_bucket=BUCKETS[b], rate_per_team_play=P["rate"][t, b, ci], team_plays_left=P["nrest"][ci, b]))
        pd.DataFrame(rows).to_csv(a.table, index=False)
    pool = idx.subset(idx.season <= FIT_MAX_SEASON)
    res = {}
    rng = np.random.default_rng(20261227)
    for stat, (kind, ns) in STATS.items():
        s = props.STATS.index(stat)
        P = tab.p[stat]
        recs = []
        for r in np.where((idx.stat == s) & ~fit)[0]:
            tcg = tc.get((str(gid[r]), int(idx.side[r])))
            if tcg is None:
                continue
            fin = float(idx.cum[r, -1])
            for ci, c in enumerate(CPS):
                so_far = float(idx.cum[r, c]); marg = float(idx.margin[r, c]); pr = float(idx.prior[r])
                d = props.similar_spot(pool, stat=stat, t=c * 60.0, so_far=so_far, margin=marg, expect=pr)
                if d is None:
                    continue
                y = fin - so_far
                muC = tab.predict(stat, pr, prior_n[r], marg, ci, so_far, tcg[kind][ci], blend=True)
                muB = tab.predict(stat, pr, prior_n[r], marg, ci, so_far, tcg[kind][ci], blend=False)
                bA = bB = bC = 0.0
                for n in ns:
                    o = 1.0 if y >= n else 0.0
                    bA += (d.p_over(n - 0.5) - o) ** 2
                    bB += (nb_tail(max(muB, 1e-6), P["alpha"], n) - o) ** 2
                    bC += (nb_tail(max(muC, 1e-6), P["alpha"], n) - o) ** 2
                recs.append((str(gid[r]), ci, y, d.mean(), muB, muC, bA / len(ns), bB / len(ns), bC / len(ns)))
        df = pd.DataFrame(recs, columns=["game", "cp", "y", "mA", "mB", "mC", "bA", "bB", "bC"])
        games = df["game"].unique()
        grp = {g: np.where(df["game"].to_numpy() == g)[0] for g in games}

        def stats_of(sel):
            d = df.iloc[sel]
            return dict(rmse_A=float(np.sqrt(((d.y - d.mA) ** 2).mean())), rmse_B=float(np.sqrt(((d.y - d.mB) ** 2).mean())), rmse_C=float(np.sqrt(((d.y - d.mC) ** 2).mean())),
                        brier_A=float(d.bA.mean()), brier_B=float(d.bB.mean()), brier_C=float(d.bC.mean()))
        full = stats_of(np.arange(len(df)))
        diffs = []
        for _ in range(2000):
            pick = rng.choice(len(games), len(games))
            sel = np.concatenate([grp[games[i]] for i in pick])
            d = df.iloc[sel]
            diffs.append((d.bA.mean() - d.bC.mean(), d.bA.mean() - d.bB.mean(), np.sqrt(((d.y - d.mA) ** 2).mean()) - np.sqrt(((d.y - d.mC) ** 2).mean())))
        diffs = np.array(diffs)
        full["brier_gain_C_vs_A"] = float(df.bA.mean() - df.bC.mean())
        full["brier_gain_C_ci"] = [float(np.percentile(diffs[:, 0], 2.5)), float(np.percentile(diffs[:, 0], 97.5))]
        full["brier_gain_B_vs_A"] = float(df.bA.mean() - df.bB.mean())
        full["brier_gain_B_ci"] = [float(np.percentile(diffs[:, 1], 2.5)), float(np.percentile(diffs[:, 1], 97.5))]
        full["rmse_gain_C_ci"] = [float(np.percentile(diffs[:, 2], 2.5)), float(np.percentile(diffs[:, 2], 97.5))]
        full["rows"] = int(len(df)); full["games"] = int(len(games))
        full["by_checkpoint"] = {int(cp): stats_of(np.where(df.cp.to_numpy() == cp)[0]) for cp in range(3)}
        full["kept"] = bool(full["rmse_C"] < full["rmse_A"] and full["brier_gain_C_ci"][0] > 0)
        res[stat] = full
    res["verdict_kept_both"] = bool(all(res[s]["kept"] for s in STATS))
    print(json.dumps(res, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
