"""Shadow scorecard v2 (`syndicate/features/shared/model_scorecard_v2.py`): same recorder, same settlers, same cells,
graded on the earliest sighting that carries a model number. Writes ONLY its own state and its own latest file, on the
data root; no overlay, no optimizer, no sim-gap study, no web publish. Nothing reads it. Betting change: no.

Its signature is the live scorecard's signature plus the v2 variant and a digest of the filter, so a change to either
resets only v2. Its first runs backfill the 35-day retain window at --max-board-dates per run.

    python scripts/publish_model_scorecard_v2.py [--max-board-dates 10] [--sports auto]
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import inspect
import json
import os
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import publish_model_scorecard as pub  # noqa: E402
from syndicate.features.shared import model_scorecard as msc  # noqa: E402
from syndicate.features.shared import model_scorecard_v2 as v2  # noqa: E402


def v2_signature(signature: str) -> str:
    filt = hashlib.sha256((inspect.getsource(v2.earliest_with_model) + inspect.getsource(v2._group))
                          .encode("utf-8")).hexdigest()[:12]
    return json.dumps({"v1": json.loads(signature), "variant": v2.VARIANT, "filter_code": filt}, sort_keys=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sports", default="auto")
    ap.add_argument("--max-board-dates", type=int, default=10)
    ap.add_argument("--resamples", type=int, default=None)
    args = ap.parse_args(argv)
    try:
        os.nice(19)  # shadow reporting on a shared host
    except (AttributeError, OSError):
        pass

    now = datetime.now(timezone.utc)
    token = pub.admin_token()
    if not token:
        pub.log("V2 REFUSING: no ADMIN_TOKEN")
        return 2
    bs = msc.load_bucket_search()
    today = msc.central_today(now, bs.SCORECARD.central_date)
    if args.sports.strip().lower() == "auto":
        sports = list(pub.sports_in_season(date.fromisoformat(today)))
    elif args.sports.strip().lower() == "all":
        sports = list(pub.ALL_SPORTS)
    else:
        sports = [s.strip().lower() for s in args.sports.split(",") if s.strip()]
    reader = pub.WebReader(pub.base_url(), token)
    cache = Path(tempfile.mkdtemp(prefix="model_scorecard_v2_cache_"))

    from syndicate.features.mlb.prop_outcomes import MlbPropGrader
    from syndicate.features.shared.population_outcomes import build_extra_settler
    from syndicate.features.shared.population_outcomes_espn import EspnPopulationSettler

    mlb = MlbPropGrader(cache_dir=cache / "statsapi")
    settler = build_extra_settler(cache_dir=cache / "settlers", fetch_export=reader.text)
    espn_scores = EspnPopulationSettler(cache_dir=cache / "chip_score_repair")
    signature, sport_versions, grader = pub.grader_signature(bs, settler)
    pub_core_signature = signature
    signature = v2_signature(signature)
    grader = {**grader, "variant": v2.VARIANT, "signature": signature}

    state_file = pub.data_root() / v2.STATE_PATH
    try:
        saved = msc.decode_state(state_file.read_bytes()) if state_file.exists() else None
    except (OSError, ValueError) as exc:
        pub.log(f"V2 REFUSING: unreadable v2 state ({type(exc).__name__}: {exc})")
        return 4
    state, reset = msc.load_state(saved, signature, now=now, sport_versions=sport_versions)
    refusal = pub.reset_refusal(saved, reset, pub_core_signature)
    if refusal:
        pub.log(f"V2 REFUSING_RESET: {refusal}")
        return 5
    pub.log(f"V2 START today={today} sports={','.join(sports)} games={len(state['games'])} "
            f"pending={len(state['pending'])} reset={reset}")

    fetched_ok, merge_counts = 0, {}
    for day in msc.board_dates_to_fetch(state, today, limit=args.max_board_dates):
        try:
            records, parts = pub.fetch_board_date(reader, bs, day, sports)
        except pub.FetchError as exc:
            pub.log(f"V2 FETCH_FAILED board_date={day} {exc}")
            continue
        fetched_ok += 1
        merge_counts[day] = {"parts": parts, **msc.merge_board_date(
            state, day, records, today=today, central_date=bs.SCORECARD.central_date,
            fetched_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"))}
        records = None
    if fetched_ok == 0:
        pub.log("V2 REFUSING: every board-date fetch failed")
        return 3

    base = functools.partial(bs.grade_population, prop_settler=mlb.settle, score_source=mlb.final_score,
                             extra_settler=settler)
    grading = msc.grade_pending(state, today=today, grade=v2.wrap_grade(base),
                                chips_for=functools.partial(pub.fetch_chips_repaired, bs, espn_scores),
                                central_date=bs.SCORECARD.central_date)
    msc.prune(state, today)
    run_info = {"variant": v2.VARIANT, "board_dates": merge_counts, "grading": grading, "reset": reset,
                "settlers": settler.report()}
    previous = None
    latest_file = pub.data_root() / v2.LATEST_PATH
    if latest_file.exists():
        try:
            previous = json.loads(latest_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = None
    scorecard, _overlay = msc.build_scorecard(state, bs=bs, today=today, now=now, grader=grader, run=run_info,
                                              previous=previous, resamples=args.resamples)
    scorecard["shadow"] = {"variant": v2.VARIANT, "reads_it": "nothing (shadow)", "v1_latest": msc.LATEST_PATH}
    pub.write(v2.STATE_PATH, msc.encode_state(state))
    pub.write(v2.LATEST_PATH, json.dumps(scorecard, indent=1, sort_keys=True, default=str))
    pub.log(f"V2 DONE graded={grading} games={len(state['games'])} wrote={v2.LATEST_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
