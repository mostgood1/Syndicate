"""Read-only: real-money (live) orders since a date, by sport x family x execution style.

Prints counts, stakes and results ONLY: no keys, account details, balances, tickers or order ids.
Reads the live ledger document the way scripts/live_cell_scorecard.py does and refuses when it does not read.

Run on the fleet host (fleet venv, refresh-worker env), at low priority:
    nice -n 19 python scripts/live_orders_since.py --since 2026-12-08
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

LIVE_VENUES = ("kalshi", "polymarket")


def family(order: dict) -> str:
    if str(order.get("player_name") or "").strip():
        return "prop"
    m = str(order.get("market") or "").lower()
    for key, fam in (("total", "totals"), ("spread", "spreads"), ("h2h", "h2h")):
        if m.startswith(key) or m.startswith("alternate_" + key):
            return fam
    return "other"


def summarise(orders, since: str) -> list[tuple]:
    cells: dict[tuple, list[float]] = defaultdict(lambda: [0, 0.0, 0.0, 0, 0, 0])
    for o in orders:
        if str(o.get("venue") or "") not in LIVE_VENUES or str(o.get("submitted_at") or "") < since:
            continue
        if str(o.get("status") or "") != "filled":
            continue
        key = (str(o.get("sport")), family(o), str(o.get("execution_style") or "taker"))
        c = cells[key]
        c[0] += 1
        c[1] += float(o.get("fill_stake_dollars") or 0.0)
        pnl = o.get("pnl_dollars")
        if pnl is not None:
            c[2] += float(pnl)
            c[3] += 1
            c[4] += 1 if float(pnl) > 0 else 0
        else:
            c[5] += 1
    return sorted(((k, *v) for k, v in cells.items()), key=lambda r: -r[2])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True)
    args = ap.parse_args(argv)
    from live_cell_scorecard import fleet_orders

    orders = fleet_orders()
    if orders is None:
        return 2
    print("sport family style | fills staked$ | settled won pnl$ | open")
    for (sport, fam, style), n, staked, pnl, settled, won, open_ in summarise(orders, args.since):
        print(f"{sport} {fam} {style} | {n} {staked:.2f} | {settled} {won} {pnl:.2f} | {open_}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
