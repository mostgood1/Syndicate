"""Men's college basketball totals, live: points still to come from a table of 6,164 past games, by minutes left, margin band, bonus state and conference flag.

Read-only and pure. The table is <data root>/scenario/ncaab_totals_model.json (written rarely by scripts/write_ncaab_totals_model.py); the web reads it once per file change and never
rebuilds it. Every number here is a description of last season, NOT a tested bet: the evidence block in the file says blind late-game totals did not pay at real prices, so every
line this module feeds says 'Not proven yet'.

Table path: tables[context][<L>min_left][band][conf_flag] = {n, mean, sd, p10, p90, mean_clock_only, ...}; context h1_total (period 1, to the end of the half),
game_total_from_h1 (period 1, to the end of the game incl. overtime), game_total_from_h2 (period 2). Cells under 30 games are not written."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

MODEL_FILE = "ncaab_totals_model.json"
BANDS = ((2, "0-2"), (5, "3-5"), (9, "6-9"), (14, "10-14"), (19, "15-19"))
MAX_GAP_MIN = 3.0          # the nearest table row must be within this many minutes of the live clock
H1_MIN_LEFT = 2.0          # a first-half total is not priced inside the last 2:00 of the half
MIN_MIN_LEFT = 1.0         # inside the last minute the numbers are too blunt (fouling, stopped clock)
PACE_CLAMP = 4.0           # points: how far a fast or slow game may move the table's number
_CACHE: dict = {}


def load_model(root: Path | str) -> dict | None:
    """The model file, parsed once per file change. None when it is missing or unreadable."""
    p = Path(root) / "scenario" / MODEL_FILE
    try:
        mt = p.stat().st_mtime
    except OSError:
        return None
    hit = _CACHE.get(str(p))
    if hit and hit[0] == mt:
        return hit[1]
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("tables"), dict):
        return None
    _CACHE[str(p)] = (mt, doc)
    return doc


def margin_band(margin: float) -> str:
    m = abs(int(round(margin)))
    for hi, name in BANDS:
        if m <= hi:
            return name
    return "20+"


def context_for(kind: str, period: int) -> str | None:
    """kind 'h1' (first-half total) or 'g' (full game). None when the span is already past (h1 in the second half) or overtime."""
    if period == 1:
        return "h1_total" if kind == "h1" else "game_total_from_h1"
    if period == 2 and kind == "g":
        return "game_total_from_h2"
    return None


def _minute_rows(table: dict) -> list[tuple[float, str]]:
    rows = []
    for k in table:
        m = re.fullmatch(r"(\d+)min_left", k)
        if m:
            rows.append((float(m.group(1)), k))
    return sorted(rows)


def _pick(row: dict, band: str, bonus_k: int | None, conf: str) -> tuple[dict | None, str]:
    """The most specific cell the row has: band with bonus state, then band, then all; the conference cell, else the all-conference one."""
    keys = []
    if bonus_k is not None:
        keys.append(f"{band}|bonus_{bonus_k}")
    keys += [band, "all"]
    for k in keys:
        cells = row.get(k)
        if not cells:
            continue
        for cf in (conf, "all"):
            if cells.get(cf):
                return cells[cf], f"{k}" + ("" if cf == "all" else f" ({cf})")
    return None, ""


def lookup(model: dict, context: str, mins_left: float, margin: float, bonus_k: int | None, conf: str) -> dict | None:
    """Points still to come, interpolated between the table rows either side of the live clock. None when there is no table that close or the clock is inside the last minute."""
    table = (model.get("tables") or {}).get(context)
    if not table or mins_left < MIN_MIN_LEFT:
        return None
    rows = _minute_rows(table)
    if not rows:
        return None
    band = margin_band(margin)
    lo = max((r for r in rows if r[0] <= mins_left), default=None)        # the nearest row at or below the live minutes left
    hi = min((r for r in rows if r[0] > mins_left), default=None)         # the nearest row above
    got = []
    for r in (lo, hi):
        if r is None:
            continue
        cell, basis = _pick(table[r[1]], band, bonus_k, conf)
        if cell is not None:
            got.append((r[0], cell, basis))
    got = [g for g in got if abs(g[0] - mins_left) <= MAX_GAP_MIN]
    if not got:
        return None
    if len(got) == 1 or got[0][0] == got[1][0]:
        r0, c, basis = got[0]
        out = {k: c.get(k) for k in ("n", "mean", "sd", "p10", "p90", "mean_clock_only", "mean_minus_clock_only", "pace_fit")}
        out.update(basis=basis, rows=[r0], interpolated=False)
        return out
    (r0, c0, b0), (r1, c1, b1) = got                                          # r0 < mins_left < r1
    f = (mins_left - r0) / (r1 - r0)
    mix = lambda k: None if c0.get(k) is None or c1.get(k) is None else c0[k] + f * (c1[k] - c0[k])
    return {"n": min(c0.get("n") or 0, c1.get("n") or 0), "mean": mix("mean"), "sd": mix("sd"), "p10": mix("p10"), "p90": mix("p90"), "mean_clock_only": mix("mean_clock_only"),
            "mean_minus_clock_only": mix("mean_minus_clock_only"), "pace_fit": c0.get("pace_fit") or c1.get("pace_fit"), "basis": b0 if b0 == b1 else f"{b0} / {b1}", "rows": [r0, r1], "interpolated": True}


def pace_shift(cell: dict, points_so_far: float, minutes_elapsed: float, mins_left: float) -> float:
    """Points a fast or slow game adds to the table's number: slope x (this game's pace-only count - the table's own typical one), kept within +-4. 0 when the cell carries no fit."""
    fit = cell.get("pace_fit") or {}
    slope, typical = fit.get("slope_on_clock_only"), cell.get("mean_clock_only")
    if slope is None or typical is None or minutes_elapsed <= 0:
        return 0.0
    live = points_so_far / minutes_elapsed * mins_left
    return max(-PACE_CLAMP, min(PACE_CLAMP, slope * (live - typical)))


def _phi(z: float) -> float:
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def chance_over(score_now: float, line: float, to_go_mean: float, sd: float) -> float:
    """Chance the finished total is above the line: points still to come above (line - score now), on a normal curve around the table mean."""
    if not sd or sd <= 0:
        return 1.0 if score_now + to_go_mean > line else 0.0
    return 1 - _phi((line - score_now - to_go_mean) / sd)


def fair_line(score_now: float, to_go_mean: float) -> float:
    return round((score_now + to_go_mean) * 2) / 2


def per_minute(model: dict, context: str, mins_left: float, margin: float, bonus_k: int | None, conf: str) -> float | None:
    """Points a minute the table expects right now: the fall in the expected points still to come per minute of clock, from the rows around the live clock."""
    a = lookup(model, context, mins_left + 1.0, margin, bonus_k, conf)
    b = lookup(model, context, max(MIN_MIN_LEFT, mins_left - 1.0), margin, bonus_k, conf)
    if not a or not b or a.get("mean") is None or b.get("mean") is None:
        return None
    span = (mins_left + 1.0) - max(MIN_MIN_LEFT, mins_left - 1.0)
    return (a["mean"] - b["mean"]) / span if span > 0 else None


# ---- empirical second-half spots: the share of past games at this clock, lead and points needed (no curve) ----
SPOTS_FILE = Path(__file__).with_name("ncaab_spots_v1.json")
_SPOTS: dict = {}


def load_spots(path: Path | str | None = None) -> dict | None:
    p = Path(path) if path else SPOTS_FILE
    key = str(p)
    if key not in _SPOTS:
        try:
            _SPOTS[key] = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _SPOTS[key] = None
    return _SPOTS[key]


USE_PACE = False   # the pace move did not improve the held-out score (Brier 0.1617 with it, 0.1615 without; close games 0.1868 vs 0.1856), so it is off


def _cell_p(cell: dict, band_need: float, rate: float, cell_mins: float, slide: float = 0.0) -> tuple[float, float]:
    """(chance of more than `band_need` points still to come, expected points to come) in one table cell. `slide` moves the cell's games to the live clock
    (the points still to come at the live clock minus this cell's mean), so two clocks blend as one distribution, not two."""
    shift = slide
    if USE_PACE:
        shift += max(-PACE_CLAMP, min(PACE_CLAMP, cell["b"] * (rate * cell_mins - cell["co"])))
    t = band_need - shift
    k = int(math.floor(t)) + 1
    hist = cell["hist"]
    over = sum(hist[max(k, 0):]) / cell["n"] if k <= len(hist) - 1 else 0.0
    return over, cell["mean"] + shift


def spots_chance_over(spots: dict | None, mins_left: float, margin: float, score_now: float, elapsed: float, line: float) -> dict | None:
    """Share of past games, at the two table clocks around this one and this lead band, that finished above the line: {p, n, mean_to_go}. The two clocks are slid to the live
    clock by the gap between their means (points still to come fall about 6 a minute) and averaged by distance. None when the table does not cover the spot
    (first half, more than 10:00 or under 1:00 left, or a lead band with fewer than 30 games)."""
    if not spots or elapsed < spots.get("min_elapsed", 20.0) - 1e-9 or mins_left > spots.get("max_mins", 10.0) or mins_left < MIN_MIN_LEFT:
        return None
    clocks = sorted(int(k) for k in spots["cells"])
    sec = mins_left * 60.0
    lo = max((c for c in clocks if c <= sec), default=None)
    hi = min((c for c in clocks if c >= sec), default=None)
    band = margin_band(margin)
    if lo is None or hi is None:
        return None
    rate = score_now / elapsed if elapsed > 0 else 0.0
    cl = spots["cells"].get(str(lo), {}).get(band)
    ch = spots["cells"].get(str(hi), {}).get(band)
    if not cl or not ch:
        return None
    w = 0.0 if hi == lo else (sec - lo) / (hi - lo)
    live_mean = cl["mean"] + (ch["mean"] - cl["mean"]) * w
    p1, m1 = _cell_p(cl, line - score_now, rate, lo / 60.0, live_mean - cl["mean"])
    p2, m2 = _cell_p(ch, line - score_now, rate, hi / 60.0, live_mean - ch["mean"])
    return {"p": p1 + (p2 - p1) * w, "n": min(cl["n"], ch["n"]), "mean_to_go": live_mean, "clock": sec}
