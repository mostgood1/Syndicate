"""PRE-REGISTERED NCAAB live full-game SPREAD rules (college-basketball owner, area college-basketball).

Registered 2026-12-08 ~1:00 AM CST (07:00Z), BEFORE any outcome of a game on 2026-12-08 or later was read.
The rules, the population, the thresholds and the verdict logic below are FIXED. Do not edit them after
registration; a changed rule is a new registration with a new date. Aligned with live rail's
`live_edge_prereg_1208.py` (same window, grade date, bootstrap and verdict), so one 12-22 reading moves every
candidate.

Read-only. Betting change: no. A PASS changes nothing by itself: colouring a rail cell green is a separate
display change and the user's call. It never stakes anything.

WHY. NCAAB live spreads were green as G2 until 12-04 (53a45b322 pulled them): the grader then scored spreads
as `home - away + line > 0`, but the ledger's spread line is the frame of `model_home_win_prob` = P(home -
away > line). Fleet check 12-08: on 81 decisive late (period 2, <= 240 s left) 12-0x NCAAB rows, the served
probability agrees with `H - A > L` on 80 and with `H - A + L > 0` on 1. Evaluation's 12-08 §22 strict read
(614 games, -0.0471) used `scripts/nhl_live_cell_grade.py`, which still has the flipped outcome. Re-graded
with `H - A > L`, 11-19..12-07, Brier model minus market, game bootstrap: strict >= 10 pp repeats in
period >= 2 -0.0321 [-0.0414, -0.0222] over 614 games, LODO -0.0293; strict >= 10 pp first sighting
q <= 30 s -0.0218 [-0.0297, -0.0148] over 534 games. In-sample only, so it is graded once on unseen games.

POPULATION. Graded flags from `scripts/live_edge_accuracy.py` (outcome `home - away > line`, line 283-286;
first sighting per game x segment x market x line x side), enriched by `scripts/live_edge_context.py`.
NCAAB, full game, main spreads only (family "spread"; no alts). Central slate dates 2026-12-08..2026-12-21
inclusive. Graded ONCE, on or after 2026-12-22. Only rail fields: segment, market, gap, quote age, period.

THE RULES (hit - fair in points; 95% bootstrap over games, 2,000 draws, seed 20261222):
  S1  NCAAB full main spreads, edge_pp >= 10, quote_age_seconds <= 30, state_period >= 2 (second half or OT)
  S2  NCAAB full main spreads, edge_pp >= 10, quote_age_seconds <= 30, any period (every first sighting)
  S3  S1 on the STRICT read: the game state is no newer than the quote (`live_state_as_of` <= the quote's time,
      `recorded_at` - `quote_age_seconds`; a flag missing either is dropped)
  S4  S2 on the STRICT read
  (S3/S4 added ~1:20 AM CST 12-08, still before any 12-08 outcome: the in-sample edge exists ONLY on the strict
  read. Loose, same grader, 11-19..12-07: repeats period >= 2 -0.0013 [-0.0093, +0.0069] over 688 games,
  first q <= 30 s -0.0025 [-0.0107, +0.0057], i.e. parity. A PASS on S1/S2 alone is not expected.)

VERDICT, per rule (the 1202/1208 logic): THIN under MIN_GAMES games; PASS when the interval's lower bound > 0
AND the point >= +2.4 (a -110 bet's break-even over fair); FAIL when the upper bound < +2.4; else OPEN.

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
MIN_EDGE_PP = 10.0
MAX_QUOTE_AGE_S = 30.0
BOOT, SEED = 2000, 20261222


def _big_fresh_spread(flag: Mapping[str, Any], min_period: float) -> bool:
    edge, age, period = flag.get("edge_pp"), flag.get("quote_age_seconds"), flag.get("state_period")
    return (flag.get("sport") == "ncaab" and flag.get("family") == "spread" and flag.get("segment") == "full"
            and WINDOW[0] <= str(flag.get("date") or "") <= WINDOW[1]
            and edge is not None and abs(float(edge)) >= MIN_EDGE_PP
            and age is not None and float(age) <= MAX_QUOTE_AGE_S
            and (min_period <= 0 or (period is not None and float(period) >= min_period)))


def _strict(flag: Mapping[str, Any]) -> bool:
    from datetime import datetime, timedelta

    try:
        state = datetime.fromisoformat(str(flag["live_state_as_of"]).replace("Z", "+00:00"))
        quote = datetime.fromisoformat(str(flag["recorded_at"]).replace("Z", "+00:00")) - timedelta(
            seconds=float(flag["quote_age_seconds"]))
    except (KeyError, TypeError, ValueError):
        return False
    return state.replace(microsecond=0) <= quote.replace(microsecond=0)


RULES: dict[str, tuple[str, Callable[[Mapping[str, Any]], bool]]] = {
    "S1": ("NCAAB full main spreads, gap >= 10 pp, quote <= 30 s, period >= 2", lambda f: _big_fresh_spread(f, 2)),
    "S2": ("NCAAB full main spreads, gap >= 10 pp, quote <= 30 s, any period", lambda f: _big_fresh_spread(f, 0)),
    "S3": ("S1, strict read (state no newer than the quote)", lambda f: _big_fresh_spread(f, 2) and _strict(f)),
    "S4": ("S2, strict read (state no newer than the quote)", lambda f: _big_fresh_spread(f, 0) and _strict(f)),
}
MIN_GAMES = {"S1": 60, "S2": 60, "S3": 60, "S4": 60}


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
