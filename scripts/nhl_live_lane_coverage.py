"""How much live NHL game-time carried a live model, and why the rest did not (lane nhl-live-lane-flicker).

Reads `<data root>/live_evidence/nhl/<date>.jsonl`, the live evidence log (`live_evidence_log.py`), which keeps one
row per game lane per NHL live-lens tick. Read-only, stdlib only, so it runs on the fleet as
`nice -n 19 python3 scripts/nhl_live_lane_coverage.py --from 2026-12-08 --to 2026-12-09`.

RECONSTRUCTION. The log writes a `live_resim` lane on every tick, but a refusal only when its signature changes.
So a game's lane at snapshot tick `t` is its last row at or before `t`. A tick counts `duration = next tick - t`,
capped at 300 s, so a gap in the log is never counted as game time. A game is LIVE from its first lane that is
neither `game_not_started` nor `game_final` until its first `game_final`. `gap_after_resim` counts ticks where a
game's last row is `live_resim` but the tick wrote none for it: that should never happen (a `live_resim` lane writes
a row every tick), and a non-zero count means the reconstruction cannot be trusted for that date.

The categories are the lane's `source` (`live_resim`) or its refusal (`in_intermission`, `budget_exhausted`, ...).
`intermission_resumed` is the `live_resim` time whose lane carries `liveIntermission`, i.e. the minutes that
`SYNDICATE_NHL_LIVE_INTERMISSION_RESUME` added.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys
from datetime import date as Date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping

MAX_TICK_SECONDS = 300.0
NOT_LIVE = ("game_not_started", "game_final")


def _ts(value: str) -> float:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()


def _category(row: Mapping[str, Any]) -> str:
    if row.get("source") == "live_resim":
        return "live_resim"
    return str(row.get("refusal") or row.get("source") or "unknown")


def coverage(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Seconds of live game-time per lane category, over one date's evidence rows."""
    rows = [r for r in rows if r.get("t")]
    ticks = sorted({r["t"] for r in rows}, key=_ts)
    duration = {}
    for i, t in enumerate(ticks):
        duration[t] = min(MAX_TICK_SECONDS, _ts(ticks[i + 1]) - _ts(t)) if i + 1 < len(ticks) else 0.0
    by_game: dict[tuple[str, str], dict[str, Mapping[str, Any]]] = collections.defaultdict(dict)
    for r in rows:
        by_game[(str(r.get("away") or ""), str(r.get("home") or ""))][r["t"]] = r
    seconds: collections.Counter = collections.Counter()
    games_live = 0
    gap_after_resim = 0
    for rmap in by_game.values():
        last = None
        was_live = False
        for t in ticks:
            row = rmap.get(t)
            if row is None and last is not None and last.get("source") == "live_resim":
                gap_after_resim += 1
                continue
            if row is not None:
                last = row
            if last is None:
                continue
            cat = _category(last)
            if cat in NOT_LIVE:
                continue
            was_live = True
            seconds[cat] += duration[t]
            extra = last.get("extra") if isinstance(last.get("extra"), Mapping) else {}
            if cat == "live_resim" and extra.get("liveIntermission"):
                seconds["intermission_resumed"] += duration[t]
        games_live += int(was_live)
    live_total = sum(v for k, v in seconds.items() if k != "intermission_resumed")
    with_model = seconds.get("live_resim", 0.0)
    return {
        "snapshot_ticks": len(ticks),
        "games_live": games_live,
        "gap_after_resim": gap_after_resim,
        "live_minutes": round(live_total / 60.0, 1),
        "minutes": {k: round(v / 60.0, 1) for k, v in seconds.most_common()},
        "share": {k: round(v / live_total, 4) for k, v in seconds.most_common()} if live_total else {},
        "with_model_share": round(with_model / live_total, 4) if live_total else None,
    }


def _dates(args: argparse.Namespace) -> list[str]:
    if args.date:
        return list(args.date)
    start, end = Date.fromisoformat(args.from_date), Date.fromisoformat(args.to_date or args.from_date)
    out = []
    while start <= end:
        out.append(start.isoformat())
        start += timedelta(days=1)
    return out


def _root(args: argparse.Namespace) -> Path:
    if args.root:
        return Path(args.root)
    env = str(os.environ.get("SYNDICATE_DATA_ROOT") or "").strip()
    return Path(env) if env else Path.home() / "syndicate-prod" / "data"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", action="append", help="a CST slate date (repeatable)")
    ap.add_argument("--from", dest="from_date")
    ap.add_argument("--to", dest="to_date")
    ap.add_argument("--root", help="the data root (default SYNDICATE_DATA_ROOT, else ~/syndicate-prod/data)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not args.date and not args.from_date:
        ap.error("give --date or --from")
    base = _root(args) / "live_evidence" / "nhl"
    results = {}
    for d in _dates(args):
        path = base / f"{d}.jsonl"
        if not path.exists():
            results[d] = {"missing": str(path)}
            continue
        with path.open(encoding="utf-8") as fh:
            results[d] = coverage(json.loads(line) for line in fh if line.strip())
    if args.json:
        print(json.dumps(results, indent=1, sort_keys=True))
        return 0
    for d, res in results.items():
        if "missing" in res:
            print(f"{d}  no evidence file ({res['missing']})")
            continue
        print(f"{d}  live game-minutes {res['live_minutes']}  games {res['games_live']}  ticks {res['snapshot_ticks']}"
              f"  with a model {100 * (res['with_model_share'] or 0):.1f}%  gap_after_resim {res['gap_after_resim']}")
        for k, minutes in res["minutes"].items():
            print(f"    {k:22s} {minutes:8.1f} min  {100 * res['share'].get(k, 0):5.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
