"""Similar-game distributions for football scoring windows.

The question is always: how many points will be scored from NOW (elapsed seconds `t`) to the end of a
window (`we`), by the game total, the home side, the away side or the margin. Each historical game is
read at the SAME checkpoint `t`, so a game contributes at most one sample, and is weighted by how close
its state is: points scored vs the pace its own pregame total implies, how lopsided it is, and how
different its pregame total was. A shrinkage term pulls a thin match toward the unconditional
distribution at that clock (the "plain average for that much time"), so a sparse neighbourhood cannot
look more certain than the data allows.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

STEP = 30
BANDWIDTH = {"pace": 5.0, "margin": 7.0, "total": 4.0}
SHRINK_M = 30.0  # pseudo-games of unconditional distribution mixed in
BANDWIDTH_NBA = {"pace": 10.0, "margin": 10.0, "total": 10.0}  # first guess; tuned in scripts/backtest_scenario_similar.py --sport nba
SCALE_BETA = 1.0  # remaining points are rescaled by (pregame total / that game's pregame total) ** beta (fitted; see backtest)


@dataclass
class Index:
    ids: list[str]
    season: np.ndarray
    spread: np.ndarray
    total: np.ndarray
    h: np.ndarray  # (games, checkpoints)
    a: np.ndarray
    length: int = 3600     # regulation seconds: 3600 football, 2880 basketball

    @classmethod
    def from_json(cls, blob: dict) -> "Index":
        g = blob["games"]
        return cls([x["id"] for x in g], np.array([x["season"] for x in g]),
                   np.array([x["spread"] for x in g], float), np.array([x["total"] for x in g], float),
                   np.array([x["h"] for x in g], float), np.array([x["a"] for x in g], float), int(blob.get("length", 3600)))

    def subset(self, mask: np.ndarray) -> "Index":
        return Index([i for i, m in zip(self.ids, mask) if m], self.season[mask], self.spread[mask],
                     self.total[mask], self.h[mask], self.a[mask], self.length)


@lru_cache(maxsize=4)
def load_index(path: str, mtime: float = 0.0) -> Index:
    return Index.from_json(json.loads(Path(path).read_text()))


def _col(t: float, length: int = 3600) -> int:
    return int(min(length, max(0, round(t / STEP) * STEP)) // STEP)


def window_target(idx: Index, t: float, we: float, side: str) -> np.ndarray:
    """Points scored by `side` ('total'|'home'|'away'|'margin') between t and we, per game."""
    c0, c1 = _col(t, idx.length), _col(we, idx.length)
    dh = idx.h[:, c1] - idx.h[:, c0]
    da = idx.a[:, c1] - idx.a[:, c0]
    return {"total": dh + da, "home": dh, "away": da, "margin": dh - da}[side]


@dataclass
class Dist:
    values: np.ndarray
    weights: np.ndarray
    n_games: int
    ess: float
    unconditional_mean: float

    def mean(self) -> float:
        return float(np.average(self.values, weights=self.weights))

    def p_over(self, line: float) -> float:
        return float(self.weights[self.values > line].sum() / self.weights.sum())

    def quantile(self, q: float) -> float:
        o = np.argsort(self.values)
        cw = np.cumsum(self.weights[o]) / self.weights.sum()
        return float(self.values[o][min(np.searchsorted(cw, q), len(o) - 1)])


def similar(idx: Index, *, t: float, we: float, home_pts: float, away_pts: float, pre_total: float,
            side: str = "total", shrink: float = SHRINK_M, bandwidth: dict | None = None,
            ws: float | None = None, beta: float | None = None) -> Dist:
    """Distribution of `side` points in [max(t, ws), we] given the state at clock `t`."""
    bw = bandwidth or (BANDWIDTH if idx.length == 3600 else BANDWIDTH_NBA)
    c0 = _col(t, idx.length)
    y = window_target(idx, max(t, ws if ws is not None else t), we, side)
    b = SCALE_BETA if beta is None else beta
    if b and side != "margin":
        y = y * (pre_total / idx.total) ** b
    tot = idx.h[:, c0] + idx.a[:, c0]
    mar = idx.h[:, c0] - idx.a[:, c0]
    # pace deviation: points scored beyond what the game's own pregame total implied by this clock
    pace_c = tot - idx.total * (c0 * STEP / float(idx.length))
    pace_q = (home_pts + away_pts) - pre_total * (c0 * STEP / float(idx.length))
    d2 = ((pace_c - pace_q) / bw["pace"]) ** 2 + ((np.abs(mar) - abs(home_pts - away_pts)) / bw["margin"]) ** 2 \
        + ((idx.total - pre_total) / bw["total"]) ** 2
    w = np.exp(-0.5 * d2)
    ess = float(w.sum() ** 2 / max((w ** 2).sum(), 1e-12))
    n = len(y)
    prior = np.full(n, 1.0 / n)
    # mix: kernel weights normalised to ess pseudo-games, plus `shrink` pseudo-games of the plain average
    wn = w / max(w.sum(), 1e-12) * ess
    mixed = wn + prior * shrink
    return Dist(y, mixed, n, ess, float(y.mean()))
