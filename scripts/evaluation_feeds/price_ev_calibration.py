"""Price-shopping EV calibration per cell (lane `product-optimization-program`, evaluation owner, 2026-12-08).

The live money is sized on PRICE-SHOPPING EV (book price vs the consensus fair), not on the sim: of 2,702 settled orders
in the 12-08 Portfolio Watch reading, 1,599 carry `sim_share_of_stake` 0, 19 carry > 0, and 1,085 predate the
attribution. So the question that moves money is whether the CLAIMED EV at submit is realised, cell by cell.

For each cell (sport x market x venue) of settled orders with a claimed `ev_pct`: claimed EV (mean, per order),
realised fee-net return per dollar staked (`pnl_dollars / fill_stake_dollars`, per order), their gap, a 95% CI from a
game bootstrap (2000, seed 7), the worst leave-one-date-out gap (LODO), and a BH family test (q 0.10) on "realised
below claimed". `haircut` = realised / claimed when claimed > 0, clipped to [0, 1] -- the share of the claimed EV that
the cell kept; a SHADOW number for the decision engine, never applied here.

Two grains (decision engine 12-08, for the paper-first live gate's re-arm VETO: an overstated cell does not go live
even if its paper twin passes):
  cells         sport|market|venue
  family_cells        the gate's own key, `live_cell_gate.cell_of_order` = venue|sport|family|phase, LIVE money only
                      (venue kalshi/polymarket, exactly as the gate counts it)
  family_cells_paper  the same key over the gate's PAPER TWIN (paper:<venue>, paper:<venue>:ladder) -- never pooled
                      with live: `cell_of_order` strips the paper prefix, so mixing them would grade paper as live.
Only orders with a claimed `ev_pct` are gradable. The Portfolio Watch reading drops ev_pct on in-game orders; the
ledger keeps it.

Read-only. Input: the fleet execution ledger (`execution_ledger.full_history_orders`, the same read the gate makes),
or a Portfolio Watch `live_all.json` with --live-orders. Nightly output (supervisor job `price-ev-calibration`):
`<data root>/evaluation/price_ev_calibration/price_ev_calibration_latest.json` + a dated copy.
    python scripts/evaluation_feeds/price_ev_calibration.py [--live-orders <live_all.json>] [--out PATH] [--since D]
Betting change: no.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import random
import sys
import tempfile
from datetime import datetime, timezone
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
        if x.get("status") not in (None, "filled") or x.get("outcome") not in (None, "won", "lost", "push"):
            continue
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
                    "gate_cell": _gate_cell(x), "pop": _population(x),
                    "game": str(x.get("event_id") or x.get("opening_key")), "d": day,
                    "claimed": float(ev), "realised": 100.0 * float(pnl) / float(stake),
                    "sim_share": x.get("sim_share_of_stake")})
    return out


LIVE_VENUES = ("kalshi", "polymarket")  # live_cell_gate.LIVE_VENUES; asserted equal in the tests


def ledger_rows(since: str | None = None) -> list[dict]:
    """`execution_ledger.full_history_orders()` semantics (archive, last copy per identity, then the live document
    wins), STREAMED: each order becomes its slim grading row as it is read. The full read holds every order dict at
    once -- measured 12-08 on the fleet: 87,913 orders, 1.76 GB peak for the read alone."""
    from syndicate.features.shared import execution_ledger as el
    from syndicate.features.shared.refresh_state_store import read_json_file_result

    doc, ok = read_json_file_result(el._ledger_path())[:2]
    if ok is not True:
        raise RuntimeError("execution ledger unreadable (keyvalue); refusing to grade the archive alone")
    latest: dict[str, list[dict]] = {}
    directory = el._archive_dir()
    for path in sorted(directory.glob("orders_*.jsonl")) if directory.is_dir() else ():
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    order = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(order, dict):
                    continue
                identity = el._order_identity(order)
                latest.pop(identity, None)
                latest[identity] = rows_from_orders([order], since)
    for order in (doc or {}).get("orders") or []:
        if isinstance(order, dict):
            identity = el._order_identity(order)
            latest.pop(identity, None)
            latest[identity] = rows_from_orders([order], since)
    return [r for rs in latest.values() for r in rs]


def _population(order: dict) -> str:
    venue = str(order.get("venue") or order.get("book") or "")
    if venue in LIVE_VENUES:
        return "live"
    if venue.startswith("paper:") and venue.split(":")[1] in LIVE_VENUES and (
            venue.count(":") == 1 or venue.endswith(":ladder")):
        return "twin"
    return "other"


def _gate_cell(order: dict) -> str | None:
    try:
        from syndicate.features.shared.live_cell_gate import cell_of_order
        return cell_of_order(order)
    except Exception:  # noqa: BLE001 - the market grain still stands without it
        return None


def _gap_stats(rows: list[dict]) -> dict:
    # per-game sums: the bootstrap resamples GAMES, so (n, sum claimed, sum realised) per game is all it needs
    by: dict[str, list[float]] = {}
    days: dict[str, list[float]] = {}
    for r in rows:
        g = by.setdefault(r["game"], [0, 0.0, 0.0])
        g[0] += 1; g[1] += r["claimed"]; g[2] += r["realised"]
        d = days.setdefault(r["d"], [0, 0.0])
        d[0] += 1; d[1] += r["realised"] - r["claimed"]
    games = list(by.values())
    n_all = sum(g[0] for g in games)
    claimed = sum(g[1] for g in games) / n_all
    realised = sum(g[2] for g in games) / n_all
    gap = realised - claimed
    rng = random.Random(7)
    k = len(games)
    boots, rb = [], []
    for _ in range(2000):
        n = c = r = 0.0
        for g in (games[int(rng.random() * k)] for _ in range(k)):
            n += g[0]; c += g[1]; r += g[2]
        boots.append((r - c) / n)
        rb.append(r / n)
    boots.sort(); rb.sort()
    lo, hi = boots[50], boots[1949]
    # one-sided p for "realised below claimed": share of bootstrap gaps >= 0
    p = (sum(1 for b in boots if b >= 0) + 1) / (len(boots) + 1)
    tot_n, tot_gap = n_all, sum(d[1] for d in days.values())
    lodo = max(((tot_gap - d[1]) / (tot_n - d[0]) if tot_n > d[0] else gap) for d in days.values())         if len(days) > 1 else gap
    return {"orders": n_all, "games": k, "dates": len(days), "claimed_ev_pct": round(claimed, 3),
            "realised_pct": round(realised, 3), "realised_ci95": [round(rb[50], 3), round(rb[1949], 3)],
            "gap_pct": round(gap, 3), "gap_ci95": [round(lo, 3), round(hi, 3)], "gap_lodo_worst": round(lodo, 3),
            "p_below": round(p, 5),
            "haircut": (round(min(1.0, max(0.0, realised / claimed)), 3) if claimed > 0 else None)}


def calibrate(rows: list[dict], key: str = "cell") -> dict:
    cells = collections.defaultdict(list)
    for r in rows:
        if r.get(key) is not None:
            cells[r[key]].append(r)
    out = {}
    below = {}
    for cell, rs in cells.items():
        name = "|".join(cell) if isinstance(cell, tuple) else str(cell)
        if len(rs) < MIN_ORDERS or len({r["game"] for r in rs}) < MIN_GAMES:
            # numbers shown for reading, never tested: no BH, overstated is None (not False)
            below[name] = {**(_gap_stats(rs) if len(rs) >= 5 else {"orders": len(rs),
                                                                      "games": len({r["game"] for r in rs})}),
                           "overstated": None, "why": "below the size floor"}
            continue
        out[name] = _gap_stats(rs)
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
    out.update({k: v for k, v in below.items()})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live-orders", default=None, help="a live_all.json; default: the fleet execution ledger")
    ap.add_argument("--since", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    try:
        os.nice(19)
    except (AttributeError, OSError):
        pass
    if a.live_orders:
        rows = rows_from_orders(_orders(json.loads(Path(a.live_orders).read_text(encoding="utf-8"))), a.since)
        source = str(a.live_orders)
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        rows = ledger_rows(a.since)
        source = "execution ledger (archive + document, full_history_orders semantics, streamed)"
    cells = calibrate(rows)
    live = [r for r in rows if r["pop"] == "live"]
    twin = [r for r in rows if r["pop"] == "twin"]
    family_cells = calibrate(live, key="gate_cell")
    family_cells_paper = calibrate(twin, key="gate_cell")
    pooled = {"live": _gap_stats(live) if live else None, "paper_twin": _gap_stats(twin) if twin else None}
    now = datetime.now(timezone.utc)
    res = {"version": 2, "generated_at": now.isoformat(timespec="seconds"), "input": source, "since": a.since,
           "pooled": pooled, "cells": cells, "family_cells": family_cells,
           "family_cells_paper": family_cells_paper,
           "rule": {"min_orders": MIN_ORDERS, "min_games": MIN_GAMES, "bh_q": Q,
                    "overstated": "BH pass on realised<claimed AND gap CI upper < 0 AND worst LODO gap < 0"}}
    text = json.dumps(res, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    elif not a.live_orders:
        from syndicate.features.shared.refresh_state_store import data_root
        out_dir = Path(data_root()) / "evaluation" / "price_ev_calibration"
        out_dir.mkdir(parents=True, exist_ok=True)
        for name in ("price_ev_calibration_latest.json", f"price_ev_calibration_{now:%Y%m%d}.json"):
            fd, tmp = tempfile.mkstemp(dir=str(out_dir), prefix=name + ".", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.replace(tmp, out_dir / name)
        print(f"wrote {out_dir / 'price_ev_calibration_latest.json'}", flush=True)
    print(f"pooled: {pooled}")
    graded = {k: c for k, c in cells.items() if "gap_pct" in c}
    for k, c in sorted(family_cells.items(), key=lambda kv: kv[1].get("gap_pct", 0)):
        if "gap_pct" in c:
            print(f"FAMILY {k:34s} n={c['orders']:4d} g={c['games']:4d} gap={c['gap_pct']:+7.2f} {c['gap_ci95']} "
                  f"haircut={c['haircut']} {'OVERSTATED' if c['overstated'] else ''}")
    for k, c in sorted(graded.items(), key=lambda kv: kv[1]["gap_pct"]):
        print(f"{k:38s} n={c['orders']:4d} g={c['games']:4d} claimed={c['claimed_ev_pct']:+6.2f} "
              f"realised={c['realised_pct']:+7.2f} {c['realised_ci95']} gap={c['gap_pct']:+7.2f} {c['gap_ci95']} "
              f"lodo={c['gap_lodo_worst']:+7.2f} haircut={c['haircut']} {'OVERSTATED' if c['overstated'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
