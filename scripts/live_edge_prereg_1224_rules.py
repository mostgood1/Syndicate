"""PRE-REGISTERED 2026-12-24 (~11 AM CST), BEFORE any outcome of a flag first sighted on or after 2026-12-24 16:00Z was read.
College-basketball owner. Read only, betting change no. A PASS changes nothing by itself and loads nothing.
Both rules come from `.syndicate/findings_2026-12-24_college_live_accuracy_by_time_left.md` (men's NCAAB, 12-08..12-21, in-sample). Forward test on new games.

COMMON POPULATION: graded flags of `live_edge_accuracy.py` (|gap| >= 3 pp, first sighting per game x market x line x side), enriched by
`live_edge_context.py`; NCAAB men's, full game, regulation (no OT); STATE AGE (recorded_at - live_state_as_of) <= 120 s; QUOTE AGE <= 30 s;
`recorded_at` >= 2026-12-24T16:00:00Z; slate dates 2026-12-24..2027-01-18. Bootstrap by game, 2,000 draws, seed 20270112.
VERDICT (the S2 bar): PASS = CI95 lower bound > 0 and point >= +2.4 pp over the no-vig fair; FAIL = upper bound < +2.4; THIN = under the floor; OPEN otherwise.

R1  MEN'S LATE TOTALS.  market totals, LAST 4 MINUTES of regulation (progress >= 0.90). PRIMARY window fixed here: the last 4 minutes (not the last 20%).
    Late quotes move fast, so the verdict is on flags whose line was STILL QUOTED at the next ledger snapshot (the first snapshot > 5 s after the flag, same event,
    same market, same line): the bettable ones. RECORDED beside it: all flags, the survivor share, and the next-snapshot hit - fair. PASS needs the survivor
    arm to PASS and the all-flags point > 0. Floor: 60 SURVIVOR games (in-sample 12-08..12-21: 219 flags / 116 games, only 81 flags / 65 games still quoted at the next snapshot). (In-sample: +16.8 pp on 122 fresh flags / 81 games, not formally tested; +12.2 on stale.)
R2  MEN'S EARLY SPREADS.  market spreads (main), FIRST 4 MINUTES (progress <= 0.10), |gap| 3 to < 6 pp. Verdict on all flags; RECORDED: the next-snapshot survival.
    Floor: 80 games (in-sample: 135 flags / 96 games in 14 days; 70 / 59 still quoted at the next snapshot). (In-sample: +14.9 pp discovery 80 flags, +15.2 confirmation 55; one of 10 discovery cells.)

READ DATE: ONCE, on or after 2027-01-12 (`--count-only` allowed before). THIN repeats weekly to 2027-02-01. A changed rule is a new registration.
The per-book probe nights (12-29, 12-30, 01-02) record every book's quote through the last 4 minutes, so R1's survivors can later be priced at a single book.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_edge_accuracy as lea  # noqa: E402
import live_edge_prereg_1222_spread as s2  # noqa: E402

REGISTERED = "2026-12-24"
FLAGS_FROM = datetime(2026, 12, 24, 16, 0, tzinfo=timezone.utc)
WINDOW = ("2026-12-24", "2027-01-18")
READ_ON_OR_AFTER = date(2027, 1, 12)
STATE_MAX_S, QUOTE_MAX_S, SURVIVE_AFTER_S = 120.0, 30.0, 5.0
BOOT, SEED = 2000, 20270112
FLOORS = {"R1": 60, "R2": 80}


def _base(f) -> bool:
    at, asof = s2._at(f.get("recorded_at")), s2._at(f.get("live_state_as_of"))
    return (f.get("sport") == "ncaab" and f.get("segment") == "full" and f.get("phase") != "ot" and at is not None and asof is not None
            and at >= FLAGS_FROM and WINDOW[0] <= str(f.get("date") or "") <= WINDOW[1]
            and (at - asof).total_seconds() <= STATE_MAX_S and f.get("progress") is not None
            and f.get("quote_age_seconds") is not None and float(f["quote_age_seconds"]) <= QUOTE_MAX_S and f.get("edge_pp") is not None)


def r1(f) -> bool:
    return _base(f) and f.get("family") == "total" and float(f["progress"]) >= 0.90


def r2(f) -> bool:
    return _base(f) and f.get("family") == "spread" and float(f["progress"]) <= 0.10 and 3.0 <= abs(float(f["edge_pp"])) < 6.0


def survivors(rows, ledger_root: Path | None, market: str):
    """flags whose line is still quoted at the first ledger snapshot > SURVIVE_AFTER_S after the flag (same event, market, line)."""
    if ledger_root is None:
        return None
    by_day = defaultdict(list)
    for f in rows:
        by_day[str(f["date"])].append(f)
    keep, ids = [], set()
    for day, flags in by_day.items():
        path = ledger_root / "ncaab_source" / "data" / "live_gameline_ledger" / f"live_gameline_ledger_{day}.jsonl"
        if not path.exists():
            continue
        snaps = defaultdict(lambda: defaultdict(set))  # event -> recorded_at -> lines
        for r in lea.read_jsonl(path):
            if r.get("market") == market and (r.get("segment") or "full") == "full":
                t = s2._at(r.get("recorded_at"))
                if t is not None:
                    snaps[r.get("event_id")][t].add(r.get("line"))
        for f in flags:
            t0 = s2._at(f.get("recorded_at"))
            later = sorted(t for t in snaps.get(f.get("event_id"), {}) if (t - t0).total_seconds() > SURVIVE_AFTER_S)
            if later and f.get("line") in snaps[f["event_id"]][later[0]]:
                keep.append(f)
                ids.add(id(f))
    return keep


def _stats(rows, seed):
    return lea.summarise(rows, min_games=1, boot=BOOT, rng=random.Random(seed)) if rows else {"n": 0, "games": 0}


def grade(flags, *, count_only: bool, ledger_root: Path | None = None) -> dict:
    out = {}
    for name, pred, mk in (("R1", r1, "totals"), ("R2", r2, "spreads")):
        rows, dropped = s2.first_per_team(list(filter(pred, flags))) if name == "R2" else (list(filter(pred, flags)), 0)
        games = len({s2._game_key(f) for f in rows})
        surv = survivors(rows, ledger_root, mk)
        sg = None if surv is None else len({s2._game_key(f) for f in surv})
        if count_only:
            out[name] = {"flags": len(rows), "games": games, "survivor_flags": None if surv is None else len(surv), "survivor_games": sg, "floor": FLOORS[name]}
            continue
        allst = _stats(rows, SEED)
        if name == "R1":
            sv = _stats(surv or [], SEED + 1)
            v = s2.verdict(sv, FLOORS[name]) if surv else "THIN"
            if v == "PASS" and not (allst.get("hit_minus_fair_pp") or 0) > 0:
                v = "OPEN"
            out[name] = {"verdict": v, "survivor_arm": sv, "all_flags": allst, "survivor_share": (len(surv) / len(rows)) if rows and surv else None, "floor": FLOORS[name]}
        else:
            out[name] = {"verdict": s2.verdict(allst, FLOORS[name]), "all_flags": allst, "floor": FLOORS[name],
                         "survivor_share": (len(surv) / len(rows)) if rows and surv is not None else None}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--context", required=True)
    ap.add_argument("--ledger-root", default=None)
    ap.add_argument("--count-only", action="store_true")
    ap.add_argument("--today", default=None, help="tests only")
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    today = date.fromisoformat(a.today) if a.today else date.today()
    if not a.count_only and today < READ_ON_OR_AFTER:
        print(f"REFUSED: read on or after {READ_ON_OR_AFTER}; use --count-only before then.", file=sys.stderr)
        return 2
    res = {"registered": REGISTERED, "flags_from": FLAGS_FROM.isoformat(), "count_only": a.count_only,
           "rules": grade(list(lea.read_jsonl(Path(a.context))), count_only=a.count_only, ledger_root=Path(a.ledger_root) if a.ledger_root else None)}
    print(json.dumps(res, indent=1, default=str))
    if a.json_out:
        Path(a.json_out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
