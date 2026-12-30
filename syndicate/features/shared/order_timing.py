"""Three-way timing class for an order: placed before the start, truly live, or MIXED.

WHY. A paper order placed after the game's own start is not a pregame bet and is not necessarily a live bet either.
Measured 2026-12-30 over the execution-ledger archive (Oct to 12-30, graded paper orders, de-duplicated): 13% to 29% of
every sport's paper orders were placed after the start, and most of them carried a PREGAME model view (`agrees`,
`disagrees`), i.e. a pregame sim judged against a live price. Paper results that mix those with genuine pregame and
genuine live orders cannot be quoted as evidence for either. `paper_settlement` and the live cell gate's paper twin
both read the pooled record.

CLASSES (`timing_class`)
  pregame  submitted before the order's own `commence_time` (or no readable pair of timestamps: unknown reads pregame,
           which is today's behaviour everywhere).
  live     submitted at or after commence AND the model view is a live verdict (`sim_view` starts with `live_`): a live
           price judged by a live model.
  mixed    submitted at or after commence and the model view is NOT a live verdict: a pregame view (`agrees`,
           `disagrees`, `contradicts`), or no view (`unpriced`, `none`, `neutral`, empty). `timing_reason` says which.
           Where the label cannot tell (no view), `price_source` and `selection` are reported with the reason but do
           NOT promote an order to live: a venue-feed price is a live PRICE, and a live price alone is not a live view.

Pure and read-only. Nothing here changes an order, a stake or a gate on its own; the gate's use is behind
`live_cell_gate.TWIN_LIVE_ONLY_ENV` (default off).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

PREGAME = "pregame"
LIVE = "live"
MIXED = "mixed"
CLASSES = (PREGAME, LIVE, MIXED)
_NO_VIEW = {"", "unpriced", "none", "neutral"}
_SETTLED = ("won", "lost", "push")


def _parse(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def timing_of(order: Mapping[str, Any]) -> tuple[str, str]:
    """(class, reason). See the module docstring."""
    sub, ko = _parse(order.get("submitted_at")), _parse(order.get("commence_time"))
    if sub is None or ko is None or sub < ko:
        return PREGAME, "before_start" if sub and ko else "no_clock"
    view = str(order.get("sim_view") or "").strip().lower()
    if view.startswith("live_"):
        return LIVE, "live_view"
    if view in _NO_VIEW:
        return MIXED, "started_no_view:" + (str(order.get("price_source") or "no_price_source"))
    return MIXED, "started_pregame_view"


def timing_class(order: Mapping[str, Any]) -> str:
    return timing_of(order)[0]


def split_summary(orders: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """{sport: {class: {orders, settled, staked, pnl, roi_pct}}} over filled orders. Counts every order, grades the settled."""
    acc: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    for order in orders:
        sport = str(order.get("sport") or "unknown")
        bucket = acc[sport][timing_class(order)]
        bucket["orders"] += 1
        if order.get("status") != "filled" or order.get("outcome") not in _SETTLED:
            continue
        try:
            stake = float(order.get("fill_stake_dollars") or 0.0)
            pnl = float(order.get("pnl_dollars"))
        except (TypeError, ValueError):
            continue
        if stake <= 0:
            continue
        bucket["settled"] += 1
        bucket["staked"] += stake
        bucket["pnl"] += pnl
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for sport, classes in acc.items():
        out[sport] = {}
        for cls in CLASSES:
            b = classes.get(cls)
            if not b:
                continue
            out[sport][cls] = {
                "orders": int(b["orders"]), "settled": int(b["settled"]),
                "staked_dollars": round(b["staked"], 2), "pnl_dollars": round(b["pnl"], 2),
                "roi_pct": round(100.0 * b["pnl"] / b["staked"], 2) if b["staked"] else None,
            }
    return out
