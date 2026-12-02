"""PRE-REGISTERED rules from the 12-02 play-by-play context read (todo #882, lane live-edge-accuracy).

Registered 2026-12-02, BEFORE any outcome of a game on 2026-12-02 or later was read. The rules,
the population, the thresholds and the verdict logic below are FIXED. Do not edit them after
registration; a changed rule is a new registration with a new date.

Read-only. Betting change: no. Passing a rule changes nothing by itself: any use of it on the rail
or in staking is a separate change, and the user's call, and it loads only in a betting-change window.

WHY. The 11-17..12-01 context read (`.syndicate/findings_2026-12-01_live_edge_accuracy.md`, section
"2026-12-02 update") read about 150 feature cells. These five were the strongest. At that many reads,
some will be chance, so each one is tested once, on games the read never saw.

POPULATION. Graded flags from `scripts/live_edge_accuracy.py` (default flag rule: |model - fair| >= 3
pp on a quote <= 120 s, first sighting per game x segment x market x line x side, #780 cell blind),
enriched by `scripts/live_edge_context.py`. Full game, main lines only. Central slate dates
2026-12-02..2026-12-15 inclusive. Graded ONCE, on or after 2026-12-16.

THE RULES (hit - fair = the flagged side's hit rate minus the book's no-vig fair, in points; the
interval is the 95% bootstrap over games, 2,000 draws, seed 20261216):
  R1  NCAAB totals, OVER flags with >= 1 team in the bonus            (11-17..12-01: +13.3 [+9.1, +17.4], 429 games)
  R2  WNCAAB totals, UNDER flags with >= 1 team in the bonus          (+18.8 [+9.8, +27.6], 93 games)
  R3  NCAAB + WNCAAB totals, flags WITH the 2-minute scoring run: run_2min >= 1.5   (+10.3 [+8.3, +12.4], 716 games)
  R4  NCAAB ML, flags on a team leading by 3+ (margin_for_flag >= 3)  (+3.9 [+0.3, +7.6], 367 games)
  R5  NBA spreads, flags on a team trailing or level (margin_for_flag < 1)          (+7.8 [+2.4, +12.8], 106 games)

VERDICT, per rule, decided in this order:
  THIN   fewer than MIN_GAMES[rule] games -> no verdict; re-grade when the window is longer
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

REGISTERED = "2026-12-02"
WINDOW = ("2026-12-02", "2026-12-15")
GRADE_ON_OR_AFTER = date(2026, 12, 16)
BREAK_EVEN_PP = 2.4
BOOT, SEED = 2000, 20261216


def _bonus_count(flag: Mapping[str, Any]) -> int | None:
    value = flag.get("in_bonus")
    if not isinstance(value, str) or " " not in value:
        return None
    try:
        return int(value.split()[1])
    except ValueError:
        return None


def _full_main(flag: Mapping[str, Any], sport: str | tuple[str, ...], family: str) -> bool:
    sports = (sport,) if isinstance(sport, str) else sport
    return (flag.get("sport") in sports and flag.get("family") == family and flag.get("segment") == "full"
            and WINDOW[0] <= str(flag.get("date") or "") <= WINDOW[1])


RULES: dict[str, tuple[str, Callable[[Mapping[str, Any]], bool]]] = {
    "R1": ("NCAAB totals, over flags with >= 1 team in the bonus",
           lambda f: _full_main(f, "ncaab", "total") and f.get("side") == "over" and (_bonus_count(f) or 0) >= 1),
    "R2": ("WNCAAB totals, under flags with >= 1 team in the bonus",
           lambda f: _full_main(f, "wncaab", "total") and f.get("side") == "under" and (_bonus_count(f) or 0) >= 1),
    "R3": ("NCAAB + WNCAAB totals, flags with the 2-minute scoring run (run_2min >= 1.5)",
           lambda f: _full_main(f, ("ncaab", "wncaab"), "total") and (f.get("run_2min") is not None)
           and f["run_2min"] >= 1.5),
    "R4": ("NCAAB ML, flags on a team leading by 3+",
           lambda f: _full_main(f, "ncaab", "ml") and (f.get("margin_for_flag") is not None)
           and f["margin_for_flag"] >= 3),
    "R5": ("NBA spreads, flags on a team trailing or level (margin < 1)",
           lambda f: _full_main(f, "nba", "spread") and (f.get("margin_for_flag") is not None)
           and f["margin_for_flag"] < 1),
}
MIN_GAMES = {"R1": 100, "R2": 30, "R3": 100, "R4": 100, "R5": 30}


def verdict(stats: Mapping[str, Any], min_games: int) -> str:
    if stats.get("games", 0) < min_games or "hit_minus_fair_pp_ci" not in stats:
        return "THIN"
    lo, hi = stats["hit_minus_fair_pp_ci"]
    if lo > 0 and stats["hit_minus_fair_pp"] >= BREAK_EVEN_PP:
        return "PASS"
    if hi < BREAK_EVEN_PP:
        return "FAIL"
    return "OPEN"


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
