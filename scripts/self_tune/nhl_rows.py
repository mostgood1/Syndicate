#!/usr/bin/env python3
"""NHL rows for the self-tune loop (scripts/self_tune, findings s31): the pregame moneyline market-anchor weight.

Tunable `nhl.market_anchor_weight` -> `SYNDICATE_NHL_MARKET_ANCHOR_WEIGHT` (read by hockeysim
`market_anchoring.resolve_anchor_weight`; production 0.35). It is an ENGINE parameter, not a per-cell shrink.

EXPORT (read-only on the freeze, writes ONE file under the data root):
    py -3 scripts/self_tune/nhl_rows.py export --data-root R --end D [--start 2026-12-08]
  -> <R>/reports/self_tune/rows/nhl_ml_anchor.jsonl, one row per graded game:
     {game, date, y (home won), raw (p_home_ml_raw, a = 0), served (p_home_ml), a0 (anchor_weight)}
  Rows come from `predictions_<date>.history.csv` (the last write before puck drop; SYNDICATE_NHL_PREDICTIONS_HISTORY)
  or else the period freeze, never from `predictions_<date>.csv`, which is rewritten after the games. Same refusals as scripts/nhl_anchor_weight_grade.py.

PREDICT HOOK `scripts.self_tune.nhl_rows:predict_anchor`: p(a) = raw + (a / a0) (served - raw). Exact at a = 0 and
a = a0 only; the anchor acts on goal rates, so other grid points are a linear APPROXIMATION. A promotion is a
betting kit line (Amyn's LOAD YES in a window), never applied by the loop. Betting change: no (this file loads
nothing).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date as Date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scripts.nhl_anchor_weight_grade import EspnFullFinals, commence_times, observation, p_at, pregame_rows  # noqa: E402
from scripts.nhl_period_grade import _norm, _read_jsonl  # noqa: E402

ROWS_REL = Path("reports/self_tune/rows/nhl_ml_anchor.jsonl")


def predict_anchor(rows: Sequence[Mapping[str, Any]], value: float) -> list[float]:
    return [p_at(r, float(value)) for r in rows]


def export(root: Path, start: str, end: str, finals: Any, out: Path | None = None) -> dict[str, Any]:
    refusals: dict[str, int] = {}
    rows: list[dict[str, Any]] = []
    day, last = Date.fromisoformat(start), Date.fromisoformat(end)
    while day <= last:
        d = day.isoformat()
        starts = commence_times(_read_jsonl(root / "nhl_source" / "tracking" / "book_quotes" / f"{d}.jsonl") or [])
        for row in pregame_rows(root / "nhl_source" / "data" / "processed", d, starts):
            commence = starts.get((_norm(row.get("home")), _norm(row.get("away"))))
            final = finals.final(row.get("home"), row.get("away"), commence) if commence else None
            o = observation(row, commence, final, refusals)
            if o:
                game = f"{d}|{_norm(row.get('away'))}@{_norm(row.get('home'))}"
                rows.append({"game": game, "date": d, "y": o["y"], "raw": o["raw"], "served": o["served"],
                             "a0": o["a0"]})
        day += timedelta(days=1)
    path = out or (root / ROWS_REL)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)
    return {"path": str(path), "rows": len(rows), "refusals": refusals}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export")
    ex.add_argument("--data-root", required=True)
    ex.add_argument("--start", default="2026-12-08", help="the freeze starts 12-08")
    ex.add_argument("--end", required=True)
    ex.add_argument("--out", default=None)
    ex.add_argument("--cache-dir", default=None)
    args = ap.parse_args(argv)
    res = export(Path(args.data_root), args.start, args.end, EspnFullFinals(args.cache_dir),
                 Path(args.out) if args.out else None)
    print(json.dumps(res), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
