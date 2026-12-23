#!/usr/bin/env python3
"""NBA/WNBA player-prop orders written AFTER tip-off (read-only; stdlib only; changes nothing).

Lane portfolio-monitor, 2026-12-23 (coordinator: the NBA props owner found props_edges / recommendations files can carry quotes taken
after tip-off, compared with pregame projections). For every `player_*` NBA/WNBA order since --since-date, compare `submitted_at` with
`commence_time`: late = submitted_at >= commence_time. Splits LIVE from PAPER, and late rows by in-play lens (`sim_view` starting
`live_`) vs pregame view (everything else, the suspect set), with count, stake, P&L and minutes after tip.

Sources (give either or both):
  --archive-dir <data-root>/reports/intelligence/execution_ledger_archive   (orders_YYYY-MM.jsonl; PAPER, and live once archived)
  --ledger-json <file>   a dump of the execution ledger document ({"orders": [...]} or a bare list) -- LIVE rows are never trimmed
                         from the document, so the live half needs this.
    python scripts/nba_wnba_prop_after_tip_audit.py --archive-dir ... --ledger-json ... --since-date 2026-12-22 --since-submitted 2026-12-22T08:38:00Z
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
from datetime import datetime
from typing import Any, Iterable


def _t(text: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00").replace("+00:00", ""))
    except ValueError:
        return None


def load(archive_dir: str | None, ledger_json: str | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(glob.glob(os.path.join(archive_dir, "*"))) if archive_dir else []:
        with open(path, encoding="utf-8") as fh:
            rows += [json.loads(line) for line in fh if line.strip().startswith("{")]
    if ledger_json:
        with open(ledger_json, encoding="utf-8") as fh:
            doc = json.load(fh)
        rows += doc if isinstance(doc, list) else (doc.get("orders") or [])
    # The same paper position can be written again on later passes (a re-write, not a new order; the dedup gap PR 325 closes
    # when the archive is read), so keep the EARLIEST write per (key, venue, mode): that is when the order first existed.
    first: dict[Any, dict[str, Any]] = {}
    for r in rows:
        key = (r.get("idempotency_key") or id(r), r.get("venue"), r.get("mode"))
        cur = first.get(key)
        if cur is None or str(r.get("submitted_at") or "~") < str(cur.get("submitted_at") or "~"):
            first[key] = r
    out = list(first.values())
    return out


def audit(rows: Iterable[dict[str, Any]], since_date: str, since_submitted: str | None = None) -> dict[str, Any]:
    floor = _t(since_submitted) if since_submitted else None
    out: dict[str, Any] = collections.defaultdict(lambda: {"n": 0, "stake": 0.0, "pnl": 0.0, "minutes": []})
    for r in rows:
        if str(r.get("sport") or "").lower() not in {"nba", "wnba"} or not str(r.get("market") or "").startswith("player_"):
            continue
        if (r.get("selected_date") or "") < since_date:
            continue
        sub, tip = _t(r.get("submitted_at")), _t(r.get("commence_time"))
        if sub is None or tip is None or (floor and sub < floor):
            continue
        mode = "live" if r.get("mode") == "live" else "paper"
        if sub < tip:
            group = f"{mode}/pregame_order"
        else:
            view = str(r.get("sim_view") or "none")
            group = f"{mode}/after_tip/" + ("in_play_lens" if view.startswith("live_") else "pregame_view")
        g = out[group]
        g["n"] += 1
        g["stake"] += float(r.get("fill_stake_dollars") or r.get("requested_stake_dollars") or 0)
        g["pnl"] += float(r.get("pnl_dollars") or 0)
        if sub >= tip:
            g["minutes"].append((sub - tip).total_seconds() / 60)
    return {k: {"n": v["n"], "stake": round(v["stake"], 2), "pnl": round(v["pnl"], 2),
                "median_min_after_tip": round(sorted(v["minutes"])[len(v["minutes"]) // 2]) if v["minutes"] else None}
            for k, v in sorted(out.items())}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--archive-dir")
    ap.add_argument("--ledger-json")
    ap.add_argument("--since-date", default="2026-10-20")
    ap.add_argument("--since-submitted", help="only orders submitted at or after this UTC time")
    a = ap.parse_args(argv)
    if not (a.archive_dir or a.ledger_json):
        ap.error("give --archive-dir and/or --ledger-json")
    result = audit(load(a.archive_dir, a.ledger_json), a.since_date, a.since_submitted)
    for k, v in result.items():
        print(f"{k:38} n={v['n']:<6} stake=${v['stake']:<10} pnl=${v['pnl']:<9} median_min_after_tip={v['median_min_after_tip']}")
    if not result:
        print("no NBA/WNBA player-prop orders in range")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
