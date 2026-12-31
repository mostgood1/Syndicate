"""One market of one board game, summarised for the page: Fanatics' line and price (or "not offered"), the best OTHER line and price with its book, the middle number, and how old
the newest and oldest quote is. "Best" compares like with like: a better PRICE only counts at the SAME line; a different line is shown with its line and never silently mixed in.
Web-safe: pure functions over the rows the board file already holds (no file, no network)."""
from __future__ import annotations

import statistics

from syndicate.features.scenario.book_read import dec_of


def _age(r):
    return r.get("seen_age_s")


def _entry(r, **kw):
    return {"book": r.get("book_name") or r.get("book"), "fanatics": str(r.get("book")).lower() == "fanatics", "age_s": _age(r), **kw}


def _best_price(rows, key):
    """The highest decimal price in rows for `key` (None when no row carries it)."""
    cand = [r for r in rows if r.get(key) is not None]
    return max(cand, key=lambda r: dec_of(r[key])) if cand else None


def _ages(rows):
    a = [x for x in (_age(r) for r in rows) if x is not None]
    return {"newest_age_s": min(a) if a else None, "oldest_age_s": max(a) if a else None}


MAIN_DEC_LO, MAIN_DEC_HI = 1.62, 2.45      # about -160 .. +145: a book's MAIN line is priced near even money on both sides
TOTAL_TOL, SPREAD_TOL = 3.0, 3.0           # points away from the middle of the board before a line is treated as another rung


def _near_even(r, keys):
    for k in keys:
        v = r.get(k)
        if v is not None and not MAIN_DEC_LO <= dec_of(v) <= MAIN_DEC_HI:
            return False
    return True


def main_rows(rows, line_key, price_keys, tol, board=None):
    """Rows that carry a book's MAIN line: priced near even money and within `tol` points of the middle of the board. A Kalshi / Polymarket ladder rung
    (e.g. an over 39.5 beside a board at 47.5-50.5) fails one or both tests, so it can never be shown as the best other line."""
    rows = [r for r in rows if r.get(line_key) is not None]
    ref = [r for r in (board if board is not None else rows) if r.get(line_key) is not None]
    if not rows or not ref:
        return []
    mid = statistics.median(float(r[line_key]) for r in ref)
    return [r for r in rows if abs(float(r[line_key]) - mid) <= tol and _near_even(r, price_keys)]


def total(rows: list[dict]) -> dict:
    live = [r for r in rows if r.get("line") is not None]
    fan = next((r for r in live if str(r.get("book")).lower() == "fanatics"), None)
    others = [r for r in live if str(r.get("book")).lower() != "fanatics"]
    out = {"kind": "total", "n_books": len(live), **_ages(live), "fanatics": _entry(fan, line=fan["line"], over=fan.get("over"), under=fan.get("under")) if fan else None,
           "fanatics_note": None if fan else "not in our feed, check your screen"}
    if live:
        mn = main_rows(live, "line", (), TOTAL_TOL) or live
        out["middle"] = float(statistics.median(float(r["line"]) for r in mn))
    main = main_rows(others, "line", ("over", "under"), TOTAL_TOL, board=live)
    ov = [r for r in main if r.get("over") is not None]
    un = [r for r in main if r.get("under") is not None]
    if ov:     # best over = the LOWEST line, then the best price at it
        r = min(ov, key=lambda x: (float(x["line"]), -dec_of(x["over"])))
        out["best_other_over"] = _entry(r, line=float(r["line"]), price=r["over"])
    if un:     # best under = the HIGHEST line, then the best price at it
        r = max(un, key=lambda x: (float(x["line"]), dec_of(x["under"])))
        out["best_other_under"] = _entry(r, line=float(r["line"]), price=r["under"])
    if fan and fan.get("over") is not None:
        same = [r for r in main if r.get("line") == fan["line"]]
        bo, bu = _best_price(same, "over"), _best_price(same, "under")
        out["same_line_as_fanatics"] = {"line": fan["line"], "n": len(same), "best_over": _entry(bo, line=bo["line"], price=bo["over"]) if bo else None,
                                       "best_under": _entry(bu, line=bu["line"], price=bu["under"]) if bu else None}
    return out


def spread(rows: list[dict]) -> dict:
    live = [r for r in rows if r.get("home_line") is not None]
    fan = next((r for r in live if str(r.get("book")).lower() == "fanatics"), None)
    others = [r for r in live if str(r.get("book")).lower() != "fanatics"]
    out = {"kind": "spread", "n_books": len(live), **_ages(live), "fanatics": _entry(fan, home_line=fan["home_line"], home_price=fan.get("home_price"), away_price=fan.get("away_price")) if fan else None,
           "fanatics_note": None if fan else "not in our feed, check your screen"}
    main = main_rows(others, "home_line", ("home_price", "away_price"), SPREAD_TOL, board=live)
    if main:     # best home = the HIGHEST home line (most points), then price; best away = the LOWEST home line (away gets the most points), then price
        h = max(main, key=lambda x: (float(x["home_line"]), dec_of(x["home_price"]) if x.get("home_price") is not None else 0))
        a = min(main, key=lambda x: (float(x["home_line"]), -(dec_of(x["away_price"]) if x.get("away_price") is not None else 0)))
        out["best_other_home"] = _entry(h, home_line=float(h["home_line"]), price=h.get("home_price"))
        out["best_other_away"] = _entry(a, away_line=-float(a["home_line"]), price=a.get("away_price"))
    if fan:
        same = [r for r in main if r.get("home_line") == fan["home_line"]]
        bh, ba = _best_price(same, "home_price"), _best_price(same, "away_price")
        out["same_line_as_fanatics"] = {"home_line": fan["home_line"], "n": len(same), "best_home": _entry(bh, home_line=bh["home_line"], price=bh["home_price"]) if bh else None,
                                       "best_away": _entry(ba, away_line=-ba["home_line"], price=ba["away_price"]) if ba else None}
    return out


def moneyline(rows: list[dict]) -> dict:
    live = [r for r in rows if r.get("home") is not None or r.get("away") is not None]
    fan = next((r for r in live if str(r.get("book")).lower() == "fanatics"), None)
    others = [r for r in live if str(r.get("book")).lower() != "fanatics"]
    out = {"kind": "ml", "n_books": len(live), **_ages(live), "fanatics": _entry(fan, home=fan.get("home"), away=fan.get("away")) if fan else None,
           "fanatics_note": None if fan else "not in our feed, check your screen"}
    bh, ba = _best_price(others, "home"), _best_price(others, "away")
    out["best_other_home"] = _entry(bh, price=bh["home"]) if bh else None
    out["best_other_away"] = _entry(ba, price=ba["away"]) if ba else None
    return out


def summary(kind: str, rows: list[dict]) -> dict:
    return {"total": total, "spread": spread, "ml": moneyline}[kind](rows or [])
