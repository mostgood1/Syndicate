"""PRE-REGISTERED FORWARD READ of rule S2 (NCAAB live full-game main spreads), lane layer2-rail-monitor, area live-rail.

Registered 2026-12-22 (about 12:30 PM CST), BEFORE any outcome of a flag first sighted after the registration was read.
The rule, population, sample floor and verdict logic are FIXED; a changed rule is a new registration.

Read-only. Betting change: no. A PASS changes nothing by itself: the S2 green on the rail is a separate, default-off
display (`LIVE_RAIL_S2_GREEN_ON` in intelligence.html) and the user's call. It never stakes anything.

WHY. The college-basketball owner's pre-registered S1-S4 (`live_edge_prereg_1208_college.py`) all PASSED on 12-08..12-21
(S2: +14.42 pp over the no-vig fair [+8.93, +19.87], 175 games / 359 flags; 77f921354), the sign was proven against
ESPN finals (abafbd6d6) and evaluation reproduced it with its own grader (b74878b05: +14.9 [+10.8, +18.9], +10.8 at the
next quote). One two-week window. This read is the forward test on unseen games, stated on the SERVED gap (those flags
carried the gap-k shrink in place since 12-04).

POPULATION. Graded flags from `scripts/live_edge_accuracy.py`, enriched by `scripts/live_edge_context.py`. NCAAB, full
game, MAIN spreads (family "spread"; no alts), first sighting per game x market x line x side. `recorded_at` at or after
2026-12-22T21:00:00Z (before tonight's slate), slate dates 2026-12-22..2027-01-04. Graded ONCE, on or after 2027-01-05.

THE RULE (hit - fair in points; 95% bootstrap over games, 2,000 draws, seed 20270105):
  S2F  edge_pp >= 10, quote_age_seconds <= 30, any period

FIRST SIGHTING IS KEYED BY TEAM, not by home/away (college-basketball owner, 12-22): on 7 of 529 neutral-site games the
home and away labels flip within one event_id in the first period, each row staying self-consistent, so a home/away key can
count one flag twice. A flag's key is (game, flagged team, the line stated for that team: the ledger's home-frame line, negated
for an away side); only the earliest flag per key is kept. The number of flags that key removed is printed.

SAMPLE FLOOR, stated up front: MIN_GAMES = 100. The first read had 175 games in 14 days.

VERDICT, in this order (the S2 bar; same logic as live_edge_prereg_1202.py):
  THIN   fewer than MIN_GAMES games -> no verdict; repeat weekly to 2027-02-01
  PASS   the interval's lower bound > 0 AND the point >= +2.4 (a -110 bet's break-even over fair)
  FAIL   the interval's upper bound < +2.4 (cannot beat the vig)
  OPEN   anything else

RECORDED ALONGSIDE (descriptive, never part of the verdict):
  - the PRICE at the flag (p_fair_side, p_model_side, edge_pp) -- in the context file already;
  - the NEXT quote on the same event x line, from `--ledger-root` (ledger rows are home-frame: `market_fair_prob` is the
    book's no-vig P(home covers)): hit - fair at that next quote, for the same flags that have one, with its median delay;
  - quotes UNDER 10 s old, as their own line (S1's 0-10 s corner read +0.7 pp over 28 games in the owner's sign proof).

`--count-only` prints counts and NO outcome, so it may be run before the grade date.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import live_edge_accuracy as lea  # noqa: E402
from scripts.live_edge_prereg_1202 import verdict as _verdict_1202  # noqa: E402

REGISTERED = "2026-12-22"
FLAGS_FROM = datetime(2026, 12, 22, 21, 0, tzinfo=timezone.utc)
WINDOW = ("2026-12-22", "2027-01-04")
GRADE_ON_OR_AFTER = date(2027, 1, 5)
MIN_EDGE_PP = 10.0
MAX_QUOTE_AGE_S = 30.0
FRESH_CORNER_S = 10.0
MIN_GAMES = 100
BOOT, SEED = 2000, 20270105
LABEL = "NCAAB full main spreads, gap >= 10 pp, quote <= 30 s, any period, first sighting (flags from 12-22 21:00Z)"


def _at(raw: Any):
    if not raw:
        return None
    try:
        at = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _s2f(flag: Mapping[str, Any]) -> bool:
    edge, age, at = flag.get("edge_pp"), flag.get("quote_age_seconds"), _at(flag.get("recorded_at"))
    return (flag.get("sport") == "ncaab" and flag.get("family") == "spread" and flag.get("segment") == "full"
            and WINDOW[0] <= str(flag.get("date") or "") <= WINDOW[1] and at is not None and at >= FLAGS_FROM
            and edge is not None and abs(float(edge)) >= MIN_EDGE_PP
            and age is not None and float(age) <= MAX_QUOTE_AGE_S)


def _game_key(f: Mapping[str, Any]):
    return (f.get("sport"), f.get("espn_event_id") or f.get("event_id"))


def _team_key(f: Mapping[str, Any]):
    side = str(f.get("side") or "").lower()
    team = f.get("home_team") if side == "home" else f.get("away_team")
    line = f.get("line")
    team_line = None if line is None else (-float(line) if side == "away" else float(line))
    return (_game_key(f), str(team or "").strip().lower(), team_line)


def first_per_team(flags: list[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], int]:
    seen: dict = {}
    for f in sorted(flags, key=lambda f: str(f.get("recorded_at"))):
        seen.setdefault(_team_key(f), f)
    return list(seen.values()), len(flags) - len(seen)


def verdict(stats: Mapping[str, Any], min_games: int) -> str:
    return _verdict_1202(stats, min_games)


def select(flags: list[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], int]:
    return first_per_team([f for f in flags if _s2f(f)])


def _next_quote_read(rows: list[Mapping[str, Any]], ledger_root: Path | None) -> dict[str, Any]:
    """hit - fair at the next quote on the same event x line, flags that have one (descriptive only)."""
    if ledger_root is None or not rows:
        return {"status": "no --ledger-root"}
    by_day: dict[str, list[Mapping[str, Any]]] = {}
    for f in rows:
        by_day.setdefault(str(f["date"]), []).append(f)
    diffs, delays = [], []
    for day, flags in sorted(by_day.items()):
        path = ledger_root / "ncaab_source" / "data" / "live_gameline_ledger" / f"live_gameline_ledger_{day}.jsonl"
        if not path.exists():
            continue
        later: dict = {}
        for r in lea.read_jsonl(path):
            if r.get("market") != "spreads" or (r.get("segment") or "full") != "full" or r.get("market_fair_prob") is None:
                continue
            later.setdefault((r.get("event_id"), r.get("line")), []).append(r)
        for f in flags:
            seq = later.get((f.get("event_id"), f.get("line")), [])
            at = _at(f.get("recorded_at"))
            nxt = next((r for r in sorted(seq, key=lambda r: str(r.get("recorded_at"))) if _at(r.get("recorded_at")) and _at(r.get("recorded_at")) > at
                        and r.get("market_fair_prob") != f.get("p_fair_home")), None)
            if nxt is None or f.get("hit") is None:
                continue
            fair_home = float(nxt["market_fair_prob"])
            fair_side = fair_home if str(f.get("side")) == "home" else 1.0 - fair_home
            diffs.append(((1.0 if f["hit"] else 0.0) - fair_side) * 100.0)
            delays.append((_at(nxt["recorded_at"]) - at).total_seconds())
    if not diffs:
        return {"flags_with_next_quote": 0}
    return {"flags_with_next_quote": len(diffs), "median_delay_s": round(statistics.median(delays), 1),
            "hit_minus_fair_pp_at_next_quote": round(sum(diffs) / len(diffs), 2)}


def grade(flags: list[Mapping[str, Any]], *, count_only: bool, ledger_root: Path | None = None) -> dict[str, Any]:
    rng = random.Random(SEED)
    rows, dropped = select(flags)
    games = len({_game_key(f) for f in rows})
    if count_only:
        return {"S2F": {"label": LABEL, "flags": len(rows), "games": games, "duplicate_flags_removed": dropped,
                        "min_games": MIN_GAMES}}
    stats = lea.summarise(rows, min_games=1, boot=BOOT, rng=rng)
    fresh = [f for f in rows if float(f["quote_age_seconds"]) < FRESH_CORNER_S]
    fresh_stats = lea.summarise(fresh, min_games=1, boot=BOOT, rng=random.Random(SEED)) if fresh else {"n": 0}
    keep = ("n", "games", "hit_minus_fair_pp", "hit_minus_fair_pp_ci")
    return {"S2F": {"label": LABEL, **stats, "duplicate_flags_removed": dropped, "min_games": MIN_GAMES,
                    "verdict": verdict(stats, MIN_GAMES),
                    "recorded": {"quote_under_10s": {k: fresh_stats.get(k) for k in keep},
                                 "next_quote": _next_quote_read(rows, ledger_root)}}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--context", required=True, help="live_edge_context.py --context-out over the window")
    ap.add_argument("--ledger-root", default=None, help="data root holding ncaab_source/ (for the next-quote read)")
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
    result = {"registered": REGISTERED, "window": WINDOW, "flags_from": FLAGS_FROM.isoformat(),
              "count_only": args.count_only,
              "rules": grade(flags, count_only=args.count_only,
                             ledger_root=Path(args.ledger_root) if args.ledger_root else None)}
    print(json.dumps(result, indent=1))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
