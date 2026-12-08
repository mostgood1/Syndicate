"""Price-shopping EV calibration per cell (lane `product-optimization-program`, evaluation owner, 2026-12-08).

The live money is sized on PRICE-SHOPPING EV (book price vs the consensus fair), not on the sim: of 2,702 settled orders
in the 12-08 Portfolio Watch reading, 1,599 carry `sim_share_of_stake` 0, 19 carry > 0, and 1,085 predate the
attribution. So the question that moves money is whether the CLAIMED EV at submit is realised, cell by cell.

For each cell (sport x market x venue) of settled orders with a claimed `ev_pct`: claimed EV (mean, per order),
realised fee-net return per dollar staked (`pnl_dollars / fill_stake_dollars`, per order), their gap, a 95% CI from a
game bootstrap (2000, seed 7), the worst leave-one-date-out gap (LODO), and a BH family test (q 0.10) on "realised
below claimed". `haircut` = realised / claimed when claimed > 0, clipped to [0, 1] -- the share of the claimed EV that
the cell kept; a SHADOW number for the decision engine, never applied here.

Read-only. Input: a Portfolio Watch `live_all.json` (orders with ev_pct, pnl, stake, venue, event, date).
    py -3 scripts/evaluation_feeds/price_ev_calibration.py --live-orders <live_all.json> [--out PATH] [--since D]
Betting change: no.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Iterable

MIN_ORDERS, MIN_GAMES = 40, 20
Q = 0.10

_MARKET_GROUPS = {"spreads_alt": "spreads_alt", "totals_alt": "totals_alt"}


def _orders(doc: Any) -> list[dict]:
    if isinstance(doc, list):
        return doc
    for v in doc.values():
        if isinstance(v, list) and v and isinstance(v[0], dict) and "pnl_dollars" in v[0]:
            return v
    return []


def rows_from_orders(orders: Iterable[dict], since: str | None = None) -> list[dict]:
    out = []
    for x in orders:
        stake, pnl, ev = x.get("fill_stake_dollars"), x.get("pnl_dollars"), x.get("ev_pct")
        if pnl is None or not stake or ev is None:
            continue
        day = str(x.get("selected_date") or x.get("submitted_at") or "")[:10]
        if since and day < since:
            continue
        market = str(x.get("market") or "").strip().lower()
        if market in ("", "none"):
            continue
        out.append({"cell": (str(x.get("sport") or "").lower(), market, str(x.get("venue") or x.get("book") or "")),
                    "game": str(x.get("event_id") or x.get("opening_key")), "d": day,
                    "claimed": float(ev), "realised": 100.0 * float(pnl) / float(stake),
                    "sim_share": x.get("sim_share_of_stake")})
    return out


def _gap_stats(rows: list[dict]) -> dict:
    by = collections.defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    games = list(by.values())
    mean = lambda key, gs: sum(r[key] for g in gs for r in g) / sum(len(g) for g in gs)
    rng = random.Random(7)
    boots = sorted(mean("realised", s) - mean("claimed", s) for s in
                   ([rng.choice(games) for _ in games] for _ in range(2000)))
    lo, hi = boots[50], boots[1949]
    claimed, realised = mean("claimed", games), mean("realised", games)
    gap = realised - claimed
    # one-sided p for "realised below claimed": share of bootstrap gaps >= 0
    p = (sum(1 for b in boots if b >= 0) + 1) / (len(boots) + 1)
    dates = sorted({r["d"] for r in rows})
    lodo = max((lambda rs: (sum(r["realised"] - r["claimed"] for r in rs) / len(rs)) if rs else gap)(
        [r for r in rows if r["d"] != d]) for d in dates) if len(dates) > 1 else gap
    rb = sorted(mean("realised", s) for s in ([rng.choice(games) for _ in games] for _ in range(2000)))
    return {"orders": len(rows), "games": len(games), "dates": len(dates), "claimed_ev_pct": round(claimed, 3),
            "realised_pct": round(realised, 3), "realised_ci95": [round(rb[50], 3), round(rb[1949], 3)],
            "gap_pct": round(gap, 3), "gap_ci95": [round(lo, 3), round(hi, 3)], "gap_lodo_worst": round(lodo, 3),
            "p_below": round(p, 5),
            "haircut": (round(min(1.0, max(0.0, realised / claimed)), 3) if claimed > 0 else None)}


def calibrate(rows: list[dict]) -> dict:
    cells = collections.defaultdict(list)
    for r in rows:
        cells[r["cell"]].append(r)
    out = {}
    for cell, rs in cells.items():
        if len(rs) < MIN_ORDERS or len({r["game"] for r in rs}) < MIN_GAMES:
            continue
        out["|".join(cell)] = _gap_stats(rs)
    # BH over the family on "realised below claimed"
    keys = sorted(out, key=lambda k: out[k]["p_below"])
    m = len(keys)
    passed = 0
    for i, k in enumerate(keys, 1):
        if out[k]["p_below"] <= Q * i / m:
            passed = i
    for i, k in enumerate(keys, 1):
        c = out[k]
        c["overstated"] = bool(i <= passed and c["gap_ci95"][1] < 0 and c["gap_lodo_worst"] < 0)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live-orders", required=True)
    ap.add_argument("--since", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    doc = json.loads(Path(a.live_orders).read_text(encoding="utf-8"))
    rows = rows_from_orders(_orders(doc), a.since)
    cells = calibrate(rows)
    pooled = _gap_stats(rows) if rows else None
    res = {"version": 1, "input": str(a.live_orders), "since": a.since, "pooled": pooled, "cells": cells,
           "rule": {"min_orders": MIN_ORDERS, "min_games": MIN_GAMES, "bh_q": Q,
                    "overstated": "BH pass on realised<claimed AND gap CI upper < 0 AND worst LODO gap < 0"}}
    text = json.dumps(res, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(f"pooled: {pooled}")
    for k, c in sorted(cells.items(), key=lambda kv: kv[1]["gap_pct"]):
        print(f"{k:38s} n={c['orders']:4d} g={c['games']:4d} claimed={c['claimed_ev_pct']:+6.2f} "
              f"realised={c['realised_pct']:+7.2f} {c['realised_ci95']} gap={c['gap_pct']:+7.2f} {c['gap_ci95']} "
              f"lodo={c['gap_lodo_worst']:+7.2f} haircut={c['haircut']} {'OVERSTATED' if c['overstated'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
