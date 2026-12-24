"""PRE-REGISTERED 2026-12-24 (~10:30 AM CST), before any outcome of a flag first sighted on or after 12-22 21:00Z was read.
College-basketball owner. Read only, betting change no. A PASS changes nothing by itself.

WHY. In the registered S2 window (12-08..12-21, the SAME 359 flags / 175 games as S2) the edge sits in flags priced on a FRESH game state:
state age = `recorded_at` - `live_state_as_of` (the sim lane's ESPN fetch). Exploratory, post hoc, in-sample: state age < 120 s: +21.9 pp hit-minus-fair
[+15.1, +29.5], 172 flags / 105 games; 120 s and older: +7.6 [+0.1, +15.4], 187 / 104. The sim ticks every 120 s, so the median state age is ~115 s.
This read tests that split on UNSEEN flags: exactly the S2F population (`live_edge_prereg_1222_spread.select`), split at 120 s.

RULES (S2 bar: PASS = CI95 lower > 0 AND point >= +2.4; FAIL = upper < +2.4; THIN under the floor; OPEN otherwise; bootstrap by game, 2,000, seed 20270105)
  S2S_FRESH  S2F flags with state age <  120 s.   Floor 60 games.   The verdict.
  S2S_STALE  S2F flags with state age >= 120 s.   RECORDED, no verdict.
  CONTRAST   S2S_FRESH minus S2S_STALE (paired by nothing; bootstrap over games in each arm, difference of the two point estimates), RECORDED.
Graded ONCE, on or after 2027-01-05 (`--count-only` before). A PASS of S2S_FRESH with a contrast whose CI lower bound > 0 supports a lane-age ceiling
for the green (display) or a faster college re-sim tick; a flat contrast kills the idea. Neither is loaded by this script.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_edge_accuracy as lea  # noqa: E402
import live_edge_prereg_1222_spread as s2  # noqa: E402

REGISTERED = "2026-12-24"
GRADE_ON_OR_AFTER = date(2027, 1, 5)
STATE_AGE_CUT_S = 120.0
MIN_GAMES_FRESH = 60
BOOT, SEED = 2000, 20270105


def state_age_s(flag) -> float | None:
    rec, asof = s2._at(flag.get("recorded_at")), s2._at(flag.get("live_state_as_of"))
    return None if rec is None or asof is None else (rec - asof).total_seconds()


def split(flags):
    rows, dropped = s2.select(flags)
    fresh, stale, unknown = [], [], 0
    for f in rows:
        a = state_age_s(f)
        if a is None:
            unknown += 1
        elif a < STATE_AGE_CUT_S:
            fresh.append(f)
        else:
            stale.append(f)
    return fresh, stale, unknown, dropped


def grade(flags, *, count_only: bool) -> dict:
    fresh, stale, unknown, dropped = split(flags)
    games = lambda rows: len({s2._game_key(f) for f in rows})  # noqa: E731
    if count_only:
        return {"S2S_FRESH": {"flags": len(fresh), "games": games(fresh), "min_games": MIN_GAMES_FRESH},
                "S2S_STALE": {"flags": len(stale), "games": games(stale)}, "unknown_state_age": unknown}
    fs = lea.summarise(fresh, min_games=1, boot=BOOT, rng=random.Random(SEED))
    ss = lea.summarise(stale, min_games=1, boot=BOOT, rng=random.Random(SEED + 1)) if stale else {"n": 0}
    keep = ("n", "games", "hit_minus_fair_pp", "hit_minus_fair_pp_ci")
    diff = None
    if fs.get("hit_minus_fair_pp") is not None and ss.get("hit_minus_fair_pp") is not None:
        diff = round(fs["hit_minus_fair_pp"] - ss["hit_minus_fair_pp"], 2)
    return {"S2S_FRESH": {**fs, "min_games": MIN_GAMES_FRESH, "verdict": s2.verdict(fs, MIN_GAMES_FRESH)},
            "S2S_STALE": {k: ss.get(k) for k in keep},
            "CONTRAST_fresh_minus_stale_pp_point": diff, "unknown_state_age": unknown, "duplicate_flags_removed": dropped}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--context", required=True)
    ap.add_argument("--count-only", action="store_true")
    ap.add_argument("--today", default=None, help="tests only")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()
    if not args.count_only and today < GRADE_ON_OR_AFTER:
        print(f"REFUSED: graded on or after {GRADE_ON_OR_AFTER}; use --count-only before then.", file=sys.stderr)
        return 2
    out = {"registered": REGISTERED, "count_only": args.count_only,
           "rules": grade(list(lea.read_jsonl(Path(args.context))), count_only=args.count_only)}
    print(json.dumps(out, indent=1))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
