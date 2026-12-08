"""Nightly cell tournament (lane syndicate-decision-engine). READ-ONLY: it places, sizes and changes nothing.

Registered before its data: `.syndicate/findings_2026-12-06_m3x_and_cell_tournament_preregistration.md` section B
(main `5ed189e74`; user "yes to both" 2026-12-06 21:50:59Z). Many candidate rules x many cells are scored at once:

- DISCOVERY: every (rule, cell) with >= 30 events on slates up to `run_date - 8 days` gets a one-sided p for "beats"
  (mean > 0) and, separately, "loses" (mean < 0); Benjamini-Hochberg at q = 0.10 across all pairs of that night, each
  direction on its own.
- CONFIRMATION: a survivor is frozen with the date it survived (the state file); only slates AFTER that date count
  toward it. CONFIRMED at >= 100 bets / >= 30 games and z >= 2.326 (beats) or z <= -2.326 (loses); else at
  >= 300 / >= 90 with |z| >= 1.96; DROPPED after 28 days with neither.

Metric: pregame, fee-net CLV against the sharp close per bet (percent, as each source records it); the mean is per bet
and its standard error is clustered by event. Sources in this version (v1):

- the decision-policy paper book (`decision_policy_paper/bets.jsonl` + `grades.json`): candidates C0
  `suggested_2pct`, P1 `ev_lb`, P2 `net_floor_719`, and C0 restricted to venue-net-EV >= 0 and >= 2 (`clv_sharp_pct`);
- settled live orders (a Portfolio Watch `live_all.json`): candidate LIVE `as_placed`, fee-net same-book CLV via
  `scripts/live_book_edge_readout.py`, the instrument the scale-up gate uses.

Registered candidates not scorable in v1 are listed by name with the reason (`unscored`), never silently dropped.

Usage (Windows, Idle priority):
    py -3 scripts/cell_tournament.py --paper-dir <dir> --live-orders <live_all.json> --out-dir <dir> [--run-date D]
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
for p in (str(REPO), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

VERSION = "cell_tournament_v1"
PREREGISTRATION = "5ed189e74"
Q = 0.10
DISCOVERY_LAG_DAYS = 8
MIN_DISCOVERY_EVENTS = 30
CONFIRM_STAGES = ((100, 30, 2.326), (300, 90, 1.96))
CONFIRM_MAX_DAYS = 28
EV_BANDS = ((2.0, 3.0, "ev2-3"), (3.0, 5.0, "ev3-5"), (5.0, 8.0, "ev5-8"), (8.0, None, "ev8+"))
DIMS = ("sport", "market", "phase", "venue", "ev_band")
UNSCORED = {
    "pr174_cell_clv": "its verdicts are themselves a whole-cell CLV read: scored as the live as_placed cells here",
    "consensus_lead_guard_162": "live; needs the +300 s mark-out join on the population ledger (v2)",
    "m3x_a1": "live; M3X writes its own counts and looks (registered, not re-scored here)",
    "population_hypothetical": "opportunity-population rows at the venue ask: join not built (v2)",
}


# --------------------------------------------------------------------------- rows


def _f(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def ev_band(ev: float | None) -> str:
    if ev is None:
        return "ev?"
    for lo, hi, name in EV_BANDS:
        if ev >= lo and (hi is None or ev < hi):
            return name
    return "ev<2"


def paper_rows(paper_dir: Path) -> list[dict[str, Any]]:
    grades = json.loads((paper_dir / "grades.json").read_text(encoding="utf-8"))
    out: list[dict[str, Any]] = []
    with (paper_dir / "bets.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            try:
                bet = json.loads(line)
            except ValueError:
                continue
            g = grades.get(str(bet.get("bet_id")))
            clv = _f((g or {}).get("clv_sharp_pct"))
            if clv is None:
                continue
            base = {
                "date": str(bet.get("selected_date") or ""),
                "event": str(bet.get("event_id") or ""),
                "sport": str(bet.get("sport") or "?"),
                "market": str(bet.get("market") or "?").lower(),
                "phase": "live" if (_f(bet.get("seconds_to_start")) or 0.0) < 0 else "pregame",
                "venue": str(bet.get("venue") or "?"),
                "ev_band": ev_band(_f(bet.get("board_ev_pct"))),
                "value": clv,
            }
            strategy = str(bet.get("strategy") or "")
            rule = {"suggested_2pct": "C0_suggested_at_venue", "ev_lb": "P1_ev_lb",
                    "net_floor_719": "P2_net_floor_719"}.get(strategy)
            if rule is None:
                continue
            out.append({**base, "rule": rule})
            if rule == "C0_suggested_at_venue":
                net = _f(bet.get("ev_net_pct"))
                if net is not None and net >= 0.0:
                    out.append({**base, "rule": "C0_venue_net_ev_ge0"})
                if net is not None and net >= 2.0:
                    out.append({**base, "rule": "C0_venue_net_ev_ge2"})
    return out


def live_rows(live_orders: Path) -> list[dict[str, Any]]:
    import live_book_edge_readout as rb

    data = json.loads(live_orders.read_text(encoding="utf-8"))
    out: list[dict[str, Any]] = []
    for order in data.get("orders") or []:
        bets = rb.bets_from_orders([order])
        if not bets:
            continue
        b = bets[0]
        if b.clv_net is None or b.scope != rb.SCOPE_SAME_BOOK:
            continue
        sub, com = _ts(order.get("submitted_at")), _ts(order.get("commence_time"))
        out.append({
            "rule": "LIVE_as_placed", "date": b.date, "event": b.event, "sport": b.sport or "?",
            "market": (b.market or "?").lower(), "phase": "live" if (sub and com and sub >= com) else "pregame",
            "venue": b.venue or "?", "ev_band": ev_band(b.ev_pct), "value": float(b.clv_net),
        })
    return out


def _ts(value: Any) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- stats


def cells_of(row: Mapping[str, Any]) -> list[str]:
    """The full cell and every parent made by dropping dimensions (sport is always kept)."""
    keys = []
    rest = DIMS[1:]
    for mask in range(1 << len(rest)):
        parts = [f"sport={row['sport']}"]
        for i, d in enumerate(rest):
            if mask & (1 << i):
                parts.append(f"{d}={row[d]}")
        keys.append("|".join(parts))
    return keys


def clustered(values_by_event: Mapping[str, Sequence[float]]) -> dict[str, Any]:
    flat = [v for vs in values_by_event.values() for v in vs]
    n, g = len(flat), len(values_by_event)
    if n == 0:
        return {"n": 0, "events": 0, "mean": None, "se": None, "z": None}
    mean = sum(flat) / n
    se = None
    if g > 1:
        resid = [sum(v - mean for v in vs) for vs in values_by_event.values()]
        se = math.sqrt(sum(r * r for r in resid)) / n * math.sqrt(g / (g - 1))
    z = mean / se if se else None
    return {"n": n, "events": g, "mean": round(mean, 4), "se": round(se, 4) if se else None,
            "z": round(z, 3) if z is not None else None}


def one_sided_p(z: float | None, direction: str) -> float | None:
    if z is None:
        return None
    x = z if direction == "beats" else -z
    return 0.5 * math.erfc(x / math.sqrt(2.0))


def bh(pvals: Sequence[tuple[Any, float]], q: float) -> set[Any]:
    """Benjamini-Hochberg: the keys rejected at level q."""
    ranked = sorted(pvals, key=lambda kv: kv[1])
    m = len(ranked)
    cut = 0
    for i, (_k, p) in enumerate(ranked, start=1):
        if p <= q * i / m:
            cut = i
    return {k for k, _p in ranked[:cut]}


def group(rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], dict[str, list[float]]]:
    out: dict[tuple[str, str], dict[str, list[float]]] = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        for cell in cells_of(r):
            out[(r["rule"], cell)][r["event"]].append(float(r["value"]))
    return out


# --------------------------------------------------------------------------- the night


def run(rows: list[dict[str, Any]], state: dict[str, Any], run_date: dt.date) -> dict[str, Any]:
    disc_end = (run_date - dt.timedelta(days=DISCOVERY_LAG_DAYS)).isoformat()
    discovery = group(r for r in rows if r["date"] and r["date"] <= disc_end)
    scored = {k: clustered(v) for k, v in discovery.items()}
    eligible = {k: s for k, s in scored.items() if s["events"] >= MIN_DISCOVERY_EVENTS and s["z"] is not None}
    survivors: dict[str, list[dict[str, Any]]] = {}
    for direction in ("beats", "loses"):
        pv = [(k, one_sided_p(s["z"], direction)) for k, s in eligible.items()]
        rejected = bh([(k, p) for k, p in pv if p is not None], Q)
        # A parent with exactly the same bets as a finer cell is the same test: keep the shortest name only.
        seen: dict[tuple, tuple[str, str]] = {}
        for k in sorted(rejected, key=lambda k: (k[1].count("|"), k[1])):
            sig = (k[0], eligible[k]["n"], eligible[k]["events"], eligible[k]["mean"])
            seen.setdefault(sig, k)
        kept = sorted(seen.values(), key=lambda k: (k[0] != "LIVE_as_placed",
                                                     eligible[k]["z"] * (1 if direction == "loses" else -1)))
        survivors[direction] = [{"rule": k[0], "cell": k[1], **eligible[k], "p": round(dict(pv)[k], 6)} for k in kept]

    # Confirmation state: freeze new survivors; score each tracked pair on slates after its freeze date only.
    tracked: dict[str, dict[str, Any]] = dict(state.get("tracked") or {})
    today = run_date.isoformat()
    for direction, items in survivors.items():
        for it in items:
            key = f"{direction}::{it['rule']}::{it['cell']}"
            tracked.setdefault(key, {"direction": direction, "rule": it["rule"], "cell": it["cell"],
                                     "survived_on": today, "status": "confirming"})
    by_rule_cell = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        for cell in cells_of(r):
            by_rule_cell[(r["rule"], cell)][r["date"]].append(r)
    for key, t in tracked.items():
        if t.get("status") != "confirming":
            continue
        fwd: dict[str, list[float]] = collections.defaultdict(list)
        for d, rs in by_rule_cell.get((t["rule"], t["cell"]), {}).items():
            if d > t["survived_on"]:
                for r in rs:
                    fwd[r["event"]].append(float(r["value"]))
        s = clustered(fwd)
        t["forward"] = s
        sign = 1 if t["direction"] == "beats" else -1
        for bets, games, zcut in CONFIRM_STAGES:
            if s["n"] >= bets and s["events"] >= games and s["z"] is not None and sign * s["z"] >= zcut:
                t["status"], t["confirmed_on"] = "CONFIRMED", today
                break
        else:
            age = (run_date - dt.date.fromisoformat(t["survived_on"])).days
            if age > CONFIRM_MAX_DAYS:
                t["status"], t["dropped_on"] = "DROPPED", today
    return {
        "v": VERSION, "preregistration": PREREGISTRATION, "run_date": today, "discovery_through": disc_end,
        "q": Q, "pairs_scored": len(scored), "pairs_eligible": len(eligible),
        "rules": dict(collections.Counter(r["rule"] for r in rows)),
        "survivors": survivors, "tracked": tracked,
        "confirmed": [t for t in tracked.values() if t.get("status") == "CONFIRMED"],
        "unscored": UNSCORED,
    }


def render(res: Mapping[str, Any]) -> str:
    lines = [f"CELL TOURNAMENT {res['run_date']} ({res['v']}, prereg {res['preregistration']}) discovery through "
             f"{res['discovery_through']}, BH q={res['q']}: {res['pairs_eligible']} of {res['pairs_scored']} pairs "
             f"eligible (>= {MIN_DISCOVERY_EVENTS} events)",
             "rows per rule: " + ", ".join(f"{k} {v}" for k, v in sorted(res["rules"].items()))]
    for direction in ("beats", "loses"):
        items = res["survivors"][direction]
        lines.append(f"\nDISCOVERY {direction.upper()}: {len(items)} survivors")
        for it in items[:40]:
            lines.append(f"  {it['rule']:24s} {it['cell']:60s} n={it['n']:5d} ev={it['events']:4d} "
                         f"mean={it['mean']:+.2f} z={it['z']:+.2f} p={it['p']:.2g}")
    conf = [t for t in res["tracked"].values() if t.get("status") == "confirming"]
    lines.append(f"\nCONFIRMING: {len(conf)}   CONFIRMED: {len(res['confirmed'])}")
    for t in res["confirmed"]:
        f = t.get("forward") or {}
        lines.append(f"  CONFIRMED {t['direction']} {t['rule']} {t['cell']} fwd n={f.get('n')} z={f.get('z')}")
    lines.append("\nUNSCORED (registered, not in v1): " + "; ".join(f"{k}: {v}" for k, v in res["unscored"].items()))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper-dir", required=True)
    ap.add_argument("--live-orders", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--run-date", default=None)
    args = ap.parse_args(argv)
    run_date = dt.date.fromisoformat(args.run_date) if args.run_date else dt.date.today()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    state_path = out / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    rows = paper_rows(Path(args.paper_dir)) + live_rows(Path(args.live_orders))
    res = run(rows, state, run_date)
    res["inputs_sha256"] = {
        name: hashlib.sha256(Path(p).read_bytes()).hexdigest()
        for name, p in (("bets.jsonl", Path(args.paper_dir) / "bets.jsonl"),
                        ("grades.json", Path(args.paper_dir) / "grades.json"), ("live_orders", args.live_orders))
    }
    (out / f"scoreboard_{res['run_date']}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    text = render(res)
    (out / f"scoreboard_{res['run_date']}.txt").write_text(text, encoding="utf-8")
    state_path.write_text(json.dumps({"tracked": res["tracked"], "last_run": res["run_date"]}, indent=1),
                          encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
