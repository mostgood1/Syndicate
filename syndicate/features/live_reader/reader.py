"""Live game reader (NFL): what the next possession will probably do, what that does to the game and the total, and whether to act before it.

Default OFF: `enabled()` is false unless SYNDICATE_LIVE_READER=1. Pure Python, no network, no simulation; reads data/nfl_drive_model.json and the
scenario `live_totals` tables. Ask and the live page import `read()`; nothing here edits their files.

TESTED (held-out 2025-26 seasons; scripts/build_nfl_drive_model.py, scripts/nfl_drive_study/):
  * Next-drive result (nothing / field goal / touchdown) from yards to goal, margin, clock, timeouts, pregame total and spread beats a yardage-only table
    (log loss .9125 vs .9319; league rate .9669).
  * How the teams are playing in this game (success rate, EPA, pass/run split, early downs, third downs, sacks, pace, stalls, last drive) adds NOTHING beyond
    the pregame numbers: next drive .9061 vs .9045 (all drives), .9284 vs .9257 (first half); drive time used and points to the end of the half the same.
    An empty drive does not make the next one more likely empty: P(score) after 0/1/2/3+ empties in a row is .434/.436/.395/.427.
    So `field_read` only describes; its numbers never move a probability.
NOT TESTED: whether the live line over- or under-reacts after a drive. That needs recorded live first-half prices, and none exist where this was built;
`act_now` prices the decision only when the caller supplies the lines the book showed after each kind of drive.
"""
from __future__ import annotations

import json
import math
import os
from functools import lru_cache
from pathlib import Path

from syndicate.features.scenario import live_totals as LT

MODEL = Path(__file__).resolve().parent / "data" / "nfl_drive_model.json"
NAMES = ("empty", "fg", "td")
PTS = {"empty": 0, "fg": 3, "td": 7}


def enabled() -> bool:
    return os.environ.get("SYNDICATE_LIVE_READER", "").strip().lower() in ("1", "true", "on", "yes")


@lru_cache(maxsize=1)
def model() -> dict:
    try:
        return json.loads(MODEL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _x(yards_to_goal, margin, half_seconds, first_half, to_off, to_def, home, total, spread) -> list[float]:
    yl = min(max(float(yards_to_goal if yards_to_goal is not None else 72), 1.0), 99.0)
    return [yl, yl * yl / 100.0, max(-21.0, min(21.0, float(margin))), math.log1p(max(float(half_seconds), 0.0)), 1.0 if first_half else 0.0,
            float(3 if to_off is None else to_off), float(3 if to_def is None else to_def), 1.0 if home else 0.0, float(total or LT.DEFAULT_TOTAL),
            max(-14.0, min(14.0, float(spread or 0.0)))]


def drive_probs(yards_to_goal=None, margin=0.0, half_seconds=900.0, first_half=True, to_off=3, to_def=3, home=True, total=None, spread=0.0) -> dict | None:
    """P(nothing / field goal / touchdown) for a drive starting now, and the seconds it should use. `margin` = offence's lead; `spread` = points the offence is favoured by."""
    m = model()
    if not m:
        return None
    x = _x(yards_to_goal, margin, half_seconds, first_half, to_off, to_def, home, total, spread)
    z = [(v - mu) / (sd or 1.0) for v, mu, sd in zip(x, m["mu"], m["sd"])]
    lo = [sum(c * v for c, v in zip(row, z)) + b for row, b in zip(m["coef"], m["intercept"])]
    mx = max(lo)
    e = [math.exp(v - mx) for v in lo]
    s = sum(e)
    secs = sum(c * v for c, v in zip(m["secs_coef"], z)) + m["secs_intercept"]
    return {"empty": e[0] / s, "fg": e[1] / s, "td": e[2] / s, "seconds": float(min(max(secs, 40.0), 420.0))}


def fair_total(kind: str, T: float, total: float | None, score_now: float) -> float | None:
    """Score now plus the average points still to come from this clock: where a fair total would sit."""
    if not LT.available():
        return None
    lo, hi, w = LT._pool(kind, T, total or LT.DEFAULT_TOTAL)
    if len(lo) < 40:
        return None
    return float(score_now + (1 - w) * lo.mean() + w * hi.mean())


def field_read(plays: list[dict] | None) -> dict | None:
    """Describe how a team has played this game from its scrimmage plays (dicts: epa, success, pass, yards, down, sack, converted).
    Descriptive only: tested to add nothing to the forecast."""
    pl = [p for p in (plays or []) if p.get("pass") is not None]
    if not pl:
        return None
    n = len(pl)
    drop = [p for p in pl if p.get("pass")]
    third = [p for p in pl if p.get("down") == 3]
    early = [p for p in pl if p.get("down") in (1, 2)]

    def avg(xs):
        return (sum(xs) / len(xs)) if xs else None

    suc = avg([1.0 if p.get("success") else 0.0 for p in pl])
    ypp = avg([float(p.get("yards") or 0) for p in pl])
    return {"plays": n, "success_rate": suc, "epa_per_play": avg([float(p.get("epa") or 0) for p in pl]), "yards_per_play": ypp, "pass_share": len(drop) / n,
            "sack_rate": avg([1.0 if p.get("sack") else 0.0 for p in drop]), "early_down_success": avg([1.0 if p.get("success") else 0.0 for p in early]),
            "third_down_rate": avg([1.0 if p.get("converted") else 0.0 for p in third]),
            "moves_the_ball_but_stalls": bool(n >= 15 and (suc or 0) >= 0.45 and (ypp or 0) >= 5.0), "tested_predictive": False}


def _dec(price: float) -> float:
    return 1 + (100.0 / -price if price < 0 else price / 100.0)


def act_now(branch_p: dict, branch_prob: dict, price_now: float, book_after: dict | None, price_after: float | None = None) -> dict:
    """Buy at today's line and price now, or wait for the drive and buy at the line the book shows after it?
    branch_p[b]: our chance the bet wins at the CURRENT line if the drive ends in b. book_after[b]: our chance at the line the book shows after b.
    Without book_after the question cannot be answered: the live line's reaction is not recorded, so it says so."""
    now_edge = sum(branch_prob[b] * branch_p[b] for b in NAMES) * _dec(price_now) - 1
    if not book_after:
        return {"now_edge": now_edge, "wait_edge": None, "decision": None, "why": "No recorded live prices after a drive, so I can't say whether the line over- or under-reacts."}
    d1 = _dec(price_after if price_after is not None else price_now)
    wait = sum(branch_prob[b] * max(0.0, (book_after[b] or 0.0) * d1 - 1) for b in NAMES)
    return {"now_edge": now_edge, "wait_edge": wait, "decision": "act now" if now_edge >= wait else "wait", "why": ""}


def read(kind: str, line: float, score_now: float, T: float, total: float | None, yards_to_goal: float | None, *, side: str = "under", offence_margin: float = 0.0,
         offence_home: bool = True, spread: float = 0.0, to_off: int | None = 3, to_def: int | None = 3, price: float | None = None, plays: list[dict] | None = None,
         book_lines_after: dict | None = None, price_after: float | None = None) -> dict | None:
    """The whole read for one total bet: field read, next-drive chances, chance and fair total after each result, keep / cash out / add the other side."""
    if not enabled():
        return None
    first_half = kind == "h1"
    half_s = T if first_half else (T % 900.0 or 900.0)
    dp = drive_probs(yards_to_goal, offence_margin, half_s, first_half, to_off, to_def, offence_home, total, spread)
    if dp is None or not LT.available():
        return None
    now = LT.p_under(kind, line, score_now, T, total)
    if now is None:
        return None
    flip = (lambda p: p) if side == "under" else (lambda p: None if p is None else 1 - p)
    T2 = max(T - dp["seconds"], 0.0)
    br = {}
    for key in NAMES:
        p = LT.p_under(kind, line, score_now + PTS[key], T2, total)
        br[key] = {"prob": dp[key], "p": flip(p), "fair_total": fair_total(kind, T2, total, score_now + PTS[key]), "left": T2}
    ft_now = fair_total(kind, T, total, score_now)

    def move(k):
        return None if ft_now is None or br[k]["fair_total"] is None else br[k]["fair_total"] - ft_now

    out = {"p_now": flip(now), "fair_now": LT.fair_line(flip(now)), "fair_total_now": ft_now, "branches": br, "drive_seconds": dp["seconds"],
           "p_score": dp["fg"] + dp["td"], "field_read": field_read(plays), "side": side, "fair_total_move_if_empty": move("empty"), "fair_total_move_if_td": move("td")}
    if price is not None:
        d = _dec(price)
        out["need"] = 1 / d
        out["edge_now"] = out["p_now"] * d - 1
        ba = None
        if book_lines_after:
            ba = {k: (None if book_lines_after.get(k) is None else flip(LT.p_under(kind, book_lines_after[k], score_now + PTS[k], T2, total))) for k in NAMES}
        out["act_now"] = act_now({k: br[k]["p"] for k in NAMES}, {k: br[k]["prob"] for k in NAMES}, price, ba, price_after)
        out["after"] = {"keep_if": "empty", "cash_out_if": "td", "cash_out_min_fraction_of_payout": br["td"]["p"], "add_other_side_if": "td",
                        "other_side": "over" if side == "under" else "under"}
    chk = model().get("check", {})
    out["tested"] = {"next_drive_logloss": chk.get("logloss_model"), "yardage_only_logloss": chk.get("logloss_yardage_only"),
                     "in_game_form_adds": "nothing beyond pregame (held-out 2025-26)", "line_overreaction": "not tested: no recorded live first-half prices"}
    return out
