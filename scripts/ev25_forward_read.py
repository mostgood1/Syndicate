"""The §13 forward read: is the live EV 2-5 band over-stated? Frozen before its data (evaluation owner, 2026-12-04).

Implements `.syndicate/findings_2026-11-18_product_optimization_program.md` §13 exactly, so the look is a run of this
script and not a re-derivation on the day:

  population  `live_book_edge_readout.bets_from_orders` (decided, stake > 0, fill price in (0,1), exit fee included),
              `submitted_at` >= 2026-12-03T06:00:00Z, banded by the order's admitted `ev_pct`:
              <0, 0-2, 2-5, 5-10, 10-20, >=20.
  metric      g = pnl/stake - (ev_pct/100 - fees/stake); stake-weighted mean per band; 95% CI by event-clustered
              bootstrap, 2,000 resamples, seed fixed.
  gates       look 1 at n >= 400 in band 2-5, look 2 at n >= 800. BELOW THE GATE ONLY COUNTS ARE PRINTED: the
              metric is not computed, so nobody can peek.
  verdict     OVERSTATED: CI upper < 0 AND band 2-5 passes BH at q 0.10 across the 6 bands (p from the bootstrap,
              two-sided). HELD: CI contains 0 at look 2. Otherwise UNDECIDED.
  confound    `--split-at <UTC>` (a betting change's loaded_at that alters admission EV or ranking): reported in two
              segments, the primary is the segment after the split if it reaches the gate, else "confounded".

Also reported (not tested): the same metric by venue. Read alongside it, not here (§14): the fair tier (orders carry
no fair_method; `scripts/nba_price_shop_audit/fair_tier.py` joins it from the decision records) and NBA props by stat.

Read-only. Usage (fleet token resolved by `_base_url`, never printed):
  py -3 scripts/ev25_forward_read.py [--split-at 2026-12-08T08:00:00Z] [--orders-json FILE]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

WINDOW_START = "2026-12-03T06:00:00Z"
BANDS = (("<0", None, 0.0), ("0-2", 0.0, 2.0), ("2-5", 2.0, 5.0), ("5-10", 5.0, 10.0), ("10-20", 10.0, 20.0),
         (">=20", 20.0, None))
PRIMARY = "2-5"
LOOK_GATES = (400, 800)
RESAMPLES = 2000
SEED = 20261203
BH_Q = 0.10


def band_of(ev_pct: float | None) -> str | None:
    if ev_pct is None:
        return None
    for name, lo, hi in BANDS:
        if (lo is None or ev_pct >= lo) and (hi is None or ev_pct < hi):
            return name
    return None


def g_of(bet: Any) -> float:
    """Realised net return minus the admitted EV net of this bet's own fees."""
    return bet.pnl / bet.stake - (bet.ev_pct / 100.0 - bet.fees / bet.stake)


def weighted_g(bets: Sequence[Any]) -> float | None:
    stake = sum(b.stake for b in bets)
    return sum(g_of(b) * b.stake for b in bets) / stake if stake else None


def clustered_ci(bets: Sequence[Any], *, resamples: int = RESAMPLES, seed: int = SEED) -> dict[str, Any]:
    """Stake-weighted mean of g with an event-clustered bootstrap CI and a two-sided bootstrap p for 0."""
    by_event: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for b in bets:
        by_event[b.event][0] += g_of(b) * b.stake
        by_event[b.event][1] += b.stake
    cells = list(by_event.values())
    point = weighted_g(bets)
    if len(cells) < 5 or point is None:
        return {"mean": point, "lo": None, "hi": None, "p": None, "events": len(cells)}
    rnd = random.Random(seed)
    draws = []
    for _ in range(resamples):
        smp = [cells[rnd.randrange(len(cells))] for _ in cells]
        st = sum(c[1] for c in smp)
        draws.append(sum(c[0] for c in smp) / st if st else 0.0)
    draws.sort()
    below = sum(d < 0 for d in draws) / resamples
    p = min(1.0, 2 * min(below, 1 - below))
    return {"mean": point, "lo": draws[int(0.025 * resamples)], "hi": draws[int(0.975 * resamples) - 1], "p": p,
            "events": len(cells)}


def bh_pass(p_by_band: Mapping[str, float | None], target: str, q: float = BH_Q) -> bool:
    ps = sorted((p, k) for k, p in p_by_band.items() if p is not None)
    m = len(ps)
    cutoff = 0
    for i, (p, _) in enumerate(ps, 1):
        if p <= q * i / m:
            cutoff = i
    return any(k == target for _, k in ps[:cutoff])


def in_window(bets: Iterable[Any], start: str, end: str | None = None) -> list[Any]:
    from live_book_edge_readout import _utc  # same clock parser the gate uses

    s, e = _utc(start), _utc(end) if end else None
    out = []
    for b in bets:
        t = _utc(b.submitted_at)
        if t is None or b.ev_pct is None:
            continue
        if t >= s and (e is None or t < e):
            out.append(b)
    return out


def read_segment(bets: Sequence[Any], label: str) -> dict[str, Any]:
    by_band: dict[str, list[Any]] = defaultdict(list)
    for b in bets:
        k = band_of(b.ev_pct)
        if k:
            by_band[k].append(b)
    n = len(by_band.get(PRIMARY, []))
    look = 2 if n >= LOOK_GATES[1] else 1 if n >= LOOK_GATES[0] else 0
    out: dict[str, Any] = {"segment": label, "counts": {k: len(by_band.get(k, [])) for k, *_ in BANDS},
                           "primary_n": n, "look": look}
    if not look:
        out["verdict"] = f"NO LOOK: band {PRIMARY} has {n} of {LOOK_GATES[0]} bets; metric not computed"
        return out
    stats = {k: clustered_ci(v) for k, v in by_band.items()}
    pbh = bh_pass({k: s["p"] for k, s in stats.items()}, PRIMARY)
    s = stats[PRIMARY]
    if s["hi"] is not None and s["hi"] < 0 and pbh:
        verdict = "OVERSTATED"
    elif look == 2 and s["lo"] is not None and s["lo"] <= 0 <= s["hi"]:
        verdict = "HELD"
    else:
        verdict = "UNDECIDED"
    by_venue: dict[str, list[Any]] = defaultdict(list)
    for b in by_band.get(PRIMARY, []):
        by_venue[b.venue].append(b)
    out.update(bands=stats, primary_bh_pass=pbh, verdict=verdict,
               by_venue={k: clustered_ci(v) for k, v in by_venue.items()})
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split-at", help="UTC loaded_at of a betting change that alters admission EV or ranking")
    ap.add_argument("--orders-json", help="read orders from a file instead of the fleet")
    a = ap.parse_args(argv)
    from live_book_edge_readout import bets_from_orders, fetch_live_orders

    if a.orders_json:
        raw = json.loads(Path(a.orders_json).read_text(encoding="utf-8"))
        orders = raw.get("orders", raw) if isinstance(raw, dict) else raw
    else:
        orders, _ = fetch_live_orders()
    bets = bets_from_orders(orders)
    segments = ([("all", in_window(bets, WINDOW_START))] if not a.split_at else
                [("before-split", in_window(bets, WINDOW_START, a.split_at)), ("after-split", in_window(bets, a.split_at))])
    result = [read_segment(b, label) for label, b in segments]
    if a.split_at and not result[-1]["look"]:
        result.append({"segment": "primary", "verdict": "CONFOUNDED: the after-split segment has not reached the gate"})
    print(json.dumps(result, indent=1, default=lambda x: round(x, 5) if isinstance(x, float) else str(x)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
