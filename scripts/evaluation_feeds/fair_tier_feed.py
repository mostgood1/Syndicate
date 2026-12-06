"""Daily feed for the evaluation Owner Watch panel: live pregame game-line ROI split by the FAIR TIER the board used.

Evaluation owner, 2026-12-04 (findings §14). Orders carry no `fair_method`; the board's decision record does, and since
2026-11-10 each build's pregame records are kept per `line_key` (`decision_record.read_pregame_lines`). This joins the
two for every sport and writes one small JSON the panel reads:

    <data root>/reports/evaluation/fair_tier_live.json

Read-only on everything else. Runs on the fleet (needs the keyvalue ledger), at nice 19:
    bash scripts/evaluation_feeds/run.sh fair_tier_feed.py [--days 30]
Scheduled daily by the supervisor (`local_production.SCHEDULED_JOBS` evaluation-fair-tier, 13:50Z). Betting change: no.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import random
import sys
from pathlib import Path

KEEP_STARTED = "2026-11-10"
OUT_REL = "reports/evaluation/fair_tier_live.json"


def _f(o, k):
    try:
        return float(o.get(k) or 0)
    except (TypeError, ValueError):
        return 0.0


def _ts(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def _boot(orders, n=1000, seed=7):
    by = collections.defaultdict(lambda: [0.0, 0.0])
    for o in orders:
        by[o.get("event_id")][0] += _f(o, "pnl_dollars")
        by[o.get("event_id")][1] += _f(o, "fill_stake_dollars")
    cells = list(by.values())
    if len(cells) < 5:
        return None, None
    rnd, out = random.Random(seed), []
    for _ in range(n):
        smp = [cells[rnd.randrange(len(cells))] for _ in cells]
        st = sum(c[1] for c in smp)
        out.append(sum(c[0] for c in smp) / st if st else 0.0)
    out.sort()
    return round(out[int(0.025 * n)], 4), round(out[int(0.975 * n) - 1], 4)


def summarise(orders):
    st = sum(_f(o, "fill_stake_dollars") for o in orders)
    pn = sum(_f(o, "pnl_dollars") for o in orders)
    fees = sum(_f(o, "fees_dollars") for o in orders)
    ev = sum(_f(o, "ev_pct") * _f(o, "fill_stake_dollars") for o in orders) / st if st else None
    lo, hi = _boot(orders)
    return {"bets": len(orders), "events": len({o.get("event_id") for o in orders}), "stake": round(st, 2),
            "roi": round(pn / st, 4) if st else None, "lo": lo, "hi": hi,
            "claimed_ev_pct": round(ev, 2) if ev is not None else None,
            "fees_share": round(fees / st, 4) if st else None}


def is_pregame_game_line(o):
    m = str(o.get("market") or "").split("_")[0]
    s, c = _ts(o.get("submitted_at")), _ts(o.get("commence_time"))
    return m in ("h2h", "spreads", "totals") and s is not None and c is not None and s < c


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    a = ap.parse_args(argv)
    try:
        os.nice(19)  # the supervisor job runs at the fleet's priority; this is reporting
    except (AttributeError, OSError):
        pass
    from syndicate.features.shared import decision_record as dr
    from syndicate.features.shared import execution_ledger as el

    if not list(el._load().get("orders") or []):
        print("REFUSE: live document empty (keyvalue read failed?)", flush=True)
        return 4
    today = dt.datetime.now(dt.timezone.utc).date()
    start = max(KEEP_STARTED, (today - dt.timedelta(days=a.days)).isoformat())
    rows = [o for o in el.full_history_orders()
            if o.get("mode") == "live" and o.get("status") == "filled" and o.get("outcome") in ("won", "lost", "push")
            and str(o.get("selected_date") or "") >= start and is_pregame_game_line(o)]
    by_date = collections.defaultdict(list)
    for o in rows:
        by_date[str(o.get("selected_date"))].append(o)
    tiers = collections.defaultdict(list)
    unjoined = 0
    for day, os_ in by_date.items():
        idx = {}
        for r in dr.read_pregame_lines(day):
            rec = r.get("last") or r.get("first") or {}
            idx[r["k"]] = (rec.get("market") or {}).get("fair_method") or "none"
        for o in os_:
            t = idx.get(dr.line_key(o))
            if t is None:
                unjoined += 1
                continue
            tiers[(str(o.get("sport") or "").lower(), t)].append(o)
            tiers[("all", t)].append(o)
    out = {"generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "window_start": start,
           "orders": len(rows), "unjoined": unjoined,
           "rows": [{"sport": sp, "tier": t, **summarise(os_)} for (sp, t), os_ in sorted(tiers.items())]}
    dest = Path(os.environ.get("SYNDICATE_DATA_ROOT") or "data") / OUT_REL
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1), encoding="utf-8")
    tmp.replace(dest)
    print(f"FAIR_TIER_FEED wrote {dest} orders={len(rows)} joined={len(rows) - unjoined} rows={len(out['rows'])}",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
