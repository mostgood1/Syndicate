"""PRE-REGISTERED big-gap live totals rules (lane layer2-rail-monitor, area live-rail).

Registered 2026-12-08 (02:3x Z, 8:3x PM CST 12-07), BEFORE any outcome of a game on 2026-12-08 or later
was read. The rules, the population, the thresholds and the verdict logic below are FIXED. Do not edit
them after registration; a changed rule is a new registration with a new date.

Read-only. Betting change: no. Passing a rule changes nothing by itself: colouring a rail cell green is
a separate display change and the user's call. It never stakes anything.

WHY. The owner panel's 11-23..12-06 edge-accuracy read (`live_edge_context_latest.jsonl`, built 12-07
10:03 CST) shows full-game live TOTALS flagged at a model-vs-fair gap of 12 pp or more beating the
no-vig fair in every basketball league, with fresh quotes (<= 30 s):
  NBA     +19.7 pp [+10.5, +28.0], 44 games; but 11-23..11-29 +26.0, 11-30..12-06 +9.0 [-5.3, +24.4]
  WNCAAB  +18.7 pp [ +9.7, +26.9], 72 games; both halves ~+18 (stable)
  NCAAB   already green as G1 (>= 10 pp) and not re-tested here.
NBA has no rail colour and WNCAAB totals are yellow probation, so neither can turn green on an
in-sample read (rule from 12-04: never green without a forward-graded cell). Graded once on unseen games.

POPULATION. Graded flags from `scripts/live_edge_accuracy.py` (default flag rule: |model - fair| >= 3
pp on a quote <= 120 s, first sighting per game x segment x market x line x side), enriched by
`scripts/live_edge_context.py`. Full game, main lines (family "total") only. Central slate dates
2026-12-08..2026-12-21 inclusive. Graded ONCE, on or after 2026-12-22.

THE RULES (hit - fair in points; 95% bootstrap over games, 2,000 draws, seed 20261222):
  B1  WNCAAB full totals, edge_pp >= 12, quote_age_seconds <= 30
  B2  NBA full totals,    edge_pp >= 12, quote_age_seconds <= 30

VERDICT, per rule, in this order (same logic as live_edge_prereg_1202.py):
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
from datetime import date
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import live_edge_accuracy as lea  # noqa: E402
from scripts.live_edge_prereg_1202 import verdict as _verdict_1202  # noqa: E402

REGISTERED = "2026-12-08"
WINDOW = ("2026-12-08", "2026-12-21")
GRADE_ON_OR_AFTER = date(2026, 12, 22)
MIN_EDGE_PP = 12.0
MAX_QUOTE_AGE_S = 30.0
BOOT, SEED = 2000, 20261222


def _big_fresh_total(flag: Mapping[str, Any], sport: str) -> bool:
    edge = flag.get("edge_pp")
    age = flag.get("quote_age_seconds")
    return (flag.get("sport") == sport and flag.get("family") == "total" and flag.get("segment") == "full"
            and WINDOW[0] <= str(flag.get("date") or "") <= WINDOW[1]
            and edge is not None and abs(float(edge)) >= MIN_EDGE_PP
            and age is not None and float(age) <= MAX_QUOTE_AGE_S)


RULES: dict[str, tuple[str, Callable[[Mapping[str, Any]], bool]]] = {
    "B1": ("WNCAAB full totals, gap >= 12 pp, quote <= 30 s", lambda f: _big_fresh_total(f, "wncaab")),
    "B2": ("NBA full totals, gap >= 12 pp, quote <= 30 s", lambda f: _big_fresh_total(f, "nba")),
}
MIN_GAMES = {"B1": 40, "B2": 40}


def verdict(stats: Mapping[str, Any], min_games: int) -> str:
    return _verdict_1202(stats, min_games)


def grade(flags: list[Mapping[str, Any]], *, count_only: bool) -> dict[str, Any]:
    rng = random.Random(SEED)
    out: dict[str, Any] = {}
    for rule, (label, pred) in RULES.items():
        rows = [f for f in flags if pred(f)]
        games = len({(f["sport"], f.get("espn_event_id") or f.get("event_id")) for f in rows})
        if count_only:
            out[rule] = {"label": label, "flags": len(rows), "games": games, "min_games": MIN_GAMES[rule]}
            continue
        stats = lea.summarise(rows, min_games=1, boot=BOOT, rng=rng)
        out[rule] = {"label": label, **stats, "min_games": MIN_GAMES[rule], "verdict": verdict(stats, MIN_GAMES[rule])}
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
    result = {"registered": REGISTERED, "window": WINDOW, "count_only": args.count_only,
              "rules": grade(flags, count_only=args.count_only)}
    print(json.dumps(result, indent=1))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
