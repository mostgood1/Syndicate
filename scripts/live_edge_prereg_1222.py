"""PRE-REGISTERED FORWARD READ of rule B1 (lane layer2-rail-monitor, area live-rail).

Registered 2026-12-22 (about 10 AM CST), BEFORE any outcome of a flag first sighted after 09:39 UTC on 12-22 was
read. The rule, population, sample floor and verdict logic below are FIXED; a changed rule is a new registration.

Read-only. Betting change: no. Passing it changes nothing by itself: the B1 green on the rail is a separate,
default-off display (`LIVE_RAIL_B1_GREEN_ON` in intelligence.html) and the user's call. It never stakes anything.

WHY. B1 (WNCAAB live full totals at a model-vs-fair gap of 12 pp or more on a quote of 30 s or less) was registered
2026-12-08 in `live_edge_prereg_1208.py` and graded 2026-12-22: PASS, hit - fair +9.48 pp [+1.59, +17.08], 382 flags
over 145 games (the model over-confident: hit - model -7.85). Those flags came from the model WITHOUT the WNCAAB Q2/Q3
live total offset (`SYNDICATE_WNCAAB_LIVE_TOTAL_QUARTER_OFFSET=2:1.9,3:2.2`), which production loaded at 09:39 UTC on
12-22. An exploratory replay with the offset (an approximation) gave +9.28 [+2.14, +16.32] on 402 flags / 145 games.
This read grades the SERVED numbers, offset on.

POPULATION. Graded flags from `scripts/live_edge_accuracy.py` (default flag rule: |model - fair| >= 3 pp on a quote
<= 120 s, first sighting per game x segment x market x line x side), enriched by `scripts/live_edge_context.py`.
Full game, main line (family "total"), WNCAAB, with `recorded_at` at or after 2026-12-22T09:39:00Z, slate dates
2026-12-22..2027-01-04 inclusive. Graded ONCE, on or after 2027-01-05.

THE RULE (hit - fair in points; 95% bootstrap over games, 2,000 draws, seed 20270105):
  B1F  WNCAAB full totals, edge_pp >= 12, quote_age_seconds <= 30

SAMPLE FLOOR, stated up front: MIN_GAMES = 100 games. The first read had 145 games in 14 days, so 14 days should
reach it. Below it the verdict is THIN and the read is repeated at the end of each further week, up to 2027-02-01.

VERDICT, in this order (same logic as live_edge_prereg_1202.py):
  THIN   fewer than MIN_GAMES games -> no verdict; re-grade when the window is longer
  PASS   the interval's lower bound > 0 AND the point >= +2.4 (a -110 bet's break-even over fair)
  FAIL   the interval's upper bound < +2.4 (cannot beat the vig)
  OPEN   anything else

`--count-only` prints counts and NO outcome, so it may be run before the grade date.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import live_edge_accuracy as lea  # noqa: E402
from scripts.live_edge_prereg_1202 import verdict as _verdict_1202  # noqa: E402

REGISTERED = "2026-12-22"
OFFSET_LOADED_AT = datetime(2026, 12, 22, 9, 39, tzinfo=timezone.utc)
WINDOW = ("2026-12-22", "2027-01-04")
GRADE_ON_OR_AFTER = date(2027, 1, 5)
MIN_EDGE_PP = 12.0
MAX_QUOTE_AGE_S = 30.0
MIN_GAMES = 100
BOOT, SEED = 2000, 20270105


def _after_load(flag: Mapping[str, Any]) -> bool:
    raw = flag.get("recorded_at")
    if not raw:
        return False
    try:
        at = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return False
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at >= OFFSET_LOADED_AT


def _b1f(flag: Mapping[str, Any]) -> bool:
    edge = flag.get("edge_pp")
    age = flag.get("quote_age_seconds")
    return (flag.get("sport") == "wncaab" and flag.get("family") == "total" and flag.get("segment") == "full"
            and WINDOW[0] <= str(flag.get("date") or "") <= WINDOW[1] and _after_load(flag)
            and edge is not None and abs(float(edge)) >= MIN_EDGE_PP
            and age is not None and float(age) <= MAX_QUOTE_AGE_S)


RULES: dict[str, tuple[str, Callable[[Mapping[str, Any]], bool]]] = {
    "B1F": ("WNCAAB full totals, gap >= 12 pp, quote <= 30 s, served with the Q2/Q3 offset (flags from 12-22 09:39Z)", _b1f),
}


def verdict(stats: Mapping[str, Any], min_games: int) -> str:
    return _verdict_1202(stats, min_games)


def grade(flags: list[Mapping[str, Any]], *, count_only: bool) -> dict[str, Any]:
    rng = random.Random(SEED)
    out: dict[str, Any] = {}
    for rule, (label, pred) in RULES.items():
        rows = [f for f in flags if pred(f)]
        games = len({(f["sport"], f.get("espn_event_id") or f.get("event_id")) for f in rows})
        if count_only:
            out[rule] = {"label": label, "flags": len(rows), "games": games, "min_games": MIN_GAMES}
            continue
        stats = lea.summarise(rows, min_games=1, boot=BOOT, rng=rng)
        out[rule] = {"label": label, **stats, "min_games": MIN_GAMES, "verdict": verdict(stats, MIN_GAMES)}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--context", required=True, help="live_edge_context.py --context-out over the window")
    ap.add_argument("--count-only", action="store_true")
    ap.add_argument("--today", default=None, help="override the date check (tests only)")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()
    if not args.count_only and today < GRADE_ON_OR_AFTER:
        print(f"REFUSED: the registered grade runs on or after {GRADE_ON_OR_AFTER}; use --count-only before then.",
              file=sys.stderr)
        return 2
    flags = list(lea.read_jsonl(Path(args.context)))
    result = {"registered": REGISTERED, "window": WINDOW, "offset_loaded_at": OFFSET_LOADED_AT.isoformat(),
              "count_only": args.count_only, "rules": grade(flags, count_only=args.count_only)}
    print(json.dumps(result, indent=1))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
