"""Live football totals one possession ahead: the chance a first-half or full-game total stays under (or goes over) a line now, and after each way the
next drive can end (nothing, field goal, touchdown). Reads two small stored files (see scripts/build_nfl_rest_points.py); no network, no simulation.

Method: take every regular-season game 2018-2026 whose pregame total is within 6 points of this one, look at the points scored from the SAME time left to the
end of the half (or game), and ask how often that stays at or under what the line still allows. The time-only table ignores field position and possession;
the next-drive step adds them through the smoothed start-of-drive table (what drives from this many yards out end in, and how long they take).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent / "data" / "nfl_rest_points.json"
DEFAULT_TOTAL = 47.5
BAND = 6.0
MIN_SECONDS = 150.0       # the out-of-sample test only covers 2:00 and more left; below that the all-games count is too blunt (end-of-half kicks)


@lru_cache(maxsize=1)
def doc() -> dict:
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def _arrays() -> dict:
    d = doc()
    g = d.get("games") or []
    return {"total": np.array([x["total"] for x in g]), "h1": np.array([x["h1"] for x in g]), "g": np.array([x["g"] for x in g])} if g else {}


def available() -> bool:
    return bool(_arrays())


def _pool(kind: str, T: float, total: float) -> np.ndarray:
    a = _arrays()
    sel = np.abs(a["total"] - total) <= BAND
    grid = (doc().get("grid_h1") if kind == "h1" else doc().get("grid_g"))
    T = float(min(max(T, 0.0), grid[-1]))
    i = int(T // 60)
    j = min(i + 1, len(grid) - 1)
    w = (T - grid[i]) / 60.0 if j != i else 0.0
    return a[kind][sel][:, i], a[kind][sel][:, j], w


def p_at_most(kind: str, allowed: float, T: float, total: float | None = None) -> float | None:
    """P(points scored from T seconds left to the end of the half/game <= allowed). `kind`: h1 (T = seconds left in the first half) or g (T = seconds left in the game)."""
    if not available():
        return None
    lo, hi, w = _pool(kind, T, total or DEFAULT_TOTAL)
    if len(lo) < 40:
        return None
    if allowed < 0:
        return 0.0
    p0, p1 = float((lo <= allowed).mean()), float((hi <= allowed).mean())
    return (1 - w) * p0 + w * p1


def centre_shift(kind: str, score_now: float, T: float, total: float | None, mkt: dict | None) -> float:
    """Points to add to every past rest-of-period count so that, at the market's own live line, the chance of the under equals the book's no-vig chance.
    The counts then say only how each next-drive result MOVES the chance; the level comes from the live line (the swings study found the counts alone, centred on
    the pregame total, were less accurate than the live line: log loss .712 vs .685 over 149 games, and too high on overs)."""
    if not mkt or mkt.get("line") is None or mkt.get("p_under") is None:
        return 0.0
    base = float(mkt["line"]) - score_now - 0.5
    target = min(max(float(mkt["p_under"]), 0.02), 0.98)
    lo, hi = -12.0, 12.0
    for _ in range(40):
        mid = (lo + hi) / 2
        p = p_at_most(kind, base - mid, T, total)
        if p is None:
            return 0.0
        if p > target:      # too likely under: the rest has to be larger, so shift the counts UP
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def p_under(kind: str, line: float, score_now: float, T: float, total: float | None = None, shift: float = 0.0) -> float | None:
    return p_at_most(kind, line - score_now - 0.5 - shift, T, total)


def fair_line(p: float | None) -> str:
    if p is None or not 0 < p < 1:
        return "n/a"
    return f"+{round(100 * (1 - p) / p)}" if p < 0.5 else f"-{round(100 * p / (1 - p))}"


def drive_row(yards_to_goal: float | None) -> tuple[float, float, float, float]:
    rows = doc().get("drives") or []
    if not rows:
        return 0.2, 0.17, 0.63, 170.0
    y = 72 if yards_to_goal is None else min(max(int(round(yards_to_goal)), 1), 99)
    r = rows[y - 1]
    return float(r[1]), float(r[2]), float(r[3]), float(r[4])


def next_drive(kind: str, line: float, score_now: float, T: float, total: float | None, yards_to_goal: float | None, mkt: dict | None = None) -> dict | None:
    """Chance under `line` now, and after the next drive ends empty / in a field goal / in a touchdown (clock used by drives from that field position)."""
    shift = centre_shift(kind, score_now, T, total, mkt)
    now = p_under(kind, line, score_now, T, total, shift)
    if now is None:
        return None
    ptd, pfg, pe, secs = drive_row(yards_to_goal)
    out = {"now": now, "branches": {}, "shift": shift}
    exp = 0.0
    for key, pts, pr in (("empty", 0, pe), ("fg", 3, pfg), ("td", 7, ptd)):
        T2 = max(T - secs, 0.0)
        p = p_under(kind, line, score_now + pts, T2, total, shift)
        out["branches"][key] = {"prob": pr, "p": p, "left": T2, "score": score_now + pts}
        exp += pr * (p if p is not None else 0.0)
    out["after_expected"] = exp
    out["drive_seconds"] = secs
    return out


def check_text() -> str:
    c = (doc().get("check") or {})
    bands = c.get("bands") or []
    if not bands:
        return ""
    hi = [b for b in bands if b["n"] > 500]
    lo = min(hi, key=lambda b: b["said"]) if hi else bands[0]
    up = max(hi, key=lambda b: b["said"]) if hi else bands[-1]
    return (f"Tested on seasons it was not built from ({c.get('n', 0):,} spots): when it said about {round(lo['said'] * 100)}% it hit {round(lo['hit'] * 100)}%, "
            f"and when it said about {round(up['said'] * 100)}% it hit {round(up['hit'] * 100)}%.")
