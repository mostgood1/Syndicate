"""Shadow scorecard v2: grade the EARLIEST sighting that CARRIES a model number, beside the live scorecard.

Evaluation owner, 2026-12-07 (findings_2026-11-18_product_optimization_program.md section 15; coordinator design:
"a separate, versioned population ... its own signature and its own scorecard, running beside the current one in
shadow"). The live grader (`bucket_search.grade_population`) keeps the earliest sighting per (sport, key, phase), and
p_model needs `me` on THAT record, so a market first listed before the sim (NCAAF moneylines ~153 h out) is graded
market-only: ncaaf|h2h|full|pregame graded `me` on 40 of 275 games, a later sighting carried it on 239.

v2 changes ONLY which sighting is graded: within each (sport, key, phase), sightings before the first `me`-carrying
one are dropped, so the grader's own earliest-sighting rule then picks the earliest sighting with a model number.
A group with no `me` at all is left whole (it grades market-only, exactly as v1). The live grader's source is not
touched, so v1's signature and history do not move.

Nothing reads v2's outputs: no overlay, no optimizer, no rail. Betting change: no.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from syndicate.features.shared import measured_bucket_skill as mbs
from syndicate.features.shared.model_scorecard import REPORT_DIR

VARIANT = "earliest_sighting_with_model_v2"
STATE_PATH = f"{REPORT_DIR}/state/scorecard_state_v2.json.gz"
LATEST_PATH = f"{REPORT_DIR}/model_scorecard_v2_latest.json"


def _group(record: Mapping[str, Any]) -> tuple[str, str, str]:
    return (str(record.get("sport") or "").strip().lower(), str(record.get("k") or ""),
            mbs._phase(record.get("gs"), sighted_at=record.get("t"), commence_time=record.get("ct")))


def earliest_with_model(records: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Drop, per (sport, key, phase), every sighting earlier than the first one that carries `me`."""
    records = list(records)
    first_me: dict[tuple[str, str, str], str] = {}
    for record in records:
        if record.get("me") is None:
            continue
        group, t = _group(record), str(record.get("t") or "")
        if group not in first_me or t < first_me[group]:
            first_me[group] = t
    return [r for r in records if (cut := first_me.get(_group(r))) is None or str(r.get("t") or "") >= cut]


def wrap_grade(grade: Any) -> Any:
    def graded(records: Iterable[Mapping[str, Any]], *args: Any, **kwargs: Any) -> Any:
        return grade(earliest_with_model(records), *args, **kwargs)
    return graded
