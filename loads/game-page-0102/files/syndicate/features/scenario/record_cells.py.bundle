"""Our record "in spots like this" for a game card, from the evaluation owner's one shared file `<data root>/scenario/season_record_cards.json`:

    {"version": 1, "as_of": str, "sports": {"<sport>": {"summary": str, "cells": [{"market": "spread|total|moneyline", "phase": "pregame|live", "side": str, "gap_min": num|null, "gap_max": num|null,
       "games": int, "wins": int, "losses": int, "pushes": int, "roi": num, "roi_lo": num, "roi_hi": num, "price_basis": str, "seasons": [..], "source": str, "verdict": str, "line": str}]}}}

A cell matches a spot only when market, phase and side are equal and the gap sits in [gap_min, gap_max) (null = open). Exactly one matching cell gives its `line`; more than one, or none, gives the sport's `summary`
(never a cell because it looks good). No file, no sport, or no text gives nothing, and the card shows nothing in its place. Display only."""
from __future__ import annotations

import json
from pathlib import Path

_CACHE: dict = {}


def _file(root) -> dict:
    p = Path(root) / "scenario" / "season_record_cards.json"
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
        if _CACHE.get("key") != key:
            d = json.loads(p.read_text(encoding="utf-8"))
            _CACHE.update(key=key, doc=d if isinstance(d, dict) else {})
        return _CACHE.get("doc") or {}
    except (OSError, ValueError):
        return {}


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _match(cell: dict, spot: dict) -> bool:
    if cell.get("situation") and not spot.get("situation"):      # a cell about a kind of situation (ranked, rest, road...) is never matched by a spot that does not carry it
        return False
    if cell.get("market") != spot.get("market") or cell.get("phase") != spot.get("phase") or cell.get("side") != spot.get("side"):
        return False
    gap = _num(spot.get("gap"))
    lo, hi = _num(cell.get("gap_min")), _num(cell.get("gap_max"))
    if gap is None:
        return False
    return (lo is None or gap >= lo) and (hi is None or gap < hi)


def lines(root, sport: str, spots: list[dict] | None = None) -> list[str]:
    """One line per spot that has exactly one matching cell with text; else the sport's summary once. Empty when there is nothing to say."""
    doc = _file(root)
    s = ((doc.get("sports") or {}).get(sport)) if isinstance(doc.get("sports"), dict) else None
    if not isinstance(s, dict):
        return []
    out: list[str] = []
    cells = [c for c in (s.get("cells") or []) if isinstance(c, dict)]
    for spot in spots or []:
        hit = [c for c in cells if _match(c, spot)]
        if len(hit) == 1 and str(hit[0].get("line") or "").strip():
            t = str(hit[0]["line"]).strip()
            if t not in out:
                out.append(t)
    if not out and str(s.get("summary") or "").strip():
        out.append(str(s["summary"]).strip())
    return out[:6]


def kind(root, sport: str) -> str:
    """`record_type` of a sport's section: "accuracy" for how close our numbers came (women's college: most games never get a line), else "betting"."""
    doc = _file(root)
    s = ((doc.get("sports") or {}).get(sport)) if isinstance(doc.get("sports"), dict) else None
    return "accuracy" if isinstance(s, dict) and s.get("record_type") == "accuracy" else "betting"
