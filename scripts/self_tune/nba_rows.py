#!/usr/bin/env python3
"""NBA rows for the self-tune loop: the pregame market-anchor weights (tunables/basketball.json).

Tunables (read per game by syndicate/features/shared/basketball_props_smart_sim.py, refresh-worker; absent = today's
weights 0.7 total / 0.95 margin, from quarters_blend_weights.json when present):
  basketball.nba_total_anchor_w   SYNDICATE_NBA_SIM_TOTAL_ANCHOR_W    rows nba_total_anchor.jsonl
  basketball.nba_margin_anchor_w  SYNDICATE_NBA_SIM_MARGIN_ANCHOR_W   rows nba_margin_anchor.jsonl

EXPORT (read-only on the data root; writes the two rows files under it unless --out is given):
    py -3 scripts/self_tune/nba_rows.py export --root R --end 2026-12-14 [--start 2026-10-21] [--out DIR]
  One row per graded game: {game, date, y, raw, market}.
  * sim     nba_source/data/processed/smart_sim_<date>_<HOME>_<AWAY>.json, its `market_anchor` record: the model's
            PRE-anchor mean (model_total_raw / model_margin_raw) and the market line the anchor used (market_total;
            the home margin is -market_spread). The record is written by the pregame sim; a file whose line was taken
            at or after the tip (schedule_2026_27.json datetime_utc) is refused, never used.
  * final   nba_source/data/processed/recon_games_<date>.csv (ESPN finals, full game incl. overtime).
  Refusals are counted by reason, never silently skipped.
  y: the FINAL total (total rows) or the FINAL home margin (margin rows), in points.

PREDICT HOOKS: anchored mean m(w) = (1-w)*raw + w*market. This is exactly what the sim does with its means before it
draws (measured 2026-12-15 over 414 games: max error 6e-14 on totals, 0.03 pts on margins), so the hooks are exact,
not an approximation. The adapter's loss sum (pred - y)^2 is the squared POINT error of the served mean against the
final. A promotion is a betting kit line (Amyn's LOAD YES in a window), never applied by the loop. Betting change: no.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

TOTAL_ROWS_REL = Path("reports/self_tune/rows/nba_total_anchor.jsonl")
MARGIN_ROWS_REL = Path("reports/self_tune/rows/nba_margin_anchor.jsonl")
PROCESSED_REL = Path("nba_source/data/processed")
SCHEDULE_NAME = "schedule_2026_27.json"


def _anchored(raw: float, market: float, w: float) -> float:
    return (1.0 - w) * raw + w * market


def predict_anchor(rows: Sequence[Mapping[str, Any]], value: float) -> list[float]:
    """Either rows file: the anchored mean at weight `value` (scored against the final)."""
    return [_anchored(float(r["raw"]), float(r["market"]), float(value)) for r in rows]


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _utc(text: Any) -> datetime | None:
    s = str(text or "").strip()
    if not s:
        return None
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def load_tips(processed: Path) -> dict[tuple[str, str, str], datetime]:
    """(date_est, HOME, AWAY) -> tip time (UTC) from the season schedule."""
    out: dict[tuple[str, str, str], datetime] = {}
    try:
        rows = json.loads((processed / SCHEDULE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for r in rows if isinstance(rows, list) else []:
        t = _utc(r.get("datetime_utc"))
        d = str(r.get("date_est") or "")[:10]
        if t and d:
            out[(d, str(r.get("home_tricode") or "").upper(), str(r.get("away_tricode") or "").upper())] = t
    return out


def load_finals(processed: Path, start: str, end: str) -> dict[tuple[str, str, str], tuple[float, float]]:
    out: dict[tuple[str, str, str], tuple[float, float]] = {}
    for path in sorted(processed.glob("recon_games_*.csv")):
        d = path.stem[len("recon_games_"):]
        if not (start <= d <= end):
            continue
        with open(path, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                hp, ap = _f(r.get("home_pts")), _f(r.get("visitor_pts"))
                if hp is None or ap is None:
                    continue
                out[(str(r.get("date") or d)[:10], str(r.get("home_tri") or "").upper(),
                     str(r.get("away_tri") or "").upper())] = (hp, ap)
    return out


def export(root: Path, start: str, end: str, out: Path | None = None) -> dict[str, Any]:
    processed = root / PROCESSED_REL
    finals = load_finals(processed, start, end)
    tips = load_tips(processed)
    refusals: Counter[str] = Counter()
    total_rows: list[dict[str, Any]] = []
    margin_rows: list[dict[str, Any]] = []
    for key in sorted(finals):
        d, home, away = key
        path = processed / f"smart_sim_{d}_{home}_{away}.json"
        if not path.exists():
            refusals["no_sim"] += 1
            continue
        try:
            rec = json.loads(path.read_text(encoding="utf-8")).get("market_anchor") or {}
        except (OSError, ValueError, AttributeError):
            refusals["sim_unreadable"] += 1
            continue
        tip, as_of = tips.get(key), _utc(rec.get("market_line_as_of"))
        if tip is not None and as_of is not None and as_of >= tip:
            refusals["line_at_or_after_tip"] += 1
            continue
        hp, ap = finals[key]
        base = {"game": f"{d}|{away}@{home}", "date": d}
        rt, mt = _f(rec.get("model_total_raw")), _f(rec.get("market_total"))
        if rt is None or mt is None:
            refusals["total_missing"] += 1
        else:
            total_rows.append(dict(base, y=hp + ap, raw=rt, market=mt))
        rm, ms = _f(rec.get("model_margin_raw")), _f(rec.get("market_spread"))
        if rm is None or ms is None:
            refusals["margin_missing"] += 1
        else:
            margin_rows.append(dict(base, y=hp - ap, raw=rm, market=-ms))
    result: dict[str, Any] = {"refusals": dict(refusals), "finals": len(finals)}
    for name, rows, rel in (("total", total_rows, TOTAL_ROWS_REL), ("margin", margin_rows, MARGIN_ROWS_REL)):
        path = (out / rel.name) if out else (root / rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".jsonl.tmp")
        tmp.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
        tmp.replace(path)
        result[name] = {"path": str(path), "rows": len(rows)}
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export")
    ex.add_argument("--root", required=True, help="data root (SYNDICATE_DATA_ROOT)")
    ex.add_argument("--start", default="2026-10-21", help="regular season start")
    ex.add_argument("--end", required=True)
    ex.add_argument("--out", default=None, help="directory for the rows files (default: under the root)")
    args = ap.parse_args(argv)
    print(json.dumps(export(Path(args.root), args.start, args.end, Path(args.out) if args.out else None)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
