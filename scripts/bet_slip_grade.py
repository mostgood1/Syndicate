"""Nightly grader for the bet slip (lane `bet-slip`): settle what the grid could not, then write `record.json`.

Every pick the slip SHOWED is in `picks_<sport>_<date>.jsonl` at the price shown. Game lines are settled in the
worker by the grid's own finals (`track_<sport>_<date>.json`); props, and any game line the grid never saw final, are
settled here from box scores through the same composite settler the cheat sheets and the scorecard use
(`population_outcomes.build_extra_settler`). Results from here go to `box_<sport>_<date>.json`, never into the
worker's track file, so the two writers never share a file.

Then `record.json`: per rule, per level, per sport and overall -- shown, graded, W-L-P, ROI per unit staked with a
95% interval, pregame CLV at the book, live +300 s mark-out at the book. `bet_slip.effective_level` reads it to move a
rule from Lean to Bet, or off the list, on its own record. Read-only against everything but its own files.

    py -3 scripts/bet_slip_grade.py [--days 14] [--today YYYY-MM-DD] [--no-box]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from syndicate.features.shared import bet_slip as bs  # noqa: E402

SETTLE_AFTER_HOURS = 4.0


def central_today() -> str:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("America/Chicago")).date().isoformat()
    except Exception:
        return (datetime.now(timezone.utc) - timedelta(hours=6)).date().isoformat()


def _files(root: Path, days: list[str]) -> list[tuple[str, str]]:
    out = []
    for d in days:
        for path in sorted(root.glob(f"picks_*_{d}.jsonl")):
            sport = path.name[len("picks_"):-len(f"_{d}.jsonl")]
            out.append((sport, d))
    return out


def _box_path(sport: str, date_str: str) -> Path:
    return bs.slip_dir() / f"box_{sport}_{date_str}.json"


def settle_box(sport: str, date_str: str, picks: list[dict[str, Any]], tracks: dict[str, Any], settler: Any,
               now: datetime) -> int:
    box = bs._read_json(_box_path(sport, date_str)) or {}
    graded = 0
    for p in picks:
        pid = str(p.get("pick_id"))
        if (tracks.get(pid) or {}).get("result") in ("won", "lost", "push") or (box.get(pid) or {}).get("result"):
            continue
        start = bs._parse_iso(p.get("commence_time"))
        if start is None or (now - start).total_seconds() < SETTLE_AFTER_HOURS * 3600:
            continue
        shaped = {"sport": p.get("sport"), "market": p.get("market"), "segment": "full",
                  "player_name": p.get("player"), "side": str(p.get("side") or "").lower(), "line": p.get("line"),
                  "event_id": p.get("event_id"), "commence_time": p.get("commence_time"),
                  "home_team": p.get("home_team"), "away_team": p.get("away_team")}
        out = settler(shaped, {})
        if not out:
            continue
        result, reason = out
        mapped = {"win": "won", "loss": "lost", "push": "push"}.get(str(result or ""))
        if mapped:
            box[pid] = {"result": mapped, "settled_by": "box", "settled_at": bs._now_iso(now)}
            graded += 1
        elif reason:
            box[pid] = {"result": None, "reason": str(reason), "checked_at": bs._now_iso(now)}
    if box:
        bs._write_json(_box_path(sport, date_str), box)
    return graded


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--today", default=None)
    ap.add_argument("--all", action="store_true", help="every date on disk for the record (default: --days window "
                                                        "for settling, every date for the record)")
    ap.add_argument("--no-box", action="store_true", help="skip box-score settlement (record only)")
    a = ap.parse_args(argv)
    try:  # the fleet shares the host: research and grading run at the lowest priority
        import os

        os.nice(19)
    except (AttributeError, OSError):
        pass
    now = datetime.now(timezone.utc)
    today = a.today or central_today()
    root = bs.slip_dir()
    if not root.exists():
        print(f"[bet_slip] BET_SLIP_GRADE no slip dir {root}", flush=True)
        return 0
    t0 = datetime.fromisoformat(today)
    window = [(t0 - timedelta(days=i)).date().isoformat() for i in range(a.days)]
    settler = None
    if not a.no_box:
        from syndicate.features.shared.population_outcomes import build_extra_settler

        settler = build_extra_settler(cache_dir=root / ".settler_cache")
    graded = 0
    for sport, d in _files(root, window):
        if settler is None:
            break
        picks = bs.read_picks(sport, d)
        tracks = bs._read_json(bs.track_path(sport, d)) or {}
        graded += settle_box(sport, d, picks, tracks, settler, now)

    record = bs.build_record(now)
    every = record["dates"]
    if settler is not None:
        try:
            record["settler"] = settler.report()
        except Exception:
            pass
    bs._write_json(bs.record_path(), record)
    a_ = record.get("all", {}).get("all") or {}
    print("[bet_slip] BET_SLIP_GRADE " + json.dumps({
        "dates": len(every), "box_graded_now": graded, "shown": a_.get("shown", 0), "graded": a_.get("graded", 0),
        "roi_pct": a_.get("roi_pct"), "levels": record["levels_now"]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
