"""Similar-spot player stat distributions (NFL).

A candidate is another player-game for the SAME stat, read at the SAME clock. It is weighted by how close
its state is: stat so far relative to the player's own expectation (his prior-games mean), his team's
margin, and the size of his expectation. Its remaining production is rescaled by the ratio of expectations
so a 250-yard passer informs a 220-yard passer. Shrinks toward the unconditioned pool when the match is thin.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

STATS = ["pass_yds", "pass_att", "pass_td", "rush_yds", "rush_att", "rec_yds", "rec"]
STAT_LABEL = {"pass_yds": "passing yards", "pass_att": "pass attempts", "pass_td": "passing TDs", "rush_yds": "rushing yards",
              "rush_att": "rushing attempts", "rec_yds": "receiving yards", "rec": "receptions"}
STEP = 60
SMALL_COUNTS = {"rec", "pass_td"}               # receptions, touchdown passes: a rescaled count is not a count
COUNTS = {"pass_att", "rush_att"}
BW = {"progress": 0.12, "margin": 8.0, "level": 0.30}
SHRINK = 40.0


@dataclass
class PropIndex:
    stat: np.ndarray
    side: np.ndarray
    season: np.ndarray
    prior: np.ndarray
    cum: np.ndarray      # (n, 61) int16
    margin: np.ndarray   # (n, 61) float32, the player's team margin at each checkpoint
    name: np.ndarray
    pid: np.ndarray

    def subset(self, mask: np.ndarray) -> "PropIndex":
        return PropIndex(*(getattr(self, f)[mask] for f in ("stat", "side", "season", "prior", "cum", "margin", "name", "pid")))


def load(npz_path: str, totals_index) -> PropIndex:
    z = np.load(npz_path, allow_pickle=False)
    row = {gid: i for i, gid in enumerate(totals_index.ids)}
    gids = z["game_id"]
    keep = np.array([g in row for g in gids])
    rows = np.array([row.get(g, 0) for g in gids])
    side = z["side"]
    h = totals_index.h[rows][:, ::2]  # 30s grid -> 60s grid
    a = totals_index.a[rows][:, ::2]
    margin = np.where(side[:, None] == 0, h - a, a - h).astype(np.float32)
    idx = PropIndex(z["stat"], side, z["season"], z["prior"], z["cum"], margin, z["name"], z["pid"])
    ok = keep & np.isfinite(idx.prior) & (idx.prior > 0)
    return idx.subset(ok)


@lru_cache(maxsize=2)
def cached(npz_path: str, mtime: float, totals_path: str, totals_mtime: float) -> PropIndex:
    from syndicate.features.scenario.answer import _load_totals
    return load(npz_path, _load_totals(totals_path, totals_mtime))


@dataclass
class PropDist:
    values: np.ndarray      # remaining production, rescaled to the query player's expectation
    weights: np.ndarray
    n: int
    ess: float
    plain_mean: float

    def p_over(self, need: float) -> float:
        return float(self.weights[self.values > need].sum() / self.weights.sum())

    def mean(self) -> float:
        return float(np.average(self.values, weights=self.weights))

    def quantile(self, q: float) -> float:
        o = np.argsort(self.values)
        cw = np.cumsum(self.weights[o]) / self.weights.sum()
        return float(self.values[o][min(np.searchsorted(cw, q), len(o) - 1)])


def similar_spot(idx: PropIndex, *, stat: str, t: float, so_far: float, margin: float, expect: float,
                 shrink: float = SHRINK, exclude_pid: str | None = None) -> PropDist | None:
    s = STATS.index(stat)
    c = int(min(60, max(0, round(t / STEP))))
    m = idx.stat == s
    if exclude_pid is not None:
        m &= idx.pid != exclude_pid
    if not m.any():
        return None
    e_c = idx.prior[m].astype(float)
    x_c = idx.cum[m][:, c].astype(float)
    fin = idx.cum[m][:, -1].astype(float)
    rem = fin - x_c
    if stat in SMALL_COUNTS:
        pass                                   # whole numbers stay whole: neighbours are chosen by level, never rescaled
    elif stat in COUNTS:
        rem = np.rint(rem * (expect / e_c))
    else:
        rem = rem * (expect / e_c)
    prog_c = x_c / e_c
    prog_q = so_far / max(expect, 1e-6)
    bwp = BW["progress"] * (0.35 + 0.65 * (c / 60.0)) + 0.02
    d2 = ((prog_c - prog_q) / bwp) ** 2 + ((idx.margin[m][:, c] - margin) / BW["margin"]) ** 2 \
        + (np.log(e_c / max(expect, 1e-6)) / BW["level"]) ** 2
    w = np.exp(-0.5 * d2)
    ess = float(w.sum() ** 2 / max((w ** 2).sum(), 1e-12))
    n = len(rem)
    wm = float((w * e_c).sum() / max(w.sum(), 1e-12))
    if not (0.7 * expect <= wm <= 1.43 * expect):
        return None                            # nobody in the history looks like this player's level: say nothing rather than rescale
    mixed = w / max(w.sum(), 1e-12) * ess + np.full(n, 1.0 / n) * shrink
    return PropDist(rem, mixed, n, ess, float(rem.mean()))
