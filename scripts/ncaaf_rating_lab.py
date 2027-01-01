"""NCAAF rating lab: walk-forward margin/total models and their benchmarks.

Research tooling only. Nothing here is imported by the app. Pass marks live in
.syndicate/findings_2027-01-01_ncaaf_number_rebuild.md and were written first.

Inputs (read from a local directory, copied read-only from the fleet's
ncaaf_source/historical_truth): games_<Y>.json.gz, drives_<Y>.json.gz,
sp_ratings_<Y>.json. SP+ file Y is the season-FINAL rating for Y, so it is only a
preseason prior for Y+1.

Walk-forward rule: a prediction for a game in week w of season Y uses only games
in weeks < w of Y and all of earlier seasons, plus priors fixed before the season.
"""

from __future__ import annotations

import gzip
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

POWER = {"SEC", "Big Ten", "Big 12", "ACC", "Pac-12"}
# CFBD garbage-time score margins by period.
GARBAGE = {1: 43, 2: 37, 3: 27, 4: 22}


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", "and").replace("san jose", "san jos")
    s = re.sub(r"\bstate\b", "st", s)
    return re.sub(r"[^a-z0-9]", "", s)


@dataclass
class Game:
    gid: int
    season: int
    week: int
    date: str
    home: str
    away: str
    hconf: str
    aconf: str
    neutral: bool
    hp: int
    ap: int
    helo: float | None
    aelo: float | None
    postseason: bool = False
    hid: int = 0
    aid: int = 0

    @property
    def margin(self) -> int:
        return self.hp - self.ap

    @property
    def total(self) -> int:
        return self.hp + self.ap


def load_games(d: Path, seasons) -> list[Game]:
    out = []
    for y in seasons:
        for x in json.load(gzip.open(d / f"games_{y}.json.gz")):
            if not x.get("completed") or x["homePoints"] is None:
                continue
            if x["homeClassification"] != "fbs" or x["awayClassification"] != "fbs":
                continue
            out.append(
                Game(x["id"], y, x["week"], x["startDate"], x["homeTeam"], x["awayTeam"],
                     x["homeConference"] or "", x["awayConference"] or "", bool(x["neutralSite"]),
                     x["homePoints"], x["awayPoints"], x["homePregameElo"], x["awayPregameElo"],
                     False, x["homeId"], x["awayId"])
            )
    out.sort(key=lambda g: (g.season, g.week, g.date, g.gid))
    return out


def load_drives(d: Path, seasons) -> dict[int, list[dict]]:
    by: dict[int, list[dict]] = {}
    for y in seasons:
        p = d / f"drives_{y}.json.gz"
        if not p.exists():
            continue
        for x in json.load(gzip.open(p)):
            by.setdefault(x["gameId"], []).append(x)
    return by


def load_sp(d: Path, y: int) -> dict[str, tuple[float, float]]:
    p = d / f"sp_ratings_{y}.json"
    if not p.exists():
        return {}
    return {norm(k): tuple(v) for k, v in json.load(open(p))["teams"].items()}


# ----------------------------------------------------------------------------
# drive values (step 1)
# ----------------------------------------------------------------------------

OFF_PTS = {"TD": 7.0, "FG": 3.0, "FUMBLE TD": 7.0}
TURNOVER = {"INT", "FUMBLE", "INT TD", "FUMBLE RETURN TD"}
DEF_SCORE = {"INT TD": -7.0, "FUMBLE RETURN TD": -7.0, "SF": -2.0}
DROP = {"END OF HALF", "END OF GAME", "PUNT TD", "PUNT RETURN TD", "Uncategorized"}
FAIL = {"PUNT", "DOWNS", "MISSED FG"}


def is_garbage(dr: dict) -> bool:
    per = min(max(int(dr["startPeriod"] or 1), 1), 4)
    return abs(dr["startOffenseScore"] - dr["startDefenseScore"]) >= GARBAGE[per]


def ep_table(drives_by_game: dict[int, list[dict]], gids: set[int]) -> np.ndarray:
    """Mean points per drive by start yards-to-go-goal, in 10-yard bins (0..9), from
    non-garbage drives of the given games only. Also returns the replacement value
    (mean outcome of non-turnover failures) per bin as row 1."""
    s = np.zeros(10)
    n = np.zeros(10)
    fs = np.zeros(10)
    fn = np.zeros(10)
    for g in gids:
        for dr in drives_by_game.get(g, []):
            r = dr["driveResult"]
            if r in DROP or is_garbage(dr):
                continue
            b = min(max(int(dr["startYardsToGoal"]) - 1, 0) // 10, 9)
            v = OFF_PTS.get(r, DEF_SCORE.get(r, 0.0))
            s[b] += v
            n[b] += 1
            if r in FAIL:
                fs[b] += v
                fn[b] += 1
    ep = s / np.maximum(n, 1)
    rep = fs / np.maximum(fn, 1)
    return np.vstack([ep, rep])


def drive_side_values(drs: list[dict], table: np.ndarray, luck: float = 0.5):
    """Per offense in one game: (points over expected per non-garbage drive,
    drive count, plays per drive, yards per play). Turnover drives are valued
    at (1-luck)*actual + luck*replacement (non-turnover failure) to reduce
    turnover luck."""
    out: dict[str, list] = {}
    for dr in drs:
        r = dr["driveResult"]
        if r in DROP or is_garbage(dr):
            continue
        b = min(max(int(dr["startYardsToGoal"]) - 1, 0) // 10, 9)
        v = OFF_PTS.get(r, DEF_SCORE.get(r, 0.0))
        if r in TURNOVER:
            v = (1 - luck) * v + luck * table[1][b]
        rec = out.setdefault(dr["offense"], [0.0, 0, 0, 0])
        rec[0] += v - table[0][b]
        rec[1] += 1
        rec[2] += int(dr["plays"])
        rec[3] += int(dr["yards"])
    return {
        t: (v / n if n else 0.0, n, p / max(n, 1), y / max(p, 1))
        for t, (v, n, p, y) in out.items()
    }


# ----------------------------------------------------------------------------
# joint offense/defense ridge
# ----------------------------------------------------------------------------


@dataclass
class Obs:
    """One team-side of one game: points-like target for `off` against `dfn`."""

    season: int
    week: int
    off: str
    dfn: str
    y: float
    home: bool
    neutral: bool
    w: float = 1.0
    off_conf: str = ""
    dfn_conf: str = ""


def fit_ridge(obs: list[Obs], teams: list[str], confs: list[str], lam: float, lam_conf: float,
              prior_off: dict[str, float] | None, prior_def: dict[str, float] | None,
              use_conf: bool):
    """y = mu + hfa*home_nonneutral + off_t + def_d (+ coff_c + cdef_c).
    Ridge centred on the priors (0 when None). Returns a dict of parameters."""
    T = len(teams)
    C = len(confs)
    ti = {t: i for i, t in enumerate(teams)}
    ci = {c: i for i, c in enumerate(confs)}
    k = 2 + 2 * T + (2 * C if use_conf else 0)
    X = np.zeros((len(obs), k))
    y = np.zeros(len(obs))
    w = np.zeros(len(obs))
    for r, o in enumerate(obs):
        X[r, 0] = 1.0
        X[r, 1] = 1.0 if (o.home and not o.neutral) else (-1.0 if (not o.home and not o.neutral) else 0.0)
        X[r, 2 + ti[o.off]] = 1.0
        X[r, 2 + T + ti[o.dfn]] = 1.0
        if use_conf:
            X[r, 2 + 2 * T + ci[o.off_conf]] = 1.0
            X[r, 2 + 2 * T + C + ci[o.dfn_conf]] = 1.0
        y[r] = o.y
        w[r] = o.w
    mu0 = np.zeros(k)
    if prior_off:
        for t, v in prior_off.items():
            if t in ti:
                mu0[2 + ti[t]] = v
    if prior_def:
        for t, v in prior_def.items():
            if t in ti:
                mu0[2 + T + ti[t]] = v
    pen = np.zeros(k)
    pen[2 : 2 + 2 * T] = lam
    if use_conf:
        pen[2 + 2 * T :] = lam_conf
    pen[1] = 1e-3
    pen[0] = 1e-6
    Xw = X * w[:, None]
    A = Xw.T @ X + np.diag(pen)
    b = Xw.T @ y + pen * mu0
    th = np.linalg.solve(A, b)
    return dict(th=th, ti=ti, ci=ci, T=T, C=C, use_conf=use_conf)


def predict_points(m, off: str, dfn: str, home: bool, neutral: bool, off_conf="", dfn_conf="") -> float:
    th, ti, T, C = m["th"], m["ti"], m["T"], m["C"]
    v = th[0]
    if not neutral:
        v += th[1] * (1 if home else -1)
    v += th[2 + ti[off]] + th[2 + T + ti[dfn]]
    if m["use_conf"]:
        v += th[2 + 2 * T + m["ci"][off_conf]] + th[2 + 2 * T + C + m["ci"][dfn_conf]]
    return float(v)
