"""Read-only: real-money (live) orders since a date, by sport x family x execution style.

Prints counts, stakes and results ONLY: no keys, account details, balances, tickers or order ids.

WHAT IT TOUCHES. One Redis GET of the live ledger document (`execution_ledger.json`, the same read
`scripts/live_cell_scorecard.py dump` makes) plus reads of the archive files under
`<reports root>/intelligence/execution_ledger_archive/`. It writes no file and no Redis key, and makes no venue or
network call other than the loopback Redis read. It refuses (exit 2) when the live document is absent or did not
read, because an archive-only count would silently show no live orders (the archive holds none).

RUN (needs the repo on PYTHONPATH and the state env; the fleet's own Python):
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<repo> SYNDICATE_REFRESH_STATE_BACKEND=keyvalue \
      SYNDICATE_REFRESH_STATE_URL=redis://127.0.0.1:6379/0 SYNDICATE_DATA_ROOT=<data> SYNDICATE_REPORTS_ROOT=<data>/reports \
      nice -n 19 <venv>/bin/python live_orders_since.py --since 2026-12-08
"""
from __future__ import annotations

import argparse
from collections import defaultdict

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
    """(sport, family, style, fills, staked, settled, wins, pnl, open) rows, biggest stake first."""
    cells: dict[tuple, list[float]] = defaultdict(lambda: [0, 0.0, 0, 0, 0.0, 0])
    for o in orders:
        if not isinstance(o, dict) or str(o.get("venue") or "") not in LIVE_VENUES:
            continue
        if str(o.get("submitted_at") or "") < since or str(o.get("status") or "") != "filled":
            continue
        c = cells[(str(o.get("sport")), family(o), str(o.get("execution_style") or "taker"))]
        c[0] += 1
        c[1] += float(o.get("fill_stake_dollars") or 0.0)
        pnl = o.get("pnl_dollars")
        if pnl is None:
            c[5] += 1
        else:
            c[2] += 1
            c[3] += 1 if float(pnl) > 0 else 0
            c[4] += float(pnl)
    return sorted(((*k, *v) for k, v in cells.items()), key=lambda r: -r[4])


def load_orders():
    """Live document + archive, or None when the document is absent or unreadable."""
    from syndicate.features.shared import execution_ledger
    from syndicate.features.shared.refresh_state_store import read_json_file_result

    payload, ok = read_json_file_result(execution_ledger._ledger_path())
    n_doc = len((payload or {}).get("orders") or []) if isinstance(payload, dict) else 0
    print(f"live_document_read_ok={ok} document_orders={n_doc}", flush=True)
    if ok is not True or not n_doc:
        print("REFUSED: the live ledger document did not read (or is empty); a count now would be the archive alone "
              "and show no live orders. Check SYNDICATE_REFRESH_STATE_URL / namespace.", flush=True)
        return None
    return execution_ledger.full_history_orders()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True, help="UTC date, e.g. 2026-12-08")
    args = ap.parse_args(argv)
    orders = load_orders()
    if orders is None:
        return 2
    print(f"since {args.since}; live venues {','.join(LIVE_VENUES)}; style taker = no execution_style on the row")
    print("sport family style | fills staked$ | settled wins pnl$ | open")
    rows = summarise(orders, args.since)
    for sport, fam, style, n, staked, settled, wins, pnl, open_ in rows:
        print(f"{sport} {fam} {style} | {n} {staked:.2f} | {settled} {wins} {pnl:.2f} | {open_}")
    print(f"TOTAL fills {sum(r[3] for r in rows)} staked {sum(r[4] for r in rows):.2f} pnl {sum(r[7] for r in rows):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
