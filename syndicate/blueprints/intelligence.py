from __future__ import annotations

import logging
import hashlib
import math
import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import quote

from flask import Blueprint, current_app, jsonify, make_response, redirect, render_template, request
from flask import redirect
from flask.json.provider import DefaultJSONProvider

from pipeline.intelligence_state import read_latest_intelligence_board_snapshot_response
from pipeline.intelligence_state import read_latest_intelligence_state_response
from pipeline.intelligence_state import queue_intelligence_state_refresh
from pipeline.intelligence_state import queue_board_state_refresh
from pipeline.intelligence_state import canonical_board_state_enabled
from pipeline.intelligence_state import canonical_board_state_shadow_compare_enabled
from pipeline.intelligence_state import read_intelligence_board_state
# `#564`. THE REPO'S EXISTING AGE HELPER, not a second one. Adding a
# parallel implementation is the mistake this session already made once
# tonight (`#563`) and had to back out: two age functions can disagree, and
# `_recomputed_freshness_block` rebuilds freshness verdicts from the same
# kind of stamp elsewhere in this payload.
from pipeline.intelligence_state import _timestamp_age_seconds
from pipeline.intelligence_state import read_latest_intelligence_board_state
from pipeline.intelligence_state import slice_intelligence_board_state_for_request
from pipeline.intelligence_state import read_combined_intelligence_response
from syndicate.features.shared import memory_observability
from syndicate.features.intelligence import _market_focus_labels
from syndicate.features.intelligence import _parlay_request_summary
from syndicate.features.intelligence import _query_preferences
from syndicate.features.intelligence import _attach_intelligence_response_aliases
from syndicate.features.intelligence_board import build_intelligence_board_contract
from syndicate.features.shared.json_safety import dumps_json_safe, json_safe_value
from syndicate.features.intelligence_board import _recommendation_lane
from syndicate.features.shared.artifact_manifests import load_artifact_manifests
from syndicate.features.shared.game_chip_scoreboard import (
    GAME_CHIP_DEFAULT_SPORTS,
    build_game_chips,
)
from syndicate.features.shared.intelligence_evaluation import build_intelligence_evaluation_bundle
from syndicate.features.shared.coverage_report_artifact import empty_coverage_report
from syndicate.features.shared.coverage_report_artifact import read_coverage_report
from syndicate.features.shared.refresh_state_store import read_json_file
from syndicate.features.shared.refresh_state_store import reports_root
from syndicate.features.shared.timezone import normalize_timestamped_payload
from syndicate.features.shared.timezone import central_today_iso
from syndicate.features.shared.ops_refresh import launch_refresh_run
from syndicate.features.shared.ops_refresh import load_latest_refresh_status
from syndicate.features.portfolio_summary import build_portfolio_summary
from syndicate.features.prediction_ledger import delete_prediction
from syndicate.features.prediction_ledger import record_prediction
from syndicate.features.shared.service_identity import service_marker


intelligence_bp = Blueprint("syndicate_intelligence", __name__)
_LOGGER = logging.getLogger(__name__)

DEFAULT_QUESTION = "top edges today"

LAST_RESULT = {
    "recommendations": [],
    "portfolio": {},
    "parlays": [],
}


def _server_timestamp() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def _log_intelligence_timing(step: str, started_at: float, **fields: Any) -> None:
    payload = {
        "event": step,
        "timestamp": _server_timestamp(),
        "elapsed_ms": round((time.perf_counter() - started_at) * 1000.0, 3),
        **fields,
    }
    print("[INTEL_STATUS_TIMING]", payload, flush=True)


def _log_api_state_read(state: dict[str, object] | None) -> None:
    state = state if isinstance(state, dict) else {}
    print(
        "[API READ]",
        {
            "timestamp": _server_timestamp(),
            "state_last_updated": state.get("last_updated"),
            "candidate_count": len(state.get("candidates", [])),
        },
    )


def _api_error_response(error: Exception):
    print("[API ERROR]", str(error))
    response = jsonify({"error": str(error)})
    response.status_code = 500
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


def _date_string_from_value(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    normalized = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized).date().isoformat()
    except Exception:
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10]
    return text


def _latest_available_intelligence_date() -> str:
    latest_date = ""
    intelligence_root = reports_root() / "intelligence"
    for path in (
        intelligence_root / "board_snapshot.json",
        intelligence_root / "intelligence_state.json",
    ):
        if not path.is_file():
            continue
        candidate = ""
        try:
            payload = read_json_file(path)
        except Exception:
            payload = None
        if isinstance(payload, dict):
            candidate = _date_string_from_value(
                payload.get("selected_date")
                or payload.get("date")
                or (payload.get("response") or {}).get("selected_date")
                or (payload.get("response") or {}).get("date")
                or payload.get("updated_at")
                or payload.get("last_updated")
                or payload.get("state_last_updated")
                or ""
            ).strip()
        if not candidate:
            try:
                candidate = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).date().isoformat()
            except Exception:
                candidate = ""
        if candidate and candidate > latest_date:
            latest_date = candidate

    for pattern in ("board_snapshot_*.json", "intelligence_state_*.json"):
        if not intelligence_root.exists():
            break
        for path in sorted(intelligence_root.glob(pattern), reverse=True):
            if not path.is_file():
                continue
            candidate = ""
            try:
                payload = read_json_file(path)
            except Exception:
                payload = None
            if isinstance(payload, dict):
                candidate = _date_string_from_value(
                    payload.get("selected_date")
                    or payload.get("date")
                    or (payload.get("response") or {}).get("selected_date")
                    or (payload.get("response") or {}).get("date")
                    or payload.get("updated_at")
                    or payload.get("last_updated")
                    or payload.get("state_last_updated")
                    or ""
                ).strip()
            if not candidate:
                stem_parts = path.stem.rsplit("_", 3)
                if len(stem_parts) >= 4:
                    candidate = "-".join(stem_parts[-3:])
            if not candidate:
                try:
                    candidate = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).date().isoformat()
                except Exception:
                    candidate = ""
            if candidate and candidate > latest_date:
                latest_date = candidate
    try:
        manifests = load_artifact_manifests()
    except Exception:
        manifests = []
    for manifest in manifests:
        for collection_name in ("predictions", "edges", "recommendations", "live_data"):
            collection = getattr(manifest, collection_name, ())
            for artifact in collection or ():
                artifact_date = str(getattr(artifact, "date", "") or "").strip()
                if artifact_date and artifact_date > latest_date:
                    latest_date = artifact_date
    return latest_date or central_today_iso()


def _no_cache_response(response):
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


def _is_hosted_request() -> bool:
    raw_value = str(service_marker("SYNDICATE_HOSTED") or os.environ.get("SYNDICATE_REQUIRE_HOSTED_STORAGE") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def combined_board_default_enabled() -> bool:
    # Dark-launched like SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE: ships
    # off, flips on once production logs confirm it behaves as expected. See
    # #93 follow-up -- "no explicit date" becomes "everything currently
    # relevant across sports/dates" instead of "today only", with date
    # turning into a client-side filter (syndicate/templates/intelligence.html)
    # rather than the primary query key.
    raw_value = str(os.environ.get("SYNDICATE_INTELLIGENCE_COMBINED_BOARD_DEFAULT") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _query_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value or "").strip().lower()
    return normalized in {"1", "true", "t", "yes", "y", "on"}


def _json_safe_value(value: object) -> object:
    # Moved to syndicate/features/shared/json_safety.py 2026-08-04 and wired
    # into the Flask app's own JSON provider (syndicate/app.py) after the
    # same NaN-in-JSON failure this was built for (2026-07-31, see that
    # module's docstring) recurred in a second, unrelated blueprint
    # (ask_the_syndicate.py) that this call-site-scoped version never
    # covered. Kept as a thin alias -- this module's own call sites and
    # tests still import the name from here.
    return json_safe_value(value)


def _response_hash(payload: dict[str, object]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _provably_same(left: Any, right: Any, _depth: int = 0) -> bool:
    """Deep equality PROVED WITHOUT SERIALISING ANYTHING.

    `_slim_embedded_board_payload` proves redundancy with `json.dumps` on both
    sides. That is affordable once per page render and NOT on a request path:
    the pairs here are 5.9-6.4 MB each, so the proof would add ~13 MB of
    transient strings to the very peak this is meant to reduce.

    Measured on real alias output instead: of a normalised row's 19 fields, 15
    are THE SAME OBJECT on both sides (they come from `dict(item)` over the same
    source row) and the other four are freshly computed scalars -- `sport_slug`,
    `american_odds`, `rationale`, `missing_advanced_inputs`. So identity carries
    most of the proof and `==` finishes it, with no allocation at all.

    Conservative in every direction it can be: differing types, an exceeded depth
    bound, or any value it cannot compare returns False, which means "keep the
    key". The failure mode is "no saving", never "wrong data".
    """
    if left is right:
        return True
    if _depth > 8:
        return False
    kind = type(left)
    if kind is not type(right):
        return False
    if kind is dict:
        if len(left) != len(right):
            return False
        for key, value in left.items():
            if key not in right or not _provably_same(value, right[key], _depth + 1):
                return False
        return True
    if kind is list:
        if len(left) != len(right):
            return False
        return all(_provably_same(a, b, _depth + 1) for a, b in zip(left, right))
    if kind in (str, int, float, bool) or left is None:
        return left == right
    return False


def _slim_response_aliases(response: Any) -> Any:
    """Drop API payload keys that are provably rebuildable, and say how.

    MEASURED on the live endpoint 2026-09-04, after the self-mirror fix:

        recommendations == top_opportunities     6,441,138 B
        boardContract   == board_contract        5,857,770 B
        by_sport         regroups from ranked_all 5,859,557 B
        -------------------------------------------------------
                                                18,158,465 B  ~50% of what remains

    **THE CANONICAL FOR THE OPPORTUNITY PAIR IS `top_opportunities`, NOT
    `ranked_all`.** `_slim_embedded_board_payload` aliases both to `ranked_all`,
    which is right for the EMBED and wrong here: on this payload
    `recommendations` matches `top_opportunities` (both 6,441,138 B) and does NOT
    match `ranked_all` (5,859,516 B). Reusing that function unchanged would have
    silently saved 6.4 MB less.

    OPT-IN, because dropping keys IS a contract change. Consumers that do not ask
    get exactly what they got before -- see `_alias_slim_requested`.
    """
    if not isinstance(response, dict):
        return response
    slim = dict(response)
    aliases: dict[str, str] = {}

    canonical = slim.get("top_opportunities")
    if isinstance(canonical, list) and canonical and "recommendations" in slim:
        if _provably_same(slim.get("recommendations"), canonical):
            slim.pop("recommendations", None)
            aliases["recommendations"] = "top_opportunities"

    if "boardContract" in slim and isinstance(slim.get("board_contract"), dict):
        if _provably_same(slim.get("boardContract"), slim.get("board_contract")):
            slim.pop("boardContract", None)
            aliases["boardContract"] = "board_contract"

    # `by_sport` is `ranked_all` PARTITIONED. Rebuilt by grouping on each row's
    # own `sport` and dropped only when that reconstruction is exact, so any
    # payload whose grouping differs -- ordering, a row with no sport, a key the
    # rows do not carry -- keeps the original.
    by_sport = slim.get("by_sport")
    ranked_all = slim.get("ranked_all")
    if isinstance(by_sport, dict) and by_sport and isinstance(ranked_all, list):
        rebuilt: dict[str, list] = {}
        for row in ranked_all:
            if not isinstance(row, dict):
                rebuilt = {}
                break
            rebuilt.setdefault(str(row.get("sport") or ""), []).append(row)
        if rebuilt and _provably_same(rebuilt, by_sport):
            slim.pop("by_sport", None)
            aliases["by_sport"] = "__group_ranked_all_by_sport__"

    if aliases:
        slim["_response_aliases"] = aliases
    return slim


#: Row-level fields the query payload carries THREE TIMES and NOTHING READS.
#:
#: MEASURED on the live endpoint 2026-09-06 against the served payload
#: (`slim_aliases=true`, i.e. AFTER the existing alias slimming):
#:
#:     payload                        17.4 MB raw / 2.51 MB gzipped
#:       top_opportunities   2004 rows  6.59 MB
#:       ranked_all          2004 rows  5.92 MB
#:       board_contract.cards 2004 rows 5.91 MB
#:
#:     per list:  trace 0.40 MB   score_breakdown 0.51 MB
#:     x3 lists:  2.73 MB = 15.7% of the payload
#:
#: CONSUMER SURVEY, and it is why only these two are here. This endpoint has
#: exactly two consumers: `templates/intelligence.html` and
#: `scripts/watch_clamp_trigger.py`. Neither mentions `trace` or
#: `score_breakdown` anywhere. `board_score_components` LOOKS like a third
#: candidate of the same kind and is NOT dropped -- `intelligence.html:3085`
#: reads it (`const parts = (item && item.board_score_components) || {}`).
#:
#: WHY THIS IS NOT PART OF `slim_aliases`. That flag's contract is "dropped keys
#: are provably REBUILDABLE, and `_response_aliases` says how". These are not
#: rebuildable -- they are simply gone. Folding them into that flag would make
#: its promise false for the fields that need it most, so this is its own
#: opt-in with its own declaration.
#:
#: **`rationale` JOINED 2026-11-17** (lane `board-query-diag-strip`, todo `#827`).
#: It rides on `top_opportunities` / `recommendations` (4,500 rows, 2.83 MB) and
#: `top_live_opportunities` (2,176 rows, 1.42 MB) of the fleet's 11-16 7:48 PM CST
#: response -- the single largest field `row_refs` still sent. The flag had FOUR
#: senders by then, and every one was surveyed, every access form plus generic row
#: consumption (`Object.keys` / `for..in` / `JSON.stringify` / spreads of a row):
#: `templates/intelligence.html` and the scripts it loads (bet_slip / watchlist
#: build their entries from DOM attributes, the portfolio POST picks named fields;
#: `ask_bar.js` reads `rationale_summary` from `/api/syndicate/query`, a different
#: endpoint), `scripts/build_cheat_sheets.py` (reads `board_contract.cards` only,
#: which never carry `rationale`), `scripts/layer2_rail_monitor_probe.py` with its
#: runner and grader, and `scripts/verify_layer2_row_parity.py`: 0 reads.
#: `scripts/watch_clamp_trigger.py` walks the payload generically but never sends
#: this flag. `tests/test_intelligence_query_diag_strip.py` re-proves it against
#: every sender on each run, and fails on a sender nobody surveyed.
_UNCONSUMED_ROW_DIAGNOSTICS = ("trace", "score_breakdown", "rationale")

#: `quote` sub-fields nothing reads. **16.1% of the wire on their own** --
#: `quote` is 33.8% of every row and these are 73% of `quote`:
#:
#:     book_prices 141.2 KB   other_sides 66.7 KB
#:     venue_basis  62.6 KB   best_any_book 58.4 KB
#:     fair_method  18.3 KB   quote_seen_age_seconds 16.7 KB   (per list, x4 lists)
#:
#: PROVEN UNREFERENCED, not grepped once and hoped. For each name, across BOTH
#: consumers (`templates/intelligence.html`, `scripts/watch_clamp_trigger.py`),
#: in every access form: `.name`, `["name"]`, bare word, and string literal --
#: all zero. AND nothing consumes `quote` generically, which is the way a field
#: gets used without ever being named: no `Object.keys(quote)`,
#: `Object.entries(quote)`, `for..in quote`, `JSON.stringify(quote)`, and no
#: `...quote` spread. All zero.
#:
#: `fair_probability` is the counter-example that made this check necessary: it
#: greps 0 in the HTML and is used 34 times in the other consumer. A single
#: grep over one file would have "proved" it droppable. It is NOT in this list.
#:
#: **A PROOF OF "UNREFERENCED" EXPIRES WHEN THE CONSUMER CHANGES** `[2026-10-02,
#: lane layer2-freshness-1h]`. `quote_seen_age_seconds` WAS on this list. The page
#: then started reading it twice -- the live "Price seen" clock (09-12) and the
#: pregame "Checked Xm ago" clock (10-02) -- and both silently fell back or went
#: blank, because this endpoint is the page's data source and stripped the field
#: before it arrived: 0 of 328 cards rendered "Checked" on the fleet 15:4xZ.
#: `tests/test_intelligence_query_payload.py` now re-proves this list against the
#: template on every run, so the next field the page starts reading fails a test
#: instead of a card.
_UNCONSUMED_QUOTE_FIELDS = (
    "book_prices",
    "other_sides",
    "venue_basis",
    "best_any_book",
    "fair_method",
    # In-play consensus clock (lane `inplay-fresh-price-loss`, 2026-12-03): read by the
    # Suggested guard and the recorder at build time, never by the page.
    "consensus_age_seconds",
)

#: `board_score_components` sub-keys the page never reads (lane board-memory-owner,
#: 2026-12-09). Measured on the fleet's served board that afternoon: the dict is
#: 1,928,537 B over 5,106 `ranked_all` rows, the third-largest row key. The page reads
#: six of its 14 keys (`value_pct`, `ev_component`, `market_move_component`,
#: `sim_component`, `book_confidence`, `freshness_factor`; intelligence.html, blotter
#: score tooltip and movement tip) and ranks by the row's own `board_score`, never
#: `components.score`. These eight appear nowhere in the template or static JS.
#: Dropped only under `SYNDICATE_QUERY_DROP_SCORE_EXTRAS` (default OFF), and re-proved
#: against the template on every run (`tests/test_score_component_extras_drop.py`).
_UNCONSUMED_SCORE_COMPONENT_FIELDS = (
    "score",
    "sim_capped",
    "movement_component",
    "movement_kind",
    "movement_term_enabled",
    "movement_capped",
    "price_reliability",
    "reliability_applied",
    # Surfaces lead 2026-12-10 (3406009fa): also unread by the template, static JS and
    # every other sender of `drop_row_diagnostics`.
    "optimizer_factor",
    "skill_reliability",
    "skill_source",
)

#: `quote` and `gate` sub-keys nothing reads, dropped under the SAME switch as the
#: score extras (surfaces lead 2026-12-10, 3406009fa; lane board-memory-owner). Measured
#: on the served board 12-10 ~00:00Z: ~178 KB of 267 KB of `quote` over 600 ranked_all
#: rows, and `gate.fair_method` 17 KB. Zero hits for each name in the template, static
#: JS, `watch_clamp_trigger.py` and the other `drop_row_diagnostics` senders
#: (cheat sheets, rail monitor probe/runner, row parity); re-proved every run by
#: `tests/test_score_component_extras_drop.py`.
_UNCONSUMED_QUOTE_EXTRA_FIELDS = (
    "fair_anchor_median_gap_pp",
    "fair_unresolved_reason",
    "fair_anchor_refusal",
    "fair_anchor_hold_pct",
    "fair_anchor_refusals",
    "fair_devig_method",
    "fair_anchor_book",
    "assumed_hold_pct",
    "suspect_stale",
    "quote_source",
    "book_age_source",
)
_UNCONSUMED_GATE_FIELDS = ("fair_method",)
SCORE_EXTRAS_DROP_ENV = "SYNDICATE_QUERY_DROP_SCORE_EXTRAS"


def _score_extras_drop_enabled() -> bool:
    return str(os.environ.get(SCORE_EXTRAS_DROP_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


#: `movement` sub-keys that are `null` on EVERY row -- 1,497 of 1,497, measured
#: 2026-09-06. Transmitting `"percent_change": null` costs ~22 B per row per
#: key and carries no information the absence of the key does not.
#:
#: SAFE BECAUSE THE CLIENT IS ALREADY undefined-TOLERANT ON EXACTLY THESE, and
#: that was checked rather than assumed -- dropping a key turns `null` into
#: `undefined`, which is only safe if nothing tests presence:
#:     :1268/:1397  `Array.isArray(movement.history)`        undefined -> false
#:     :1396/:2924  `numericValue(movement.delta)`
#:     :1403        `movement.previous_line !== undefined && ... !== null`
#: The last one checks BOTH, explicitly.
_ALL_NULL_MOVEMENT_FIELDS = (
    "delta",
    "history",
    "last_line",
    "last_updated",
    "percent_change",
    "previous_line",
)

#: Row fields that are BYTE-IDENTICAL to another field on the same row, 1,497 of
#: 1,497. Unlike everything above these ARE read (`market_key` 4, `game_pk` 1,
#: `selection` 20 references), so they are dropped as REBUILDABLE aliases and
#: declared in `_dropped_row_aliases` -- the same contract `_slim_response_aliases`
#: uses at the top level, applied per row, which is the level it never reached.
#:
#: Dropped ONLY on an exact match, per row. A row whose pair genuinely differs
#: keeps both. The failure mode is "no saving", never "wrong value".
_REBUILDABLE_ROW_ALIASES = (
    ("market_key", "market"),
    ("game_pk", "event_id"),
    ("selection", "display_name"),
)

#: Lists whose rows carry them. Named explicitly rather than walked, so a new
#: list elsewhere in the payload is NOT silently stripped by a future edit.
#:
#: **`top_live_opportunities` was missing until 2026-11-17** (lane
#: `board-query-diag-strip`, todo `#827`): measured on the fleet's 11-16 response,
#: its 2,176 rows still carried `trace` (0.47 MB), `score_breakdown` (0.83 MB), the
#: unconsumed `quote` fields, the all-null `movement` fields and the rebuildable
#: aliases, and under `row_refs` its patch was 5.2 MB of the remaining 33.1 MB.
#: No sender of this flag reads the list at all (survey above, at `rationale`).
#: The page restores its row aliases with the other lists' (`rehydrateAliases`,
#: pinned to this tuple by `tests/test_intelligence_query_diag_strip.py`).
_DIAGNOSTIC_ROW_LISTS = ("top_opportunities", "ranked_all", "recommendations", "top_live_opportunities")


def _row_diagnostics_drop_requested(payload: Any) -> bool:
    """Only drop when the caller asks. Absent means NO.

    Same reasoning as `_alias_slim_requested`: the consumers of this endpoint
    are not all in this repository, and an opt-in costs the caller one field
    and costs everyone else nothing.
    """
    if not isinstance(payload, dict):
        return False
    return _query_bool(payload.get("drop_row_diagnostics"))


def _drop_unconsumed_row_diagnostics(response: Any) -> Any:
    """Strip `_UNCONSUMED_ROW_DIAGNOSTICS` from every row list, and SAY SO.

    Declares `_dropped_row_fields` on the payload. A consumer that finds a
    field missing can then see that it was dropped deliberately and which ones
    -- rather than reading an absent key as "the server had no value", which is
    a different fact and the one that would send someone debugging upstream.
    """
    if not isinstance(response, dict):
        return response
    slim = dict(response)
    dropped = False

    aliased = False
    # ONE stripped copy per source object, for this call (lane board-memory-owner,
    # 2026-12-08). The lists share `quote` / `movement` dicts (each normaliser copies
    # its row shallowly), and the same row object can sit in two lists. Stripping each
    # object once does less work, and the lists keep SHARING the stripped copy, so
    # `encode_row_refs` (the next stage) proves those fields equal by identity instead
    # of walking them. Same bytes on the wire: the copies are equal by construction.
    # Keyed by id(), with the source object held alongside so the id stays its own.
    _rows_done: dict[int, tuple[Any, Any]] = {}
    _quotes_done: dict[int, tuple[Any, Any]] = {}
    _movements_done: dict[int, tuple[Any, Any]] = {}
    # Set forms of the tuples above: `isdisjoint` and `in` run in C.
    row_fields = frozenset(_UNCONSUMED_ROW_DIAGNOSTICS)
    extras_on = _score_extras_drop_enabled()
    quote_fields = frozenset(_UNCONSUMED_QUOTE_FIELDS) | (
        frozenset(_UNCONSUMED_QUOTE_EXTRA_FIELDS) if extras_on else frozenset()
    )
    score_fields = frozenset(_UNCONSUMED_SCORE_COMPONENT_FIELDS) if extras_on else frozenset()
    gate_fields = frozenset(_UNCONSUMED_GATE_FIELDS) if extras_on else frozenset()
    _scores_done: dict[int, tuple[Any, Any]] = {}
    _gates_done: dict[int, tuple[Any, Any]] = {}
    gate_dropped = False
    score_dropped = False

    def _strip_score(parts: dict) -> dict:
        hit = _scores_done.get(id(parts))
        if hit is not None and hit[0] is parts:
            return hit[1]
        out = {k: v for k, v in parts.items() if k not in score_fields}
        _scores_done[id(parts)] = (parts, out)
        return out

    def _strip_gate(gate: dict) -> dict:
        hit = _gates_done.get(id(gate))
        if hit is not None and hit[0] is gate:
            return hit[1]
        out = {k: v for k, v in gate.items() if k not in gate_fields}
        _gates_done[id(gate)] = (gate, out)
        return out

    def _strip_quote(quote: dict) -> dict:
        hit = _quotes_done.get(id(quote))
        if hit is not None and hit[0] is quote:
            return hit[1]
        out = {k: v for k, v in quote.items() if k not in quote_fields}
        _quotes_done[id(quote)] = (quote, out)
        return out

    def _strip_movement(movement: dict) -> dict:
        hit = _movements_done.get(id(movement))
        if hit is not None and hit[0] is movement:
            return hit[1]
        out = {
            k: v
            for k, v in movement.items()
            if not (k in _ALL_NULL_MOVEMENT_FIELDS and v is None)
        }
        _movements_done[id(movement)] = (movement, out)
        return out

    def _strip_row(row: Any) -> Any:
        nonlocal dropped, aliased
        if not isinstance(row, dict):
            return row
        hit = _rows_done.get(id(row))
        if hit is not None and hit[0] is row:
            return hit[1]
        stripped, row_dropped, row_aliased = _strip_row_once(row)
        dropped = dropped or row_dropped
        aliased = aliased or row_aliased
        _rows_done[id(row)] = (row, stripped)
        return stripped

    def _strip_row_once(row: dict) -> tuple[dict, bool, bool]:
        nonlocal score_dropped, gate_dropped
        dropped = aliased = False
        # The row is copied at most ONCE (2026-12-03; it used to be copied once per kind of
        # strip, up to four times a row on a ~6,200-row board). Same output: each step reads
        # the row as the previous steps left it.
        source = row
        if not row_fields.isdisjoint(row):
            row = {k: v for k, v in row.items() if k not in row_fields}
            dropped = True

        def _own() -> dict:
            nonlocal row
            if row is source:
                row = dict(row)
            return row

        quote = row.get("quote")
        if isinstance(quote, dict) and not quote_fields.isdisjoint(quote):
            _own()["quote"] = _strip_quote(quote)
            dropped = True
        movement = row.get("movement")
        if isinstance(movement, dict) and any(
            movement.get(k) is None for k in _ALL_NULL_MOVEMENT_FIELDS if k in movement
        ):
            _own()["movement"] = _strip_movement(movement)
            dropped = True
        if score_fields:
            parts = row.get("board_score_components")
            if isinstance(parts, dict) and not score_fields.isdisjoint(parts):
                _own()["board_score_components"] = _strip_score(parts)
                score_dropped = True
        if gate_fields:
            gate = row.get("gate")
            if isinstance(gate, dict) and not gate_fields.isdisjoint(gate):
                _own()["gate"] = _strip_gate(gate)
                gate_dropped = True
        for alias, canonical in _REBUILDABLE_ROW_ALIASES:
            if alias in row and canonical in row and row[alias] == row[canonical]:
                _own().pop(alias, None)
                aliased = True
        return row, dropped, aliased

    def _strip(rows: Any) -> Any:
        if not isinstance(rows, list):
            return rows
        return [_strip_row(row) for row in rows]

    for key in _DIAGNOSTIC_ROW_LISTS:
        if key in slim:
            slim[key] = _strip(slim.get(key))

    contract = slim.get("board_contract")
    if isinstance(contract, dict) and "cards" in contract:
        contract = dict(contract)
        contract["cards"] = _strip(contract.get("cards"))
        slim["board_contract"] = contract

    if dropped:
        slim["_dropped_row_fields"] = list(_UNCONSUMED_ROW_DIAGNOSTICS)
        slim["_dropped_quote_fields"] = list(_UNCONSUMED_QUOTE_FIELDS)
        slim["_dropped_movement_fields"] = list(_ALL_NULL_MOVEMENT_FIELDS)
    if dropped and extras_on:
        slim["_dropped_quote_fields"] = list(_UNCONSUMED_QUOTE_FIELDS) + list(_UNCONSUMED_QUOTE_EXTRA_FIELDS)
    if score_dropped:
        slim["_dropped_score_component_fields"] = list(_UNCONSUMED_SCORE_COMPONENT_FIELDS)
    if gate_dropped:
        slim["_dropped_gate_fields"] = list(_UNCONSUMED_GATE_FIELDS)
    if aliased:
        # REBUILDABLE, so it is declared as a map rather than a list: the client
        # restores `alias = row[canonical]`. Distinct key from the drops above
        # precisely because the contracts differ -- these come back, those do not.
        slim["_dropped_row_aliases"] = {a: c for a, c in _REBUILDABLE_ROW_ALIASES}
    return slim


def _row_refs_wire_payload(payload: Any, response_payload: Any) -> Any:
    """The copy to SERIALISE when the caller sent `row_refs` (lane board-query-row-refs).

    `top_opportunities`, `top_live_opportunities` and `board_contract.cards` go as
    references into `ranked_all` plus a per-row patch -- measured on the fleet's
    11-16 response, 80.3 -> 33.1 MB raw and 14.4 -> 5.7 MB gzipped. See
    `syndicate/features/shared/response_row_refs.py`.

    RETURNS A SEPARATE OBJECT, AND ONLY THE SERIALISER MAY READ IT. The debug
    fields (`candidate_count` is `len(top_opportunities)`) and the stage log keep
    reading `response_payload`, which this never mutates. Opt-in; the server's off
    switch is `SYNDICATE_QUERY_ROW_REFS=off`; absent honours the request.
    """
    from syndicate.features.shared.response_row_refs import encode_row_refs, row_refs_requested

    if not row_refs_requested(payload):
        return response_payload
    try:
        from flask import current_app

        # The provider's own setting decides the rebuilt rows' key order.
        sort_keys = bool(getattr(current_app.json, "sort_keys", True))
    except RuntimeError:  # no app context: Flask's default provider sorts
        sort_keys = True
    return encode_row_refs(response_payload, sort_keys=sort_keys)


def _alias_slim_requested(payload: Any) -> bool:
    """Only slim when the caller asks. Absent means NO.

    Dropping keys is a contract change, and the consumers of this endpoint are
    not all in this repository. An opt-in costs the caller one field and costs
    everyone else nothing.
    """
    if not isinstance(payload, dict):
        return False
    return _query_bool(payload.get("slim_aliases"))


#: Canonical rows above which the response is slimmed WHETHER OR NOT the caller
#: asked. `#632`, and this bound is measured, not chosen round.
#:
#: MEASURED 2026-09-08 on the live endpoint, one request, no `slim_aliases`:
#: **3,927 candidates -> a 64.98 MB payload carrying the SAME 3,927 rows five
#: times** (`recommendations`, `top_opportunities`, `ranked_all`, and `cards`
#: twice), built in **28.2 s**. Web's container limit is 2 GiB across 8 gunicorn
#: slots. Two such builds do not fit, and web was `oomKilled memoryLimit=2Gi`
#: minutes later. `response_compression.py` already documents this endpoint at
#: **53-67 MB per call** -- the size was known; that it can kill the container
#: was not written down.
#:
#: THE UI IS SAFE ONLY BECAUSE IT OPTS IN. `intelligenceQueryPayload` sends
#: `slim_aliases: true`. **Every other caller gets the 65 MB shape by default** --
#: including `scripts/watch_clamp_trigger.py:340`, which POSTs
#: `{"question": "show me the board"}` with no slimming on a 600 s poll. That
#: script last wrote an observation on 2026-08-16 and is NOT currently running,
#: so it is a LOADED GUN rather than today's cause -- but a default that OOMs
#: the service when used as documented is the defect either way.
#:
#: 2,500 sits above the ~2,004-row payloads the UI is measured serving and well
#: below the 3,927 that killed it.
_RESPONSE_SLIM_ROW_GUARD = 2500


def _oversized_response_rows(response: Any) -> int:
    """Canonical row count, O(1) in the lists rather than serialising.

    Serialising to measure would cost the very memory this is here to avoid.
    """
    if not isinstance(response, dict):
        return 0
    best = 0
    for key in ("top_opportunities", "ranked_all", "recommendations"):
        value = response.get(key)
        if isinstance(value, list):
            best = max(best, len(value))
    return best


def _slim_oversized_response(response: Any, *, requested: bool) -> Any:
    """Slim a dangerously large response even when the caller did not ask.

    `_slim_response_aliases` drops ONLY keys it proves are exact duplicates and
    declares each one in `_response_aliases`, so a caller can rebuild every
    dropped key -- which is what makes doing this unasked defensible. The
    contract for normal-sized payloads is untouched: below the guard, a caller
    that did not ask gets exactly what it got before.
    """
    if requested:
        return response          # already slimmed by the caller's own request
    rows = _oversized_response_rows(response)
    if rows <= _RESPONSE_SLIM_ROW_GUARD:
        return response
    slimmed = _slim_response_aliases(response)
    if isinstance(slimmed, dict) and slimmed is not response:
        # NAMED, not silent. A caller seeing fewer keys than it sent for must be
        # able to tell "the server slimmed this" from "the server had no value",
        # and a reader of the logs must be able to count how often this fires.
        slimmed["_response_slimmed_reason"] = "row_guard"
        slimmed["_response_slimmed_rows"] = rows
        print(
            f"[intelligence] RESPONSE_SLIM_GUARD rows={rows} "
            f"guard={_RESPONSE_SLIM_ROW_GUARD} dropped={sorted((slimmed.get('_response_aliases') or {}))}",
            flush=True,
        )
    return slimmed


def _versioned_query_response(response_payload: dict[str, object]) -> dict[str, object]:
    response_payload = _json_safe_value(dict(response_payload))
    payload_hash = _response_hash(dict(response_payload))
    return {
        "version": payload_hash,
        "timestamp": _server_timestamp(),
        "response_hash": payload_hash,
        "response": response_payload,
    }


_SERIALIZE_ONCE_MARK = "_syndicate_serialized_once"


def _serialize_once_enabled() -> bool:
    """Server off switch for `_versioned_query_json_response`. ABSENT IS ON.

    `SYNDICATE_QUERY_SERIALIZE_ONCE=off` (or 0/false/no) restores the old exit,
    `_versioned_query_response` + `jsonify`. The old exit produces the same bytes, so
    this switch exists for timing and as a fallback, not for correctness. On the fleet,
    env is built only at `up`, so flipping it needs a drained `down`/`up`.
    """
    raw = str(os.environ.get("SYNDICATE_QUERY_SERIALIZE_ONCE") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _client_already_holds(payload_hash: str, envelope_fields: Mapping[str, object]) -> bool:
    """True when the caller says it already holds exactly this board (lane
    surface-consistency-oversight, 2026-12-02): its `known_response_hash` equals the
    hash of the bytes we would send, AND its `known_state_last_updated` equals this
    response's `state_last_updated`. Those are the two things the page compares
    before it re-renders (`loadIntelligence`: `hasFreshPayload` / `workerStateChanged`),
    so a stub can only replace a response the page would have dropped unrendered.

    OPT-IN by the caller: a request without `known_response_hash` gets the full
    response, byte for byte as before. The board page polls every 60 s and each
    tick re-downloaded the whole board (~4-5 MB gzip) to find it unchanged.
    Never raises: any doubt sends the full response.
    """
    try:
        body = request.get_json(silent=True) if request else None
    except Exception:
        return False
    if not isinstance(body, dict) or not payload_hash:
        return False
    known_hash = str(body.get("known_response_hash") or "").strip()
    if not known_hash or known_hash != payload_hash:
        return False
    if "known_state_last_updated" not in body:
        return False
    known_state = str(body.get("known_state_last_updated") or "").strip()
    return known_state == str(envelope_fields.get("state_last_updated") or "").strip()


def _drop_by_sport_if_requested(response_payload: Any) -> Any:
    """Drop the top-level `by_sport` when the caller opts in with `drop_by_sport: true` (lane
    surface-consistency-oversight, 2026-12-03), and SAY SO (`_dropped_lists`).

    The board page never reads `by_sport`: its only mention is the alias rebuild in
    `rehydrateAliases`, which regroups `ranked_all` when the server aliased it. In the query it
    is usually NOT aliased: `drop_row_diagnostics` strips `trace` / `score_breakdown` from the
    row lists but not from `by_sport`, so the exact-partition proof fails and the whole map is
    sent. Measured on the fleet 2026-12-03 ~17:10Z: `by_sport` 31.9 MB raw / 3.19 MB gzip of a
    9.99 MB gzip response, re-sent on every 60 s poll. Opt-in, so every other sender
    (`build_cheat_sheets.py`, the rail probe, the parity verifier) is unchanged.
    """
    if not isinstance(response_payload, dict) or "by_sport" not in response_payload:
        return response_payload
    try:
        body = request.get_json(silent=True) if request else None
    except Exception:
        return response_payload
    if not isinstance(body, dict) or not _query_bool(body.get("drop_by_sport")):
        return response_payload
    slim = dict(response_payload)
    slim.pop("by_sport", None)
    aliases = slim.get("_response_aliases")
    if isinstance(aliases, dict) and "by_sport" in aliases:
        slim["_response_aliases"] = {k: v for k, v in aliases.items() if k != "by_sport"}
    slim["_dropped_lists"] = sorted(set(list(slim.get("_dropped_lists") or []) + ["by_sport"]))
    return slim


_NONFINITE_LOG_EVERY_SECONDS = 600.0
_nonfinite_logged_at = 0.0


def _log_nonfinite_paths(payload: Any) -> None:
    """At most once per 10 min per process: one `[intelligence] BOARD_NONFINITE_PATHS` line naming the fields that
    hold NaN / Infinity on the served board, so the NaN walk can be removed at its writer. Never raises."""
    global _nonfinite_logged_at
    now = time.monotonic()
    if now - _nonfinite_logged_at < _NONFINITE_LOG_EVERY_SECONDS:
        return
    _nonfinite_logged_at = now
    try:
        from syndicate.features.shared.json_safety import nonfinite_paths

        print("[intelligence] BOARD_NONFINITE_PATHS " + json.dumps(nonfinite_paths(payload), sort_keys=True), flush=True)
    except Exception:  # noqa: BLE001
        pass


def _versioned_query_json_response(
    response_payload: dict[str, object],
    envelope_fields: Mapping[str, object],
):
    """The `/api/intelligence/query` HTTP response, with the payload serialised ONCE.

    The old exit serialised the ~24 MB board payload twice
    (`findings_2026-11-17_board_query_response_cache.md`, lead a):
    - `_versioned_query_response` ran `_json_safe_value` over it and `json.dumps` of it,
      only to hash it;
    - `jsonify` then ran the app provider's `json_safe_value` walk and a second
      `json.dumps` of the same tree, to send it.

    Here the payload is walked once and dumped once with the provider's own settings.
    Those bytes are hashed for `version` / `response_hash` and spliced into the small
    envelope as `response`.

    The output is byte-identical to the old exit's. The provider's
    `json.dumps(..., sort_keys=True, separators=(",", ":"))` writes a nested value the
    same wherever it sits, and the envelope is dumped by that same provider. The
    hash is the old hash too, whenever nothing in the payload needs a JSON `default`
    (the old hash used `default=str`, the provider uses its own `_default`). When
    something does need one, `version` hashes the bytes actually sent, which is the
    more useful definition; the page compares versions only for equality
    (`intelligence.html` skips a re-render on an unchanged `response_hash`).

    Falls back to the old exit when the provider is not Flask's default kind (its dump
    settings are unknown), when it pretty-prints (debug mode; the splice assumes compact
    output), or when the switch is off.
    """
    provider = current_app.json
    response_payload = _drop_by_sport_if_requested(response_payload)
    single_pass = (
        _serialize_once_enabled()
        and isinstance(provider, DefaultJSONProvider)
        # Flask's own rule for pretty-printing a jsonify response.
        and not (provider.compact is False or (provider.compact is None and current_app.debug))
    )
    if not single_pass:
        versioned = _versioned_query_response(response_payload)
        versioned.update(envelope_fields)
        if _client_already_holds(str(versioned.get("response_hash") or ""), envelope_fields):
            versioned.pop("response", None)
            versioned["unchanged"] = True
        return jsonify(versioned)
    separators = (",", ":")
    # The NaN walk runs only when the tree holds a non-finite float (`dumps_json_safe`): the same
    # bytes, without copying ~60 MB of dicts on every poll for nothing.
    body_text, _walked = dumps_json_safe(
        response_payload,
        default=provider.default,
        ensure_ascii=provider.ensure_ascii,
        sort_keys=provider.sort_keys,
        separators=separators,
    )
    body = body_text.encode("utf-8")
    del body_text
    if _walked:
        _log_nonfinite_paths(response_payload)
    payload_hash = hashlib.sha256(body).hexdigest()
    if _client_already_holds(payload_hash, envelope_fields):
        del body
        stub: dict[str, object] = {
            "version": payload_hash,
            "timestamp": _server_timestamp(),
            "response_hash": payload_hash,
            "unchanged": True,
        }
        stub.update({k: v for k, v in envelope_fields.items() if k != "response"})
        stub_response = current_app.response_class(
            provider.dumps(stub, separators=separators).encode("utf-8") + b"\n", mimetype=provider.mimetype
        )
        setattr(stub_response, _SERIALIZE_ONCE_MARK, True)
        return stub_response
    # A placeholder string stands in for the payload while the small envelope goes
    # through the provider (NaN guard, key order and all). It is then replaced by the
    # bytes above. A uuid cannot occur in the envelope by accident, and the count
    # check below makes it impossible to splice anywhere but exactly once. The keys go
    # in the old exit's order, so the bytes match even under `sort_keys=False`.
    placeholder = f"__syndicate_serialize_once_{uuid.uuid4().hex}__"
    envelope: dict[str, object] = {
        "version": payload_hash,
        "timestamp": _server_timestamp(),
        "response_hash": payload_hash,
        "response": placeholder,
    }
    envelope.update(envelope_fields)
    if envelope.get("response") is not placeholder:
        raise ValueError("envelope_fields must not carry 'response'")
    outer = provider.dumps(envelope, separators=separators).encode("utf-8")
    token = json.dumps(placeholder).encode("utf-8")
    if outer.count(token) != 1:
        raise RuntimeError("serialize-once placeholder must occur exactly once in the envelope")
    at = outer.index(token)
    data = b"".join((outer[:at], body, outer[at + len(token):], b"\n"))
    del body
    http_response = current_app.response_class(data, mimetype=provider.mimetype)
    # Read by QUERY_STAGE_MS, so a log line says which exit ran (off != on).
    setattr(http_response, _SERIALIZE_ONCE_MARK, True)
    # Read by QUERY_STAGE_MS: whether this board held a non-finite float, so the walk ran.
    setattr(http_response, "_syndicate_nan_walked", bool(_walked))
    return http_response


def _unwrap_response_payload(payload: dict[str, object] | None) -> dict[str, object]:
    current = dict(payload or {})
    while isinstance(current.get("response"), dict) and (
        "version" in current or "timestamp" in current
    ):
        current = dict(current.get("response") or {})
    return current


def _board_headline_for_question(question: str, response_payload: dict[str, object]) -> str | None:
    headline = str(response_payload.get("headline") or "").strip()
    if headline:
        return headline

    preferences: dict[str, object] = {}
    try:
        preferences = _query_preferences(question)
    except Exception:
        preferences = {}

    intent = str(preferences.get("intent") or response_payload.get("preferences", {}).get("intent") or "").strip().lower()
    if intent == "parlay":
        return "The Syndicate parlay builder"
    if intent == "live_bets":
        return "The Syndicate live board brief"
    if intent == "pregame_bets":
        return "The Syndicate pregame board brief"

    requested_markets = preferences.get("requested_markets") if isinstance(preferences.get("requested_markets"), list) else []
    if requested_markets:
        first_market = str(requested_markets[0] or "").strip().lower()
        if first_market:
            return f"The Syndicate {first_market} board"

    requested_subjects = preferences.get("requested_subjects") if isinstance(preferences.get("requested_subjects"), list) else []
    if bool(preferences.get("comparison_requested")) and len(requested_subjects) >= 2:
        first_subject = " ".join(part.capitalize() for part in str(requested_subjects[0]).split())
        second_subject = " ".join(part.capitalize() for part in str(requested_subjects[1]).split())
        if first_subject and second_subject:
            return f"The Syndicate comparison: {first_subject} vs {second_subject}"

    return "The Syndicate brief"


def _parsed_request_for_question(question: str, payload: dict[str, object]) -> dict[str, object]:
    try:
        preferences = dict(_query_preferences(
            question,
            mode=payload.get("mode"),
            sport=payload.get("sport"),
            limit=payload.get("limit"),
            timing=payload.get("timing"),
            include_props=payload.get("include_props"),
            include_games=payload.get("include_games"),
        ))
        parsed_request = dict(_parlay_request_summary(preferences))
    except Exception:
        parsed_request = {}
    if question and not parsed_request.get("question"):
        parsed_request["question"] = question
    return parsed_request


def _is_board_response(payload: dict[str, object] | None) -> bool:
    current = dict(payload or {})
    if not current:
        return False
    if any(key in current for key in ("top_opportunities", "by_sport", "portfolio", "parlays")):
        return True
    analysis = current.get("analysis") if isinstance(current.get("analysis"), dict) else None
    if isinstance(analysis, dict) and any(key in analysis for key in ("recommendations", "picks", "top_live_opportunities", "parlays", "portfolio")):
        return True
    return False


def _response_has_content(payload: dict[str, object] | None) -> bool:
    current = dict(payload or {})
    if not current:
        return False
    if _response_candidate_count(current) > 0:
        return True
    for key in ("top_opportunities", "by_sport", "portfolio", "parlays"):
        value = current.get(key)
        if isinstance(value, dict) and value:
            return True
        if isinstance(value, list) and value:
            return True
    analysis = current.get("analysis") if isinstance(current.get("analysis"), dict) else None
    if isinstance(analysis, dict):
        for key in ("recommendations", "picks", "top_live_opportunities", "parlays", "portfolio"):
            value = analysis.get(key)
            if isinstance(value, dict) and value:
                return True
            if isinstance(value, list) and value:
                return True
    return False


def _response_has_board_content(payload: dict[str, object] | None) -> bool:
    current = dict(payload or {})
    if not current:
        return False
    if _response_candidate_count(current) <= 0:
        return False
    candidate_pool = current.get("candidate_pool") if isinstance(current.get("candidate_pool"), dict) else None
    if isinstance(candidate_pool, dict):
        candidates = candidate_pool.get("candidates")
        if isinstance(candidates, list) and any(isinstance(item, dict) for item in candidates):
            return True
    candidates = current.get("candidates")
    if isinstance(candidates, list) and any(isinstance(item, dict) for item in candidates):
        return True
    for key in ("top_opportunities", "recommendations"):
        value = current.get(key)
        if isinstance(value, list) and any(isinstance(item, dict) for item in value):
            return True
    analysis = current.get("analysis") if isinstance(current.get("analysis"), dict) else None
    if isinstance(analysis, dict):
        for key in ("recommendations", "top_live_opportunities"):
            value = analysis.get(key)
            if isinstance(value, list) and any(isinstance(item, dict) for item in value):
                return True
    board_contract = current.get("board_contract") if isinstance(current.get("board_contract"), dict) else None
    if isinstance(board_contract, dict):
        for key in ("top_overall", "live", "pregame"):
            value = board_contract.get(key)
            if isinstance(value, list) and any(isinstance(item, dict) for item in value):
                return True
    return False


def _status_candidate_count_from_response(payload: dict[str, object] | None) -> int:
    current = dict(payload or {})
    board_candidate_count = current.get("candidate_count")
    if isinstance(board_candidate_count, int) and board_candidate_count >= 0:
        return board_candidate_count

    candidate_pool = current.get("candidate_pool") if isinstance(current.get("candidate_pool"), dict) else None
    if isinstance(candidate_pool, dict):
        candidate_count = candidate_pool.get("candidate_count")
        if isinstance(candidate_count, int) and candidate_count >= 0:
            return candidate_count
        candidates = candidate_pool.get("candidates")
        if isinstance(candidates, list):
            return len([candidate for candidate in candidates if isinstance(candidate, Mapping)])

    candidates = current.get("candidates")
    if isinstance(candidates, list):
        return len([candidate for candidate in candidates if isinstance(candidate, Mapping)])

    top_opportunities = current.get("top_opportunities")
    if isinstance(top_opportunities, list):
        return len([opportunity for opportunity in top_opportunities if isinstance(opportunity, Mapping)])

    analysis = current.get("analysis") if isinstance(current.get("analysis"), dict) else None
    if isinstance(analysis, dict):
        recommendations = analysis.get("recommendations")
        if isinstance(recommendations, list):
            return len([recommendation for recommendation in recommendations if isinstance(recommendation, dict)])

    return 0


def _response_contains_unhydrated_live_items(payload: dict[str, object] | None) -> bool:
    current = dict(payload or {})
    sources: list[dict[str, object]] = []

    for key in ("top_opportunities", "recommendations"):
        items = current.get(key)
        if isinstance(items, list):
            sources.extend(item for item in items if isinstance(item, dict))

    analysis = current.get("analysis") if isinstance(current.get("analysis"), dict) else None
    if isinstance(analysis, dict):
        for key in ("recommendations", "top_live_opportunities"):
            items = analysis.get(key)
            if isinstance(items, list):
                sources.extend(item for item in items if isinstance(item, dict))

    for item in sources:
        status_text = " ".join(
            str(part or "").strip().lower()
            for part in (
                item.get("status_display"),
                item.get("status_context"),
                item.get("game_state"),
            )
        )
        if not (
            bool(item.get("is_live"))
            or "live" in status_text
            or "in progress" in status_text
        ):
            continue
        has_live_projection = item.get("live_projection") is not None and str(item.get("live_projection") or item.get("liveProjection") or "").strip() not in {"", "-"}
        has_actual = item.get("actual") is not None
        live_state = item.get("live_state") if isinstance(item.get("live_state"), dict) else {}
        has_live_state = bool(live_state) and any(bool(live_state.get(key)) for key in ("in_progress", "final", "period", "clock", "players", "boxscore"))
        if not has_actual and not has_live_projection and not has_live_state:
            return True
    return False


def _response_selected_date(payload: dict[str, object] | None) -> str | None:
    current = dict(payload or {})
    for key in ("selected_date", "date"):
        value = str(current.get(key) or "").strip()
        if value:
            return value
    for container in (
        current.get("response") if isinstance(current.get("response"), dict) else None,
        current.get("analysis") if isinstance(current.get("analysis"), dict) else None,
    ):
        if not isinstance(container, dict):
            continue
        for key in ("selected_date", "date"):
            value = str(container.get(key) or "").strip()
            if value:
                return value
        evaluation_record = container.get("evaluation_record") if isinstance(container.get("evaluation_record"), dict) else None
        if isinstance(evaluation_record, dict):
            artifact_metadata = evaluation_record.get("artifact_metadata") if isinstance(evaluation_record.get("artifact_metadata"), dict) else None
            if isinstance(artifact_metadata, dict):
                for key in ("selected_date", "date"):
                    value = str(artifact_metadata.get(key) or "").strip()
                    if value:
                        return value
                manifest_summary = artifact_metadata.get("manifest_summary") if isinstance(artifact_metadata.get("manifest_summary"), dict) else None
                if isinstance(manifest_summary, dict):
                    for key in ("selected_date", "date"):
                        value = str(manifest_summary.get(key) or "").strip()
                        if value:
                            return value
    return None


def _response_age_seconds(payload: dict[str, object] | None) -> float | None:
    current = dict(payload or {})
    for key in ("last_updated", "updated_at", "computed_at", "latestComputedAt", "timestamp"):
        raw_value = str(current.get(key) or "").strip()
        if not raw_value:
            continue
        normalized = raw_value.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except Exception:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds())
    return None


def _response_item_latest_timestamp(item: dict[str, object] | None) -> datetime | None:
    current = dict(item or {})
    candidates: list[str] = []
    for key in ("last_updated", "updated_at", "computed_at", "latestComputedAt", "timestamp", "generated_at", "odds_refreshed_at"):
        value = str(current.get(key) or "").strip()
        if value:
            candidates.append(value)

    movement = current.get("movement") if isinstance(current.get("movement"), dict) else None
    if isinstance(movement, dict):
        for key in ("last_updated", "updated_at", "computed_at", "timestamp", "generated_at"):
            value = str(movement.get(key) or "").strip()
            if value:
                candidates.append(value)

    movement_history = current.get("movement_history") if isinstance(current.get("movement_history"), list) else None
    if isinstance(movement_history, list) and movement_history:
        tail = movement_history[-1] if isinstance(movement_history[-1], dict) else None
        if isinstance(tail, dict):
            for key in ("timestamp", "last_updated", "updated_at", "computed_at", "generated_at"):
                value = str(tail.get(key) or "").strip()
                if value:
                    candidates.append(value)

    parsed_values: list[datetime] = []
    for raw_value in candidates:
        normalized = raw_value.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except Exception:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        parsed_values.append(parsed.astimezone(timezone.utc))
    if not parsed_values:
        return None
    return max(parsed_values)


def _response_has_live_hydration(item: dict[str, object] | None) -> bool:
    current = dict(item or {})
    live_projection = current.get("live_projection") if current.get("live_projection") is not None else current.get("liveProjection")
    actual = current.get("actual")
    if actual is not None:
        return True
    if live_projection is not None and str(live_projection).strip() not in {"", "-"}:
        return True
    live_state = current.get("live_state") if isinstance(current.get("live_state"), dict) else None
    if isinstance(live_state, dict) and bool(live_state):
        return any(
            bool(live_state.get(key))
            for key in ("in_progress", "final", "period", "clock", "players", "boxscore")
        )
    return False


def _recommendation_sources(response_payload: dict[str, object] | None) -> list[dict[str, object]]:
    # Referenced by _board_response_needs_refresh below for a long time
    # without ever being defined anywhere in this repo -- every call site
    # wrapped it in a bare try/except, so live-vs-pregame freshness
    # classification always silently saw an empty list. Checks every shape a
    # response can take (top-level, nested under "response", or nested under
    # "analysis") since callers pass all three across this file.
    current = dict(response_payload or {})
    nested = current.get("response") if isinstance(current.get("response"), dict) else {}
    analysis = current.get("analysis") if isinstance(current.get("analysis"), dict) else (nested.get("analysis") if isinstance(nested.get("analysis"), dict) else {})
    sources: list[dict[str, object]] = []
    for container in (current, nested, analysis):
        if not isinstance(container, dict):
            continue
        for key in ("recommendations", "top_opportunities"):
            value = container.get(key)
            if isinstance(value, list):
                sources.extend(item for item in value if isinstance(item, dict))
    return sources


def _board_response_needs_refresh(
    request_payload: dict[str, object],
    response_payload: dict[str, object] | None,
    *,
    live_freshness_seconds: float = 45.0,
    pregame_freshness_seconds: float = 300.0,
) -> bool:
    if not _response_has_content(response_payload):
        return True
    if _response_contains_unhydrated_live_items(response_payload):
        return True
    request_date = str(request_payload.get("date") or request_payload.get("selected_date") or "").strip()
    response_date = _response_selected_date(response_payload)
    if request_date and response_date and request_date != response_date:
        return True

    response_age_seconds = _response_age_seconds(response_payload)
    try:
        sources = _recommendation_sources(response_payload)
    except Exception:
        sources = []

    live_sources = [item for item in sources if isinstance(item, dict) and _recommendation_lane(item) == "live"]
    if live_sources:
        live_event_ids = {
            str(item.get("event_id") or item.get("game_id") or "").strip()
            for item in live_sources
            if str(item.get("event_id") or item.get("game_id") or "").strip()
        }
        if not live_event_ids:
            return True
        hydrated_live_sources = [item for item in live_sources if _response_has_live_hydration(item)]
        if not hydrated_live_sources:
            return True
        if response_age_seconds is not None and response_age_seconds > float(live_freshness_seconds):
            return True
        latest_signal = max(
            (timestamp for item in live_sources if (timestamp := _response_item_latest_timestamp(item)) is not None),
            default=None,
        )
        if latest_signal is not None:
            latest_signal_age = max(0.0, (datetime.now(timezone.utc) - latest_signal).total_seconds())
            if latest_signal_age > float(live_freshness_seconds):
                return True
        return False

    if response_age_seconds is not None and response_age_seconds > float(pregame_freshness_seconds):
        return True
    return False


def _response_needs_refresh(request_payload: dict[str, object], response_payload: dict[str, object] | None, *, freshness_seconds: float = 90.0) -> bool:
    _ = freshness_seconds
    return _board_response_needs_refresh(request_payload, response_payload)


def _response_unsafe_to_display(request_payload: dict[str, object], response_payload: dict[str, object] | None) -> bool:
    # Narrower than _response_needs_refresh: that answers "should a fresh
    # compute be triggered" (age, live-hydration completeness, date match --
    # all reasonable reasons to refresh in the background). This answers a
    # different question -- "would showing this response actively mislead
    # the viewer" -- so intelligence_home can serve a merely-aged, same-date
    # pregame board (strictly better than an empty page while a post-deploy
    # compute cycle catches up, which can take several minutes before any
    # fresh state has been persisted) while still refusing to show a
    # different date's picks as if they were today's, or a live game's
    # odds/state without proper hydration (which can be badly wrong
    # mid-game, not just stale).
    if _response_contains_unhydrated_live_items(response_payload):
        return True
    request_date = str(request_payload.get("date") or request_payload.get("selected_date") or "").strip()
    response_date = _response_selected_date(response_payload)
    return bool(request_date and response_date and request_date != response_date)


def _load_canonical_board_response(payload: dict[str, object]) -> tuple[dict[str, object] | None, str]:
    # Migration step 3 (intelligence-state rebuild plan): tried first in
    # _cached_intelligence_response_with_source below, behind
    # SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE. Falls through to the
    # existing multi-layer cascade (unchanged) whenever the flag is off or
    # this read misses -- so with the flag off (the default) this is a
    # no-op and behavior is identical to before this function existed.
    #
    # Also computed (but never served) when only the shadow-compare flag is
    # on -- that's what lets _cached_intelligence_response_with_source below
    # log a canonical-vs-legacy diff during the validation window without
    # actually switching what gets served.
    if not (canonical_board_state_enabled() or canonical_board_state_shadow_compare_enabled()):
        return None, "canonical_disabled"
    requested_date = str(payload.get("date") or payload.get("selected_date") or "").strip()
    state = read_intelligence_board_state(requested_date) if requested_date else read_latest_intelligence_board_state()
    if not isinstance(state, dict):
        return None, "canonical_miss"
    requested_sport = str(payload.get("sport") or "all").strip().lower() or "all"
    covered_sports = state.get("covered_sports") if isinstance(state.get("covered_sports"), list) else []
    # Direct membership check against the canonical state's own
    # covered_sports list, in place of the legacy cascade's
    # _response_has_sport_data guessing (which infers sport coverage from
    # whatever candidates happen to be present, since the legacy
    # board_snapshot/intelligence_state artifacts never recorded which
    # sports a cycle actually considered).
    if requested_sport != "all" and requested_sport not in covered_sports:
        return None, "canonical_miss"
    raw_limit = payload.get("limit")
    try:
        limit_value = int(raw_limit) if raw_limit is not None and str(raw_limit).strip() else None
    except Exception:
        limit_value = None
    sliced = slice_intelligence_board_state_for_request(state, sport=requested_sport, limit=limit_value)
    response = dict(sliced)
    response.setdefault("ok", True)
    response["selected_date"] = state.get("selected_date")
    response.setdefault("candidate_count", state.get("candidate_count"))
    response.setdefault("board_contract", state.get("board_contract"))
    if not _is_board_response(response) or not _response_has_board_content(response):
        return None, "canonical_miss"
    return _hydrate_board_response_payload(response), "canonical_board_state"


def _cached_intelligence_response_from_legacy_cascade(payload: dict[str, object], *, force_refresh: bool = True) -> tuple[dict[str, object] | None, str]:
    cached_response = read_latest_intelligence_state_response(payload, force_refresh=force_refresh, allow_latest_fallback=False)
    if _is_board_response(cached_response) and _response_has_board_content(cached_response) and not _response_needs_refresh(payload, cached_response):
        return _hydrate_board_response_payload(cached_response), "worker"
    board_snapshot_response = read_latest_intelligence_board_snapshot_response(payload, force_refresh=force_refresh)
    if _is_board_response(board_snapshot_response) and _response_has_board_content(board_snapshot_response) and not _response_needs_refresh(payload, board_snapshot_response):
        return _hydrate_board_response_payload(board_snapshot_response), "board_snapshot"
    question_text = str(payload.get("question") or "").strip().lower()
    if question_text == DEFAULT_QUESTION.lower() and not str(payload.get("date") or payload.get("selected_date") or "").strip():
        latest_board_snapshot = read_latest_intelligence_board_snapshot_response(None, force_refresh=force_refresh)
        if _is_board_response(latest_board_snapshot) and _response_has_board_content(latest_board_snapshot):
            return _hydrate_board_response_payload(latest_board_snapshot), "board_snapshot_latest"
    return None, "fallback"


def _log_canonical_board_state_shadow_diff(
    payload: dict[str, object],
    *,
    canonical_response: dict[str, object] | None,
    canonical_source: str,
    served_response: dict[str, object] | None,
    served_source: str,
) -> None:
    # Best-effort/never-raises: this is purely an observability aid for the
    # migration step 4 validation window, watched via logs while the legacy
    # cascade still serves every real request. A logging bug here must never
    # be able to affect what a user actually sees.
    try:
        canonical_count = _status_candidate_count_from_response(canonical_response)
        served_count = _status_candidate_count_from_response(served_response)

        def _names(response: dict[str, object] | None) -> set[str]:
            items = (response or {}).get("top_opportunities")
            if not isinstance(items, list):
                return set()
            return {str(item.get("name") or "").strip() for item in items if isinstance(item, dict) and item.get("name")}

        canonical_names = _names(canonical_response)
        served_names = _names(served_response)
        _LOGGER.info(
            "CANONICAL_BOARD_STATE_SHADOW_DIFF",
            extra={
                "requested_date": str(payload.get("date") or payload.get("selected_date") or "").strip() or None,
                "requested_sport": str(payload.get("sport") or "all").strip().lower() or "all",
                "canonical_source": canonical_source,
                "served_source": served_source,
                "served_is_canonical": served_source == canonical_source and canonical_response is not None,
                "canonical_candidate_count": canonical_count,
                "served_candidate_count": served_count,
                "candidate_count_delta": canonical_count - served_count,
                "names_only_in_canonical": sorted(name for name in (canonical_names - served_names) if name),
                "names_only_in_served": sorted(name for name in (served_names - canonical_names) if name),
            },
        )
    except Exception:
        _LOGGER.exception("CANONICAL_BOARD_STATE_SHADOW_DIFF_FAILED")


def _cached_intelligence_response_with_source(payload: dict[str, object], *, force_refresh: bool = True) -> tuple[dict[str, object] | None, str]:
    canonical_response, canonical_source = _load_canonical_board_response(payload)
    canonical_fresh = canonical_response is not None and not _response_needs_refresh(payload, canonical_response)
    shadow_compare = canonical_board_state_shadow_compare_enabled()

    if canonical_board_state_enabled() and canonical_fresh:
        if shadow_compare:
            _log_canonical_board_state_shadow_diff(
                payload,
                canonical_response=canonical_response,
                canonical_source=canonical_source,
                served_response=canonical_response,
                served_source=canonical_source,
            )
        return canonical_response, canonical_source

    legacy_response, legacy_source = _cached_intelligence_response_from_legacy_cascade(payload, force_refresh=force_refresh)
    if shadow_compare:
        _log_canonical_board_state_shadow_diff(
            payload,
            canonical_response=canonical_response if canonical_fresh else None,
            canonical_source=canonical_source if canonical_fresh else "canonical_miss",
            served_response=legacy_response,
            served_source=legacy_source,
        )
    return legacy_response, legacy_source


def _cached_intelligence_response(payload: dict[str, object]) -> dict[str, object] | None:
    cached_response, _ = _cached_intelligence_response_with_source(payload)
    return cached_response


def _compute_intelligence_response(payload: dict[str, object], *, source: str = "query_api") -> dict[str, object] | None:
    # Imported here, not at module load, so this always sees whatever object
    # pipeline.intelligence_state._INTELLIGENCE_STATE_SERVICE currently names
    # -- a top-level `from ... import _INTELLIGENCE_STATE_SERVICE` would bind
    # the name ONCE at blueprint-import time, silently ignoring any later
    # `patch("pipeline.intelligence_state._INTELLIGENCE_STATE_SERVICE", ...)`
    # (tests need real isolation here; ops.py's admin candidate-trace debug
    # endpoint already imports it the same lazy way for this exact reason).
    from pipeline.intelligence_state import _INTELLIGENCE_STATE_SERVICE

    try:
        read_latest_intelligence_state_response(payload, force_refresh=False, allow_latest_fallback=False)
        computed_response = _INTELLIGENCE_STATE_SERVICE._compute_response(
            {
                "question": str(payload.get("question") or "").strip(),
                "date": str(payload.get("date") or payload.get("selected_date") or central_today_iso()).strip() or central_today_iso(),
                "mode": str(payload.get("mode") or "").strip() or None,
                "sport": str(payload.get("sport") or "").strip() or None,
                "game_state": str(payload.get("game_state") or "").strip() or None,
                "limit": payload.get("limit"),
                "timing": str(payload.get("timing") or "").strip() or None,
                "include_props": payload.get("include_props"),
                "include_games": payload.get("include_games"),
                "policy": str(payload.get("policy") or "").strip() or None,
            },
            force_refresh=True,
        )
        if not isinstance(computed_response, dict):
            return None
        state_payload = dict(computed_response)
        state_payload["candidate_count"] = len(state_payload.get("recommendations") or [])
        response = dict(state_payload)
        # _compute_response returns board state, which has never carried
        # parsed_request -- so the query API stopped reporting how it interpreted
        # the question (risk profile, requested sports/subjects, parlay shape).
        # _parsed_request_for_question exists precisely for this and was dead
        # code: defined, never called. Real consumer impact, not just tests --
        # ask_the_syndicate_adapter.py:171 reads parsed_request off this result
        # and was silently getting {}.
        #
        # Set before the "response" copy below, so the nested alias carries it
        # too; callers read either shape.
        if not isinstance(response.get("parsed_request"), dict):
            # _parsed_request_for_question builds the UI-facing summary shape
            # (timing/board_scope/chips/sports/etc, see _parlay_request_summary)
            # -- this is always the base. The engine's OWN parsed_request
            # (run_intelligence_query's final_response["parsed_request"]) is a
            # different, raw-preferences shape with none of those display
            # fields, but its requested_subjects/requested_markets ARE
            # resolved against the real candidate pool and can't be
            # reproduced by re-parsing the question text alone (#74) -- so
            # overlay just those two fields when the engine actually
            # resolved something, rather than replacing the whole dict
            # wholesale (confirmed live 2026-07-28: wholesale replacement
            # silently dropped timing/sports/chips from every query response,
            # since the engine's dict never carried them in the first place).
            analysis_payload = response.get("analysis") if isinstance(response.get("analysis"), dict) else {}
            analysis_parsed = analysis_payload.get("parsed_request") if isinstance(analysis_payload.get("parsed_request"), dict) else None
            parsed_request = _parsed_request_for_question(
                str(payload.get("question") or "").strip(),
                payload,
            )
            if isinstance(analysis_parsed, dict):
                for engine_field in ("requested_subjects", "requested_markets"):
                    engine_value = analysis_parsed.get(engine_field)
                    if engine_value:
                        parsed_request[engine_field] = engine_value
            response["parsed_request"] = parsed_request
        response.setdefault("ok", True)
        response.setdefault("response", dict(response))
        response.setdefault(
            "board_contract",
            {
                "schema": "intelligence_board_v1",
                "top_overall": [],
                "by_sport": {},
                "live": [],
                "pregame": [],
                "portfolio": {},
                "parlays": [],
            },
        )
        # Every cached read path hydrates before returning (see
        # _cached_intelligence_response_with_source) -- a fresh compute must
        # too, or top-level parlays/recommendations/portfolio only exist on
        # the nested analysis and the two branches serve different shapes.
        response = _hydrate_board_response_payload(response)
        _attach_intelligence_response_aliases(response)
        global LAST_RESULT
        LAST_RESULT = dict(response.get("response") or response.get("analysis") or {})
        versioned_response = _versioned_query_response(response)
        versioned_response.update(_debug_state_fields(response, source=source))
        versioned_response["selected_date"] = str(payload.get("date") or payload.get("selected_date") or central_today_iso()).strip() or central_today_iso()
        return versioned_response
    except Exception:
        _LOGGER.exception("BETTING_BOARD_REFRESH_FAILURE")
        return None


# The row lists a board response can carry. Named explicitly rather than
# discovered by walking the payload: a loose "does it look like a row?" walk
# over this response descends into every nested quote and alternatives entry and
# reported 101,648 "rows" for a 150-row board, which is how you end up
# annotating a price as if it were an opportunity.
_BOARD_ROW_LIST_KEYS = (
    "recommendations",
    "top_opportunities",
    "top_live_opportunities",
    "ranked_all",
)


def _regate_board_rows(payload: dict[str, object]) -> None:
    """Re-run the eligibility gate over every row, at SERVE time (#245).

    This is what removes the need for the board's client-side copy of the
    staleness rule. `board_lane` is stamped during enrichment, but a candidate
    pool can be republished from cache for a long time -- measured: capture age
    pinned at 7,806s across four polls eight minutes apart -- so a lane decided
    at build time can be badly out of date by the time anyone reads it. The gate
    is a pure function over the row, so running it again here costs nothing and
    means the answer is always current as of the request.

    Mutates in place, over explicitly named lists, including the duplicated
    `response.*` copies. Never raises.
    """
    try:
        from syndicate.features.shared.opportunity_gate import annotate

        seen: list[dict[str, object]] = []
        for container in (payload, payload.get("response") if isinstance(payload.get("response"), dict) else {}):
            if not isinstance(container, dict):
                continue
            for key in _BOARD_ROW_LIST_KEYS:
                rows = container.get(key)
                if isinstance(rows, list):
                    seen.extend(row for row in rows if isinstance(row, dict))
            by_sport = container.get("by_sport")
            if isinstance(by_sport, dict):
                for rows in by_sport.values():
                    if isinstance(rows, list):
                        seen.extend(row for row in rows if isinstance(row, dict))
        for row in seen:
            annotate(row)
    except Exception:
        return


def _stamp_live_buyer(response_payload: dict[str, object]) -> dict[str, object]:
    """The live buyer's verdict on every pick card (`live_verdict.stamp_board_payload`, #861 step 3b).

    One cached read per shortlist date the board covers (60 s per process); copy-on-write, so the cached board
    response is never mutated. Display only: a failure serves the board without the tag.
    """
    try:
        from syndicate.features.shared.timezone import central_today_iso
        from syndicate.features.shared import live_verdict

        dates = [str(d) for d in (response_payload.get("dates_covered") or []) if d] or [central_today_iso()]
        return live_verdict.stamp_board_payload(response_payload, dates)
    except Exception as exc:  # noqa: BLE001
        print(f"[live_verdict] BOARD_STAMP_FAILED error={type(exc).__name__}: {str(exc)[:160]}", flush=True)
        return response_payload


def _hydrate_board_response_payload(response_payload: dict[str, object] | None) -> dict[str, object]:
    current = dict(response_payload or {})
    nested = current.get("response") if isinstance(current.get("response"), dict) else {}
    nested = dict(nested or {})


    def _copy_items(key: str) -> list[dict[str, object]]:
        items = nested.get(key) if isinstance(nested.get(key), list) else []
        return [dict(item) for item in items if isinstance(item, dict)]

    if not isinstance(current.get("top_opportunities"), list) or not current.get("top_opportunities"):
        nested_top = _copy_items("top_opportunities")
        nested_recommendations = _copy_items("recommendations")
        if nested_top:
            current["top_opportunities"] = nested_top
        elif nested_recommendations:
            current["top_opportunities"] = nested_recommendations

    if not isinstance(current.get("top_opportunities"), list) or not current.get("top_opportunities"):
        current_recommendations = current.get("recommendations") if isinstance(current.get("recommendations"), list) else []
        normalized_current_recommendations = [dict(item) for item in current_recommendations if isinstance(item, dict)]
        if normalized_current_recommendations:
            current["top_opportunities"] = normalized_current_recommendations

    if not isinstance(current.get("top_opportunities"), list) or not current.get("top_opportunities"):
        analysis = current.get("analysis") if isinstance(current.get("analysis"), dict) else None
        if isinstance(analysis, dict):
            analysis_recommendations = analysis.get("recommendations")
            if isinstance(analysis_recommendations, list):
                normalized_recommendations = [dict(item) for item in analysis_recommendations if isinstance(item, dict)]
                if normalized_recommendations:
                    current["top_opportunities"] = normalized_recommendations
                    if isinstance(nested, dict) and (not isinstance(nested.get("top_opportunities"), list) or not nested.get("top_opportunities")):
                        nested["top_opportunities"] = list(normalized_recommendations)

    if not isinstance(current.get("recommendations"), list) or not current.get("recommendations"):
        nested_recommendations = _copy_items("recommendations")
        if nested_recommendations:
            current["recommendations"] = nested_recommendations

    if not isinstance(current.get("top_live_opportunities"), list) or not current.get("top_live_opportunities"):
        nested_live = _copy_items("top_live_opportunities")
        if nested_live:
            current["top_live_opportunities"] = nested_live

    if not isinstance(current.get("parlays"), list) or not current.get("parlays"):
        nested_parlays = _copy_items("parlays")
        if nested_parlays:
            current["parlays"] = nested_parlays

    if not isinstance(current.get("portfolio"), dict) or not current.get("portfolio"):
        nested_portfolio = nested.get("portfolio") if isinstance(nested.get("portfolio"), dict) else {}
        if nested_portfolio:
            current["portfolio"] = dict(nested_portfolio)

    if not isinstance(current.get("structured_response"), dict) or not current.get("structured_response"):
        nested_structured = nested.get("structured_response") if isinstance(nested.get("structured_response"), dict) else {}
        if not nested_structured:
            nested_analysis = nested.get("analysis") if isinstance(nested.get("analysis"), dict) else {}
            nested_structured = nested_analysis.get("structured_response") if isinstance(nested_analysis.get("structured_response"), dict) else {}
        if nested_structured:
            current["structured_response"] = dict(nested_structured)

    if not isinstance(current.get("recommendation_history"), dict) or not current.get("recommendation_history"):
        nested_history = nested.get("recommendation_history") if isinstance(nested.get("recommendation_history"), dict) else {}
        if nested_history:
            current["recommendation_history"] = dict(nested_history)

    if not isinstance(current.get("portfolio_tracking"), dict) or not current.get("portfolio_tracking"):
        nested_tracking = nested.get("portfolio_tracking") if isinstance(nested.get("portfolio_tracking"), dict) else {}
        if nested_tracking:
            current["portfolio_tracking"] = dict(nested_tracking)

    if not isinstance(current.get("portfolio_events"), dict) or not current.get("portfolio_events"):
        nested_events = nested.get("portfolio_events") if isinstance(nested.get("portfolio_events"), dict) else {}
        if nested_events:
            current["portfolio_events"] = dict(nested_events)

    if not isinstance(current.get("portfolio_event_records"), list) or not current.get("portfolio_event_records"):
        nested_records = nested.get("portfolio_event_records") if isinstance(nested.get("portfolio_event_records"), list) else []
        if nested_records:
            current["portfolio_event_records"] = [dict(item) for item in nested_records if isinstance(item, dict)]

    if not isinstance(current.get("board_contract"), dict) or not current.get("board_contract"):
        try:
            current["board_contract"] = build_intelligence_board_contract(current)
        except Exception:
            current.setdefault("board_contract", {"schema": "intelligence_board_v1", "waterfall": []})

    if not isinstance(current.get("boardContract"), dict) or not current.get("boardContract"):
        current["boardContract"] = dict(current.get("board_contract") or {})

    _refresh_live_columns_from_artifact(current)

    # #245: the gate is the LAST word on which lane a row is in, and it runs
    # here so the answer is current as of this request rather than as of
    # whenever the pool was last built.
    _regate_board_rows(current)
    # TEAM LOGOS on every row (user 2026-10-08 item 8, lane
    # layer2-board-ui-redesign): `home_logo` / `away_logo` from the committed
    # ESPN branding snapshots, read once per process -- dictionary lookups here,
    # no network. Measured on the 10-08 board: 5,199 of 5,200 rows resolve.
    # Every row list gets the same deterministic stamp, so the embed's
    # exact-match row references (`_slim_embedded_board_payload`) still hold.
    # `by_sport` INCLUDED: it was left out on 10-08, so its exact match against
    # `ranked_all` failed on every request and the `/` embed shipped the board
    # twice -- measured 2026-10-09 on the fleet, 25.4 MB of a 49.8 MB page for a
    # key the page never reads (lane home-embed-by-sport-dedupe).
    try:
        from syndicate.features.shared.team_logos import stamp_row_logos

        for key in ("ranked_all", "top_opportunities", "recommendations"):
            stamp_row_logos(current.get(key))
        by_sport = current.get("by_sport")
        if isinstance(by_sport, dict):
            for rows in by_sport.values():
                stamp_row_logos(rows)
    except Exception as exc:  # noqa: BLE001 -- a logo must never break the board
        print(f"[team_logos] STAMP_FAILED {type(exc).__name__}: {exc}", flush=True)
    _null_nonfinite_row_lines(current)
    return current


def _null_nonfinite_row_lines(payload: dict[str, object]) -> None:
    """A row's `line` that is NaN / Infinity becomes None, in place, before the response is dumped.

    Measured 2026-12-05 (`BOARD_NONFINITE_PATHS`, fleet web.log 16:03Z and 16:07Z): the ONLY non-finite floats on the
    served board were `line` on 22 `ranked_all` rows (18 NBA, 4 NHL), and their copies in `by_sport`. Each one made
    `dumps_json_safe` fall back to walking and copying the whole ~30-60 MB tree on every poll (`nan_walk` true on 12
    of 12). The walk wrote `null` for them anyway, so the served bytes are the same; only the walk goes. Idempotent
    on a cached row, like the logo stamp above. Never raises. The writer of the NaN is the board build's (lead).
    """
    try:
        lists = [payload.get(key) for key in ("ranked_all", "top_opportunities", "recommendations", "top_live_opportunities")]
        by_sport = payload.get("by_sport")
        if isinstance(by_sport, dict):
            lists.extend(by_sport.values())
        # 2026-12-05 16:2xZ, after the rows were nulled: the walk still ran, on
        # `_response_row_refs.board_contract.cards.patch[].line` (22). The contract's cards are separate copies, so
        # the NaN survived there and, NaN != NaN, surfaced as a patch against each nulled row.
        contract = payload.get("board_contract")
        if isinstance(contract, dict):
            lists.append(contract.get("cards"))
        for rows in lists:
            if not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict):
                    line = row.get("line")
                    if isinstance(line, float) and not math.isfinite(line):
                        row["line"] = None
    except Exception:  # noqa: BLE001
        return


# Only the two columns that go stale by the minute. Everything else on a
# card is a property of the bet, not of the game clock, and stays owned by
# the worker's build.
_LIVE_ARTIFACT_COLUMNS = ("live_projection", "actual")


def _matchup_key(value: object) -> str:
    return " ".join(str(value or "").upper().replace("@", " ").split())


def _live_lens_game_index(context_label: str, report_cache: dict, index_cache: dict) -> dict | None:
    """Index the live-lens report once per request: pk -> game, matchup -> game.

    Built here rather than per candidate because a busy slate has hundreds of
    candidates over ~15 games, and the report is the same document for all of
    them.
    """
    if context_label in index_cache:
        return index_cache[context_label]
    try:
        from syndicate.features.intelligence import _mlb_live_lens_report_cached
        from syndicate.features.intelligence import _safe_int

        report = _mlb_live_lens_report_cached(context_label, report_cache)
        games = report.get("games") if isinstance(report, dict) else None
        if not isinstance(games, list):
            index_cache[context_label] = None
            return None
        by_pk: dict[int, dict] = {}
        by_matchup: dict[str, dict] = {}
        for game in games:
            if not isinstance(game, dict):
                continue
            status = game.get("status") if isinstance(game.get("status"), dict) else {}
            is_live = str(status.get("abstract") or "").strip().lower() == "live"
            rows = game.get("trackedProps")
            if not (isinstance(rows, list) and rows):
                rows = game.get("props") if isinstance(game.get("props"), list) else []
            entry = {"is_live": is_live, "rows": [row for row in rows if isinstance(row, dict)]}
            game_pk = _safe_int(game.get("gamePk"))
            if game_pk:
                by_pk[game_pk] = entry
            matchup = game.get("matchup") if isinstance(game.get("matchup"), dict) else {}
            away = (matchup.get("away") or {}).get("abbr") if isinstance(matchup.get("away"), dict) else None
            home = (matchup.get("home") or {}).get("abbr") if isinstance(matchup.get("home"), dict) else None
            if away and home:
                by_matchup[_matchup_key(f"{away} {home}")] = entry
        index_cache[context_label] = {"by_pk": by_pk, "by_matchup": by_matchup}
    except Exception:
        index_cache[context_label] = None
    return index_cache[context_label]


def _refresh_live_columns_from_artifact(payload: dict[str, object]) -> None:
    """Re-read LIVE PROJ. / LIVE ACTUAL from the live-lens artifact at read time.

    These two columns were only ever written during refresh-worker's board
    build, so they aged at the build cadence -- minutes -- while the values
    they display change every pitch. Confirmed live 2026-08-05: the board
    showed live_projection on 1 of 9 live MLB props for over 15 minutes,
    while web's OWN live-lens artifact was 3 minutes old and carried 329
    tracked props with real actual/liveProjection for every live game. The
    numbers were already sitting on this box; nothing was reading them.

    This is a read-path refresh of two display fields from an artifact the
    web service already has, which is the "light transformation for display"
    the runtime split allows -- not a recompute. It does NOT call
    run_intelligence_query, rebuild a candidate pool, or touch the sim. If
    the artifact is missing or unreadable the card keeps whatever the build
    gave it, exactly as before.

    Deliberately narrow: only candidates already flagged is_live, only the
    two clock-sensitive columns, and one cached artifact read per request
    regardless of how many candidates match.

    NBA props get the same refresh from their own lens (`_refresh_lens_prop_live_columns`).
    NHL and NFL props get their Actual (only) from the box their live tick publishes
    (`_refresh_live_player_actual_columns`).
    """
    try:
        _refresh_lens_prop_live_columns(payload)
    except Exception as exc:  # noqa: BLE001 -- never break the board over a display refresh
        print(f"[intelligence] LIVE_COLUMN_REFRESH_FAILED sport=nba {type(exc).__name__}: {exc}", flush=True)
    try:
        _refresh_live_player_actual_columns(payload)
    except Exception as exc:  # noqa: BLE001 -- never break the board over a display refresh
        print(f"[intelligence] LIVE_COLUMN_REFRESH_FAILED sport=nhl,nfl {type(exc).__name__}: {exc}", flush=True)

    try:
        from syndicate.features.intelligence import _mlb_hydrate_live_prop_projection
        from syndicate.features.intelligence import _mlb_live_lens_prop_rows_for_game
        from syndicate.features.intelligence import _safe_int
    except Exception:
        return

    collections = [key for key in ("top_opportunities", "top_live_opportunities", "recommendations", "ranked_all") if isinstance(payload.get(key), list)]
    by_sport = payload.get("by_sport") if isinstance(payload.get("by_sport"), dict) else {}

    report_cache: dict[str, dict | None] = {}
    index_cache: dict[str, dict | None] = {}
    refreshed = 0
    promoted = 0

    def _visit(candidate: object) -> None:
        nonlocal refreshed, promoted
        if not isinstance(candidate, dict):
            return
        if str(candidate.get("sport_slug") or "").lower() != "mlb":
            return
        context_label = str(candidate.get("game_date") or candidate.get("source_board_date") or "").strip()
        if not context_label:
            return
        index = _live_lens_game_index(context_label, report_cache, index_cache)
        if not index:
            return

        # Resolve the game by pk, falling back to the matchup abbreviations.
        # Confirmed live 2026-08-05: game_pk is blank on a fifth of MLB
        # candidates (4 of 12 present for CWS @ BOS), and a candidate with no
        # game identity could be matched to nothing at all.
        game_pk = _safe_int(candidate.get("game_pk") or candidate.get("gamePk") or candidate.get("game_id"))
        entry = index["by_pk"].get(game_pk) if game_pk else None
        if entry is None:
            entry = index["by_matchup"].get(_matchup_key(candidate.get("matchup")))
        if entry is None:
            return

        # is_live was set per candidate during the build and disagreed with
        # reality both across and WITHIN games: 8 MLB games were live while
        # only 4 matchups had any candidate flagged, and PIT @ MIL had live
        # numbers on 4 candidates with zero flagged live. The artifact's own
        # per-game status is the authoritative, minutes-fresh answer, so use
        # it rather than whatever the build happened to stamp. Only promotes
        # to live -- demoting a card the build considers live is a bigger
        # behaviour change than this read-path refresh should make.
        if entry["is_live"] and not candidate.get("is_live"):
            candidate["is_live"] = True
            candidate.setdefault("lane", "live")
            promoted += 1

        rows = entry["rows"]
        if not rows:
            return
        before = {column: candidate.get(column) for column in _LIVE_ARTIFACT_COLUMNS}
        _mlb_hydrate_live_prop_projection(candidate, rows)
        if any(candidate.get(column) != before[column] for column in _LIVE_ARTIFACT_COLUMNS):
            refreshed += 1

    try:
        for key in collections:
            for candidate in payload.get(key) or []:
                _visit(candidate)
        for items in by_sport.values():
            if isinstance(items, list):
                for candidate in items:
                    _visit(candidate)
    except Exception as exc:  # never break the board over a display refresh
        _LOGGER.warning("LIVE_COLUMN_REFRESH_FAILED %s: %s", type(exc).__name__, exc)
        return

    if refreshed:
        print(f"[intelligence] LIVE_COLUMNS_REFRESHED_FROM_ARTIFACT candidates={refreshed}", flush=True)


# THE SAME READ-TIME REFRESH FOR NBA PROPS `[2026-11-04, lane nba-live-proj-actuals]`.
#
# NBA's LIVE PROJ. / LIVE ACTUAL were only ever written by the Layer 2 build, whose prop join runs every ~9 min
# and publishes ~6.5 min after that. Measured on the served board 2026-11-05 00:49Z: 3 of 5 live games
# (CHA@BKN, CHI@NYK, MIL@BOS) had 0 live rows with either column, because the 00:41:34Z join ran before the
# re-sim picked them up at 00:44:01Z and the 00:48:04Z publish carried that join. The live lens on this box
# already held their re-sim props (721 for MIL@BOS at 00:50Z). Same shape as the MLB defect above.
#
# Keyed EXACTLY as the build's join keys (`live_projection_join.live_prop_hit`: player, market aliases, line),
# so a refresh can never attach a different lens row than the build would. Props only: a game line's live
# number is a priced probability, and refreshing it without its edge would put two different moments on one row.
_LENS_PROP_REFRESH_SPORTS = ("nba",)
# Every open board polls this route; the lens changes once per live-lens tick (~60 s), so a few seconds of
# per-process reuse costs nothing in freshness and saves re-parsing a ~1.2 MB document per poll.
_LENS_PROP_INDEX_TTL_SECONDS = 15.0
_LENS_PROP_INDEX_CACHE: dict[str, tuple[float, dict | None]] = {}
_LENS_PROP_INDEX_LOCK = threading.Lock()


def _lens_prop_index(sport: str, *, now: float | None = None) -> dict | None:
    """`build_live_prop_index` over `<data root>/live/<sport>_live_lens.json` (keyvalue-aware read), plus the lens's
    own date, which the caller matches before joining anything."""
    from syndicate.features.shared.live_projection_join import build_live_prop_index
    from syndicate.features.shared.refresh_state_store import data_root

    clock = time.monotonic() if now is None else now
    with _LENS_PROP_INDEX_LOCK:
        cached = _LENS_PROP_INDEX_CACHE.get(sport)
        if cached is not None and clock - cached[0] < _LENS_PROP_INDEX_TTL_SECONDS:
            return cached[1]
    snapshot = read_json_file(data_root() / "live" / f"{sport}_live_lens.json")
    indexed: dict | None = None
    if isinstance(snapshot, dict):
        indexed = build_live_prop_index(snapshot)
        lens_date = str(snapshot.get("date") or "").strip()
        indexed["lens_date"] = lens_date
        # #777: after midnight Central the NBA lens also carries the PREVIOUS date's games still in play, each
        # stamped `slateDate` (`nba/live_lens._attach_prior_slate`). Every date it carries games for; a lens with
        # no date of its own carries none.
        indexed["lens_slate_dates"] = sorted({lens_date} | {
            str(game.get("slateDate") or "").strip() for game in snapshot.get("games") or []
            if isinstance(game, dict) and str(game.get("slateDate") or "").strip()
        }) if lens_date else []
        indexed["lens_generated_at"] = str(snapshot.get("generated_at") or snapshot.get("generatedAt") or "")
    with _LENS_PROP_INDEX_LOCK:
        _LENS_PROP_INDEX_CACHE[sport] = (clock, indexed)
    return indexed


def _finite_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number == number and number not in (float("inf"), float("-inf")) else None


def _refresh_lens_prop_live_columns(payload: dict[str, object]) -> dict[str, dict[str, int]]:
    """Overwrite `live_projection` / `actual` on live NBA prop rows with the live lens's current numbers.

    Only rows the build already flagged live, only when the lens carries the row's own date (a lens with no date
    joins nothing), and a row the lens does not carry keeps whatever the build gave it. The lens carries its own
    date and, after midnight Central, the previous date's games still in play (`slateDate`, #777)."""
    from syndicate.features.shared.live_projection_join import live_prop_hit

    collections = [key for key in ("top_opportunities", "top_live_opportunities", "recommendations", "ranked_all") if isinstance(payload.get(key), list)]
    by_sport = payload.get("by_sport") if isinstance(payload.get("by_sport"), dict) else {}
    indexes: dict[str, dict | None] = {}
    counts: dict[str, dict[str, int]] = {}
    seen: set[int] = set()

    def _visit(candidate: object) -> None:
        if not isinstance(candidate, dict) or id(candidate) in seen:
            return
        sport = str(candidate.get("sport_slug") or candidate.get("sport") or "").strip().lower()
        if sport not in _LENS_PROP_REFRESH_SPORTS or not candidate.get("is_live"):
            return
        if not (candidate.get("player_name") or str(candidate.get("candidate_type") or "").strip().lower() == "prop"):
            return
        seen.add(id(candidate))
        if sport not in indexes:
            indexes[sport] = _lens_prop_index(sport)
        indexed = indexes[sport]
        tally = counts.setdefault(sport, {"considered": 0, "matched": 0, "refreshed": 0, "no_lens_for_date": 0})
        tally["considered"] += 1
        game_date = str(candidate.get("game_date") or candidate.get("source_board_date") or "").strip()
        if not indexed or not indexed.get("lens_date") or game_date not in (
                indexed.get("lens_slate_dates") or (indexed["lens_date"],)):
            tally["no_lens_for_date"] += 1
            return
        hit = live_prop_hit(indexed, candidate.get("player_name") or candidate.get("entity"),
                            candidate.get("market"), candidate.get("line"))
        if hit is None:
            return
        tally["matched"] += 1
        before = (candidate.get("live_projection"), candidate.get("actual"))
        live_value = _finite_float(hit.get("live_projection"))
        if live_value is not None:
            # Both names, as `layer2_board._live_projection_columns` writes them for a prop.
            candidate["live_projection"] = live_value
            candidate["live_total"] = live_value
        actual_value = _finite_float(hit.get("actual_so_far"))
        if actual_value is not None:
            candidate["actual"] = actual_value
        if (candidate.get("live_projection"), candidate.get("actual")) != before:
            tally["refreshed"] += 1

    for key in collections:
        for candidate in payload.get(key) or []:
            _visit(candidate)
    for items in by_sport.values():
        if isinstance(items, list):
            for candidate in items:
                _visit(candidate)

    for sport, tally in counts.items():
        indexed = indexes.get(sport) or {}
        print(
            f"[intelligence] LIVE_COLUMNS_REFRESHED_FROM_ARTIFACT sport={sport} considered={tally['considered']} "
            f"matched={tally['matched']} refreshed={tally['refreshed']} no_lens_for_date={tally['no_lens_for_date']} "
            f"lens_date={indexed.get('lens_date') or None} lens_generated_at={indexed.get('lens_generated_at') or None}",
            flush=True,
        )
    return counts


# THE SAME READ-TIME REFRESH FOR NHL / NFL PROP ACTUALS `[2026-11-10, lane nhl-nfl-actual-read-time, todo #769 (c)]`.
#
# The Layer 2 build stamps a live NHL/NFL prop's Actual (`live_player_actuals.attach_live_player_actuals`) once
# per build, so a board-build row (`source=layer2_shortlist`) shows the box as of that build. The in-play
# overlay's rows are refreshed far more often, and both sit in one served payload. Measured on the served board
# 2026-11-10 at NFL halftime (box frozen): overlay rows matched the ESPN box 40 of 40, board-build rows were
# BEHIND on 14 of 28, and Josh Allen's passing yards read 70 on one row and 122 on another in the same response
# (7 of 43 NFL player/market groups split two ways; 0 of 248 for NBA, which the refresh above covers). Every
# NHL row was a board-build row.
#
# ACTUAL ONLY. Neither sport has a live player model, so there is no Live proj. to refresh, and nothing the edge,
# the ranking or the gate reads is written. Keyed by the build join's OWN index and lookup
# (`index_live_player_blocks` / `lookup_live_actual`), so a refresh attaches exactly what the next build would;
# a row the lookup refuses (stale block, ambiguous name, segment prop...) keeps whatever the build gave it.
# The sports and snapshot paths are board_enrichment's (`_live_actual_refresh_snapshots`), not a second list.
_LIVE_ACTUAL_INDEX_CACHE: dict[str, tuple[float, dict | None]] = {}
_LIVE_ACTUAL_INDEX_LOCK = threading.Lock()


def _live_actual_refresh_snapshots() -> dict[str, str]:
    """`{sport: live snapshot name}` for every sport the build routes to the display-only Actual join right now.

    board_enrichment decides it in one place (`_LIVE_PLAYER_ACTUAL_SPORTS`, minus any sport admitted to the
    priced prop join, read from `_LIVE_GAMELINE_SNAPSHOT_PATHS`). Reading it here means admitting NHL to the
    priced join later moves web's refresh with the build instead of leaving a second writer behind."""
    from syndicate.features.shared import board_enrichment as enrichment

    priced = enrichment._live_prop_sports()
    return {
        sport: enrichment._LIVE_GAMELINE_SNAPSHOT_PATHS.get(sport, f"{sport}_live_lens.json")
        for sport in sorted(enrichment._LIVE_PLAYER_ACTUAL_SPORTS)
        if sport not in priced
    }


def _live_actual_index(sport: str, snapshot_name: str, *, now: float | None = None) -> dict | None:
    """`index_live_player_blocks` over `<data root>/live/<snapshot_name>` (keyvalue-aware read), reused for
    `_LENS_PROP_INDEX_TTL_SECONDS` per process: NHL's tick publishes every ~60 s and NFL's every 300 s."""
    from syndicate.features.shared.live_player_actuals import index_live_player_blocks
    from syndicate.features.shared.refresh_state_store import data_root

    clock = time.monotonic() if now is None else now
    with _LIVE_ACTUAL_INDEX_LOCK:
        cached = _LIVE_ACTUAL_INDEX_CACHE.get(sport)
        if cached is not None and clock - cached[0] < _LENS_PROP_INDEX_TTL_SECONDS:
            return cached[1]
    snapshot = read_json_file(data_root() / "live" / snapshot_name)
    indexed = index_live_player_blocks(snapshot, sport=sport) if isinstance(snapshot, dict) else None
    with _LIVE_ACTUAL_INDEX_LOCK:
        _LIVE_ACTUAL_INDEX_CACHE[sport] = (clock, indexed)
    return indexed


def _refresh_live_player_actual_columns(
    payload: dict[str, object], *, now: datetime | None = None
) -> dict[str, dict[str, object]]:
    """Overwrite `actual` on live NHL/NFL prop rows with the box count the sport's live tick last published.

    Only rows the build flagged live, only the `actual` column, one snapshot read per sport per request (and at
    most one per `_LENS_PROP_INDEX_TTL_SECONDS` per process). A row the lookup refuses keeps what the build gave it."""
    from syndicate.features.shared.live_player_actuals import lookup_live_actual

    routed = _live_actual_refresh_snapshots()
    collections = [key for key in ("top_opportunities", "top_live_opportunities", "recommendations", "ranked_all") if isinstance(payload.get(key), list)]
    by_sport = payload.get("by_sport") if isinstance(payload.get("by_sport"), dict) else {}
    instant = now or datetime.now(timezone.utc)
    indexes: dict[str, dict | None] = {}
    counts: dict[str, dict[str, object]] = {}
    seen: set[int] = set()

    def _visit(candidate: object) -> None:
        if not isinstance(candidate, dict) or id(candidate) in seen:
            return
        sport = str(candidate.get("sport_slug") or candidate.get("sport") or "").strip().lower()
        if sport not in routed or not candidate.get("is_live"):
            return
        if not (candidate.get("player_name") or str(candidate.get("candidate_type") or "").strip().lower() == "prop"):
            return
        seen.add(id(candidate))
        if sport not in indexes:
            indexes[sport] = _live_actual_index(sport, routed[sport])
        indexed = indexes[sport]
        tally = counts.setdefault(sport, {"considered": 0, "matched": 0, "refreshed": 0, "no_snapshot": 0, "refused": {}})
        tally["considered"] += 1  # type: ignore[operator]
        if not indexed:
            tally["no_snapshot"] += 1  # type: ignore[operator]
            return
        hit, why = lookup_live_actual(
            indexed,
            away=candidate.get("away_team"),
            home=candidate.get("home_team"),
            market=candidate.get("market"),
            player_name=candidate.get("player_name"),
            segment=candidate.get("segment"),
            now=instant,
        )
        if hit is None:
            refused = tally["refused"]
            refused[why] = refused.get(why, 0) + 1  # type: ignore[index,union-attr]
            return
        tally["matched"] += 1  # type: ignore[operator]
        if candidate.get("actual") != hit["value"]:
            candidate["actual"] = hit["value"]
            tally["refreshed"] += 1  # type: ignore[operator]

    for key in collections:
        for candidate in payload.get(key) or []:
            _visit(candidate)
    for items in by_sport.values():
        if isinstance(items, list):
            for candidate in items:
                _visit(candidate)

    for sport, tally in counts.items():
        print(
            f"[intelligence] LIVE_ACTUALS_REFRESHED_FROM_BOX sport={sport} snapshot={routed[sport]} "
            f"considered={tally['considered']} matched={tally['matched']} refreshed={tally['refreshed']} "
            f"no_snapshot={tally['no_snapshot']} refused={tally['refused']}",
            flush=True,
        )
    return counts


def _response_candidate_count(response_payload: dict[str, object] | None) -> int:
    current = dict(response_payload or {})
    candidate_pool = current.get("candidate_pool") if isinstance(current.get("candidate_pool"), dict) else {}
    candidates = candidate_pool.get("candidates") if isinstance(candidate_pool, dict) else current.get("candidates")
    if isinstance(candidates, list) and candidates:
        return len(candidates)
    top_opportunities = current.get("top_opportunities") if isinstance(current.get("top_opportunities"), list) else []
    if isinstance(top_opportunities, list) and top_opportunities:
        return len(top_opportunities)
    recommendations = current.get("recommendations") if isinstance(current.get("recommendations"), list) else []
    if isinstance(recommendations, list) and recommendations:
        return len(recommendations)
    return 0


def _line_move_tracking_fields(response_payload: dict[str, object] | None) -> dict[str, object]:
    current = dict(response_payload or {})
    recommendations = current.get("recommendations") if isinstance(current.get("recommendations"), list) else []
    candidate_pool = current.get("candidate_pool") if isinstance(current.get("candidate_pool"), dict) else {}
    candidates = candidate_pool.get("candidates") if isinstance(candidate_pool, dict) else current.get("candidates")
    if not isinstance(candidates, list):
        candidates = []

    tracked_recommendations = 0
    tracked_histories = 0
    tracked_sources = 0
    seen_tracking_keys: set[str] = set()

    def _tracking_key(item: dict[str, object]) -> str:
        candidate_id = str(item.get("candidate_id") or "").strip().lower()
        prediction_id = str(item.get("prediction_id") or "").strip().lower()
        recommendation_id = str(item.get("recommendation_id") or "").strip().lower()
        name = str(item.get("name") or item.get("display_name") or item.get("selection") or item.get("market") or "").strip().lower()
        market = str(item.get("market_key") or item.get("market") or "").strip().lower()
        return "|".join(part for part in (candidate_id, prediction_id, recommendation_id, name, market) if part)

    for item in [*recommendations, *candidates]:
        if not isinstance(item, dict):
            continue
        tracking_key = _tracking_key(item)
        if tracking_key and tracking_key in seen_tracking_keys:
            continue
        if tracking_key:
            seen_tracking_keys.add(tracking_key)
        movement = item.get("movement") if isinstance(item.get("movement"), dict) else {}
        movement_history = item.get("movement_history") if isinstance(item.get("movement_history"), list) else []
        market_data = item.get("market_data") if isinstance(item.get("market_data"), dict) else {}
        market_history = market_data.get("movement_history") if isinstance(market_data, dict) and isinstance(market_data.get("movement_history"), list) else []
        line_delta = movement.get("line_delta") if isinstance(movement, dict) else None
        line_movement_impact = item.get("line_movement_impact")
        if movement_history or market_history or line_delta not in (None, 0) or line_movement_impact not in (None, 0):
            tracked_sources += 1
        if movement_history:
            tracked_histories += len(movement_history)
        elif market_history:
            tracked_histories += len(market_history)
        if movement_history or market_history or line_delta not in (None, 0) or line_movement_impact not in (None, 0):
            tracked_recommendations += 1

    return {
        "line_moves_tracked": tracked_recommendations,
        "line_move_history_count": tracked_histories,
        "line_move_source_count": tracked_sources,
    }


def _debug_state_fields(response_payload: dict[str, object] | None, *, source: str, state_last_updated: str | None = None) -> dict[str, object]:
    current = dict(response_payload or {})
    state_meta = current.get("state_meta") if isinstance(current.get("state_meta"), dict) else {}
    derived_last_updated = str(
        state_last_updated
        or state_meta.get("computed_at")
        or state_meta.get("latestComputedAt")
        or current.get("snapshot_generated_at")
        or current.get("timestamp")
        or current.get("state_last_updated")
        or current.get("computed_at")
        or current.get("updated_at")
        or current.get("last_updated")
        or current.get("latestComputedAt")
        or ""
    ).strip() or None
    debug_fields = {
        "state_last_updated": derived_last_updated,
        "candidate_count": _response_candidate_count(current),
        "selected_date": str(current.get("selected_date") or current.get("date") or "").strip() or None,
        "snapshot_generated_at": str(current.get("snapshot_generated_at") or derived_last_updated or "").strip() or None,
        "debug_source": source,
    }
    debug_fields.update(_line_move_tracking_fields(current))
    return debug_fields


def _store_response_cache_state(state: dict[str, object]) -> None:
    return None


def _load_status_response_cache_state() -> dict[str, object] | None:
    return None


def _status_source_fingerprint(selected_date: str) -> str:
    worker_state = read_latest_intelligence_state({"date": selected_date})
    if isinstance(worker_state, dict):
        fingerprint = str(worker_state.get("latestSourceFingerprint") or worker_state.get("sourceFingerprint") or "").strip()
        if fingerprint:
            return fingerprint
    return _response_hash({"selected_date": str(selected_date or "").strip()})


def _cached_intelligence_status(selected_date: str, *, force_refresh: bool = False, cache_ttl_seconds: int = 60) -> dict[str, object]:
    _ = force_refresh
    _ = cache_ttl_seconds
    return read_latest_intelligence_state({"date": selected_date})


def _number_value(value: object) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip()
        if not text:
            return None
        return float(text)
    except Exception:
        return None


def _normalize_user_profile(payload: dict[str, object]) -> dict[str, object] | None:
    raw_profile = payload.get("user_profile")
    if not isinstance(raw_profile, dict):
        return None
    bankroll = _number_value(raw_profile.get("bankroll"))
    if bankroll is not None and bankroll <= 0.0:
        bankroll = None
    risk_tolerance = str(raw_profile.get("risk_tolerance") or "medium").strip().lower()
    if risk_tolerance not in {"low", "medium", "high"}:
        risk_tolerance = "medium"
    preferred_sports = []
    for sport in raw_profile.get("preferred_sports") or []:
        sport_key = str(sport).strip().lower()
        if sport_key:
            preferred_sports.append(sport_key)
    return {
        "bankroll": bankroll,
        "risk_tolerance": risk_tolerance,
        "preferred_sports": sorted(set(preferred_sports)),
    }


def _risk_multiplier(risk_tolerance: str) -> float:
    return {
        "low": 0.8,
        "medium": 1.0,
        "high": 1.2,
    }.get(risk_tolerance, 1.0)


def _candidate_sport_key(candidate: dict[str, object]) -> str:
    return str(candidate.get("sport") or candidate.get("sport_slug") or "unknown").strip().lower() or "unknown"


def _matches_preferred_sports(candidate: dict[str, object], preferred_sports: list[str]) -> bool:
    if not preferred_sports:
        return True
    return _candidate_sport_key(candidate) in set(preferred_sports)


def _adjust_pick_for_profile(candidate: dict[str, object], user_profile: dict[str, object]) -> dict[str, object]:
    adjusted = dict(candidate)
    bet_size = _number_value(adjusted.get("recommended_bet_size"))
    if bet_size is not None:
        bet_size *= _risk_multiplier(str(user_profile.get("risk_tolerance") or "medium"))
        bankroll = _number_value(user_profile.get("bankroll"))
        if bankroll is not None:
            bet_size *= bankroll
        adjusted["recommended_bet_size"] = round(bet_size, 4)
    return adjusted


def _adjust_portfolio_for_profile(portfolio: dict[str, object], user_profile: dict[str, object]) -> dict[str, object]:
    adjusted = dict(portfolio)
    total_exposure = _number_value(adjusted.get("total_exposure"))
    if total_exposure is not None:
        multiplier = _risk_multiplier(str(user_profile.get("risk_tolerance") or "medium"))
        bankroll = _number_value(user_profile.get("bankroll"))
        if bankroll is not None:
            total_exposure *= bankroll
        total_exposure *= multiplier
        adjusted["total_exposure"] = round(total_exposure, 4)
    adjusted["engine_risk_level"] = adjusted.get("risk_level")
    adjusted["risk_level"] = str(user_profile.get("risk_tolerance") or adjusted.get("risk_level") or "medium").strip().lower() or "medium"
    if user_profile.get("bankroll") is not None:
        adjusted["bankroll"] = _number_value(user_profile.get("bankroll"))
    return adjusted


def _filter_parlay_for_profile(parlay: dict[str, object], preferred_sports: list[str]) -> bool:
    if not preferred_sports:
        return True
    legs = parlay.get("legs") if isinstance(parlay.get("legs"), list) else []
    if not legs:
        return _matches_preferred_sports(parlay, preferred_sports)
    preferred = set(preferred_sports)
    return all(_candidate_sport_key(leg) in preferred for leg in legs if isinstance(leg, dict))


def _apply_user_profile_to_response(response_payload: dict[str, object], user_profile: dict[str, object] | None) -> dict[str, object]:
    if not user_profile:
        return response_payload

    preferred_sports = list(user_profile.get("preferred_sports") or [])

    top_opportunities = response_payload.get("top_opportunities") if isinstance(response_payload.get("top_opportunities"), list) else []
    if preferred_sports:
        response_payload["top_opportunities"] = [
            dict(item)
            for item in top_opportunities
            if isinstance(item, dict) and _matches_preferred_sports(item, preferred_sports)
        ]

        by_sport = response_payload.get("by_sport") if isinstance(response_payload.get("by_sport"), dict) else {}
        response_payload["by_sport"] = {
            str(key): [dict(item) for item in items if isinstance(item, dict) and _matches_preferred_sports(item, preferred_sports)]
            for key, items in by_sport.items()
            if str(key).strip().lower() in set(preferred_sports)
        }

    analysis = response_payload.get("analysis") if isinstance(response_payload.get("analysis"), dict) else None
    if analysis is None:
        return response_payload

    for key in ("recommendations", "picks", "top_live_opportunities"):
        items = analysis.get(key)
        if not isinstance(items, list):
            continue
        processed_items: list[dict[str, object]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            if preferred_sports and not _matches_preferred_sports(item, preferred_sports):
                continue
            if key in {"recommendations", "picks"}:
                item = _adjust_pick_for_profile(item, user_profile)
            processed_items.append(dict(item))
        analysis[key] = processed_items

    parlay_items = analysis.get("parlays")
    if isinstance(parlay_items, list):
        analysis["parlays"] = [
            dict(item)
            for item in parlay_items
            if isinstance(item, dict) and _filter_parlay_for_profile(item, preferred_sports)
        ]

    portfolio = analysis.get("portfolio") if isinstance(analysis.get("portfolio"), dict) else None
    if portfolio is not None:
        analysis["portfolio"] = _adjust_portfolio_for_profile(portfolio, user_profile)

    response_payload["analysis"] = analysis
    if "response" in response_payload:
        response_payload["response"] = analysis
    return response_payload


def _intelligence_page_payload(selected_date: str, *, sport: str | None = None, force_refresh: bool = False) -> dict[str, object]:
    return {
        "question": DEFAULT_QUESTION,
        "date": selected_date,
        "mode": "recommendation",
        "sport": str(sport or "").strip().lower() or "all",
        "game_state": "all",
        "timing": "all",
        "include_props": True,
        "include_games": True,
        "force_refresh": force_refresh,
    }


def _safe_queue_intelligence_state_refresh(payload: dict[str, object]) -> None:
    try:
        queue_intelligence_state_refresh(dict(payload))
    except Exception:
        _LOGGER.warning("Intelligence refresh queue failed; serving cached or empty state instead.", exc_info=True)
    # Additive, separate from the payload-keyed queue above (see the
    # _watched_board_dates comment in pipeline/intelligence_state.py) --
    # without this, _background_loop's canonical-state drain never has
    # anything queued to write, regardless of whether
    # SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE is on. Gated behind the
    # same flag (or its shadow-compare sibling) so this is a genuine no-op
    # while both are off, matching every other canonical-store call site.
    if canonical_board_state_enabled() or canonical_board_state_shadow_compare_enabled():
        try:
            selected_date = str(payload.get("date") or payload.get("selected_date") or "").strip() or None
            queue_board_state_refresh(selected_date)
        except Exception:
            _LOGGER.warning("Canonical board-state refresh queue failed.", exc_info=True)


def _normalize_default_query_payload(payload: dict[str, object]) -> dict[str, object]:
    normalized = dict(payload or {})
    if str(normalized.get("question") or "").strip() == DEFAULT_QUESTION:
        normalized["date"] = str(normalized.get("date") or normalized.get("selected_date") or central_today_iso()).strip() or central_today_iso()
        normalized.setdefault("mode", "recommendation")
        normalized.setdefault("timing", "all")
    return normalized


def _empty_default_intelligence_response() -> dict[str, object]:
    empty_analysis = {
        "recommendations": [],
        "picks": [],
        "top_live_opportunities": [],
        "portfolio": {},
        "parlays": [],
        "movement": {},
    }
    return {
        "ok": True,
        "top_opportunities": [],
        "by_sport": {},
        "analysis": dict(empty_analysis),
        "response": {
            **empty_analysis,
            "top_opportunities": [],
        },
        "board_contract": {
            "schema": "intelligence_board_v1",
            "top_overall": [],
            "by_sport": {},
            "live": [],
            "pregame": [],
            "portfolio": {},
            "parlays": [],
        },
    }


def read_latest_intelligence_state(payload: dict[str, object] | None = None) -> dict[str, object]:
    started_at = time.perf_counter()
    snapshot = read_latest_intelligence_state_response(payload, force_refresh=False, allow_latest_fallback=False)
    _log_intelligence_timing(
        "read_latest_intelligence_state_response",
        started_at,
        has_snapshot=isinstance(snapshot, dict),
        snapshot_candidate_count=_response_candidate_count(snapshot) if isinstance(snapshot, dict) else 0,
    )
    hydrated_snapshot = _hydrate_board_response_payload(snapshot) if isinstance(snapshot, dict) else None
    hydrated_candidate_count = _response_candidate_count(hydrated_snapshot) if isinstance(hydrated_snapshot, dict) else 0
    if isinstance(hydrated_snapshot, dict) and _response_has_content(hydrated_snapshot) and hydrated_candidate_count > 0 and not (str(hydrated_snapshot.get("query_type") or "").strip().lower() == "explanation" and hydrated_candidate_count <= 0):
        return hydrated_snapshot
    board_started_at = time.perf_counter()
    board_snapshot = read_latest_intelligence_board_snapshot_response(payload, force_refresh=False)
    _log_intelligence_timing(
        "read_latest_intelligence_board_snapshot_response",
        board_started_at,
        has_snapshot=isinstance(board_snapshot, dict),
        snapshot_candidate_count=_response_candidate_count(board_snapshot) if isinstance(board_snapshot, dict) else 0,
    )
    if not (isinstance(board_snapshot, dict) and _response_candidate_count(board_snapshot) > 0):
        from pipeline.intelligence_state import _latest_non_empty_intelligence_board_snapshot_response

        latest_started_at = time.perf_counter()
        board_snapshot = _latest_non_empty_intelligence_board_snapshot_response(payload)
        _log_intelligence_timing(
            "_latest_non_empty_intelligence_board_snapshot_response",
            latest_started_at,
            has_snapshot=isinstance(board_snapshot, dict),
            snapshot_candidate_count=_response_candidate_count(board_snapshot) if isinstance(board_snapshot, dict) else 0,
        )
    if isinstance(board_snapshot, dict):
        return _hydrate_board_response_payload(board_snapshot)
    return _empty_default_intelligence_response()


def _slim_embedded_board_payload(response: Any) -> Any:
    """Drop keys from the HTML EMBED that are byte-identical to another key.

    MEASURED on the served `/` page 2026-08-30 (12,437,156 bytes, TTFB ~4.9-5.9s):
    of an 11,283,324-char JSON blob -- 98.4% of the page, against 8,501 chars of
    actual markup -- the SAME 685-row list is serialised SIX times.

        top_opportunities   685 rows  1,860,287  sha1 2e6b803dfe9b
        recommendations     685 rows  1,860,287  sha1 2e6b803dfe9b   identical
        ranked_all          685 rows  1,860,287  sha1 2e6b803dfe9b   identical
        boardContract       ...       1,860,034  == board_contract, same object
        by_sport (flat)     685 rows  1,860,325  == ranked_all, grouped by sport

    **82% of the payload is duplication.** `boardContract` is a deliberate
    camelCase alias minted at `features/intelligence.py:277` and here at
    `:1034`, and `intelligence.html` reads BOTH spellings in different places
    (`:1434` vs `:3450`) -- which is why neither can simply be deleted. The fix
    is to send one copy and rebuild the aliases on load.

    TWO RULES, and they are what make this safe rather than clever:

      1. **NOTHING IS DROPPED THAT IS NOT PROVABLY REDUNDANT.** Each candidate is
         compared against its canonical form and dropped ONLY on an exact match.
         If a payload ever carries a genuinely different `recommendations`, it
         survives untouched and the page is merely as large as it is today. The
         failure mode is "no saving", never "wrong data".
      2. **THE EMBED ONLY.** `_hydrate_board_response_payload` is shared with
         `/api/intelligence/query`; slimming there would change an API contract
         with consumers this lane has not surveyed. This runs after hydration,
         on the copy handed to the template, and nowhere else.

    The client rebuilds from `_embed_aliases` immediately after `JSON.parse`,
    before any consumer reads the payload.
    """
    if not isinstance(response, dict):
        return response
    import json as _json

    def _same(a: Any, b: Any) -> bool:
        try:
            return _json.dumps(a, sort_keys=True, default=str) == _json.dumps(b, sort_keys=True, default=str)
        except Exception:
            # Unserialisable means "cannot prove redundant", which means keep.
            return False

    slim = dict(response)
    aliases: dict[str, str] = {}

    canonical_rows = slim.get("ranked_all")
    if isinstance(canonical_rows, list) and canonical_rows:
        for key in ("top_opportunities", "recommendations"):
            if key in slim and _same(slim.get(key), canonical_rows):
                slim.pop(key, None)
                aliases[key] = "ranked_all"

    if "boardContract" in slim and _same(slim.get("boardContract"), slim.get("board_contract")):
        slim.pop("boardContract", None)
        aliases["boardContract"] = "board_contract"

    # `by_sport` is the same rows PARTITIONED. Rebuilt by grouping on each row's
    # own `sport`, and dropped only if that reconstruction is exact -- so a
    # payload whose grouping differs in any way (ordering, a row with no sport,
    # a sport key the rows do not carry) keeps the original.
    by_sport = slim.get("by_sport")
    if isinstance(by_sport, dict) and by_sport and isinstance(canonical_rows, list):
        rebuilt: dict[str, list] = {}
        for row in canonical_rows:
            if not isinstance(row, dict):
                rebuilt = {}
                break
            rebuilt.setdefault(str(row.get("sport") or ""), []).append(row)
        if rebuilt and _same(rebuilt, by_sport):
            slim.pop("by_sport", None)
            aliases["by_sport"] = "__group_ranked_all_by_sport__"

    # `board_contract.cards` IS `ranked_all` AGAIN, and the exact-match rule above
    # cannot see it. MEASURED on the served `/` 2026-09-22: the page was
    # 32,802,992 bytes (4,579,458 gzipped) with TTFB 4.1-8.5 s against 0.46 s for
    # `/nfl`, and 99.3% of it was this embed -- `ranked_all` 15.54 MB and
    # `board_contract.cards` 15.53 MB, the SAME 3,244 rows. They are not
    # byte-identical only because 695 cards omit `board_lane` / `gate` /
    # `market_state`, so `_same` keeps both copies.
    #
    # DROPPED AS UNREAD, NOT AS REDUNDANT -- and the difference is measured, not
    # assumed. The first version of this checked that every card was a subset of
    # its ranked row and would have dropped the list on that proof; run against
    # production's own payload it REFUSED, because 642 of the 3,244 cards carry a
    # DIFFERENT value than the row (`gate` on 633, `live_projection` 6, `actual`
    # 2, `is_live` 1). So the two lists are not copies, and no alias can rebuild
    # one from the other.
    #
    # The justification is the same one `_drop_unconsumed_row_diagnostics` uses:
    # the only consumer of this embed is `intelligence.html`, and it never reads
    # `board_contract.cards`. Its sole mentions are the row-alias repair loop
    # (`:734`), which tolerates the key's absence, and a comment (`:4128`).
    # `tests/test_intelligence.py::test_the_page_still_does_not_read_the_embedded_board_cards`
    # fails if that stops being true. The rest of `board_contract` (summary,
    # waterfall, lane counts, `recommendation_count`, `card_fields`) is KEPT --
    # the page reads it (`:1688`) -- and the page's own next request
    # (`/api/intelligence/query`, fired on load) carries the full contract for
    # any future consumer.
    contract = slim.get("board_contract")
    if isinstance(contract, dict) and isinstance(contract.get("cards"), list) and contract.get("cards"):
        contract = dict(contract)
        contract.pop("cards", None)
        slim["board_contract"] = contract
        slim["_embed_dropped"] = ["board_contract.cards"]

    # `top_opportunities` IS A SUBSET OF `ranked_all`, ROW FOR ROW, and
    # `recommendations` IS `top_opportunities` -- the exact-match rule above
    # compares whole lists to `ranked_all`, so it saw neither. MEASURED on the
    # served `/` 2026-10-08 17:09Z (lane layer2-board-ui-redesign): a 48.7 MB
    # embed (7.8 MB gzipped) carried ranked_all 17.8 MB (5,188 rows) plus
    # top_opportunities 15.4 MB and recommendations 15.4 MB (the same 4,500
    # rows, every one also in ranked_all). Same rule as above: each row must be
    # EXACTLY its ranked_all row by `pick_id` (unique), or nothing changes.
    top = slim.get("top_opportunities")
    if isinstance(top, list) and top and isinstance(canonical_rows, list) and canonical_rows:
        by_id: dict[str, Any] = {}
        ids: list[str] | None = []
        for row in canonical_rows:
            pid = row.get("pick_id") if isinstance(row, dict) else None
            if not pid or pid in by_id:
                ids = None
                break
            by_id[str(pid)] = row
        if ids is not None:
            for row in top:
                pid = str(row.get("pick_id") or "") if isinstance(row, dict) else ""
                # Identity first: the hydrated lists usually share row objects,
                # and serialising 4,500 rows twice cost 9.5 s on the 10-08 payload.
                if not pid or pid not in by_id or not (row is by_id[pid] or _same(row, by_id[pid])):
                    ids = None
                    break
                ids.append(pid)
        if ids:
            if "recommendations" in slim and _same(slim.get("recommendations"), top):
                slim.pop("recommendations", None)
                aliases["recommendations"] = "top_opportunities"
            slim.pop("top_opportunities", None)
            slim["_embed_row_refs"] = {"top_opportunities": {"from": "ranked_all", "key": "pick_id", "ids": ids}}

    if aliases:
        slim["_embed_aliases"] = aliases

    # THE SAME SLIMMING THIS PAGE ASKS THE API FOR ONE REQUEST LATER. `intelligence.html`
    # sends `drop_row_diagnostics: true` (`:4141`) for fields it never reads -- `trace`,
    # `score_breakdown`, unconsumed `quote` sub-fields, all-null `movement` fields and
    # rebuildable row aliases -- and rebuilds/tolerates them from `_dropped_row_fields` /
    # `_dropped_row_aliases` (`:725-750`) whichever producer sent them. The embed never
    # applied it: measured 2026-09-22, `trace` 0.69 MB + `score_breakdown` 0.98 MB per row
    # list. Applied here, on the template's copy only, never on the API's.
    return _cap_embed_rows(_drop_embed_unread_row_fields(_drop_unconsumed_row_diagnostics(slim)))


def _board_row_window() -> int:
    """`SYNDICATE_BOARD_ROW_WINDOW`: how many blotter rows the board page draws before a "Show more" button.
    Absent / 0 / junk = OFF (every row, as before). Display only; lane surface-consistency-oversight 2026-12-08."""
    try:
        return max(0, int(str(os.environ.get("SYNDICATE_BOARD_ROW_WINDOW") or "0").strip()))
    except ValueError:
        return 0


def _board_render_coalesce() -> bool:
    """`SYNDICATE_BOARD_RENDER_COALESCE`: chip / price-edge arrivals during a board query defer to the query's render.
    Absent = OFF. Display only; lane surface-consistency-oversight 2026-12-08."""
    return str(os.environ.get("SYNDICATE_BOARD_RENDER_COALESCE") or "").strip().lower() in {"1", "true", "yes", "on"}


def _home_embed_row_cap() -> int:
    """`SYNDICATE_HOME_EMBED_ROW_CAP`: how many `ranked_all` rows the HTML embed carries. Absent / 0 / junk = OFF."""
    try:
        return max(0, int(str(os.environ.get("SYNDICATE_HOME_EMBED_ROW_CAP") or "0").strip()))
    except ValueError:
        return 0


def _cap_embed_rows(slim: Any) -> Any:
    """The embed carries only the board's first N rows; the page's own load, fired right after first paint, brings
    the rest. DEFAULT OFF (`SYNDICATE_HOME_EMBED_ROW_CAP`, absent = off).

    Measured on the fleet's `/` 2026-12-07 19:2xZ (lane surface-consistency-oversight): 20.6 MB of HTML (3.95 MB
    gzip, 2.5-4.0 s), 19.9 MB of it `ranked_all` (5,255 rows, every field read by the page). The page renders the
    embed, then immediately sends `/api/intelligence/query`, which returns the whole board again, so the embed's
    long tail is transferred twice and painted once. Capped, the embed is the head of the ranking.

    The capped embed's `response_hash` is BLANKED, so the page's first query can never come back as an "unchanged"
    stub against the partial board: it always gets the full one. `top_opportunities` refs keep only kept ids.
    """
    cap = _home_embed_row_cap()
    if not cap or not isinstance(slim, dict):
        return slim
    rows = slim.get("ranked_all")
    if not isinstance(rows, list) or len(rows) <= cap:
        return slim
    slim = dict(slim)
    kept = rows[:cap]
    slim["ranked_all"] = kept
    refs = slim.get("_embed_row_refs")
    if isinstance(refs, dict) and isinstance(refs.get("top_opportunities"), dict):
        kept_ids = {str(r.get("pick_id")) for r in kept if isinstance(r, dict) and r.get("pick_id")}
        top = dict(refs["top_opportunities"])
        top["ids"] = [i for i in (top.get("ids") or []) if i in kept_ids]
        slim["_embed_row_refs"] = dict(refs, top_opportunities=top)
    slim["response_hash"] = ""
    slim["_embed_row_cap"] = {"kept": cap, "of": len(rows)}
    return slim


#: Row fields that NO page reads, dropped from the HTML EMBED only (lane
#: surface-consistency-oversight, 2026-12-02). Measured on the fleet's served
#: `/intelligence` 22:1xZ: 26.3 MB raw / 3.51 MB gzip -> 23.3 MB / 3.19 MB.
#:
#: EMBED ONLY, never the API: the query response has consumers outside the page
#: (`scripts/surface_consistency_check.py` reads `suggested_reasons`, among
#: others), and the page re-fetches the full query right after rendering the
#: embed anyway. The only consumer of the embed is `intelligence.html`, and
#: `tests/test_embed_unread_row_fields.py` re-proves on every run that no
#: template and no `syndicate/static` script names any of these, in any form,
#: so the next field the page starts reading fails a test instead of a card.
_EMBED_UNREAD_ROW_FIELDS = (
    "inplay_overlay",
    "market_posted",
    "movement_age_seconds",
    "movement_basis",
    "movement_book",
    "movement_line_delta",
    "movement_line_gate_waived",
    "movement_line_prob_delta_pp",
    "movement_open_bookmaker",
    "movement_open_line",
    "movement_open_price",
    "movement_opening_match",
    "movement_price_not_comparable",
    "movement_price_to",
    "movement_prob_delta_pp",
    "movement_series_basis",
    "movement_since",
    "movement_summary",
    "sim_view_basis",
    "simulated_edge",
    "steam_basis",
    "steam_reason",
    "subject_key",
    "suggested_reasons",
    "surface_key",
)
_EMBED_UNREAD_ROW_LISTS = ("ranked_all", "top_live_opportunities")


def _drop_embed_unread_row_fields(response: Any) -> Any:
    """Strip `_EMBED_UNREAD_ROW_FIELDS` from the embed's row lists, and SAY SO
    (`_embed_dropped_row_fields`). Rows are copied, never mutated: the hydrated
    lists can share row objects with cached state."""
    if not isinstance(response, dict):
        return response
    drop = frozenset(_EMBED_UNREAD_ROW_FIELDS)
    slim = dict(response)
    dropped = False
    for key in _EMBED_UNREAD_ROW_LISTS:
        rows = slim.get(key)
        if not isinstance(rows, list):
            continue
        out = []
        for row in rows:
            if isinstance(row, dict) and not drop.isdisjoint(row):
                row = {k: v for k, v in row.items() if k not in drop}
                dropped = True
            out.append(row)
        slim[key] = out
    if dropped:
        slim["_embed_dropped_row_fields"] = list(_EMBED_UNREAD_ROW_FIELDS)
    return slim


# THE EMBED IS BUILT ONCE PER WINDOW, NOT ONCE PER REQUEST.
#
# MEASURED 2026-09-22, after `ec620c7d` took the embed from 30,994,816 to
# 11,986,801 chars: the server-side median for `/` moved 7,843 -> 7,600 ms, i.e.
# NOT AT ALL. Serialising is not the cost; BUILDING is -- every request runs
# `read_combined_intelligence_response` + `_hydrate_board_response_payload` +
# `_slim_embedded_board_payload` from scratch, and web has 8 request slots, so
# ~34 home requests after a boot (median 12.3 s each) is what fills them.
#
# WHAT IS CACHED IS THE RENDERED JSON STRING, not the payload. The object graph
# behind 12 MB of JSON is 5-10x that in Python, and web's memory guard recycles
# a worker at 650 MB anon (`gunicorn.conf.py`); a str is the payload's own size
# and skips `tojson` on top of the build.
#
# TTL + SINGLE FLIGHT, and NOT `lru_cache` -- `features/soccer/sources.py`
# records why in prose: gunicorn workers never auto-recycle, so an lru_cache here
# would freeze the first-ever read until the next deploy, turning a latency bug
# into a silent staleness bug. While one thread rebuilds, the others serve the
# PREVIOUS string rather than queueing behind it: a slot held for 7 s is exactly
# what starves `/healthz` (lane `web-flap-0922`). Staleness is bounded by the TTL
# and is harmless here -- the page fetches `/api/intelligence/query` on load and
# replaces the embed seconds later.
#
# EMPTINESS IS NEVER CACHED. `learnings.md` 2026-08-18 has the rule (1,282 BVP
# cache files, every one `by_batter: {}`): a build that resolved nothing is
# returned but not stored, so recovery is immediate.
_HOME_EMBED_CACHE: dict[str, tuple[float, str]] = {}
_HOME_EMBED_LOCKS: dict[str, "threading.Lock"] = {}
_HOME_EMBED_REGISTRY_LOCK = threading.Lock()


def _home_embed_cache_seconds() -> int:
    """Absent = 60s. `0` disables the cache (every request rebuilds)."""
    raw = str(os.environ.get("SYNDICATE_HOME_EMBED_CACHE_SECONDS") or "").strip()
    try:
        return max(0, int(float(raw))) if raw else 60
    except ValueError:
        return 60


def _embed_json_text(payload: Any) -> str:
    """Exactly what `| tojson` would have produced -- same escaping, so the
    `<script>` block is byte-for-byte what the template used to emit."""
    from jinja2.utils import htmlsafe_json_dumps

    # NaN / Infinity -> null FIRST, the same `json_safe_value` the app's JSON
    # provider applies to every jsonify() response. This path bypasses that
    # provider, and Python's json.dumps writes a bare `NaN` that browsers reject:
    # measured 2026-10-08 17:2xZ, one row's `"line": NaN` made `JSON.parse` throw,
    # the page's try/catch turned the whole embed into `{}`, and the board sat on
    # "Loading board…" until /api/intelligence/query landed (rows at 12.9 s).
    # Python's own json.loads accepts NaN, which is why every server-side check
    # passed. Lane layer2-board-ui-redesign.
    # `dumps_json_safe` (2026-12-03): the same text, walking for NaN only when the tree holds one.
    return str(htmlsafe_json_dumps(payload, dumps=lambda obj, **kw: dumps_json_safe(obj, default=str, **kw)[0]))


def _embed_is_cacheable(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    rows = payload.get("ranked_all")
    return bool(isinstance(rows, list) and rows)


def _home_embed_cache_path(key: str) -> str:
    """The CONTAINER-LOCAL copy both gunicorn workers read. `#2026-09-22`.

    The in-process cache above is per WORKER, so web's two workers each paid the
    build every window -- 6 `[home_embed] BUILD` lines in 8 minutes, measured --
    and every recycle by the memory guard (650 MB anon, `gunicorn.conf.py`)
    starts cold. The workers share this container's filesystem, which is what
    `app.py:_bootstrap_lock_path` already relies on, so the rendered text goes in
    the temp dir and the second worker reads it instead of rebuilding.

    NOT the keyvalue store: it refuses writes over 8 MB (`#638`, 3,192 refusals
    in 40 hours) and this string is ~12 MB. NOT the mounted disk either -- this
    is a per-boot cache, and the temp dir dies with the container, which is
    exactly the lifetime wanted.
    """
    import tempfile

    digest = hashlib.sha1(key.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), f"syndicate_home_embed_{digest}.json")


def _read_home_embed_file(key: str, ttl: int) -> str | None:
    """The sibling worker's copy, if it is still inside the TTL. `None` on any
    problem at all: a cache that raises is worse than a cache that misses."""
    path = _home_embed_cache_path(key)
    try:
        age = time.time() - os.path.getmtime(path)
        if age > ttl:
            return None
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return None
    return text or None


def _write_home_embed_file(key: str, text: str) -> None:
    """Atomic, so a reader never sees half a payload: write a sibling temp file
    and `os.replace` it, which is atomic within a filesystem on POSIX and
    Windows alike."""
    path = _home_embed_cache_path(key)
    staging = f"{path}.{os.getpid()}.tmp"
    try:
        with open(staging, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(staging, path)
    except OSError as exc:
        print(f"[home_embed] FILE_WRITE_FAILED key={key} {type(exc).__name__}", flush=True)
        try:
            os.remove(staging)
        except OSError:
            pass


def _home_embed_lock(key: str) -> "threading.Lock":
    with _HOME_EMBED_REGISTRY_LOCK:
        lock = _HOME_EMBED_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _HOME_EMBED_LOCKS[key] = lock
        return lock


def _home_embed_max_stale_seconds() -> int:
    """How old a copy may be and still be served while a refresh runs behind it.

    Default 60 min (was 10; lane surface-consistency-oversight, 2026-12-02).
    Past this the caller waits for a real build.

    Why 60: the page renders the embed and IMMEDIATELY fetches the current board
    (`loadIntelligence({})` right after the first `renderIntelligence`, under a
    "Loading board..." status), so a stale embed is on screen only until that
    fetch lands. At 10 min the board page was a request-path build for most
    visits: the fleet's web.log 11-26 01:09Z .. 12-02 21:55Z holds 132
    `default:` builds with `source=request` (p50 8.5 s, p90 22.2 s, max 117 s)
    against 38 `STALE_SERVED`, and real browser loads of `/` took 6.6-31 s while
    one served under the cap took 1.2 s. A copy older than 60 min is still not
    shown: that caller waits.
    """
    raw = str(os.environ.get("SYNDICATE_HOME_EMBED_MAX_STALE_SECONDS") or "").strip()
    try:
        return max(0, int(float(raw))) if raw else 3600
    except ValueError:
        return 3600


def _build_and_store_home_embed(key: str, build: "Callable[[], Any]", ttl: int, *, source: str) -> str:
    started = time.time()
    payload = build()
    text = _embed_json_text(payload)
    cacheable = _embed_is_cacheable(payload)
    if cacheable:
        _HOME_EMBED_CACHE[key] = (time.time() + ttl, text)
        _write_home_embed_file(key, text)
    print(
        f"[home_embed] BUILD key={key} source={source} ms={int((time.time() - started) * 1000)} "
        f"chars={len(text)} ttl_s={ttl} cached={cacheable}",
        flush=True,
    )
    return text


def _spawn_home_embed_refresh(key: str, build: "Callable[[], Any]", ttl: int) -> bool:
    """Rebuild BEHIND the response. Mirrors `_warm_combined_board_overlays_once`'s
    contract one layer up: the same rebuild a request would have done, without a
    request waiting for it.

    NOT periodic work -- `#241` is the precedent for why that is never free. This
    only runs when a request arrives after the window expired, so an idle service
    does nothing, and the per-key lock means one refresh at a time.
    """
    lock = _home_embed_lock(key)
    if not lock.acquire(blocking=False):
        return False   # a refresh (or an inline build) already holds it
    app = None
    try:
        from flask import current_app

        app = current_app._get_current_object()
    except Exception:  # noqa: BLE001 -- no app context is not a reason to skip the refresh
        app = None

    def _run() -> None:
        try:
            if app is not None:
                # The build path reaches `current_app`; a bare thread has no
                # application context and would raise instead of rebuilding.
                with app.app_context():
                    _build_and_store_home_embed(key, build, ttl, source="background")
            else:
                _build_and_store_home_embed(key, build, ttl, source="background")
        except Exception as exc:  # noqa: BLE001 -- a failed refresh leaves the served copy as it was
            print(f"[home_embed] REFRESH_FAILED key={key} {type(exc).__name__}: {exc}", flush=True)
        finally:
            lock.release()

    threading.Thread(target=_run, name="home-embed-refresh", daemon=True).start()
    return True


def cached_home_embed_json(key: str, build: "Callable[[], Any]") -> str:
    """The embed's JSON text for `key`, built at most once per TTL per container
    and never on a request's own thread once a copy exists."""
    ttl = _home_embed_cache_seconds()
    if ttl <= 0:
        return _embed_json_text(build())

    cached = _HOME_EMBED_CACHE.get(key)
    if cached and cached[0] > time.time():
        return cached[1]

    # THE SIBLING WORKER'S COPY, before paying for a build. This is the whole
    # point of the file layer: a cold worker -- a fresh one, or the other one in
    # this container -- serves what its sibling already built.
    shared = _read_home_embed_file(key, ttl)
    if shared:
        _HOME_EMBED_CACHE[key] = (time.time() + ttl, shared)
        print(f"[home_embed] FILE_HIT key={key} chars={len(shared)}", flush=True)
        return shared

    # A STALE COPY BEATS A SLOT HELD FOR SECONDS. Measured 2026-09-22 with the
    # per-container cache: the three requests that landed on a window boundary
    # took 10.3 / 6.2 / 8.2 s while the other nine took 0.41-1.81 s. Whoever
    # arrives first now gets the previous copy and the rebuild runs behind it.
    # The cap applies to the IN-MEMORY copy too, not just the file: a worker
    # that served nothing for an hour holds an hour-old entry, and "serve stale"
    # is about keeping a slot free, not about showing an hour-old board.
    max_stale = _home_embed_max_stale_seconds()
    stale = None
    if cached and (time.time() - (cached[0] - ttl)) <= max_stale:
        stale = cached[1]
    elif not cached:
        stale = _read_home_embed_file(key, max_stale)
    if stale:
        spawned = _spawn_home_embed_refresh(key, build, ttl)
        print(
            f"[home_embed] STALE_SERVED key={key} chars={len(stale)} refresh={int(spawned)}",
            flush=True,
        )
        return stale

    # Nothing usable: the first request after a boot, or a copy past the stale
    # cap. This one waits, under the lock so eight slots cannot all build.
    lock = _home_embed_lock(key)
    lock.acquire()
    try:
        fresh = _HOME_EMBED_CACHE.get(key)
        if fresh and fresh[0] > time.time():
            return fresh[1]
        shared = _read_home_embed_file(key, ttl)
        if shared:
            # A sibling finished while this thread waited for the lock.
            _HOME_EMBED_CACHE[key] = (time.time() + ttl, shared)
            print(f"[home_embed] FILE_HIT key={key} chars={len(shared)} after_lock=1", flush=True)
            return shared
        return _build_and_store_home_embed(key, build, ttl, source="request")
    finally:
        lock.release()


@intelligence_bp.get("/intelligence")
def intelligence_home():
    # #93 follow-up, extended alongside intelligence_query_api's identical
    # fix (see that function's comment for the full "why"): an explicit
    # ?date= now still uses the combined-board reader, just windowed to that
    # one date, instead of dropping to the older single-date cascade below.
    explicit_date_value = str(request.args.get("date") or "").strip()
    explicit_date = bool(explicit_date_value)
    selected_date = explicit_date_value or central_today_iso()
    if combined_board_default_enabled():

        def _build_embed_payload() -> Any:
            try:
                requested_dates = [explicit_date_value] if explicit_date else None
                built = read_combined_intelligence_response(dates=requested_dates, sport="all")
                built = _hydrate_board_response_payload(built)
            except Exception:
                _LOGGER.exception("COMBINED_BOARD_RESPONSE_FAILURE")
                built = _empty_default_intelligence_response()
            return _slim_embedded_board_payload(built)

        # Keyed on the WINDOW, not the visitor: the default board and an explicit
        # ?date= are different pages, and nothing else in this response varies per
        # request. `central_today_iso()` is in the key so the cache cannot serve
        # yesterday's default board after the date rolls.
        cache_key = f"date={explicit_date_value}" if explicit_date else f"default:{central_today_iso()}"
        return render_template(
            "intelligence.html",
            initial_intelligence_response_json=cached_home_embed_json(cache_key, _build_embed_payload),
            initial_intelligence_selected_date=selected_date if explicit_date else None,
            rail_edge_tiers_enabled=_rail_edge_tiers_enabled(),
            rail_edge_reasons_enabled=_rail_edge_reasons_enabled(),
            rail_green_fresh_quote_mode=_rail_green_fresh_quote_mode(),
            board_honest_edge=_board_honest_edge(),
            top_plays_stage=_top_plays_stage(),
            rail_held_rules=_rail_held_rules(),
            board_row_window=_board_row_window(),
            board_render_coalesce=_board_render_coalesce(),
            initial_intelligence_today_iso=central_today_iso(),
        )
    payload = _intelligence_page_payload(selected_date, force_refresh=True)
    initial_response: dict[str, Any] = {}
    try:
        cached_loader = _cached_intelligence_response_with_source
        if hasattr(cached_loader, "call_count"):
            cached_response, _ = cached_loader(payload, force_refresh=False)
            # A stale-but-present, same-date response is still shown below --
            # only its staleness triggers a background refresh here. Showing
            # nothing while that refresh runs (which can take several minutes
            # right after a deploy, before any fresh state has been
            # persisted) is strictly worse than showing the last real board.
            if _response_needs_refresh(payload, cached_response):
                _safe_queue_intelligence_state_refresh(dict(payload))
            if isinstance(cached_response, dict) and _response_has_content(cached_response) and not _response_unsafe_to_display(payload, cached_response):
                initial_response = dict(cached_response)
            else:
                initial_response = _empty_default_intelligence_response()
        else:
            board_snapshot_response = read_latest_intelligence_board_snapshot_response(payload, force_refresh=True)
            state_response = read_latest_intelligence_state_response(payload, force_refresh=False, allow_latest_fallback=False)
            refresh_queued = False
            for response_candidate in (state_response, board_snapshot_response):
                if not isinstance(response_candidate, dict):
                    continue
                if not _response_has_board_content(response_candidate):
                    continue
                if not refresh_queued and _response_needs_refresh(payload, response_candidate):
                    _safe_queue_intelligence_state_refresh(dict(payload))
                    refresh_queued = True
                if not _response_unsafe_to_display(payload, response_candidate):
                    initial_response = dict(response_candidate)
                    break
            if not initial_response:
                if not refresh_queued:
                    _safe_queue_intelligence_state_refresh(dict(payload))
                initial_response = _empty_default_intelligence_response()
    except Exception:
        initial_response = _empty_default_intelligence_response()
    return render_template(
        "intelligence.html",
        initial_intelligence_response=_slim_embedded_board_payload(initial_response),
        initial_intelligence_selected_date=selected_date,
        rail_edge_tiers_enabled=_rail_edge_tiers_enabled(),
        rail_edge_reasons_enabled=_rail_edge_reasons_enabled(),
        rail_green_fresh_quote_mode=_rail_green_fresh_quote_mode(),
        board_honest_edge=_board_honest_edge(),
        top_plays_stage=_top_plays_stage(),
        rail_held_rules=_rail_held_rules(),
        board_row_window=_board_row_window(),
        board_render_coalesce=_board_render_coalesce(),
        initial_intelligence_today_iso=selected_date,
    )


@intelligence_bp.post("/api/intelligence/query")
def intelligence_query_api():
    global LAST_RESULT
    raw_payload = request.get_json(silent=True) or {}
    # #93 follow-up. Captured from the RAW body, before _normalize_default_query_payload
    # runs below -- that function only stamps a date onto the DEFAULT
    # question, so checking here (rather than after) is what keeps a caller
    # that always passes its own date (e.g. ask_the_syndicate.py) scoped to
    # exactly that date below: explicit_date_value carries the caller's real
    # requested date into the combined-board branch's `dates=[...]` window,
    # instead of `_normalize_default_query_payload`'s stamped default
    # silently widening it to the full cross-date window.
    explicit_date_value = str(raw_payload.get("date") or raw_payload.get("selected_date") or "").strip()
    explicit_date = bool(explicit_date_value)
    payload = _normalize_default_query_payload(raw_payload)
    question = str(payload.get("question") or "").strip()
    if not question:
        response = jsonify({"ok": False, "error": "question is required."})
        response.status_code = 400
        return _no_cache_response(response)
    if combined_board_default_enabled():
        # Serves the cross-date, cross-sport combined board instead of the
        # older single-date snapshot_read/board_snapshot cascade below. #114
        # (todo.md) closed one accidental trigger into that older cascade
        # (a background poll silently carrying a stale client-side date);
        # #111/#113 closed two more -- all three were different ways an
        # explicit date snuck in, and every one of them was fixed by keeping
        # the request off this branch entirely rather than by making this
        # branch handle a date. That whack-a-mole was the actual bug: this
        # branch could always serve a single explicit date too --
        # read_combined_intelligence_response already takes a `dates` list,
        # windowed to exactly one date when the caller wants exactly one
        # date -- so there was never a structural reason for an explicit
        # date to leave this path. Confirmed live 2026-07-28 that skipping
        # this branch on any explicit date was the actual root cause of the
        # user-visible "different sources, varying numbers" complaint: the
        # same nominal "today" query returned 72 candidates
        # (combined_board_window, no date) vs. 54 (snapshot_read, explicit
        # date=today) from the live API, not a UI artifact. See
        # read_combined_intelligence_response's own docstring for why it is
        # safe to call directly from a request handler: it never computes,
        # only reads what the background loop's board-window watch set
        # (_ensure_default_board_window_watched) has already built.
        # `#632`: PER-STAGE TIMING, because production probing could not resolve
        # this. Measured 2026-09-08: the SAME request varied 7,759 -> 3,000 ms
        # run to run -- a 4,759 ms spread, NINE TIMES the 541 ms effect I was
        # trying to attribute to one transform. Two-sample A/Bs on this endpoint
        # are noise, and I drew (and retracted) a wrong conclusion from one.
        # Server-side stage timing is the only instrument with the resolution
        # this needs. One line per request, cheap, no flag -- a sampled
        # instrument would reintroduce the sample-size problem it exists to fix.
        _stage_ms: dict[str, float] = {}
        _stage_t0 = time.perf_counter()

        def _stage(name: str) -> None:
            nonlocal _stage_t0
            now = time.perf_counter()
            _stage_ms[name] = round((now - _stage_t0) * 1000.0, 1)
            _stage_t0 = now

        try:
            requested_sport = str(payload.get("sport") or "all").strip().lower() or "all"
            requested_dates = [explicit_date_value] if explicit_date else None
            response_payload = read_combined_intelligence_response(dates=requested_dates, sport=requested_sport, limit=payload.get("limit"))
            _stage("board_read")
        except Exception:
            _LOGGER.exception("COMBINED_BOARD_RESPONSE_FAILURE")
            response_payload = None
        if isinstance(response_payload, dict):
            # Before hydrate, not only at the exit: a caller that asked for no `by_sport`
            # (the board page) should not pay for regating, logo-stamping and the alias proof
            # of ~6,200 rows it is about to drop. Shallow copy, so the cached board is intact;
            # the exit's call is then a no-op.
            response_payload = _drop_by_sport_if_requested(response_payload)
            response_payload = _hydrate_board_response_payload(response_payload)
            # #861 step 3b: the LIVE BUYER's verdict on each pick card (bought / buying / passed and why).
            response_payload = _stamp_live_buyer(response_payload)
            _stage("live_buyer")
            response_payload.setdefault("ok", True)
            # `#632`. THE MIRROR BELOW IS SERIALISED AND IT IS DEAD WEIGHT.
            # Measured on the live endpoint 2026-09-04: `response.response` was **36.42 MB of
            # a 67.19 MB payload -- 50%** -- and this route is the largest per-request
            # allocator the per-process profiler found (~82 MB/call). All 17 keys of the
            # mirror were VALUE-EQUAL to the outer payload.
            #
            # It exists for exactly one reader: `LAST_RESULT`, two lines down. Once that has
            # been taken it is redundant, and the client already copes without it --
            # `intelligence.html:1517` reads `boardResponse.response || boardResponse`, and
            # `normalizeIntelligenceResponse` prefers top-level keys and consults the nested
            # copy only as a fallback.
            #
            # WHY THE FLAG RATHER THAN A COMPARISON. `setdefault` only creates the mirror
            # when the key is ABSENT, so "did we create it" is the exact question, is free,
            # and can never remove a `response` that a caller genuinely supplied. The first
            # attempt at this compared identities instead (`outer[k] is inner[k]`) on the
            # reasoning that `dict()` is a shallow copy -- correct in principle, INERT in
            # production, because `_attach_intelligence_response_aliases` runs in between and
            # `_normalize_opportunity_item` rebuilds each item with `dict(item)`. It shipped,
            # saved nothing, and only a measurement of the SERVED payload caught it.
            _mirror_is_ours = "response" not in response_payload
            response_payload.setdefault("response", dict(response_payload))
            _drop_asked = _row_diagnostics_drop_requested(payload)
            _attach_intelligence_response_aliases(
                response_payload, skip_rationale=_drop_asked,
                skip_rationale_nested=_drop_asked and _mirror_is_ours)   # the mirror is served only when not ours
            # `#632`: measure what this reassignment ALLOCATES and what it
            # REFUNDS. The old value -- a full copy of the previous query's
            # payload -- loses its last reference here and is freed by refcount,
            # inside THIS request's measured window. Split, because a new value
            # the same size as the old nets to ~0 and hides the mechanism.
            _lr_before, _lr_label = memory_observability.measure_global_reassign("LAST_RESULT")
            _lr_prev = LAST_RESULT
            LAST_RESULT = dict(response_payload.get("response") or response_payload.get("analysis") or {})
            _lr_mid = memory_observability._process_anon_mb() if _lr_before is not None else None
            del _lr_prev
            memory_observability.finish_global_reassign(_lr_before, _lr_label, _lr_mid)
            if _mirror_is_ours:
                response_payload.pop("response", None)      # `#632`: 50% of the payload
            _stage("hydrate_and_mirror")
            _slim_asked = _alias_slim_requested(payload)
            if _slim_asked:
                response_payload = _slim_response_aliases(response_payload)
            else:
                # `#632`: the UNASKED path is the one that OOMs a 2 GiB
                # container. See `_RESPONSE_SLIM_ROW_GUARD`.
                response_payload = _slim_oversized_response(
                    response_payload, requested=_slim_asked)
            _stage("slim")
            if _row_diagnostics_drop_requested(payload):
                response_payload = _drop_unconsumed_row_diagnostics(response_payload)
            _stage("drop_row_diagnostics")
            _wire_payload = _row_refs_wire_payload(payload, response_payload)
            _stage("row_refs")
            _envelope = _debug_state_fields(response_payload, source="combined_board_window")
            # Was unconditionally None -- correct back when this branch was
            # only ever reached for the dateless default query. Now that an
            # explicit single date also routes here (see the comment above),
            # leaving this None would un-fix #113/#114: both of those wired
            # intelligence.html's board-freshness-chip and #board-date input
            # sync off this exact field, and a None here for an explicit-date
            # request would read as "no date selected" again.
            _envelope["selected_date"] = explicit_date_value if explicit_date else None
            _envelope["dates_covered"] = response_payload.get("dates_covered")
            # I-13 lead a: this stage now also covers the serialisation the old exit's
            # `jsonify` did after the timer stopped. Single pass, it is the same one dump
            # the hash always cost; with the switch off it includes `jsonify` too.
            _http_response = _versioned_query_json_response(_wire_payload, _envelope)
            _stage("version_and_debug")
            # Rows carried, so a slow request can be read against its SIZE
            # rather than against an assumed board.
            _inner = response_payload.get("response") if isinstance(
                response_payload.get("response"), dict) else response_payload
            _rows = 0
            if isinstance(_inner, dict):
                for _k in ("ranked_all", "top_opportunities"):
                    _v = _inner.get(_k)
                    if isinstance(_v, list):
                        _rows = max(_rows, len(_v))
            print(
                "[intelligence] QUERY_STAGE_MS " + json.dumps(
                    {"rows": _rows, "slim": bool(_slim_asked),
                     "drop": bool(_row_diagnostics_drop_requested(payload)),
                     "refs": _wire_payload is not response_payload,
                     "serialize_once": bool(getattr(_http_response, _SERIALIZE_ONCE_MARK, False)),
                     "nan_walk": getattr(_http_response, "_syndicate_nan_walked", None),
                     "limit": payload.get("limit"), "stages": _stage_ms,
                     "total_ms": round(sum(_stage_ms.values()), 1)},
                    sort_keys=True),
                flush=True,
            )
            _LOGGER.info(
                "BETTING_BOARD_REFRESH_COMPLETE",
                extra={"selected_date": _envelope["selected_date"], "candidate_count": _response_candidate_count(response_payload), "source": "query_api_combined"},
            )
            return _no_cache_response(_http_response)
        # A combined-reader failure falls through to the existing today-only
        # path below rather than ever surfacing a 500.
    force_refresh = _query_bool(payload.get("force_refresh"))
    _LOGGER.info("BETTING_BOARD_REFRESH_START", extra={"selected_date": str(payload.get("date") or payload.get("selected_date") or central_today_iso()).strip() or None, "force_refresh": force_refresh, "source": "query_api"})
    if force_refresh:
        if _is_hosted_request():
            queued = True
            try:
                _safe_queue_intelligence_state_refresh(dict(payload))
            except Exception:
                queued = False
                _LOGGER.exception("BETTING_BOARD_REFRESH_FAILURE")

            cached_response, execution_source = _cached_intelligence_response_with_source(payload, force_refresh=True)
            if isinstance(cached_response, dict) and _response_has_board_content(cached_response):
                response_payload = dict(cached_response)
                response_payload["queued_refresh"] = True
                response_payload["execution_source"] = execution_source
                response_payload.setdefault("queued", queued)
                response_payload.setdefault("ok", True)
                _mirror_is_ours = "response" not in response_payload   # `#632`, see above
                response_payload.setdefault("response", dict(response_payload))
                _drop_asked = _row_diagnostics_drop_requested(payload)
                _attach_intelligence_response_aliases(
                    response_payload, skip_rationale=_drop_asked,
                    skip_rationale_nested=_drop_asked and _mirror_is_ours)   # the mirror is served only when not ours
                # global LAST_RESULT already declared at the top of this
                # function -- a second nested declaration here is now a
                # SyntaxError, since the new combined-board branch above
                # assigns to LAST_RESULT earlier in the function body.
                LAST_RESULT = dict(response_payload.get("response") or response_payload.get("analysis") or {})
                if _mirror_is_ours:
                    response_payload.pop("response", None)  # `#632`: 50% of the payload
                _slim_asked = _alias_slim_requested(payload)
                if _slim_asked:
                    response_payload = _slim_response_aliases(response_payload)
                else:
                    # `#632`: same guard as the other two exits. A response path
                    # left unguarded is the one a caller finds.
                    response_payload = _slim_oversized_response(
                        response_payload, requested=_slim_asked)
                if _row_diagnostics_drop_requested(payload):
                    response_payload = _drop_unconsumed_row_diagnostics(response_payload)
                _envelope = _debug_state_fields(response_payload, source="snapshot_read")
                _envelope["selected_date"] = str(payload.get("date") or payload.get("selected_date") or central_today_iso()).strip() or central_today_iso()
                _http_response = _versioned_query_json_response(_row_refs_wire_payload(payload, response_payload), _envelope)
                _LOGGER.info("BETTING_BOARD_REFRESH_CANDIDATE_COUNT", extra={"selected_date": _envelope.get("selected_date"), "candidate_count": _response_candidate_count(response_payload), "source": "query_api"})
                _LOGGER.info("BETTING_BOARD_REFRESH_COMPLETE", extra={"selected_date": _envelope.get("selected_date"), "candidate_count": _response_candidate_count(response_payload), "source": "query_api"})
                return _no_cache_response(_http_response)

            # No cached snapshot exists yet for this exact payload (e.g. a
            # never-before-requested date, such as tomorrow's day-ahead
            # slate). #109 follow-up, 2026-07-27: this used to fall through to
            # a synchronous _compute_intelligence_response(...) call right
            # here -- i.e. a full candidate-pool build running INSIDE the web
            # request handler, on the memory-constrained web container.
            # Confirmed live: a single request with a novel question/payload
            # (never matching the background loop's own cached key) drove web
            # to 100% memory / 0MB headroom. That directly violates this
            # repo's load-bearing rule -- web does no heavy computation,
            # intelligence runs on refresh-worker (4GB) via the background
            # loop, web only ever reads what it already computed. Always
            # return the queued/empty placeholder on a cache miss instead;
            # the caller's own _safe_queue_intelligence_state_refresh call
            # just above already told refresh-worker to build this payload,
            # and the next poll will get a real answer once that lands.
            response_payload = dict(_empty_default_intelligence_response())
            response_payload["queued_refresh"] = True
            response_payload["execution_source"] = execution_source
            response_payload.setdefault("queued", queued)
            response_payload.setdefault("ok", True)
            # `#632`. THE MIRROR BELOW IS SERIALISED AND IT IS DEAD WEIGHT.
            # Measured on the live endpoint 2026-09-04: `response.response` was **36.42 MB of
            # a 67.19 MB payload -- 50%** -- and this route is the largest per-request
            # allocator the per-process profiler found (~82 MB/call). All 17 keys of the
            # mirror were VALUE-EQUAL to the outer payload.
            #
            # It exists for exactly one reader: `LAST_RESULT`, two lines down. Once that has
            # been taken it is redundant, and the client already copes without it --
            # `intelligence.html:1517` reads `boardResponse.response || boardResponse`, and
            # `normalizeIntelligenceResponse` prefers top-level keys and consults the nested
            # copy only as a fallback.
            #
            # WHY THE FLAG RATHER THAN A COMPARISON. `setdefault` only creates the mirror
            # when the key is ABSENT, so "did we create it" is the exact question, is free,
            # and can never remove a `response` that a caller genuinely supplied. The first
            # attempt at this compared identities instead (`outer[k] is inner[k]`) on the
            # reasoning that `dict()` is a shallow copy -- correct in principle, INERT in
            # production, because `_attach_intelligence_response_aliases` runs in between and
            # `_normalize_opportunity_item` rebuilds each item with `dict(item)`. It shipped,
            # saved nothing, and only a measurement of the SERVED payload caught it.
            _mirror_is_ours = "response" not in response_payload
            response_payload.setdefault("response", dict(response_payload))
            _drop_asked = _row_diagnostics_drop_requested(payload)
            _attach_intelligence_response_aliases(
                response_payload, skip_rationale=_drop_asked,
                skip_rationale_nested=_drop_asked and _mirror_is_ours)   # the mirror is served only when not ours
            # `#632`: measure what this reassignment ALLOCATES and what it
            # REFUNDS. The old value -- a full copy of the previous query's
            # payload -- loses its last reference here and is freed by refcount,
            # inside THIS request's measured window. Split, because a new value
            # the same size as the old nets to ~0 and hides the mechanism.
            _lr_before, _lr_label = memory_observability.measure_global_reassign("LAST_RESULT")
            _lr_prev = LAST_RESULT
            LAST_RESULT = dict(response_payload.get("response") or response_payload.get("analysis") or {})
            _lr_mid = memory_observability._process_anon_mb() if _lr_before is not None else None
            del _lr_prev
            memory_observability.finish_global_reassign(_lr_before, _lr_label, _lr_mid)
            if _mirror_is_ours:
                response_payload.pop("response", None)      # `#632`: 50% of the payload
            _slim_asked = _alias_slim_requested(payload)
            if _slim_asked:
                response_payload = _slim_response_aliases(response_payload)
            else:
                # `#632`: the UNASKED path is the one that OOMs a 2 GiB
                # container. See `_RESPONSE_SLIM_ROW_GUARD`.
                response_payload = _slim_oversized_response(
                    response_payload, requested=_slim_asked)
            if _row_diagnostics_drop_requested(payload):
                response_payload = _drop_unconsumed_row_diagnostics(response_payload)
            _envelope = _debug_state_fields(response_payload, source="snapshot_read")
            _envelope["selected_date"] = str(payload.get("date") or payload.get("selected_date") or central_today_iso()).strip() or central_today_iso()
            _http_response = _versioned_query_json_response(_row_refs_wire_payload(payload, response_payload), _envelope)
            _LOGGER.info("BETTING_BOARD_REFRESH_CANDIDATE_COUNT", extra={"selected_date": _envelope.get("selected_date"), "candidate_count": _response_candidate_count(response_payload), "source": "query_api"})
            _LOGGER.info("BETTING_BOARD_REFRESH_COMPLETE", extra={"selected_date": _envelope.get("selected_date"), "candidate_count": _response_candidate_count(response_payload), "source": "query_api"})
            return _no_cache_response(_http_response)
        else:
            try:
                read_latest_intelligence_state_response(payload, force_refresh=False, allow_latest_fallback=False)
                computed_response = _compute_intelligence_response(payload, source="compute_refresh")
                if isinstance(computed_response, dict):
                    _LOGGER.info("BETTING_BOARD_REFRESH_CANDIDATE_COUNT", extra={"selected_date": computed_response.get("selected_date"), "candidate_count": _response_candidate_count(computed_response), "source": "query_api"})
                    _LOGGER.info("BETTING_BOARD_REFRESH_COMPLETE", extra={"selected_date": computed_response.get("selected_date"), "candidate_count": _response_candidate_count(computed_response), "source": "query_api"})
                    return _no_cache_response(jsonify(computed_response))
            except Exception:
                _LOGGER.exception("BETTING_BOARD_REFRESH_FAILURE")
    state_payload = read_latest_intelligence_state(dict(payload))
    if force_refresh:
        _safe_queue_intelligence_state_refresh(dict(payload))
    board_snapshot_payload = read_latest_intelligence_board_snapshot_response(payload, force_refresh=False)

    # "Has board content" alone only checks that a candidate carries *some*
    # recommendations -- it says nothing about whether that content is for
    # the date/lane actually requested. _response_needs_refresh() already
    # catches a date mismatch (among other staleness signals) but was never
    # consulted here, which let a cached response for a completely
    # different day (observed: a request for today served candidates
    # stamped six weeks earlier) get accepted as-is with no indication
    # anything was wrong. Prefer a candidate that is both non-empty AND
    # date-matched before ever falling back to a stale one.
    #
    # _response_needs_refresh only checks date/hydration/age -- it has no
    # concept of sport. read_latest_intelligence_board_snapshot_response's
    # board_snapshot.json fallback is *also* sport-agnostic (unlike
    # pipeline.intelligence_state's IntelligenceStateService, which does
    # track sport per snapshot). Observed: requesting sport="wnba" on a day
    # WNBA has no games returned MLB-tagged candidates instead of an honest
    # empty result, because nothing here ever checked which sport the
    # cached candidates actually belonged to.
    def _response_sport_slugs(response_payload: dict[str, object] | None) -> set[str]:
        slugs: set[str] = set()
        for item in _recommendation_sources(response_payload):
            value = str(item.get("sport_slug") or item.get("sport") or "").strip().lower()
            if value:
                slugs.add(value)
        return slugs

    def _matches_requested_sport(candidate: dict[str, object] | None) -> bool:
        requested_sport = str(payload.get("sport") or "").strip().lower()
        if not requested_sport or requested_sport == "all":
            return True
        candidate_sports = _response_sport_slugs(candidate)
        if not candidate_sports:
            # No sport tag found on any candidate -- can't confirm a match,
            # but can't prove a mismatch either; do not block on an absent
            # field the same way the date check treats a missing date.
            return True
        return requested_sport in candidate_sports

    def _fresh_enough(candidate: dict[str, object] | None) -> bool:
        return (
            isinstance(candidate, dict)
            and _response_has_board_content(candidate)
            and not _response_needs_refresh(payload, candidate)
            and _matches_requested_sport(candidate)
        )

    # A confirmed synchronous recompute for a genuinely stale slate can
    # return zero candidates (there just isn't a game today) -- so a
    # "stale" cached candidate isn't always secretly hiding fresher data
    # somewhere; sometimes it's just old. Old-but-recent (e.g. yesterday's
    # board, still refreshing) is still useful labeled as stale; a cached
    # response from weeks ago is not "today's board, a bit behind" -- it's
    # a different day's settled slate, and showing it (even labeled) would
    # be misleading for a "today" board. Cap how old a stale fallback can
    # be before we'd rather show honestly empty.
    def _stale_within_threshold(candidate: dict[str, object] | None, *, max_age_days: int = 2) -> bool:
        request_date_text = str(payload.get("date") or payload.get("selected_date") or "").strip()
        candidate_date_text = _response_selected_date(candidate) if isinstance(candidate, dict) else None
        if not request_date_text or not candidate_date_text:
            return True
        try:
            request_dt = datetime.fromisoformat(request_date_text)
            candidate_dt = datetime.fromisoformat(candidate_date_text)
        except Exception:
            return True
        return abs((request_dt - candidate_dt).days) <= max_age_days

    if not _fresh_enough(state_payload):
        if _fresh_enough(board_snapshot_payload):
            state_payload = board_snapshot_payload
        else:
            _safe_queue_intelligence_state_refresh(dict(payload))
            queued_state = read_latest_intelligence_state(dict(payload))
            if _fresh_enough(queued_state):
                state_payload = queued_state
            else:
                # Nothing date-matched is available yet -- a background
                # refresh was just queued above. Serve the best
                # content-bearing, not-too-old candidate we do have rather
                # than an empty board, but say so explicitly instead of
                # presenting it as current.
                stale_fallback = next(
                    (
                        candidate
                        for candidate in (queued_state, state_payload, board_snapshot_payload)
                        if isinstance(candidate, dict) and _response_has_board_content(candidate) and _stale_within_threshold(candidate) and _matches_requested_sport(candidate)
                    ),
                    None,
                )
                if stale_fallback is not None:
                    state_payload = dict(stale_fallback)
                    state_payload["stale"] = True
                    state_payload["freshness_state"] = "stale"
                else:
                    state_payload = _empty_default_intelligence_response()
                    state_payload["queued"] = True
    candidate_count = _response_candidate_count(state_payload) if isinstance(state_payload, dict) else 0
    if candidate_count <= 0 or not isinstance(state_payload, dict) or not _response_has_board_content(state_payload):
        _safe_queue_intelligence_state_refresh(dict(payload))
        queued_state = read_latest_intelligence_state(dict(payload))
        # This is the same re-fetch-after-queuing pattern as above, so it
        # needs the same discipline: "has content" alone previously let this
        # block re-accept the identical stale, wrong-date cache it was just
        # rejected for above, silently undoing that rejection.
        if _fresh_enough(queued_state):
            state_payload = queued_state
        elif isinstance(queued_state, dict) and _response_has_board_content(queued_state) and _stale_within_threshold(queued_state) and _matches_requested_sport(queued_state):
            state_payload = dict(queued_state)
            state_payload["stale"] = True
            state_payload["freshness_state"] = "stale"
        else:
            state_payload = _empty_default_intelligence_response()
            state_payload["queued"] = True
    response = dict(state_payload)
    response.setdefault("ok", True)
    response.setdefault("response", dict(response))
    response.setdefault(
        "board_contract",
        {
            "schema": "intelligence_board_v1",
            "top_overall": [],
            "by_sport": {},
            "live": [],
            "pregame": [],
            "portfolio": {},
            "parlays": [],
        },
    )
    _attach_intelligence_response_aliases(response)
    LAST_RESULT = dict(response.get("response") or response.get("analysis") or {})
    _envelope = _debug_state_fields(response, source="snapshot_read")
    _envelope["selected_date"] = str(payload.get("date") or payload.get("selected_date") or central_today_iso()).strip() or central_today_iso()
    _http_response = _versioned_query_json_response(response, _envelope)
    _LOGGER.info("BETTING_BOARD_REFRESH_CANDIDATE_COUNT", extra={"selected_date": _envelope.get("selected_date"), "candidate_count": candidate_count, "source": "query_api"})
    _LOGGER.info("BETTING_BOARD_REFRESH_COMPLETE", extra={"selected_date": _envelope.get("selected_date"), "candidate_count": candidate_count, "source": "query_api"})
    return _no_cache_response(_http_response)


@intelligence_bp.post("/api/intelligence/portfolio-event")
def intelligence_portfolio_event_api():
    try:
        payload = request.get_json(silent=True) or {}
        portfolio_event = payload.get("portfolio_event")
        if not isinstance(portfolio_event, dict):
            portfolio_event = payload.get("event") if isinstance(payload.get("event"), dict) else None
        if not isinstance(portfolio_event, dict):
            response = jsonify({"ok": False, "error": "portfolio_event is required."})
            response.status_code = 400
            return _no_cache_response(response)

        # #297. Normalize BEFORE the bundle is built and persisted: a board row
        # names teams `home_team`/`away_team`, the settlement key extractor
        # reads `home`/`away`/`team`, and those never collide -- so a bet logged
        # from an L2-A row reaches the ledger with no team value in its key set
        # and can never be matched to a graded row. Measured on production:
        # a game row's key set was {event_id, market}, neither of which a graded
        # row ever emits. It returns 200 and fails silently at grading, so this
        # has to happen on the write path rather than be repaired later.
        from syndicate.features.shared.evaluation_settlement import normalize_portfolio_event_identity

        portfolio_event = normalize_portfolio_event_identity(portfolio_event)

        selected_date = str(payload.get("date") or payload.get("selected_date") or central_today_iso()).strip() or central_today_iso()
        question = str(payload.get("question") or "manual portfolio event").strip() or "manual portfolio event"
        sport = str(payload.get("sport") or "").strip() or None
        persist = bool(payload.get("persist", True))

        bundle = build_intelligence_evaluation_bundle(
            query={"question": question, "selected_date": selected_date, "sport": sport},
            response={
                "selected_date": selected_date,
                "sport": sport,
                "recommendations": [],
                "portfolio_events": [dict(portfolio_event)],
            },
            persist=persist,
        )
        response_payload = {
            "ok": True,
            "selected_date": selected_date,
            "question": question,
            "portfolio_event": dict(portfolio_event),
            "evaluation_bundle": bundle,
            "evaluationBundle": dict(bundle),
            "portfolio_tracking": dict(bundle.get("portfolio_tracking") or {}),
            "portfolioTracking": dict(bundle.get("portfolio_tracking") or {}),
            "portfolio_events": dict(bundle.get("portfolio_events") or {}),
            "portfolioEvents": dict(bundle.get("portfolio_events") or {}),
            "portfolio_event_records": list(bundle.get("portfolio_event_records") or []),
            "portfolioEventRecords": list(bundle.get("portfolio_event_records") or []),
            "recommendation_history": dict(bundle.get("history") or {}),
            "recommendationHistory": dict(bundle.get("history") or {}),
            "performance_analytics": dict(bundle.get("performance_analytics") or {}),
            "performanceAnalytics": dict(bundle.get("performance_analytics") or {}),
        }
        return _no_cache_response(jsonify(response_payload))
    except Exception:
        _LOGGER.exception("INTELLIGENCE STATUS FAILURE")
        raise


def _quote_ref_for_payload(source: dict[str, Any], *, fallback: dict[str, Any]) -> dict[str, Any] | None:
    """Look up the per-book quote behind one logged bet (or one parlay leg).

    Never raises: failing to resolve a quote must not stop a bet being logged.
    A bet with no quote is worse than one with a quote, but a bet that silently
    404s because the odds log was mid-write is worse than both.
    """
    try:
        from syndicate.features.shared.odds_book_quotes import quote_ref_for_bet

        date_str = (
            source.get("game_date")
            or fallback.get("game_date")
            or fallback.get("selected_date")
            or central_today_iso()
        )
        return quote_ref_for_bet(
            sport=source.get("sport") or fallback.get("sport"),
            date_str=str(date_str)[:10],
            event_id=source.get("event_id") or fallback.get("event_id"),
            market=source.get("market") or fallback.get("market"),
            selection=source.get("pick") or source.get("selection"),
            line=source.get("line"),
            player_name=source.get("player_name") or source.get("player"),
            bookmaker=source.get("bookmaker") or source.get("book"),
        )
    except Exception:
        _LOGGER.exception("PORTFOLIO BET QUOTE LOOKUP FAILURE")
        return None


@intelligence_bp.post("/api/portfolio/bets")
def portfolio_bets_api():
    # Writes into data/prediction_ledger.json -- the same store /portfolio
    # reads (syndicate/features/prediction_ledger.py) -- unlike
    # /api/intelligence/portfolio-event above, which writes into a
    # separate evaluation ledger the Portfolio page never reads. The bet
    # slip's "Log to portfolio" action needs THIS endpoint to actually
    # show up as a position.
    try:
        payload = request.get_json(silent=True) or {}
        bet_type = str(payload.get("bet_type") or "straight").strip().lower() or "straight"
        stake = payload.get("stake")
        odds = payload.get("odds")
        recommendation_id = payload.get("recommendation_id")
        # Key names match what prediction_reconciliation.py's _prediction_keys/
        # _prediction_date already read from features_snapshot (event_id/
        # game_id/line/selected_date/date/game_date) -- no reconciliation
        # read-side changes needed for those. "pick" (the wagered Over/Under
        # side) is new: without it, a straight prop bet's ledger entry has no
        # way to be graded even once real actual/line data exists, since
        # `selection` is the player's name, not the side.
        features_snapshot_fields = {
            "recommendation_id": recommendation_id,
            "pick": payload.get("pick"),
            "line": payload.get("line"),
            "event_id": payload.get("event_id"),
            "game_date": payload.get("game_date"),
        }
        features_snapshot = {key: value for key, value in features_snapshot_fields.items() if value not in (None, "")} or None

        if bet_type == "parlay":
            legs = payload.get("legs")
            if not isinstance(legs, list) or not legs:
                response = jsonify({"ok": False, "error": "legs is required for a parlay bet."})
                response.status_code = 400
                return _no_cache_response(response)
            sport = "multi"
            market = "parlay"
            selection = f"{len(legs)}-leg parlay"
        else:
            legs = None
            sport = payload.get("sport")
            market = payload.get("market")
            selection = payload.get("selection")
            if not sport or not market or not selection:
                response = jsonify({"ok": False, "error": "sport, market, and selection are required for a straight bet."})
                response.status_code = 400
                return _no_cache_response(response)

        # WHICH PORTFOLIO (2026-09-10). The slip's picker sends one of the manual
        # books (`portfolio_books.py`); absent means the default book. An id that
        # names no book is REFUSED rather than stored -- stored, the bet would be
        # filed under a portfolio nobody can open, and read back in the default
        # book only by the fallback that exists for deleted ones.
        portfolio_id = str(payload.get("portfolio_id") or "").strip() or None
        if portfolio_id is not None:
            from syndicate.features.shared.portfolio_books import get_book

            if get_book(portfolio_id) is None:
                response = jsonify({"ok": False, "error": f"unknown portfolio {portfolio_id!r}."})
                response.status_code = 400
                return _no_cache_response(response)

        # Record the price we struck at, across every book quoting it. This is
        # the OPENING half of CLV; nothing else in the system captures it, and a
        # bet logged without it can never have a closing-line value no matter
        # what settlement does later. Unrecorded here is unrecoverable -- the
        # same failure as #208, where the books were lost not by decision but
        # because nothing wrote them down. Per-leg for a parlay, since each leg
        # has its own market and its own close.
        if bet_type == "parlay":
            for leg in legs or []:
                if not isinstance(leg, dict) or leg.get("quote"):
                    continue
                resolved = _quote_ref_for_payload(leg, fallback=payload)
                # Only stamp a leg when a quote actually resolved -- writing
                # `quote: None` onto every leg would change the stored shape of
                # legs that have nothing to say, for no gain.
                if resolved:
                    leg["quote"] = resolved
            quote = None
        else:
            quote = _quote_ref_for_payload(payload, fallback=payload)

        record = record_prediction(
            sport=sport,
            market=market,
            selection=selection,
            odds=odds,
            edge=payload.get("edge"),
            confidence=payload.get("confidence"),
            model_probability=payload.get("model_probability"),
            implied_probability=payload.get("implied_probability"),
            stake=stake,
            bet_type=bet_type,
            legs=legs,
            prediction_id=payload.get("prediction_id"),
            features_snapshot=features_snapshot,
            quote=quote,
            portfolio_id=portfolio_id,
        )
        return _no_cache_response(jsonify({"ok": True, "bet": record}))
    except Exception:
        _LOGGER.exception("PORTFOLIO BET RECORD FAILURE")
        raise


@intelligence_bp.get("/intelligence/run")
def run_intelligence():
    selected_date = central_today_iso()
    launch_result: dict[str, Any] | None = None
    launched = False
    try:
        launch_result = launch_refresh_run(
            date=selected_date,
            mode=None,
            phase=None,
            regions=None,
            execution_mode=None,
            skip_mirror=None,
        )
        launched = True
    except Exception:
        launch_result = load_latest_refresh_status()
    _safe_queue_intelligence_state_refresh(_intelligence_page_payload(selected_date, force_refresh=True))
    return jsonify({"ok": True, "selected_date": selected_date, "launched": launched, "refresh": normalize_timestamped_payload(launch_result), "queued": True})


@intelligence_bp.get("/api/intelligence/slate-phases")
def intelligence_slate_phases_api():
    """Each sport's slate phase (pregame / starting_soon / live) for the board's
    sport tabs. READ-ONLY: the observing worker resolves and publishes it
    (`slate_phase.publish_phases`); this route never computes a phase, because
    doing so costs schedule fetches and ESPN subprocesses. Missing or stale
    means an empty `sports` map and no label -- never a guessed one."""
    from syndicate.features.shared.slate_phase import read_published_phases

    return jsonify(read_published_phases(read=read_json_file))


_PROP_PRICE_EDGE_GAME_MARKETS = frozenset({"totals", "totals_alt", "spreads", "spreads_alt", "h2h", "h2h_3_way"})


def prop_price_edges(payload: Any, window: str = "28d") -> dict[str, Any]:
    """The scorecard's LIVE PROP groups whose return at the shown price holds (`edge_holds`, 95% CI above 0).

    User 2026-12-04 ("If nothing is green our app is a failure ... get me some quick wins"): the board's PRICE EDGE
    badge, the same grade that turns a Games-rail card green on price (`/api/model-scorecard/rail-cells`, which keeps
    only game lines). The scorecard's own grade, nothing recomputed. Keyed `sport|market (lower case)|segment`.
    """
    if not isinstance(payload, dict):
        return {"ok": False, "error": "no_scorecard"}
    win = ((payload.get("windows") or {}).get(window)) or {}
    cells: dict[str, dict[str, Any]] = {}
    # 2026-12-06 (coordinator: make the pregame grades easy to act on, display-only, default-off): PREGAME prop groups
    # that hold go to their own map, so a live row never borrows a pregame grade. The page shows them only when the
    # browser has opted in to pregame grades (the rail's PREGAME GRADES box).
    pregame_cells: dict[str, dict[str, Any]] = {}
    for row in win.get("price_cells") or []:
        if not isinstance(row, dict) or row.get("phase") not in ("live", "pregame") or row.get("verdict") != "edge_holds":
            continue
        market = str(row.get("market") or "").strip().lower()
        ci = row.get("roi_ci95")
        if not market or market in _PROP_PRICE_EDGE_GAME_MARKETS or not isinstance(ci, list) or len(ci) != 2:
            continue
        try:
            if float(ci[0]) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        key = f"{str(row.get('sport') or '').strip().lower()}|{market}|{row.get('segment') or 'full'}"
        target = cells if row.get("phase") == "live" else pregame_cells
        target[key] = {f: row.get(f) for f in ("realised_roi", "roi_ci95", "games", "dates", "predicted_ev")}
    meta = payload.get("sim_gap_ev") or {}
    return {"ok": True, "generated_at": payload.get("generated_at"), "window": window,
            "window_dates": (meta.get("window") or {}) if isinstance(meta, dict) else {}, "cells": cells,
            "pregame_cells": pregame_cells}


@intelligence_bp.get("/api/intelligence/prop-price-edges")
def intelligence_prop_price_edges_api():
    """READ-ONLY, a few hundred bytes: which live prop groups carry the board's PRICE EDGE badge."""
    from syndicate.blueprints.model_scorecard import LATEST, _read_json

    payload, status = _read_json(LATEST)
    if status != 200:
        return jsonify(payload), status
    response = jsonify(prop_price_edges(payload))
    response.headers["Cache-Control"] = "max-age=300"
    return response


_STATUS_PICK_LIMIT = 150


def _status_single_copy_enabled() -> bool:
    """Serve the board ONCE, under `status`, instead of also echoing it at top level.

    Why: the handler spread every state key at top level AND nested the same
    state under `status`, so the body carried the board twice -- 201,652,054 B
    in 195,711 ms on the fleet 2026-12-03 (105.6 MB on 11-09). A 60 s
    diagnostic read (`scripts/diagnose_betting_pipeline.py`) can never finish,
    and one call holds a web worker for minutes.
    On: top level keeps only scalars (candidate_count, snapshot_generated_at,
    debug fields...); every dict/list is read from `status`. ABSENT = OFF, and
    off is byte-identical to before. `SYNDICATE_INTELLIGENCE_STATUS_SINGLE_COPY`.
    Not a betting change: no worker reads this response.
    """
    raw = str(os.environ.get("SYNDICATE_INTELLIGENCE_STATUS_SINGLE_COPY") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


@intelligence_bp.get("/api/intelligence/status")
def intelligence_status_api():
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    selected_sport = str(request.args.get("sport") or "").strip() or "all"
    refresh_requested = str(request.args.get("refresh") or request.args.get("force_refresh") or "").strip().lower() in {"1", "true", "yes", "on"}
    if refresh_requested:
        _LOGGER.info("BETTING_BOARD_REFRESH_START", extra={"selected_date": selected_date, "source": "status_api", "refresh_requested": True})
    status_payload = _intelligence_page_payload(selected_date, sport=selected_sport, force_refresh=False)
    stale_snapshot = False
    current_snapshot = read_latest_intelligence_state(dict(status_payload))
    state_candidate_count = _response_candidate_count(current_snapshot) if isinstance(current_snapshot, dict) else 0
    has_snapshot = isinstance(current_snapshot, dict) and _response_has_board_content(current_snapshot)
    if not refresh_requested:
        stale_snapshot = bool(_response_selected_date(current_snapshot) and _response_selected_date(current_snapshot) != selected_date)
    if refresh_requested:
        _safe_queue_intelligence_state_refresh(_intelligence_page_payload(selected_date, sport=selected_sport, force_refresh=True))
    elif not has_snapshot:
        _safe_queue_intelligence_state_refresh(_intelligence_page_payload(selected_date, sport=selected_sport, force_refresh=True))
    elif stale_snapshot:
        _safe_queue_intelligence_state_refresh(_intelligence_page_payload(selected_date, sport=selected_sport, force_refresh=True))
    status = read_latest_intelligence_state(dict(status_payload))
    board_snapshot = read_latest_intelligence_board_snapshot_response(status_payload, force_refresh=False)
    if state_candidate_count <= 0 and _response_candidate_count(board_snapshot) > 0 and _response_has_board_content(board_snapshot):
        status = board_snapshot
    elif not isinstance(status, dict) or not _response_has_board_content(status):
        if _response_candidate_count(current_snapshot) > 0 and _response_has_board_content(current_snapshot):
            status = current_snapshot
        elif _response_candidate_count(board_snapshot) > 0 and _response_has_board_content(board_snapshot):
            status = board_snapshot
        else:
            queued_state = read_latest_intelligence_state(dict(status_payload))
            if _response_candidate_count(queued_state) > 0 and _response_has_board_content(queued_state):
                status = queued_state
            else:
                status = _empty_default_intelligence_response()
    # ONE LIST (lane intelligence-evidence-coverage, user 2026-10-07, approach
    # A): the pick lists come from the Layer 2 board every other surface reads
    # (`read_combined_intelligence_response`); the build/freshness fields stay
    # the worker state's. Legacy picks ride along as `legacy_recommendations`
    # for the comparison window. Capped: this payload echoes the state twice.
    if isinstance(status, dict):
        from syndicate.features.intelligence_layer2_view import layer2_board_view, overlay_pick_lists

        status = overlay_pick_lists(status, layer2_board_view(selected_date, limit=_STATUS_PICK_LIMIT))
    state_snapshot = dict(status)
    response_payload = {"ok": True, "status": state_snapshot}
    if isinstance(status, dict) and _response_has_board_content(status):
        single_copy = _status_single_copy_enabled()
        for key, value in status.items():
            if key == "ok":
                continue
            if single_copy and isinstance(value, (dict, list)):
                continue
            response_payload[key] = normalize_timestamped_payload(value)
        if single_copy:
            response_payload["status_single_copy"] = True
    response_payload.update(_debug_state_fields(state_snapshot, source="snapshot_read"))
    response_payload["selected_date"] = selected_date
    _LOGGER.info("BETTING_BOARD_REFRESH_DATE", extra={"selected_date": selected_date, "candidate_count": _response_candidate_count(state_snapshot), "source": "status_api"})
    _LOGGER.info("BETTING_BOARD_REFRESH_COMPLETE", extra={"selected_date": selected_date, "candidate_count": _response_candidate_count(state_snapshot), "source": "status_api"})
    return _no_cache_response(jsonify(response_payload))


# Re-exported from the shared module so the worker that BUILDS the chips and
# the endpoint that SERVES them cannot drift apart on which sports exist.
_GAME_CHIP_DEFAULT_SPORTS = list(GAME_CHIP_DEFAULT_SPORTS)


def _game_chip_artifact_max_age_seconds() -> float:
    """How old the worker's chip artifact may be before this handler rebuilds. `#564`.

    120 s, chosen against the page's own poll rather than picked round: the
    board polls `/api/board/game-chips` every 60 seconds, so a two-poll
    allowance keeps the artifact authoritative through ordinary publish jitter
    and gives way the moment the worker actually falls behind.

    Raise it toward the publish cadence to favour the worker and accept a
    staler scoreboard; set it very high to restore `#545`'s
    always-read-the-artifact behaviour exactly.
    """
    raw = str(os.environ.get("SYNDICATE_GAME_CHIP_ARTIFACT_MAX_AGE_SECONDS") or "").strip()
    if raw:
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            pass
    return 120.0


def _past_date_chip_artifact_enabled() -> bool:
    """On unless SYNDICATE_GAME_CHIP_PAST_DATE_ARTIFACT says 0/false/no/off. ABSENT IS ON (display only)."""
    raw = str(os.environ.get("SYNDICATE_GAME_CHIP_PAST_DATE_ARTIFACT") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _past_date_chip_artifact_decision(
    selected_date: str, published: Any, *, today: str | None = None
) -> tuple[bool, str]:
    """Whether a PAST date's worker chip artifact is final, so it is served whatever its age.

    Lane past-date-chips-latency, 2026-11-29. THE COST: for a past date the worker's artifact is always older
    than the 120 s freshness bound (`_game_chip_artifact_max_age_seconds`), so every past-date request rebuilt
    every sport inline in the request thread. On Saturday 11-28 the three browser loads of 11-27's full board
    took 80.0, 72.5 and 68.7 s. Each ran on a web worker that was also serving the page's board query
    (36-50 s), its home page or embed (35 s) and an overlay board build, with gen-2 GC pauses, and each
    recycled for memory before it answered. The same build took 2-10 s for the 8 AM grader that morning.

    THE 120 s BOUND IS ABOUT LIVE STATE, and a past date's own games are over. The worker keeps publishing the
    prior date while its games run (`_maybe_carry_over_prior_date_layer2`), and its last write lands after the
    date ends: 12:37-5:53 AM CST the next morning for 11-19..11-28 (fleet keyvalue, read 2026-11-29). On a clean
    date that artifact equals the inline build on every chip dated that day except `plays` (prop grading lands
    later; the serve re-reads it). Measured 11-21, 11-26, 11-27.

    Served only when ALL of these hold (each refusal is named in the reason):
    - the switch is on, and the date is before Central today (`not_past`);
    - the artifact exists and holds a chip list (`no_artifact`);
    - it was written after the date ended, at Central midnight (`undateable`, `written_before_day_end`).
    Otherwise the request builds inline, as before. A chip of that day still marked `live` is handled at the
    serve (`_refresh_from_newer_artifacts`), not here: at most it costs one sport, not the whole date.
    """
    if not _past_date_chip_artifact_enabled():
        return False, "off"
    today_value = str(today or "").strip() or central_today_iso()
    selected = str(selected_date or "").strip()
    try:
        day = datetime.fromisoformat(selected).date()
        today_date = datetime.fromisoformat(today_value).date()
    except ValueError:
        return False, "bad_date"
    if day >= today_date:
        return False, "not_past"
    if not isinstance(published, Mapping) or not isinstance(published.get("chips"), list):
        return False, "no_artifact"
    raw = str(published.get("written_at") or "").strip()
    try:
        written = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return False, "undateable"
    if written.tzinfo is None:
        written = written.replace(tzinfo=timezone.utc)
    from syndicate.features.shared.timezone import CENTRAL_TIMEZONE

    next_day = day + timedelta(days=1)
    day_end = datetime(next_day.year, next_day.month, next_day.day, tzinfo=CENTRAL_TIMEZONE)
    if written < day_end:
        return False, "written_before_day_end"
    return True, "ok"


def _chip_identity(chip: Mapping[str, Any]) -> tuple[str, str]:
    return str(chip.get("sport") or "").strip().lower(), str(chip.get("game_key") or "").strip()


class _ChipArtifactIndex:
    """The worker's chip artifact per date, read once per request and indexed by (sport, game_key)."""

    def __init__(self) -> None:
        self._by_date: dict[str, dict[tuple[str, str], Mapping[str, Any]]] = {}

    def get(self, day: str) -> dict[tuple[str, str], Mapping[str, Any]]:
        if day not in self._by_date:
            from pipeline.intelligence_state import read_game_chips

            index: dict[tuple[str, str], Mapping[str, Any]] = {}
            try:
                own = read_game_chips(day)
            except Exception:  # noqa: BLE001 -- an unreadable date has no copies
                own = None
            if isinstance(own, Mapping) and isinstance(own.get("chips"), list):
                for chip in own["chips"]:
                    if isinstance(chip, Mapping) and _chip_identity(chip)[1]:
                        index[_chip_identity(chip)] = chip
            self._by_date[day] = index
        return self._by_date[day]


# A past day's chip in one of these states is over; any other state on a past day is a write the feed had not
# yet closed (`live`, `pregame`, `suspended`), so it is refreshed (`_refresh_from_newer_artifacts`).
_PAST_DAY_TERMINAL_CHIP_STATES = frozenset({"final", "postponed", "cancelled", "canceled"})


def _newer_artifact_dates(selected_date: str, *, today: str | None = None) -> list[str]:
    """Where a newer copy of a past day's chip is looked for, freshest write first: today (rebuilt every ~2 min),
    tomorrow, then each day back to the day after `selected_date`. At most 14."""
    try:
        day = datetime.fromisoformat(selected_date).date()
        last = datetime.fromisoformat(str(today or "").strip() or central_today_iso()).date()
    except ValueError:
        return []
    out = [last.isoformat(), (last + timedelta(days=1)).isoformat()]
    out += [(last - timedelta(days=n)).isoformat() for n in range(1, max(0, (last - day).days))]
    return out[:14]


PAST_DATE_CHIPS_OWN_WEEK_ENV = "SYNDICATE_PAST_DATE_CHIPS_OWN_WEEK"


def _own_week_artifacts_enabled() -> bool:
    return str(os.environ.get(PAST_DATE_CHIPS_OWN_WEEK_ENV) or "").strip().lower() in {"1", "true", "on", "yes"}


def _extend_with_following_days(order: list, selected_date: str, *, today: str | None = None, days: int = 8) -> list:
    """`order` plus the `days` dates after `selected_date` (not after today), freshest first, each once."""
    try:
        day = datetime.fromisoformat(selected_date).date()
        last = datetime.fromisoformat(str(today or "").strip() or central_today_iso()).date()
    except ValueError:
        return list(order)
    out = list(order)
    for n in range(days, 0, -1):
        candidate = day + timedelta(days=n)
        if candidate <= last and candidate.isoformat() not in out:
            out.append(candidate.isoformat())
    return out


def _refresh_from_newer_artifacts(
    chips: list, selected_date: str, *, today: str | None = None, artifacts: _ChipArtifactIndex | None = None
) -> dict[str, Any]:
    """Bring a past date's frozen chips up to what an inline build would serve now, from NEWER worker artifacts.

    Two kinds of chip need it (measured on the fleet's 11-19..11-28 artifacts, 2026-11-29):
    - LATER-DATED chips: a date's list also holds games after it (soccer's matchday window, the NFL week), and
      the inline build gives them their state now. 206-292 per date; each takes the same game's copy from
      today's, tomorrow's or its own date's artifact (at most three reads). 11-27's 2 postponed soccer games
      read `pregame` in the frozen copy and `postponed` in today's.
    - A SAME-DAY chip not in a terminal state (`_PAST_DAY_TERMINAL_CHIP_STATES`; an undated chip counts as that
      day's): 11-25's last write held 5 NBA and 2 NCAAB games `live` and 16 undated NFL week-12 chips
      `pregame`, GB @ LA among them (FINAL in the inline build); 11-28's held DAL @ POR at `live 101'` (so did
      the inline build). Each takes the same game's copy from the freshest artifact that lists it
      (`_newer_artifact_dates`), whatever that copy's state: it was built later from the sources an inline
      build reads now. One no newer artifact lists stays, and its SPORT is returned for an inline rebuild.
    Keyed (sport, game_key). Reads artifacts only. Returns {spliced, stale, resolved, rebuilt_sports}.
    """
    artifacts = artifacts or _ChipArtifactIndex()
    order = _newer_artifact_dates(selected_date, today=today)
    # THE 14-DATE WINDOW OUTAGES A PAST DATE'S OWN WEEK `[2026-12-14, lane board-memory-owner, lead 2026-12-01]`.
    # `_newer_artifact_dates` stops at 14 entries counted from TODAY, so a date more than ~2 weeks old never reaches
    # the artifacts written the week after it: 11-26/11-27's NFL week-12 chips are undated (start_time_utc null)
    # and read `pregame` in their frozen copy, while the 11-30 artifact holds all 16 final. Measured 12-14 on the
    # fleet: 10 of 16 still `pregame` on both dates. With the switch on, a stale chip also searches the 8 days
    # after its date (freshest first, after the window). Display only; absent = off = the old window, byte-identical.
    if _own_week_artifacts_enabled():
        order = _extend_with_following_days(order, selected_date, today=today)
    spliced = stale = resolved = 0
    unresolved: set[str] = set()
    for position, chip in enumerate(chips):
        if not isinstance(chip, Mapping):
            continue
        chip_day = _chip_central_date(chip) or selected_date
        identity = _chip_identity(chip)
        if chip_day > selected_date:
            where = list(dict.fromkeys(order[:2] + [chip_day]))
        elif str(chip.get("state") or "").strip().lower() not in _PAST_DAY_TERMINAL_CHIP_STATES:
            stale += 1
            where = order
        else:
            continue
        fresh = None
        if identity[1]:
            for day in where:
                fresh = artifacts.get(day).get(identity)
                if fresh is not None:
                    break
            # A LATER-DATED chip whose own day has also ended: its own date's artifact can predate the game's end
            # (11-26/27's NFL week 12: 11-29's last write held 10 Sunday games `pregame`, and today's and
            # tomorrow's list week 13 only), so a non-terminal copy keeps looking, freshest first, for a terminal
            # one. None found: the first copy stands, as before.
            if (
                chip_day > selected_date
                and order
                and chip_day < order[0]
                and (fresh is None or str(fresh.get("state") or "").strip().lower() not in _PAST_DAY_TERMINAL_CHIP_STATES)
            ):
                for day in order:
                    if day in where:
                        continue
                    candidate = artifacts.get(day).get(identity)
                    if candidate is not None and str(candidate.get("state") or "").strip().lower() in _PAST_DAY_TERMINAL_CHIP_STATES:
                        fresh = candidate
                        break
        if fresh is not None:
            chips[position] = dict(fresh)
            if chip_day > selected_date:
                spliced += 1
            else:
                resolved += 1
        elif chip_day <= selected_date:
            unresolved.add(identity[0])
    return {"spliced": spliced, "stale": stale, "resolved": resolved, "rebuilt_sports": sorted(unresolved)}


def _past_date_chips_needing_plays(chips: list) -> list:
    """The past-date chips whose `plays` line can still change, so only they are re-read from the record.

    Measured 12-03 (lane past-date-chips-latency, read-only, fresh process per date): `attach_plays` was the cold
    cost of an artifact-backed past-date GET -- 2.1 s CPU for 11-23, 4.0 s for 11-24, 5.5 s for 11-25 -- because
    a date's chips span 17-22 game days (the soccer window, the NFL week, spliced later-dated chips) and each day's
    whole `layer2_game_plays` file (1-2.3 MB) plus two `layer2_pick_results` files were parsed and every play
    graded: 22.3 MB of JSON for 11-23. Grows with the date's age.
    A chip whose stamp is settled -- it has a `plays` stamp, no prop `pending`, and (final) its `line_results` --
    already reads what a re-read would: lines are graded from the chip's own final score, props from results that
    are written once. Only a chip with no stamp, a pending prop, or a final without line results is re-read.
    `SYNDICATE_GAME_CHIP_PAST_DATE_PLAYS_ALL=1` re-reads every chip (the old serve)."""
    if str(os.environ.get("SYNDICATE_GAME_CHIP_PAST_DATE_PLAYS_ALL") or "").strip().lower() in {"1", "true", "on", "yes"}:
        return list(chips)
    out = []
    for chip in chips or []:
        if not isinstance(chip, dict):
            continue
        plays = chip.get("plays")
        if not isinstance(plays, Mapping):
            out.append(chip)
            continue
        state = str(chip.get("state") or "").strip().lower()
        if state in ("postponed", "cancelled", "canceled") and plays.get("void"):
            continue
        props = plays.get("prop_results") if isinstance(plays.get("prop_results"), Mapping) else None
        if (props is not None and (props.get("pending") or 0) > 0) or ((plays.get("props") or 0) and props is None):
            out.append(chip)
            continue
        if state == "final" and (plays.get("lines") or 0) and not isinstance(plays.get("line_results"), Mapping):
            out.append(chip)
            continue
        if state != "final" and state not in ("postponed", "cancelled", "canceled"):
            out.append(chip)
    return out


def _replace_sports(chips: list, rebuilt: list, sports: list[str]) -> list:
    """`chips` with every chip of `sports` replaced by `rebuilt`'s, each sport where its first chip stood."""
    wanted = set(sports)
    groups: dict[str, list] = {}
    for chip in rebuilt or []:
        if isinstance(chip, Mapping) and _chip_identity(chip)[0] in wanted:
            groups.setdefault(_chip_identity(chip)[0], []).append(chip)
    out: list = []
    placed: set[str] = set()
    for chip in chips:
        sport = _chip_identity(chip)[0] if isinstance(chip, Mapping) else ""
        if sport in wanted:
            if sport not in placed:
                out.extend(groups.get(sport, []))
                placed.add(sport)
            continue
        out.append(chip)
    for sport in sorted(wanted - placed):
        out.extend(groups.get(sport, []))
    return out


@intelligence_bp.get("/api/board/live-rail")
def board_live_rail_api():
    # The games rail's live game-line rows between whole-board polls (todo #803, lane live-rail-fast-poll):
    # today's in-play overlay, built through the board's own card path and trimmed to the rail's fields, so the
    # page can refresh the rail every ~15 s without re-fetching the ~5 MB board. Reads the worker's artifacts
    # only. Off switch SYNDICATE_LIVE_RAIL_FAST_POLL=off (`enabled: false`; the page stops polling).
    from syndicate.features.shared.live_rail_rows import live_rail_payload

    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    response = jsonify(live_rail_payload(selected_date))
    response.headers["Cache-Control"] = "no-store"
    return response


def _rail_edge_tiers_enabled() -> bool:
    """RAIL TIERS on the Games rail (intelligence.html `liveRailEdgeTier`; user 2026-12-04). ABSENT IS ON (display
    only); SYNDICATE_RAIL_EDGE_TIERS=0/false/no/off restores the single green model-vs-line outline."""
    raw = str(os.environ.get("SYNDICATE_RAIL_EDGE_TIERS") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _board_honest_edge() -> dict[str, float] | None:
    """`{a, b}` of the honest-edge shift when `SYNDICATE_BOARD_HONEST_EDGE` is on, else None (the page shows nothing new).

    Read in the WEB process and applied by the page to each pregame row's own price and fair: no worker load needed."""
    from syndicate.features.shared import honest_edge

    return {"a": honest_edge.SHIFT_A, "b": honest_edge.SHIFT_B} if honest_edge.stamp_enabled() else None


def _top_plays_stage() -> dict | None:
    """Top plays by stage (SYNDICATE_TOP_PLAYS_STAGE; absent = None = the rail is unchanged). Display only: stage words come from the registry."""
    from syndicate.features.shared import top_plays_stage

    return top_plays_stage.config()


def _rail_green_fresh_quote_mode() -> str:
    """`live_green_fresh_quote.mode()` for the rail page (lane product-optimization-program, Amyn 12-08 "yes to both"):
    "on" = a line whose price is older than the sim's game state is never green. Absent = off. Display only."""
    from syndicate.features.shared.live_green_fresh_quote import mode

    return mode()


def _rail_held_rules() -> list[str]:
    """Rule ids the rail page shows yellow as unproven under current pricing (`rail_held_rules.held_rule_ids`); [] = off."""
    from syndicate.features.shared.rail_held_rules import held_rule_ids

    return list(held_rule_ids())


def _rail_edge_reasons_enabled() -> bool:
    """Green by graded group + a reason line on each coloured rail card (intelligence.html `liveRailCellGrade`; user
    2026-12-04 "Do both labelled", which was the yes it was built default-off for). ABSENT IS ON, like the tier switch,
    so loading it needs no fleet env restart; SYNDICATE_RAIL_EDGE_REASONS=0/false/no/off turns it off. Display only."""
    raw = str(os.environ.get("SYNDICATE_RAIL_EDGE_REASONS") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _rail_prior_date_live_chips_enabled() -> bool:
    """On unless SYNDICATE_RAIL_PRIOR_DATE_LIVE_CHIPS says 0/false/no/off. ABSENT IS ON (display only)."""
    raw = str(os.environ.get("SYNDICATE_RAIL_PRIOR_DATE_LIVE_CHIPS") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _rail_prior_date_chip_max_age_seconds() -> float:
    """How old the PRIOR date's chip artifact may be and still lend its live chips. Default 900 s.

    While the prior-date carryover runs, refresh-worker republishes that date's chips every ~6.5 min (11-27
    06:07-07:03Z). Once nothing is live it stops, and its last artifact can still say `live` for a game that has
    since ended: this bound is how long such a stale `live` can sit on the Today rail.
    """
    raw = str(os.environ.get("SYNDICATE_RAIL_PRIOR_DATE_CHIP_MAX_AGE_SECONDS") or "").strip()
    if raw:
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            pass
    return 900.0


def _chip_central_date(chip: Mapping[str, Any]) -> str | None:
    raw = str(chip.get("start_time_utc") or "").strip()
    if not raw:
        return None
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    from syndicate.features.shared.timezone import CENTRAL_TIMEZONE

    return stamp.astimezone(CENTRAL_TIMEZONE).date().isoformat()


def _prior_date_live_chips(
    selected_date: str,
    sports: list[str],
    chips: list,
    *,
    today: str | None = None,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The PREVIOUS Central date's still-live games, for the Games rail's Today tab after midnight.

    THE GAP (rail monitor R-L, 11-25 and 11-26): at midnight CT the Today rail rolls to the new date, and a game
    still in play from the evening before loses its card. On 11-26 Baylor @ Gonzaga and Texas Tech @ Oregon had 15
    rows each at 11:43 PM and no card from 12:03 AM; on 11-25, five games, one with 125 rows. The reading at 12:43
    AM held 0 chips, 0 board rows and 0 live-rail rows for them: today's chip feed carries no prior-date NCAAB
    game, and the board's lower date bound (todo `#779`) drops them on purpose, because the `portfolio_commit`
    plan is built from that shortlist. This adds the SCOREBOARD only: the card comes back with its score and clock
    and no rows. It changes no board, no row and nothing that places or sizes money.

    The prior date's games are kept alive by refresh-worker's carryover (`_maybe_carry_over_prior_date_layer2`),
    which republishes that date's chips while anything is live. This reads that ARTIFACT only and never builds:
    an inline build here would fan out over every sport on a request thread.

    Bounds, each logged in the returned report's `reason`:
    - opt-in (`carry_prior_live=1`), so other consumers of the endpoint see no change;
    - the request is for Central TODAY (a Tomorrow tab or a deep-linked date gets nothing);
    - within the carryover's own window, `_layer2_carryover_max_hours` past Central midnight (default 6);
    - the prior artifact is at most `_rail_prior_date_chip_max_age_seconds` old (default 900 s);
    - a chip is carried only if its state is `live` AND its own Central date is the prior date, and today's
      list does not already hold that game.
    Carried chips are copies tagged `carried_from_date` / `carried_onto`; the page keeps such a chip only on the
    rail whose date equals `carried_onto`.
    """
    report: dict[str, Any] = {"enabled": _rail_prior_date_live_chips_enabled(), "date": None, "added": 0}
    if not report["enabled"]:
        report["reason"] = "off"
        return [], report
    today_value = str(today or "").strip() or central_today_iso()
    if str(selected_date or "").strip() != today_value:
        report["reason"] = "not_today"
        return [], report
    try:
        today_date = datetime.fromisoformat(today_value).date()
    except ValueError:
        report["reason"] = "bad_date"
        return [], report
    prior_value = (today_date - timedelta(days=1)).isoformat()
    report["date"] = prior_value
    from pipeline.intelligence_state import _layer2_carryover_max_hours, read_game_chips
    from syndicate.features.shared.timezone import CENTRAL_TIMEZONE

    max_hours = _layer2_carryover_max_hours()
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    midnight = datetime(today_date.year, today_date.month, today_date.day, tzinfo=CENTRAL_TIMEZONE)
    hours_since_midnight = (reference - midnight).total_seconds() / 3600.0
    report["hours_since_midnight"] = round(hours_since_midnight, 2)
    if max_hours <= 0 or hours_since_midnight < 0 or hours_since_midnight > max_hours:
        report["reason"] = "outside_window"
        return [], report
    try:
        published = read_game_chips(prior_value)
    except Exception:  # noqa: BLE001 -- never cost today's scoreboard
        _LOGGER.exception("BOARD_GAME_CHIPS_PRIOR_DATE_READ_FAILURE")
        published = None
    if not isinstance(published, dict) or not isinstance(published.get("chips"), list):
        report["reason"] = "no_artifact"
        return [], report
    age = _timestamp_age_seconds(published.get("written_at"))
    report["artifact_age_seconds"] = None if age is None else round(age, 1)
    if age is None or age > _rail_prior_date_chip_max_age_seconds():
        report["reason"] = "artifact_stale"
        return [], report
    wanted = {str(slug).strip().lower() for slug in sports}
    have = {
        (str(chip.get("sport") or "").strip().lower(), str(chip.get("game_key") or "").strip())
        for chip in chips
        if isinstance(chip, Mapping)
    }
    carried: list[dict[str, Any]] = []
    for chip in published["chips"]:
        if not isinstance(chip, Mapping):
            continue
        sport = str(chip.get("sport") or "").strip().lower()
        if sport not in wanted or str(chip.get("state") or "").strip().lower() != "live":
            continue
        if _chip_central_date(chip) != prior_value:
            continue
        identity = (sport, str(chip.get("game_key") or "").strip())
        if identity[1] and identity in have:
            continue
        copy = dict(chip)
        copy["carried_from_date"] = prior_value
        copy["carried_onto"] = today_value
        carried.append(copy)
    report["added"] = len(carried)
    report["reason"] = "ok"
    return carried, report


@intelligence_bp.get("/api/board/game-chips")
def board_game_chips_api():
    # Shared scoreboard hydration for the Layer 1 and Layer 2 mini game
    # cards: team abbreviations, live scores, and an inning/quarter/clock or
    # scheduled-start status token per game. Read-only over the same
    # artifact-backed provider payloads the home page rails use.
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    sports_raw = str(request.args.get("sports") or "").strip()
    sports = [part.strip().lower() for part in sports_raw.split(",") if part.strip()] or list(_GAME_CHIP_DEFAULT_SPORTS)
    # `#545`. READ THE WORKER'S ARTIFACT. This handler used to call
    # `build_game_chips` inline, which fans out over every sport and -- for
    # soccer -- over every league, two matchdays each. That is computation in a
    # request handler, which the worker-split rule forbids outright, and the
    # widening that fixed the coverage gap is what made it indefensible rather
    # than merely against the rules.
    #
    # `source` is on the RESPONSE, not just in a log, because the two paths
    # produce chips that look identical and are not: one is what the worker
    # published, the other is this service recomputing. Without it, a permanent
    # publish failure is invisible -- the board keeps working and the request
    # fan-out `#545` set out to remove is quietly still running.
    # `#564`. SERVE THE FRESHER OF THE TWO, rather than always preferring the
    # artifact.
    #
    # THE REGRESSION THIS FIXES, reported by the user: "the compact cards used
    # to be updated every 60s". They did. Before `#545` this handler called
    # `build_game_chips` inline, and that call holds its own 30-second TTL
    # cache -- so the page's 60-second poll always got a scoreboard at most 30
    # seconds old. `#545` replaced it with an unconditional read of the worker's
    # artifact, which is written once per `build_layer2_shortlist`.
    #
    # MEASURED 2026-08-25, in a window with NO DEPLOYS AT ALL (22:36:13Z ->
    # 23:48:19Z), consecutive `GAME_CHIPS_PUBLISHED` gaps were:
    #
    #     4m58s  3m23s  5m19s  18m55s  7m20s  5m02s  3m30s
    #
    # So a 60-second scoreboard became a ~5-minute one on a quiet evening, and a
    # 20-54 minute one while refresh-worker was being redeployed. The deploy
    # storm made it acute; this made it chronic.
    #
    # AND `#545` DID NOT ACTUALLY REMOVE THE FAN-OUT IT WAS WRITTEN FOR. Web
    # still builds chips inline several times a minute -- `_refresh_layer2_live_state`
    # (`intelligence_state.py`) calls the same `build_game_chips` for the L2-A
    # live restate on the board path, which logs `LAYER2_LIVE_RESTATED` at
    # 02:39:34, 02:40:23, 02:40:45, 02:42:20, 02:42:24, 02:44:56Z on one
    # instance. So the cost `#545` moved to the worker was never actually taken
    # off web; only the BENEFIT was. This handler was reading a five-minute-old
    # artifact while the same process built fresh chips one function away.
    #
    # WHY A THRESHOLD RATHER THAN "ALWAYS BUILD INLINE": an inline build is
    # always newer by construction, so a plain "fresher wins" would never read
    # the artifact again and would reinstate the full per-request fan-out
    # unconditionally. The threshold keeps the worker's artifact authoritative
    # whenever it is actually keeping up -- which is the state `#545` wanted and
    # the state a faster publish cadence would restore -- and only pays for a
    # build when it is not.
    #
    # THE INLINE BUILD IS BOUNDED, not per-request: `build_game_chips` caches on
    # (date, sports) for 30 seconds, so a hot endpoint costs one real build per
    # 30 seconds regardless of traffic.
    artifact_max_age = _game_chip_artifact_max_age_seconds()
    chips: list = []
    source = "worker_artifact"
    published = None
    artifact_age: float | None = None
    try:
        from pipeline.intelligence_state import read_game_chips

        published = read_game_chips(selected_date)
    except Exception:
        _LOGGER.exception("BOARD_GAME_CHIPS_ARTIFACT_READ_FAILURE")

    has_artifact = isinstance(published, dict) and isinstance(published.get("chips"), list)
    if has_artifact:
        artifact_age = _timestamp_age_seconds(published.get("written_at"))

    def _from_artifact() -> list:
        wanted = {str(slug).strip().lower() for slug in sports}
        return [
            chip
            for chip in published["chips"]
            if isinstance(chip, dict) and str(chip.get("sport") or "").strip().lower() in wanted
        ]

    # An UNDATEABLE artifact counts as stale. It is the same rule the rest of
    # this fix follows -- an unreadable stamp is not evidence of freshness -- and
    # here the pessimistic branch is cheap and always correct, just slower.
    artifact_is_fresh = (
        has_artifact and artifact_age is not None and artifact_age <= artifact_max_age
    )
    # A PAST date's artifact is older than the bound by construction; when it is final it is served anyway
    # (`_past_date_chip_artifact_decision`, lane past-date-chips-latency). `None` for a fresh serve or today.
    past_date_artifact: dict[str, Any] | None = None
    if not artifact_is_fresh:
        past_used, past_reason = _past_date_chip_artifact_decision(selected_date, published)
        if past_reason != "not_past":
            past_date_artifact = {"used": past_used, "reason": past_reason}

    if artifact_is_fresh:
        chips = _from_artifact()
        # Lane games-rail-full-detail 2026-10-14: a worker artifact built by
        # older code has no line score on live NBA / WNBA / NHL chips.
        try:
            from syndicate.features.shared.game_chip_scoreboard import attach_served_linescores

            attach_served_linescores(chips, selected_date)
        except Exception:  # noqa: BLE001 -- never cost the scoreboard
            pass
    elif past_date_artifact is not None and past_date_artifact["used"]:
        # Its own `source`: the page's staleness badge keys on `worker_artifact`, and a final past date is
        # not stale. Later-dated and unclosed games take a newer artifact's copy; plays are re-read, because prop
        # results are graded after the worker's last write (the only field that differed, 11-21/26/27).
        # The plays re-read covers rebuilt sports too: it recomputes from the record, so it is idempotent.
        serve_started = time.monotonic()
        source = "worker_artifact_past_date"
        chips = _from_artifact()
        try:
            refreshed = _refresh_from_newer_artifacts(chips, selected_date)
        except Exception:  # noqa: BLE001 -- unrefreshed: rebuild every sport holding a non-terminal chip of that day
            refreshed = {
                "spliced": None,
                "stale": None,
                "resolved": 0,
                "rebuilt_sports": sorted({
                    _chip_identity(c)[0]
                    for c in chips
                    if isinstance(c, Mapping)
                    and (_chip_central_date(c) or selected_date) <= selected_date
                    and str(c.get("state") or "").strip().lower() not in _PAST_DAY_TERMINAL_CHIP_STATES
                }),
            }
        past_date_artifact.update(refreshed)
        rebuild_sports = list(refreshed["rebuilt_sports"])
        if rebuild_sports:
            try:
                chips = _replace_sports(chips, build_game_chips(selected_date, rebuild_sports), rebuild_sports)
            except Exception:  # noqa: BLE001 -- the artifact's copy beats no chip
                _LOGGER.exception("BOARD_GAME_CHIPS_FAILURE")
                past_date_artifact["rebuild_failed"] = True
        try:
            from syndicate.features.shared.game_chip_scoreboard import attach_served_linescores

            attach_served_linescores(chips, selected_date)
        except Exception:  # noqa: BLE001 -- never cost the scoreboard
            pass
        try:
            from syndicate.features.shared.game_chip_plays import attach_plays

            plays_chips = _past_date_chips_needing_plays(chips)
            attach_plays(plays_chips, selected_date)
            past_date_artifact["plays_reread"] = len(plays_chips)
        except Exception:  # noqa: BLE001 -- the plays line must never cost the scoreboard
            pass
        print(
            f"GAME_CHIPS_PAST_DATE date={selected_date} used=True reason={past_date_artifact['reason']} "
            f"written_at={(published or {}).get('written_at')} chips={len(chips)} "
            f"spliced={past_date_artifact.get('spliced')} stale={past_date_artifact.get('stale')} "
            f"resolved={past_date_artifact.get('resolved')} "
            f"rebuilt={','.join(rebuild_sports) or '-'} plays_reread={past_date_artifact.get('plays_reread')} "
            f"serve_ms={round((time.monotonic() - serve_started) * 1000.0)} pid={os.getpid()}",
            flush=True,
        )
    else:
        if past_date_artifact is not None:
            print(
                f"GAME_CHIPS_PAST_DATE date={selected_date} used=False reason={past_date_artifact['reason']} "
                f"written_at={(published or {}).get('written_at') if isinstance(published, dict) else None} "
                f"pid={os.getpid()}",
                flush=True,
            )
        source = (
            "inline_artifact_stale" if has_artifact else "inline_artifact_missing"
        )
        _LOGGER.info(
            "BOARD_GAME_CHIPS_INLINE date=%s reason=%s artifact_age=%s limit=%s",
            selected_date,
            source,
            None if artifact_age is None else round(artifact_age, 1),
            artifact_max_age,
        )
        try:
            chips = build_game_chips(selected_date, sports)
        except Exception:
            _LOGGER.exception("BOARD_GAME_CHIPS_FAILURE")
            # A STALE SCOREBOARD BEATS NO SCOREBOARD. Before this, a failed
            # inline build returned [] and blanked every sport's strip. If an
            # artifact exists at all, serving it degraded is strictly better
            # than serving nothing -- and `source` says which happened, so it
            # cannot pass for a healthy read.
            if has_artifact:
                chips = _from_artifact()
                source = "stale_artifact_after_inline_failure"
            else:
                chips = []
                source = "unavailable"
    # PREGAME LINE: Fanatics' newest saved line (else the next bettable book in config order, named), with when it was checked; "no current line" past two hours.
    # Replaces the footer's old `game_cards` average, which was hours behind (2026-12-31). Display only; same files The Syndicate page reads.
    try:
        from pathlib import Path as _Path

        from syndicate.features.shared.chip_current_line import attach_current_lines
        from syndicate.features.shared.refresh_state_store import data_root as _data_root

        chips = [dict(c) if isinstance(c, dict) else c for c in chips]
        attach_current_lines(chips, _Path(_data_root()))
    except Exception:  # noqa: BLE001
        _LOGGER.exception("BOARD_GAME_CHIPS_CURRENT_LINE_FAILURE")
        for _c in chips:  # a failure must never leave the old average on screen
            if isinstance(_c, dict) and _c.get("state") == "pregame" and str(_c.get("sport") or "") in {"nba", "nhl", "ncaaf", "nfl", "ncaab", "wncaab"}:
                _c["footer"] = "no current line"
    # The Games rail's Today tab after midnight CT: the prior date's still-live games (see
    # `_prior_date_live_chips`). Opt-in, so every other consumer of this endpoint is unchanged.
    prior_date_live = None
    if str(request.args.get("carry_prior_live") or "").strip().lower() in {"1", "true", "yes", "on"}:
        carried, prior_date_live = _prior_date_live_chips(selected_date, sports, chips)
        if carried:
            chips = list(chips) + carried
    try:  # display label only (ESPN's abbreviation); `abbr` stays the matching key. Never fails a response.
        from syndicate.features.shared.chip_display_abbr import attach_display_abbr

        chips = [dict(c) if isinstance(c, dict) else c for c in chips]
        for c in chips:
            if isinstance(c, dict):
                for side in ("away", "home"):
                    if isinstance(c.get(side), dict):
                        c[side] = dict(c[side])
        attach_display_abbr(chips)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("BOARD_GAME_CHIPS_DISPLAY_ABBR_FAILURE")
    try:  # ESPN's start time for display (the books' commence time runs ten minutes late on NBA); `start_time_utc` and `status_token` stay as they were
        from syndicate.features.shared.chip_display_start import attach_display_start
        from syndicate.features.shared.refresh_state_store import data_root

        attach_display_start(chips, data_root())
    except Exception:  # noqa: BLE001
        _LOGGER.exception("BOARD_GAME_CHIPS_DISPLAY_START_FAILURE")
    return _no_cache_response(
        jsonify(
            {
                "ok": True,
                "date": selected_date,
                "chips": chips,
                "source": source,
                "prior_date_live": prior_date_live,
                # ALWAYS THE ARTIFACT'S STAMP, even when chips were built
                # inline, so a reader can see how far behind the worker is. The
                # page keys its staleness badge on `source` being
                # `worker_artifact`, so an inline serve correctly shows no badge
                # -- the scoreboard is fresh, whatever the worker is doing.
                "published_at": (published or {}).get("written_at") if isinstance(published, dict) else None,
                "artifact_age_seconds": None if artifact_age is None else round(artifact_age, 1),
                "artifact_max_age_seconds": artifact_max_age,
                # A past date only: whether its final artifact was served, and why not when it was not.
                "past_date_artifact": past_date_artifact,
            }
        )
    )


def _attach_book_grid_game_state(grid: list, *, sport: str, selected_date: str) -> dict:
    """Delegates to the shared implementation (see board_enrichment)."""
    from syndicate.features.shared.board_enrichment import attach_game_state

    return attach_game_state(grid, sport=sport, selected_date=selected_date)


def _attach_book_grid_projections(grid: list, *, sport: str, selected_date: str) -> dict:
    """Delegates to the shared implementation (see board_enrichment)."""
    from syndicate.features.shared.board_enrichment import attach_projections

    return attach_projections(grid, sport=sport, selected_date=selected_date)


def _attach_book_grid_margin_model(grid: list) -> dict:
    """Delegates to the shared implementation (see board_enrichment)."""
    from syndicate.features.shared.board_enrichment import attach_margin_model

    return attach_margin_model(grid)

@intelligence_bp.get("/api/board/book-grid")
def board_book_grid_api():
    """L1-A: every book's price for every market on a sport/date (S1).

    A SERVE-TIME PIVOT over `book_quotes`, which already holds every book -- 11
    captured on MLB while the board rendered one "best" price. It reads one
    shard and reshapes it; it computes no simulation, generates no artifact and
    adds nothing to any worker. That is what let S1 ship while refresh-worker
    was under a memory observation hold.

    Rows are NOT filtered by quality. This is the Layer 1 research surface: a
    single-book row, or one whose best price is a stale line, still belongs here
    and arrives carrying `gaps` explaining why it is thin. Layer 2 is the
    shortlist; filtering here would make the board look complete when the
    capture is not.
    """
    from syndicate.features.shared.book_grid import book_grid_summary, build_book_grid
    from syndicate.features.shared.book_grid_artifact import read_book_grid_artifact
    from syndicate.features.shared.odds_book_quotes import book_quotes_read_affordable, read_book_quotes, read_quote_last_seen

    sport = str(request.args.get("sport") or "mlb").strip().lower()
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    market_filter = str(request.args.get("market") or "").strip().lower()
    try:
        limit = max(1, min(2000, int(str(request.args.get("limit") or "300").strip())))
    except ValueError:
        limit = 300

    # #322: PREFER THE PRECOMPUTED ARTIFACT. refresh-worker pivots the shard and
    # writes a bounded grid; web reads it. That is the architecture rule ("workers
    # compute, web reads artifacts") and it is the only way this endpoint can serve
    # MLB at all -- one shard read is ~1.3GB resident against a 2GB container.
    #
    # Falls through to the live pivot when the artifact is absent, because small
    # sports genuinely fit and degrading them would be a regression. The guard
    # below is what keeps that fallback honest.
    precomputed = read_book_grid_artifact(sport, selected_date)
    if isinstance(precomputed, dict) and isinstance(precomputed.get("rows"), list):
        grid = list(precomputed.get("rows") or [])
        if market_filter:
            grid = [row for row in grid if str(row.get("market") or "").lower() == market_filter]
        markets = sorted({str(row.get("market") or "") for row in grid if row.get("market")})

        # #328: the enrichment comes UP from the artifact, it is not recomputed
        # here. This branch used to return before the three `_attach_*` calls
        # below, which is how the served board lost Proj/Edge/Date/Game and
        # one-sided Fair the moment the artifact started being preferred.
        #
        # Decided on the DATA, not on the version number. A version int is a
        # claim about a payload; the coverage keys are the payload. If a future
        # writer bumps the version and forgets the enrichment, reading the label
        # would report `enriched: true` over blank columns -- which is precisely
        # the failure being fixed, wearing a version number.
        has_enrichment = "projections" in precomputed and "game_state" in precomputed

        # ABSENT IS NOT EMPTY, and the two must not serialize the same way.
        # `{"rows_with_projection": 0}` means "we joined and found nothing";
        # `null` here means "this artifact was written before anything joined".
        # Handing back an empty dict would let a pre-#328 artifact render as a
        # slate with no model opinion, which is the exact misreading that let
        # this sit unnoticed. Web can ship before refresh-worker -- and after a
        # CANCELLED worker deploy it silently keeps running the old commit --
        # so this window is real and self-healing, not hypothetical.
        enrichment_state = "from_artifact" if has_enrichment else "artifact_predates_enrichment"
        return _no_cache_response(
            jsonify(
                {
                    "ok": True,
                    "source": "precomputed_artifact",
                    "generated_at": precomputed.get("generated_at"),
                    "artifact_version": precomputed.get("version"),
                    "enriched": has_enrichment,
                    "enrichment_state": enrichment_state,
                    "sport": sport,
                    "date": selected_date,
                    "summary": precomputed.get("summary"),
                    "markets": markets,
                    # Pre-filter, from the artifact: it must describe the slate
                    # rather than the current view, or selecting one market
                    # would empty the selector that got you there.
                    "market_kinds": precomputed.get("market_kinds") if has_enrichment else None,
                    "game_state": precomputed.get("game_state") if has_enrichment else None,
                    "projections": precomputed.get("projections") if has_enrichment else None,
                    "margin_model": precomputed.get("margin_model") if has_enrichment else None,
                    # THE LIVE TIER'S OWN COVERAGE, which the writer has always
                    # persisted (`book_grid_artifact.py` stores `live_projections`
                    # and `live_game_state`) and this response silently dropped.
                    # Everything needed to attribute a blank live column --
                    # `rows_live_considered`, `rows_live_projected`,
                    # `rows_live_edged`, `miss_no_market_alias`,
                    # `snapshot_live_prob_seen`, `unmatched_samples` -- was being
                    # computed, written to disk, and then not served, so the only
                    # way to read it was off a raw artifact file on the worker's
                    # disk. Measured 2026-08-15: 638 live rows, 57 overlaid, 0
                    # edged, and none of those three numbers reachable from the API.
                    #
                    # `.get()` WITHOUT the `has_enrichment` gate, deliberately:
                    # these keys post-date it, so gating them on it would report
                    # `null` for an artifact that genuinely carries them. Absent
                    # still serializes as null, which is the same "this artifact
                    # predates the join" signal the gate exists to give.
                    "live_projections": precomputed.get("live_projections"),
                    "live_game_state": precomputed.get("live_game_state"),
                    # THE GAME-LINE TIER, added 2026-08-16 for the same reason
                    # and by the same argument as the two lines above -- which is
                    # the point: the writer gained `live_gamelines` (Drop 3) and
                    # `live_gameline_ledger`, this response dropped both, and the
                    # only way to read either was to stream a 9.95 MB artifact
                    # off `/api/ops/artifacts/stream`. That is how the last
                    # session spent its instrument budget.
                    #
                    # Kept as SEPARATE keys from `live_projections`, matching the
                    # writer: props and game lines are different joins with
                    # different failure modes, and folding them would make one
                    # family's zero look like the other's.
                    #
                    # NB for whoever reads `index_size` inside `live_gamelines`:
                    # it counts snapshot games carrying a `live_mc` lens, NOT
                    # live games. Measured 03:0xZ, 10 = 8 Final + 2 Live -- a
                    # Final keeps its last lens, so the number is monotone across
                    # a slate. It is the one counter here without a denominator.
                    "live_gamelines": precomputed.get("live_gamelines"),
                    "live_gameline_ledger": precomputed.get("live_gameline_ledger"),
                    # The SCORE of those records against realised outcomes.
                    #
                    # THIS LINE IS THE WHOLE POINT OF THE SCORER. The ledger is
                    # JSONL on the worker's disk and matches zero
                    # HOT_ARTIFACT_PATTERNS, so this response is the ONLY way the
                    # measurement leaves the worker. Deploying the scorer without
                    # it produced exactly that: the artifact carried a correct
                    # score and the API served `null` -- producer wired, reader
                    # not, which is the presence-is-not-reachability trap, caught
                    # only by reading the served payload instead of trusting the
                    # deploy. Forwarding is an explicit allowlist here, so a new
                    # artifact key is invisible until it is named.
                    "live_gameline_score": precomputed.get("live_gameline_score"),
                    # rows_total/rows_truncated come from the artifact so a bounded
                    # grid is attributable rather than reading as "that is all there is".
                    "total_rows": precomputed.get("rows_total"),
                    "rows_truncated": precomputed.get("rows_truncated"),
                    "returned": min(len(grid), limit),
                    "rows": grid[:limit],
                    "server_time": _server_timestamp(),
                }
            )
        )

    # MEMORY GUARD, before the read rather than after the OOM. This endpoint
    # took web down twice on 2026-08-10, once on the user's session. The shard
    # costs ~6.3x its file size resident and is never returned to the OS, so on
    # a 2Gi box running WEB_CONCURRENCY=2 gunicorn workers a ~90MB MLB shard is
    # ~570MB per worker, ~1.14GB across both, against a measured lethal ~1.55GB.
    #
    # Degrading is the documented behaviour for data that cannot be served at
    # request time, and a board that explains why it is thin beats a 24-second
    # outage every time the page is opened.
    affordable, budget_facts = book_quotes_read_affordable(sport, selected_date)
    if not affordable:
        return _no_cache_response(
            jsonify(
                {
                    "ok": True,
                    "degraded": True,
                    "degraded_reason": "book_quotes_shard_exceeds_process_memory_budget",
                    "detail": (
                        "This sport/date's quote shard is too large to pivot inside this web "
                        "process without risking the container. The data exists; serving it "
                        "here does not. The durable fix is to precompute this grid on "
                        "refresh-worker and read the result (see #322)."
                    ),
                    "budget": budget_facts,
                    "sport": sport,
                    "date": selected_date,
                    "rows": [],
                    "returned": 0,
                    "total_rows": 0,
                }
            )
        )

    try:
        rows = read_book_quotes(sport, selected_date)
    except Exception:
        _LOGGER.exception("BOARD_BOOK_GRID_READ_FAILURE sport=%s date=%s", sport, selected_date)
        rows = []

    # Last-seen, same as the persisted build. `pipeline/layer2_shortlist` passes
    # it and these endpoints did not, so the served grid discounted a motionless
    # market as stale while the persisted board did not -- the exact drift the
    # shortlist's own comment claims cannot happen ("same functions the
    # serve-time endpoint calls"). Absent sidecar leaves `seen_age_seconds`
    # absent, which every consumer already treats as unknown.
    try:
        last_seen = read_quote_last_seen(sport, selected_date)
    except Exception:
        last_seen = {}

    try:
        # max_rows exists on this signature and was never passed, so the pivot
        # built EVERY market before `grid[:limit]` threw most of them away --
        # the limit bounded the response and not the work. Bounded generously
        # (the summary below is deliberately computed pre-filter, so this must
        # not be the display limit) purely to cap the pivot's own allocation.
        grid = build_book_grid(rows, last_seen=last_seen, max_rows=max(limit * 4, 2000))
    except Exception:
        _LOGGER.exception("BOARD_BOOK_GRID_BUILD_FAILURE sport=%s date=%s", sport, selected_date)
        grid = []

    # Game state: a start time for pregames, a live status for in-progress
    # games. Not decoration -- it is what makes `age_seconds` readable. A
    # 40-minute-old price on a game that starts in six hours is normal; the same
    # age on a game in the 7th is a dead line, and #244/#245 already drop those
    # from Layer 2 for exactly that reason. Layer 1 shows them and says why.
    game_state_coverage = _attach_book_grid_game_state(grid, sport=sport, selected_date=selected_date)

    # S3: the sim's projection next to the market's price -- the differentiator.
    # Reads the daily-summary artifact directly rather than going through
    # build_cards_page_context, which is the call that OOM-killed the worker.
    projection_coverage = _attach_book_grid_projections(grid, sport=sport, selected_date=selected_date)

    # S4: fair value for markets the feed only ever quotes ONE side of, from the
    # book's own measured margin. De-vig needs both sides, so ~24% of rows had
    # no fair value at all -- `batter_home_runs` is 100% `over` across all 11
    # books, so the other side cannot be captured at any cadence. Measured from
    # this slate's two-sided markets, never a carried constant.
    margin_coverage = _attach_book_grid_margin_model(grid)

    # Summarise BEFORE the market filter and the limit, so the coverage numbers
    # describe the slate rather than the current view. A summary computed after
    # filtering would report "100% of rows have 3+ books" on a filtered view and
    # be technically true and completely misleading.
    summary = book_grid_summary(grid)

    # Market taxonomy for the board's game/prop selector. Computed HERE, before
    # the market filter, for the same reason the summary is: it must describe the
    # slate, not the current view, or selecting one market would empty the
    # selector that got you there.
    #
    # Served rather than re-derived on the client. Every row already carries the
    # `kind` this pivots on, so a client-side "is this market a game line?" name
    # test would be the same rule written twice in two languages -- which is #244,
    # removed in #245 for exactly this reason.
    market_kinds: dict[str, str] = {}
    for row in grid:
        market_name = str(row.get("market") or "")
        row_kind = str(row.get("kind") or "")
        if market_name and row_kind:
            market_kinds.setdefault(market_name, row_kind)

    if market_filter:
        grid = [row for row in grid if str(row.get("market") or "").lower() == market_filter]

    markets = sorted({str(row.get("market") or "") for row in grid if row.get("market")})
    return _no_cache_response(
        jsonify(
            {
                "ok": True,
                "sport": sport,
                "date": selected_date,
                "market": market_filter or None,
                "markets": markets,
                "market_kinds": market_kinds,
                "summary": summary,
                "game_state": game_state_coverage,
                "projections": projection_coverage,
                "margin_model": margin_coverage,
                "returned": min(len(grid), limit),
                "total_rows": len(grid),
                "rows": grid[:limit],
                "server_time": _server_timestamp(),
            }
        )
    )


@intelligence_bp.get("/api/board/layer1")
def board_layer1_api():
    """L1: the per-sport board, ONE implementation for all eight sports (`#329`).

    Replaces the per-sport `/<sport>/api/market-board` family, which was six
    bespoke builders and two sports with no route at all -- NHL and NCAAB
    returned 404 on production 2026-08-10 while the grid served them by
    parameter. Measured that day, board rows vs grid rows on the same date:
    nfl 84 vs 1,381, ncaaf 0 vs 0 on a 16-game slate, mlb 531 vs 839.

    A PURE READ of the precomputed grid. It deliberately does NOT fall back to a
    live pivot when the artifact is absent: that pivot is what OOM-killed web
    twice (`#323`), and a board that explains its own absence beats a container
    kill. `empty_reason` is what the caller renders.

    `view` gives the pregame and live boards from ONE build rather than two
    fetches, because a game going live must leave the pregame board in the same
    instant it joins the live one -- two independent queries disagree across
    that transition and show the game on both boards or neither.
    """
    from syndicate.features.shared.book_grid_artifact import read_book_grid_artifact
    from syndicate.features.shared.layer1_board import (
        artifact_read_dates,
        build_layer1_board,
        merge_grid_rows_across_dates,
        partition_board_by_state,
        resolve_window_dates,
    )

    sport = str(request.args.get("sport") or "mlb").strip().lower()
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    view = str(request.args.get("view") or "all").strip().lower()
    league = str(request.args.get("league") or "").strip().lower() or None
    # `window=slate` gives the sport its own scheduling width; `window=<n>` is an
    # explicit day count. Anchored on a DATE and counted in DAYS -- never a week
    # NUMBER, which is what `current_week.json` supplies and what `#274` (NFL
    # three weeks from vanishing) and the "week self-pins to 1" finding both
    # trace back to. A wrong width shows the wrong days and is visible; a wrong
    # week number shows an empty board and is not.
    window = str(request.args.get("window") or "day").strip().lower()
    window_dates = resolve_window_dates(sport, selected_date, window=window)

    # THE ARTIFACT IS KEYED BY CAPTURE DATE FOR MOST SPORTS, so reading only the
    # window's own dates finds nothing for a future fixture. Measured 2026-08-10:
    # NFL's 2026-09-13 fixtures (77 grid rows) live in the 2026-08-10 artifact,
    # because that is the day they were quoted. Soccer is the exception -- it
    # shards by the event's own kickoff date -- which is why a 7-day soccer
    # window worked on the first try and NFL returned zero.
    #
    # So the read set is the window PLUS today: whichever artifact happens to
    # hold a fixture, the game-date filter downstream is what decides whether it
    # belongs on this board. Extra reads only widen the candidate pool; they
    # cannot admit an off-window fixture.
    #
    # The durable fix is to key the artifact by game date everywhere, as soccer's
    # capture already does. That is worker-side and not this lane's.
    #
    # AND THE READ SET ALSO NEEDS EACH WINDOW DATE'S UTC NEIGHBOUR (2026-08-30).
    # The artifact is keyed by UTC date; this board scopes by CENTRAL game date,
    # so a kickoff after 7pm Central is the NEXT day in UTC and its row lives in
    # the NEXT day's artifact. Measured on production, `window=day&
    # date=2026-08-29`: the board showed SEVEN games while
    # `book_grid_2026-08-30.json` held Memphis @ UNLV at 2026-08-30T02:19Z --
    # 9:19pm Central on the 29th. Saturday's board dropped a Saturday-night
    # game, and the late window is the marquee one. Same game and same cause
    # `ncaaf/sources.py` already records ("7 of Saturday 08-29's 8 games"); that
    # fix corrected one consumer and this is the second.
    #
    # `artifact_read_dates` owns the rule so a third consumer calls it instead
    # of rediscovering the bug. Verified against the two real artifacts: 7 games
    # -> 8, `rows_other_dates` still 0.
    read_dates = artifact_read_dates(window_dates, today=central_today_iso())

    rows_by_date: list = []
    precomputed: dict | None = None
    missing_dates: list[str] = []
    for window_date in read_dates:
        day_artifact = read_book_grid_artifact(sport, window_date)
        if not isinstance(day_artifact, dict) or not isinstance(day_artifact.get("rows"), list):
            # Only the window's own dates count as "missing": today's artifact is
            # read opportunistically for capture-date-keyed sports, and reporting
            # its absence would put a day the caller never asked about into the
            # gap list.
            if window_date in set(window_dates):
                missing_dates.append(window_date)
            continue
        if precomputed is None or window_date == selected_date:
            # Provenance comes from the ANCHOR date's artifact where it exists,
            # so `generated_at` describes the day the caller asked about rather
            # than whichever day happened to be read last.
            precomputed = day_artifact
        rows_by_date.append((window_date, day_artifact.get("rows") or []))
    # One copy per market across the day grids -- see `merge_grid_rows_across_dates`.
    rows, cross_date_duplicates = merge_grid_rows_across_dates(rows_by_date)

    absent_reason: str | None = None
    if not isinstance(precomputed, dict):
        # No artifact is NOT an empty slate. The worker writes None rather than
        # an empty grid for exactly this reason, and collapsing the two here
        # would undo that one layer up.
        absent_reason = "no_precomputed_grid_artifact"
    elif not rows:
        absent_reason = "grid_artifact_present_but_empty"

    board = build_layer1_board(
        rows,
        sport=sport,
        selected_date=selected_date,
        grid_absent_reason=absent_reason,
        window_dates=window_dates,
        league=league,
        # The enrichment's OWN report, threaded through rather than re-inferred
        # from the rows. `#328` persists these three on the artifact for exactly
        # this purpose; inferring from row keys made NFL read `grid_not_enriched`
        # while its enrichment had run correctly and matched nothing.
        coverage={
            key: (precomputed or {}).get(key)
            for key in ("game_state", "projections", "margin_model")
            if isinstance((precomputed or {}).get(key), dict)
        },
    )
    # Which days of the window had no artifact. A five-day NFL window built from
    # three artifacts is a partial board, and saying so is the difference between
    # "those days have no games" and "we have not built them yet".
    board["window_dates_missing_artifact"] = missing_dates
    # Copies of one market dropped because two day grids both held it (a moved
    # kickoff). Stated so a thinner row count is attributable, not mysterious.
    board["rows_dropped_cross_date_duplicates"] = cross_date_duplicates
    # Provenance, so a thin board is attributable to the ARTIFACT rather than
    # read as the slate. `#331` is the standing reason this matters: the grid was
    # built from 1.7% of the day's odds and every count downstream looked real.
    board["generated_at"] = (precomputed or {}).get("generated_at")
    board["artifact_version"] = (precomputed or {}).get("version")
    board["rows_total"] = (precomputed or {}).get("rows_total")
    board["rows_truncated"] = (precomputed or {}).get("rows_truncated")
    board["source_quote_rows"] = (precomputed or {}).get("source_quote_rows")
    board["source_shard_bytes"] = (precomputed or {}).get("source_shard_bytes")

    # A PARTIAL WINDOW MUST SAY SO — and `window_dates_missing_artifact` above
    # only says which days were absent, which a reader has to diff against the
    # window to interpret. These two make it answerable directly.
    #
    # Measured 2026-08-10: soccer's 7-day window resolved 08-10..08-16 correctly
    # and served 7 rows, while 08-15 alone pivots to 690 — because the worker
    # builds artifacts for today and yesterday only, so every forward date in a
    # slate window is absent by construction. The window logic is right; the
    # data it needs is not produced yet. A board that cannot say that reads as a
    # thin slate, which is the failure `rows_truncated` stops one layer down.
    board["window_dates_read"] = [d for d in window_dates if d not in set(missing_dates)]
    if missing_dates and len(missing_dates) < len(window_dates):
        board["window_partial"] = True

    if view != "all":
        try:
            board = partition_board_by_state(board, view)
        except ValueError:
            return _no_cache_response(
                jsonify({"ok": False, "error": f"unknown view {view!r}; expected all, pregame, live or final."})
            ), 400

    # ODDS AGE IS NOT BOARD AGE, and until now only the second was served
    # (`#430`). `build_layer1_board` returns the ages the WORKER measured, which
    # are relative to its own clock at build time; only here is `generated_at`
    # known, so only here can they become a wall-clock instant the browser can
    # subtract from `Date.now()`.
    #
    # Measured on production 2026-08-14 15:00Z, MLB: `generated_at` 14:58:49Z
    # (1.6 min old) against a freshest observation of 13:09Z -- 1h51m. The board
    # header read "built 2m old" and nothing on the page contradicted it.
    #
    # AFTER THE PARTITION, DELIBERATELY, and it was written before it first.
    # `partition_board_by_state` RECOMPUTES `odds_freshness` for the filtered
    # view -- it has to, or a pregame board inherits a live game's freshness --
    # and the recomputed block carries only the worker's relative ages. Deriving
    # the timestamps upstream of that put them on a dict the partition then threw
    # away, so `view=all` was correct and every other tab silently lost the odds
    # age and fell back to rendering "unknown". Caught by
    # `tests/test_layer1_api_odds_freshness.py`, which is why that test exists.
    freshness = board.get("odds_freshness")
    if isinstance(freshness, dict):
        generated_raw = board.get("generated_at")
        generated_dt = None
        if isinstance(generated_raw, str) and generated_raw.strip():
            try:
                generated_dt = datetime.fromisoformat(generated_raw.replace("Z", "+00:00"))
            except ValueError:
                generated_dt = None
        for age_key, stamp_key in (
            ("seen_age_seconds_min", "odds_observed_at"),
            ("seen_age_seconds_median", "odds_observed_at_median"),
            ("price_move_age_seconds_min", "price_moved_at"),
        ):
            age = freshness.get(age_key)
            if generated_dt is not None and isinstance(age, (int, float)) and not isinstance(age, bool):
                # Absolute, not another age: an age computed on the server is
                # stale by the time it renders, and the client already re-derives
                # every other age it shows.
                freshness[stamp_key] = (generated_dt - timedelta(seconds=float(age))).isoformat()
            else:
                # `null` STAYS `null`. An unknown observation time must not fall
                # back to `generated_at` -- that would report a two-hour-old
                # board as freshly quoted, which is the exact failure this field
                # was added to expose.
                freshness[stamp_key] = None
        # The subtraction's own input, so a reader can check the arithmetic
        # rather than trust it -- and so an artifact age of 40 minutes is
        # visible as the reason a "fresh" board is not one.
        freshness["artifact_generated_at"] = generated_raw

    board["ok"] = True
    board["server_time"] = _server_timestamp()
    return _no_cache_response(jsonify(board))


def _clv_block(rows: Any, selected_date: str, sport: str) -> dict[str, Any]:
    """`rows`, optionally carrying each recommendation's own CLV.

    OPT-IN via `?clv=1`. Off by default so the served payload stays
    byte-identical for every existing caller, and so the hot path never pays for
    a join nobody asked for.

    Legal on the request path: `attach_clv_to_rows` reads two published
    artifacts and joins a few hundred rows by key — display-side transformation,
    not the recompute the web/worker split exists to keep out.

    Never raises. The joiner already degrades to un-enriched rows with an
    `error` in `coverage`; this adds the same guarantee for an import failure,
    because a board that renders must not stop rendering over an enrichment.
    """
    served = list(rows or ())
    if str(request.args.get("clv") or "").strip().lower() not in {"1", "true", "yes"}:
        return {"rows": served}
    try:
        from syndicate.features.shared.clv_join import attach_clv_to_rows

        joined = attach_clv_to_rows(served, selected_date, sport)
    except Exception as exc:  # pragma: no cover - environment dependent
        return {"rows": served, "clv_coverage": {"error": f"{type(exc).__name__}: {exc}"}}
    return {"rows": joined.get("rows", served), "clv_coverage": joined.get("coverage")}


def _layer2_live_state_max_build_age_seconds() -> float:
    """Oldest build whose `live` rows `/api/board/layer2-shortlist` serves as live. 0 disables.

    Default 1800 s, about twice the widest gap between consecutive NCAAF builds
    measured on a live slate (943 s, 2026-09-12), so a board that is rebuilding
    normally never trips it.
    """
    raw = str(os.environ.get("SYNDICATE_LAYER2_LIVE_STATE_MAX_BUILD_AGE_SECONDS") or "").strip()
    if not raw:
        return 1800.0
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 1800.0


def _layer2_build_age_seconds(written_at: Any) -> float | None:
    """Seconds since the shortlist build was stamped, or None when unreadable."""
    text = str(written_at or "").strip()
    if not text:
        return None
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return round(max(0.0, (datetime.now(timezone.utc) - stamp).total_seconds()), 1)


def _label_stale_live_rows(
    rows: list[dict[str, Any]], build_age_seconds: float | None, ceiling_seconds: float
) -> tuple[list[dict[str, Any]], int]:
    """Serve rows a stale build stamped `live` as `unknown`. Returns (rows, relabelled).

    An UNREADABLE build stamp counts as stale: an age nobody can read cannot
    vouch that a game is still in play. Copies every row it changes, because the
    artifact read may be shared with other requests.
    """
    if ceiling_seconds <= 0:
        return rows, 0
    if build_age_seconds is not None and build_age_seconds <= ceiling_seconds:
        return rows, 0
    labelled_rows: list[dict[str, Any]] = []
    relabelled = 0
    for row in rows:
        game = row.get("game") if isinstance(row.get("game"), dict) else None
        row_state = str(row.get("game_state") or "").strip().lower()
        game_state = str((game or {}).get("state") or "").strip().lower()
        if row_state != "live" and game_state != "live":
            labelled_rows.append(row)
            continue
        labelled = dict(row)
        labelled["game_state_at_build"] = row.get("game_state")
        labelled["game_state"] = "unknown"
        labelled["live_state_stale"] = True
        if row.get("is_live") is True:
            labelled["is_live"] = None
        if str(row.get("market_state") or "").strip().lower() == "live":
            labelled["market_state"] = "unknown"
        if game is not None and game_state == "live":
            labelled["game"] = {**game, "state": "unknown", "state_at_build": game.get("state")}
        labelled_rows.append(labelled)
        relabelled += 1
    return labelled_rows, relabelled


def _row_rank_score(row: Mapping[str, Any]) -> float:
    score = row.get("score")
    if isinstance(score, Mapping):
        score = score.get("score")
    try:
        value = float(score)
    except (TypeError, ValueError):
        return float("-inf")
    return value if value == value else float("-inf")


def _rows_within_limit_by_score(rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """WHICH rows fit under `limit` is decided by score; their ORDER is the artifact's.

    `[2026-10-02, lane layer2-freshness-1h, user: "fix the combined board cap to
    rank by score"]`. The cap used to keep the first `limit` rows in artifact
    order, which puts the nearest dates first. When 988 NCAAF props joined the
    board (BetOnline/Bovada became bettable), the all-sports view filled its
    2,000 rows with today's and tomorrow's NCAAF and dropped every NFL row and
    most NHL props -- while the top 100 by score held none of those NCAAF props.
    Survivors keep the artifact's order, so a consumer reading that order (the
    imminence seating) sees no change except which rows made the cut. No-op when
    everything fits.
    """
    if limit <= 0 or len(rows) <= limit:
        return rows
    ranked = sorted(range(len(rows)), key=lambda i: _row_rank_score(rows[i]), reverse=True)
    keep = set(ranked[:limit])
    return [row for i, row in enumerate(rows) if i in keep]


@intelligence_bp.get("/api/board/layer2-shortlist")
def board_layer2_shortlist_api():
    """L2-A: the ranked shortlist, READ from the artifact the worker built.

    A PURE READ. Unlike `/api/board/book-grid` above -- which is a serve-time
    pivot and computes its own grid -- this computes nothing at all. The rows
    were built on refresh-worker inside `_build_candidate_pool` and persisted
    into the canonical board state.

    That split is deliberate and is the reason L2-A cannot be a serve-time
    pivot like L1-A: **a board recomputed per request cannot be settled.** S6
    needs a record of what was recommended and at what price; recompute it on
    every read and there is nothing to grade against, so `settled: 0` stays 0
    structurally rather than for want of a settlement run. Each row therefore
    carries its own `quote.price` and `quote.bookmaker`.

    Why this endpoint exists before the board switches to it: the main board
    renders `ranked_all` (the legacy pool -- 229 game + 18 prop rows against
    Layer 1's 2,726 priced instances). Pointing the template at L2-A rows is
    the goal, but the two row shapes differ, and swapping the data source
    blind is how a "working" board renders blank. This makes the real rows
    inspectable first.
    """
    from pipeline.intelligence_state import read_intelligence_board_state, read_layer2_shortlist

    sport = str(request.args.get("sport") or "all").strip().lower() or "all"
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    try:
        limit = max(1, min(2000, int(str(request.args.get("limit") or "200").strip())))
    except ValueError:
        limit = 200

    # STANDALONE ARTIFACT FIRST. The board-state key is a fallback, not the
    # source: measured on production 2026-08-08, the canonical board state is
    # never written (both migration flags default False and are off), while the
    # board serves from `combined_board_window`. Reading only the board state
    # returned no_board_state for every date -- a shortlist built correctly and
    # deposited where nothing reads it. The fallback stays so that when the
    # canonical path does land, this keeps working either way.
    source = "layer2_shortlist_artifact"
    try:
        shortlist = read_layer2_shortlist(selected_date)
    except Exception:
        _LOGGER.exception("BOARD_LAYER2_SHORTLIST_READ_FAILURE date=%s", selected_date)
        shortlist = None
    state = None
    if not isinstance(shortlist, dict):
        source = "board_state"
        try:
            state = read_intelligence_board_state(selected_date)
        except Exception:
            _LOGGER.exception("BOARD_LAYER2_BOARD_STATE_READ_FAILURE date=%s", selected_date)
            state = None
        shortlist = (state or {}).get("layer2_shortlist")

    if not isinstance(shortlist, dict):
        # Absent is a REAL and distinguishable state, not an error: a board
        # state written before this shipped, or an aborted build, carries no
        # shortlist. Say so rather than returning an empty list, which would
        # read identically to "the gate rejected everything today".
        return _no_cache_response(
            jsonify(
                {
                    "ok": True,
                    "sport": sport,
                    "date": selected_date,
                    "shortlist_present": False,
                    # Three distinguishable absences, because they need
                    # different fixes: the artifact was never written, the
                    # build ran but the key did not survive, or there is no
                    # board state at all.
                    "reason": (
                        "no_shortlist_artifact"
                        if state is None
                        else "no_layer2_shortlist_key"
                    ),
                    "source": source,
                    "returned": 0,
                    "total_rows": 0,
                    "rows": [],
                    "server_time": _server_timestamp(),
                }
            )
        )

    rows = [row for row in (shortlist.get("rows") or []) if isinstance(row, dict)]
    if sport != "all":
        rows = [row for row in rows if str(row.get("sport") or "").strip().lower() == sport]

    # `layer2-prior-date-live-carryover`. A LIVE STATE IS ONLY AS CURRENT AS THE
    # BUILD THAT STAMPED IT, and this endpoint serves builds of any age. Measured
    # 2026-09-13: `?sport=ncaaf&date=2026-09-12` served the 04:58:55Z build at
    # 13:23:59Z with 28 rows still `live` over six games, five of them final for
    # hours, because that date stopped rebuilding at the midnight-CT roll. Rows a
    # stale build stamped live are served as `unknown`, the build-time state kept
    # beside it. Relabelling only: no chips, no IO, nothing recomputed.
    live_state_ceiling = _layer2_live_state_max_build_age_seconds()
    build_age_seconds = _layer2_build_age_seconds(shortlist.get("written_at"))
    rows, rows_live_state_stale = _label_stale_live_rows(rows, build_age_seconds, live_state_ceiling)
    # DISPLAY ONLY, default off (SYNDICATE_SURFACE_SHEET_VERDICT): the cheat sheet's "Not a bet" / "Not proven yet" words,
    # read from the sheet's own label functions, so one bet carries one verdict on every surface.
    from syndicate.features.shared import surface_verdict

    rows = list(surface_verdict.stamp_rows(rows))

    return _no_cache_response(
        jsonify(
            {
                "ok": True,
                "sport": sport,
                "date": selected_date,
                "shortlist_present": True,
                "source": source,
                # WHEN this artifact was built. Without it, a reading taken
                # after a deploy is indistinguishable from one taken before,
                # so neither a ranking change nor a wiring change can be
                # verified in production -- which is how a watcher armed for
                # exactly that purpose polled for ten minutes against a
                # pre-fix artifact and could never have known.
                "written_at": shortlist.get("written_at"),
                # `layer2-shard-window-flags` (2026-10-07). While a build is
                # being written, the shards land ~25-30 s before the index, and
                # the merge relabels `written_at` with the NEW shard stamp while
                # every counter on this payload is still the PREVIOUS build's.
                # A watcher keyed on `written_at` fired inside that window on
                # 10-07 (18:51:57Z) and read the 17:08 build's counters under the
                # 18:51:36Z stamp. These say which case a reading is.
                "shard_index_stale": bool(shortlist.get("shard_index_stale")),
                "index_written_at": shortlist.get("index_written_at") or shortlist.get("written_at"),
                "rows_from_shards": bool(shortlist.get("rows_from_shards")),
                "shards_loaded": shortlist.get("shards_loaded"),
                "shards_missing": shortlist.get("shards_missing"),
                # `layer2-prior-date-live-carryover`: the age every `live` row
                # is judged against, and how many rows were relabelled.
                "build_age_seconds": build_age_seconds,
                "live_state_max_build_age_seconds": live_state_ceiling,
                "rows_live_state_stale": rows_live_state_stale,
                "cards_present": len(shortlist.get("cards") or []),
                # Both halves of the accounting, so a sport showing zero rows is
                # attributable to its slate rather than to a broken read:
                # `per_sport` is what was SELECTED, `per_sport_ingest` is what
                # came IN.
                "per_sport": shortlist.get("per_sport") or {},
                "per_sport_ingest": shortlist.get("per_sport_ingest") or {},
                "active_sports": shortlist.get("active_sports") or [],
                "per_sport_limit": shortlist.get("per_sport_limit"),
                "kind_floor": shortlist.get("kind_floor"),
                "horizon_days": shortlist.get("horizon_days"),
                "rows_beyond_horizon": shortlist.get("rows_beyond_horizon"),
                # Every selection rule reports what it rejected, or a shrinking
                # board is indistinguishable from an outage. These are named
                # here explicitly because this is one of the hops `65b15a03`
                # flagged as building an EXPLICIT key list -- a new key on the
                # shortlist reaches nothing unless it is added at each hop, and
                # `rows_stale_kickoff` was silently absent from this payload
                # while the filter was live and dropping rows.
                "min_value_pct": shortlist.get("min_value_pct"),
                "rows_below_value_floor": shortlist.get("rows_below_value_floor"),
                # `2026-08-22`. The mirror of the rejection above: rows the
                # BLENDED score admitted that raw EV would have cut. Added at
                # this hop in the SAME commit as the builder, because the four
                # comments below this one all record the same failure -- a
                # counter that existed at the builder and was invisible here,
                # three times costing an investigation. Zero means the sim is
                # admitting nothing and the scoring change is inert.
                "rows_admitted_by_blend": shortlist.get("rows_admitted_by_blend"),
                # BOTH DIRECTIONS OF THE MOVEMENT TERM, forwarded together --
                # and forwarded AT ALL, which is this key list's own recurring
                # defect: a counter that exists at the builder and is invisible
                # here has cost four investigations by the comments above.
                # `rows_refused_by_movement` is the one that carries
                # information: movement is a net penalty on the served board, so
                # the admitted count is near 0 by construction and quoting it
                # alone reads as "movement does not affect admission".
                "rows_admitted_by_movement": shortlist.get("rows_admitted_by_movement"),
                "rows_refused_by_movement": shortlist.get("rows_refused_by_movement"),
                # `#381`. The builder has written this since the per-sport floor
                # shipped; the endpoint's explicit key list dropped it, so the
                # only readable number was a board-wide `rows_below_value_floor`
                # scalar. That is the third time an instrument existed at the
                # builder and was invisible at the endpoint (`#373` was the last),
                # and it cost three investigations here: it names, per sport,
                # whether the floor was MEASURED or fell back to the flat
                # MLB-shaped default, which is the whole diagnosis for soccer.
                "value_floor_by_sport": shortlist.get("value_floor_by_sport"),
                # `#373`. The comment above called this exact shot and it
                # happened again anyway: `#369`'s filter went live at 00:26Z and
                # dropped 63 of 263 rows, and its counter was absent from this
                # payload for the next 85 minutes because I added the key at the
                # builder and not at this hop. I then read that absence as
                # evidence the code had never deployed, and reasoned from there
                # toward "my commits are not reaching the worker" -- an alarming
                # conclusion drawn from a field this endpoint never emitted.
                #
                # The row data settled it in one query: 0 of 200 rows above the
                # threshold, max implied book 95.22% against a 95.00% floor. The
                # proof was in a payload already being fetched; the counter was
                # the wrong instrument, not the missing one.
                #
                # Kept separate from `rows_below_value_floor` because they are
                # different rejections: that one is "priced below our taste",
                # this one is "the book is arithmetically impossible". Collapsing
                # them would report a broken feed as a tuning choice.
                "min_implied_book_total_pct": shortlist.get("min_implied_book_total_pct"),
                "rows_implausible_book": shortlist.get("rows_implausible_book"),
                # FOURTH TIME, and the comment below predicted it
                # `[2026-10-20, lane board-implausible-book-upper-bound]`.
                # `rows_no_market_price` is the MIRROR of the counter above: an
                # impossibly HIGH implied book total, which the low-side test
                # cannot see because both it and `ev_pct` derive from the fair,
                # and the fair is exactly what is missing. I added it to
                # `select_shortlist`, shipped it, restarted the worker, and
                # measured it working off the PERSISTED index
                # (`rows_no_market_price` 12, `by_family {"ncaaf|spreads": 12}`,
                # `written_at` 13:29:22Z) -- while this endpoint served none of
                # it, because the payload is hand-built and I had not named the
                # field here.
                #
                # The by-family split is the one that matters: this refusal
                # REMOVES the rows, so the count is the only signal left, and
                # without the family a second family appearing would read as a
                # bigger number rather than as something new.
                "rows_no_market_price": shortlist.get("rows_no_market_price"),
                "rows_no_market_price_by_family": shortlist.get(
                    "rows_no_market_price_by_family"),
                # `#397`. `#391`'s per-game cap and its counters existed in
                # `select_shortlist`'s return and never reached the wire, because
                # this endpoint hand-builds its payload from an explicit key
                # list. The cap was demonstrably working -- concentration went
                # 26/19/14 to a hard 6/6/6 -- and was unreadable from the API,
                # which is the exact failure `#373` fixed for
                # `rows_implausible_book` and `#381` fixed for
                # `value_floor_by_sport`. THIRD TIME. Any new field added to
                # `select_shortlist` must be added HERE in the same commit, or
                # it is invisible no matter how well it works.
                "rows_beyond_game_cap": shortlist.get("rows_beyond_game_cap"),
                "rows_per_game": shortlist.get("rows_per_game"),
                # `#400`, added in the SAME commit as the rule that produces it
                # -- that is the discipline `#397` exists to enforce after three
                # rounds of shipping a working change with an unreadable counter.
                # A3 (model audit 2026-08-14), added in the SAME commit as the
                # rule that produces it -- the fourth time this key list has
                # been the thing that made a working filter unreadable
                # (`#373`, `#381`, `#397`, `#400` all above).
                #
                # Rows whose `ev_pct` was a restatement of the book's own hold:
                # `book_margin_model` prices a one-sided market as
                # `fair = implied x (1 - hold)`, so the price cancels and the EV
                # is identically `-hold`, carrying nothing about the bet. This
                # counter is the ONLY way to tell "soccer has no slate" apart
                # from "soccer's whole slate was one-book longshots", and those
                # need opposite responses.
                "rows_uninformative_ev": shortlist.get("rows_uninformative_ev"),
                # Basketball props whose player is OUT on the injury feed: not seated, counted.
                "rows_player_out_on_feed": shortlist.get("rows_player_out_on_feed"),
                "rows_player_out_on_feed_by_sport": shortlist.get("rows_player_out_on_feed_by_sport"),
                "rows_player_out_on_feed_sample": shortlist.get("rows_player_out_on_feed_sample"),
                # One-sided rows whose only value signal is an unmeasured (or
                # losing) model. COUNTED, not withheld, since 2026-10-05 (lane
                # `stop-market-withholding`): every line is judged on its own.
                "rows_on_unmeasured_model": shortlist.get("rows_on_unmeasured_model"),
                "on_unmeasured_model_by_market": shortlist.get("on_unmeasured_model_by_market"),
                "max_quote_age_seconds": shortlist.get("max_quote_age_seconds"),
                # The per-sport freshness gate (2026-10-02, lane layer2-freshness-1h):
                # each sport's ceiling and how many rows it refused, so a stalled
                # capture reads as a number here instead of rows quietly vanishing.
                "max_quote_age_seconds_by_sport": shortlist.get("max_quote_age_seconds_by_sport"),
                "rows_beyond_quote_age_by_sport": shortlist.get("rows_beyond_quote_age_by_sport"),
                "rows_superseded_line_by_sport": shortlist.get("rows_superseded_line_by_sport"),
                "rows_stale_quote_by_sport": shortlist.get("rows_stale_quote_by_sport"),
                "rows_stale_quote_sample": shortlist.get("rows_stale_quote_sample"),
                # Hidden lines the book itself withdrew (lane `layer2-withdrawn-lines`).
                "rows_withdrawn_line": shortlist.get("rows_withdrawn_line"),
                "rows_withdrawn_line_by_sport": shortlist.get("rows_withdrawn_line_by_sport"),
                "rows_beyond_quote_age": shortlist.get("rows_beyond_quote_age"),
                "rows_superseded_line": shortlist.get("rows_superseded_line"),
                "rows_stale_quote": shortlist.get("rows_stale_quote"),
                "stale_kickoff_seconds": shortlist.get("stale_kickoff_seconds"),
                "rows_stale_kickoff": shortlist.get("rows_stale_kickoff"),
                "opportunities_considered": shortlist.get("opportunities_considered"),
                # MOVEMENT ACCOUNTING -- the FOURTH place this same gap has been
                # paid for, and the second time I have paid it myself.
                #
                # `#397`'s rule is "add the counter in the same commit as the
                # rule". I did, twice, and both times the number still reached
                # nobody: the producer returns it, `per_sport_stats` is an
                # explicit key list, and THIS dict is a third explicit key list.
                # Measured 2026-08-16 22:20Z: `openings_records` and
                # `openings_loaded` read `None` in the served payload while the
                # producer was computing both, so the measurement had to derive
                # coverage from `movement_state` counts instead of reading it.
                #
                # The rule that actually holds: a counter is not shipped until
                # it is READ FROM THE SERVED PAYLOAD. Trace it to the endpoint,
                # do not trust the commit.
                "openings_records": shortlist.get("openings_records"),
                "openings_loaded": shortlist.get("openings_loaded"),
                "openings_error": shortlist.get("openings_error"),
                "movement_eligible_rows": shortlist.get("movement_eligible_rows"),
                "movement_rows_matched": shortlist.get("movement_rows_matched"),
                "returned": min(len(rows), limit),
                "total_rows": len(rows),
                # Returns {"rows": ...} alone unless ?clv=1 asked for the join,
                # so the default payload is byte-identical to what this endpoint
                # served before.
                **_clv_block(_rows_within_limit_by_score(rows, limit), selected_date, sport),
                "server_time": _server_timestamp(),
            }
        )
    )


@intelligence_bp.get("/api/board/cross-book")
def board_cross_book_api():
    """L2-B (arbitrage) and L2-C (low hold), over prices that COEXISTED (#261).

    A SERVE-TIME pivot on the same `market_row` the book grid serves -- §3's
    one-row-contract rule. It computes no simulation and adds nothing to any
    worker.

    Both boards come from ONE search, because arb profit is `1/overround - 1`
    and hold is `overround - 1`: "best arb" and "lowest hold" are the same
    question. `view` filters the result; it does not run a second pipeline.

    The two guards live in `board_cross_book` and both are load-bearing:
    SIMULTANEITY (an all-day append log otherwise pairs an 08:33Z price with an
    18:43Z one) and COMPLEMENTARITY (books disagree on line sign within a row,
    which is `#262`). Without the second, this endpoint reported a +250.88%
    arbitrage on production; with it, two real ones at +3.88% and +1.10%.

    `max_skew_seconds` is exposed because it is a judgement, not a constant: at
    a ~26-minute capture cadence a window tighter than the cadence returns
    nothing. Every row reports the skew it actually used.
    """
    from syndicate.features.shared.board_cross_book import (
        DEFAULT_MAX_SKEW_SECONDS,
        cross_book_opportunities,
        cross_book_summary,
    )
    from syndicate.features.shared.book_grid import build_book_grid
    from syndicate.features.shared.odds_book_quotes import read_book_quotes, read_quote_last_seen

    sport = str(request.args.get("sport") or "mlb").strip().lower()
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    view = str(request.args.get("view") or "all").strip().lower()
    try:
        limit = max(1, min(2000, int(str(request.args.get("limit") or "300").strip())))
    except ValueError:
        limit = 300
    try:
        max_skew = float(str(request.args.get("max_skew_seconds") or DEFAULT_MAX_SKEW_SECONDS).strip())
    except ValueError:
        max_skew = DEFAULT_MAX_SKEW_SECONDS
    max_skew = max(0.0, min(86400.0, max_skew))
    try:
        low_hold_threshold = float(str(request.args.get("low_hold_pct") or "2.0").strip())
    except ValueError:
        low_hold_threshold = 2.0

    try:
        rows = read_book_quotes(sport, selected_date)
    except Exception:
        _LOGGER.exception("BOARD_CROSS_BOOK_READ_FAILURE sport=%s date=%s", sport, selected_date)
        rows = []

    # Same last-seen threading as /api/board/book-grid above: cross-book edges
    # are ranked partly on freshness, so a stale-looking motionless market is
    # exactly the row this endpoint would wrongly demote.
    try:
        last_seen = read_quote_last_seen(sport, selected_date)
    except Exception:
        last_seen = {}

    try:
        grid = build_book_grid(rows, last_seen=last_seen)
    except Exception:
        _LOGGER.exception("BOARD_CROSS_BOOK_BUILD_FAILURE sport=%s date=%s", sport, selected_date)
        grid = []

    # Game state before the pivot, so each opportunity carries live/pregame with
    # it. A live arb and a pregame arb are not the same product, and #245 drops
    # dead markets on exactly this signal.
    game_state_coverage = _attach_book_grid_game_state(grid, sport=sport, selected_date=selected_date)

    try:
        opportunities = cross_book_opportunities(
            grid, max_skew_seconds=max_skew, low_hold_threshold_pct=low_hold_threshold
        )
    except Exception:
        _LOGGER.exception("BOARD_CROSS_BOOK_PIVOT_FAILURE sport=%s date=%s", sport, selected_date)
        opportunities = []

    # Summarise BEFORE the view filter, same rule as the book grid: the counts
    # describe the slate, so "2 arbs of 829 priced" stays legible on the arb tab.
    summary = cross_book_summary(opportunities)

    if view == "arb":
        selected = [row for row in opportunities if row.get("is_arbitrage")]
    elif view in {"low_hold", "low-hold"}:
        selected = [row for row in opportunities if row.get("is_low_hold")]
    else:
        selected = list(opportunities)

    return _no_cache_response(
        jsonify(
            {
                "ok": True,
                "sport": sport,
                "date": selected_date,
                "view": view,
                "max_skew_seconds": max_skew,
                "low_hold_pct": low_hold_threshold,
                "summary": summary,
                "game_state": game_state_coverage,
                "returned": min(len(selected), limit),
                "total_rows": len(selected),
                "rows": selected[:limit],
                "server_time": _server_timestamp(),
            }
        )
    )


@intelligence_bp.get("/market-board/books")
def market_board_books_page():
    """RETIRED (`#409`). Redirects to the per-sport Betting Board.

    This served `book_grid.html`, the book-pivoted Layer 1 view. It is retired
    because it could not compute a fair value for any game line on the board:
    `book_grid.html:590` reached Fair only via `modelled_fair` or
    `proj.market_fair_prob_over`, and `modelled_fair` is **0 on all 782 core
    rows across four sports** -- two-sided markets skip the margin model by
    design. Measured 2026-08-12:

        sport   core  modelled_fair  consensus  two-sided
        mlb      341        0           341        341
        wnba      40        0            40         40
        nfl      126        0           126        126
        soccer   275        0           275        275

    So its Fair column was not blank for one sport, it was structurally blank
    everywhere, always -- and its tooltip said "no two-sided market, so no-vig
    fair value cannot be computed" on 782 rows that were ALL two-sided with both
    sides priced. A tooltip naming the wrong condition is worse than a blank.

    The Betting Board reaches all 782 through its consensus-devig tier, carries
    projections on 694 of them since `#364`/`#365`, and took this page's
    per-book column layout in `#408`. Nothing here was lost.

    A REDIRECT RATHER THAN A DELETE. `cross_book.html` links here from two
    places, `market_board_hub` from one, and the URL is bookmarkable. A 404
    would turn a retirement into an outage for anyone holding the link, and the
    sport/date carry across so the reader lands on the same slate they asked
    for.
    """
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    sport = str(request.args.get("sport") or "").strip().lower()
    if sport not in {"mlb", "nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab", "wncaab", "soccer"}:
        # No sport (or an unknown one): land on the board picker, which puts the
        # sports that are playing first. It used to default to MLB, an empty page
        # for most of the year, so "Betting Board" led to "no_precomputed_grid_artifact".
        return redirect(f"/market-board?date={selected_date}", code=302)
    return redirect(f"/{sport}/market-board?date={selected_date}", code=302)


@intelligence_bp.get("/market-board/opportunities")
def market_board_opportunities_page():
    """L2-B (arbitrage) and L2-C (low hold) — the two cross-book shortlists (S5).

    Sits beside `/market-board/books` rather than inside it: the book grid is
    Layer 1 and shows everything, while these are Layer 2 and show only what
    survives a gate. Same `market_row`, opposite jobs.

    Three tabs over ONE fetch, because arb and hold are the same search ordered
    two ways. Refetching per tab would re-run an identical pivot.
    """
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    sport = str(request.args.get("sport") or "mlb").strip().lower()
    sports = ["mlb", "nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab", "soccer"]
    if sport not in sports:
        sport = "mlb"
    return _no_cache_response(
        make_response(
            render_template(
                "cross_book.html",
                sport=sport,
                sports=sports,
                selected_date=selected_date,
                nav_path=request.path,
            )
        )
    )


@intelligence_bp.get("/intelligence/status")
def intelligence_status_page():
    """The data-coverage PAGE. Reads a published artifact; never builds one.

    This route 302'd to `/api/intelligence/status` from 2026-06-10 (`5aeb8075`)
    until 2026-09-09. Two things were wrong with that. The redirect's target
    serves the intelligence BOARD STATE, not coverage -- so the board's "Data
    coverage" pill answered a different question in unrendered JSON -- and the
    template it replaced, `intelligence_status.html`, became an orphan no code
    referenced.

    It is NOT restored by reverting. The old body called
    `build_intelligence_status()`, which `pipeline/intelligence_state.py`
    records as "confirmed live to single-handedly exceed the refresh-worker's
    2GB memory limit" (2026-07-24). Web is also 2GB. That call must not be on
    a request path, so the worker publishes a projection of it and this reads
    the projection -- the worker-split rule in CLAUDE.md, applied literally.

    When nothing has been published (fresh deploy, worker behind, a date with
    no tick yet) the page renders `empty_coverage_report()` and says so. It
    does NOT backfill: "If data is missing at request time, the correct
    behavior is a degraded/empty UI state, not an on-request backfill."
    """
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    report = read_coverage_report(selected_date)
    published = report is not None
    if report is None:
        report = empty_coverage_report(selected_date)
    return render_template(
        "intelligence_status.html",
        status_report=report,
        selected_date=selected_date,
        coverage_published=published,
        coverage_generated_at=report.get("generated_at"),
    )


def _portfolio_summary_limit() -> int:
    raw = str(request.args.get("limit") or "").strip()
    try:
        value = int(raw)
    except ValueError:
        return 60
    return max(1, min(value, 500))


@intelligence_bp.get("/api/portfolio/summary")
def portfolio_summary_api():
    summary = build_portfolio_summary(limit=_portfolio_summary_limit())
    return _no_cache_response(jsonify({"ok": True, **summary}))


@intelligence_bp.get("/api/portfolio/settings")
def portfolio_settings_api():
    """The bankroll and the knobs that spend it.

    A pure read of a stored setting -- no compute, so it belongs on web.
    `sources` says per field whether the value is the user's, the
    environment's, or the built-in default, which is the difference between
    "you set $1,000" and "the store lost your edit and you are seeing the
    default". On a 256MB `allkeys-lru` keyvalue at 96% occupancy that is not a
    theoretical distinction.
    """
    from syndicate.features.shared.portfolio_settings import resolve_settings

    return _no_cache_response(jsonify({"ok": True, "settings": resolve_settings().as_dict()}))


@intelligence_bp.post("/api/portfolio/settings")
def portfolio_settings_update_api():
    """Partial edit. Unknown or out-of-range fields are rejected BY NAME.

    Returns 400 when nothing was accepted, so a client cannot read a wholly
    rejected edit as a successful save -- but 200 with a populated `rejected`
    when some fields landed, because a partial success is not a failure and
    silently discarding the good half would be worse.
    """
    from syndicate.features.shared.portfolio_settings import update_settings

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict) or not payload:
        response = jsonify({"ok": False, "error": "a JSON object with at least one field is required."})
        response.status_code = 400
        return _no_cache_response(response)

    settings, rejected = update_settings(payload)
    accepted = [key for key in payload if key not in rejected]
    body = {
        "ok": bool(accepted),
        "settings": settings.as_dict(),
        "accepted": accepted,
        "rejected": rejected,
    }
    response = jsonify(body)
    if not accepted:
        response.status_code = 400
    return _no_cache_response(response)


@intelligence_bp.get("/portfolio/settings")
def portfolio_settings_page():
    """The form lives on `/portfolio`; this sends a browser there.

    WHY THIS EXISTS. `/portfolio/settings` was POST-only -- it is the form's
    ACTION, not a page -- so typing it in a browser returned 405 with no hint
    where the form actually is. Measured 2026-08-26T01:21:20Z: a real 405 from
    a real browser, on a URL this assistant had itself just told the user to
    open, followed by three GETs of the JSON API looking for the same thing.
    The name is the obvious guess for "where do I change settings", and a URL
    that answers only one verb is a trap for whoever guesses it.

    A redirect rather than a second copy of the form: two renderings of the
    same five fields would drift, and the one nobody edits would be the one
    somebody trusts.
    """
    return redirect("/portfolio#bankroll", code=303)


@intelligence_bp.post("/portfolio/settings")
def portfolio_settings_form():
    # Plain page-form action, matching /portfolio/bets/<id>/delete above:
    # /portfolio is server-rendered with no client-side JS, so a form POST fits
    # its existing style rather than introducing a fetch flow for one field.
    from syndicate.features.shared.portfolio_settings import EDITABLE_FIELDS, update_settings

    changes = {name: request.form.get(name) for name in EDITABLE_FIELDS if request.form.get(name) not in (None, "")}
    if changes:
        update_settings(changes)
    return redirect("/portfolio#bankroll", code=303)


@intelligence_bp.get("/api/portfolio/limits")
def portfolio_limits_api():
    """The venue caps in force, and where each number came from.

    A pure read. `sources` matters more here than anywhere else on this page:
    "$200 because you set it" and "$50 because the store lost your edit" are
    the difference between a funded day and a truncated one, and they render
    identically without it.
    """
    from syndicate.features.shared.execution_limits_settings import resolve_view

    return _no_cache_response(jsonify({"ok": True, "limits": resolve_view()}))


@intelligence_bp.post("/api/portfolio/limits")
def portfolio_limits_update_api():
    """Partial edit. Out-of-range or unknown fields are rejected BY NAME.

    Same contract as `/api/portfolio/settings`: 400 when nothing was accepted,
    200 with a populated `rejected` when some fields landed -- a partial
    success is not a failure, and discarding the good half would be worse.
    """
    from syndicate.features.shared.execution_limits_settings import update_limits

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict) or not payload:
        response = jsonify({"ok": False, "error": "a JSON object with at least one field is required."})
        response.status_code = 400
        return _no_cache_response(response)

    view, rejected = update_limits(payload)
    accepted = [key for key in payload if key not in rejected]
    response = jsonify({"ok": bool(accepted), "limits": view, "accepted": accepted, "rejected": rejected})
    if not accepted:
        response.status_code = 400
    return _no_cache_response(response)


@intelligence_bp.get("/portfolio/limits")
def portfolio_limits_page():
    """The form lives on `/portfolio`; this sends a browser there.

    Same trap `/portfolio/settings` was: a URL that answers only POST returns
    405 to whoever guesses it, with no hint where the form actually is. A
    redirect rather than a second copy of the fields, for the same reason.
    """
    return redirect("/portfolio#venue-limits", code=303)


@intelligence_bp.post("/portfolio/limits")
def portfolio_limits_form():
    # Plain page-form action, matching `/portfolio/settings` -- the caps form
    # sits beside the bankroll form and posts the same way.
    from syndicate.features.shared.execution_limits_settings import EDITABLE_FIELDS, update_limits

    changes = {name: request.form.get(name) for name in EDITABLE_FIELDS if request.form.get(name) not in (None, "")}
    if changes:
        update_limits(changes)
    return redirect("/portfolio#venue-limits", code=303)


@intelligence_bp.get("/api/portfolio/plan")
def portfolio_plan_api():
    """Stage A's committed plan for a date, read from the worker's artifact.

    A PURE READ, for the same reason `/api/board/layer2-shortlist` is one: a
    portfolio computed per request cannot be settled, and Stage C's CLV gate
    needs a record of what was committed and at what price.

    An absent plan is a real and distinguishable state, not an error -- the job
    is dark by default, so "never ran" is the expected answer today and must not
    read as "committed nothing".
    """
    from pipeline.portfolio_commit import portfolio_commit_enabled, read_portfolio_plan

    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    try:
        plan = read_portfolio_plan(selected_date)
    except Exception:
        _LOGGER.exception("PORTFOLIO_PLAN_READ_FAILURE date=%s", selected_date)
        plan = None
    if not isinstance(plan, dict):
        return _no_cache_response(
            jsonify(
                {
                    "ok": True,
                    "date": selected_date,
                    "plan_present": False,
                    "reason": "commit_job_disabled" if not portfolio_commit_enabled() else "no_plan_artifact",
                    "positions": [],
                }
            )
        )
    return _no_cache_response(jsonify({"ok": True, "date": selected_date, "plan_present": True, **plan}))


# THE PAPER PAGE IS RETIRED [user "Retire it", 2026-11-17, lane paper-page-retirement].
# No person had opened it since 2026-10-19, nothing scheduled called it, and its builder
# re-read and re-settled the whole two-month paper archive per request: one GET on
# 2026-11-17 ran ~177 s until gunicorn killed its web worker. The paper BOOK is unchanged:
# the workers still place and settle paper orders, sizing's credibility sample and the
# min-EV tuner still read them from the ledger, and the refresh-worker's settle pass
# writes the all-dates paper record (`paper_settlement.write_paper_all_time`, logged
# `PAPER_ALL_TIME_WRITTEN`). A 410 rather than a 404 so a script that still calls this
# learns why.
PAPER_PAGE_RETIRED = {
    "ok": False,
    "retired": "2026-11-17",
    "error": "The paper portfolio page and API are retired. Paper orders stay in the execution ledger; "
    "the all-dates paper record is the refresh-worker's PAPER_ALL_TIME_WRITTEN line and "
    "reports/intelligence/paper_settlement_all_time.json.",
}


@intelligence_bp.get("/api/portfolio/paper")
def portfolio_paper_api():
    return _no_cache_response(jsonify(PAPER_PAGE_RETIRED)), 410


# Statuses that never became a position. Hidden by DEFAULT on the live page
# [USER DECISION 2026-08-25] and never deleted -- a toggle shows them, because
# they are the rows that say WHY a bet did not happen, which is the whole
# diagnostic surface.
# HOW OLD A WORKER STAMP CAN BE AND STILL BE "NOW". The worker restamps every
# execution tick; fifteen minutes is several missed ticks, which is a worker
# that has stopped rather than one that is between cycles. Named once because
# the banner, the warning strip, and the health verdict must agree -- three
# copies of `900` is three places to forget one.
_STATE_STALE_SECONDS = 900

_NON_POSITION_STATUSES = frozenset({"rejected", "failed"})


def _is_non_position(order) -> bool:
    """An order that never opened a position.

    `rejected` never reached the venue at all. `failed` is the harder case: a
    submit that TIMED OUT may well have landed, which is what the write-ahead
    record exists for -- so only a failure the venue ANSWERED (a 4xx) is
    certainly not a position. `execution_guard._is_venue_refusal` already draws
    that line for the day's budget, and reusing it keeps the page and the cap
    telling one story instead of two functions drifting apart.
    """
    from syndicate.features.shared.execution_guard import is_non_position

    return is_non_position(order)


def _live_health(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Per-field health for the banner, and one verdict over all of it.

    [USER DECISION 2026-08-25] "green when everything is healthy and red when
    anything is an issue."

    COMPUTED HERE, NOT IN THE TEMPLATE. The banner is the one line a person
    reads before deciding whether the system is placing bets, so what makes it
    green has to be assertable -- and the API should answer the same question
    the page does rather than leaving a caller to re-derive it from six fields.

    THE COLOUR IS ABOUT HEALTH, NOT DANGER, and that is an inversion. These
    values were painted RED when on: red meant "real money is live, pay
    attention". But that made a fully working system render as a wall of red
    and gave a reader no way to see, at a glance, that something had broken.
    Under the new rule red means BROKEN, so `armed` -- the state that used to
    justify red -- is exactly what makes it green.

    ENGAGED IS THEREFORE RED, which reverses this file's previous note that
    "engaged is the SAFE state, so it is not painted as an error". Both
    readings are defensible; they cannot both colour one pixel. Engaged means
    nothing can trade, and "nothing can trade" is the condition this banner
    now exists to surface. Safe, and not working, are not in conflict.
    """
    switch = payload.get("kill_switch") or {}
    age = payload.get("state_age_seconds")
    fields = {
        "job": bool(payload.get("execution_enabled")),
        "mode": str(payload.get("execution_mode") or "") == "live",
        "armed": bool(payload.get("live_armed")),
        # Engaged is a working kill switch AND a stopped system. Red.
        "kill_switch": not switch.get("engaged"),
        # A stamp from the worker, recent enough to be about now. Web's own env
        # is not a reading of the process that places orders, so it is never ok
        # -- "the worker has not reported" and "execution is off" are different
        # facts and this must not render them the same.
        "source": (
            payload.get("state_source") == "worker"
            and age is not None
            and age <= _STATE_STALE_SECONDS
        ),
    }
    return {**fields, "ok": all(fields.values())}


# How many dated plans an open book may pull to decorate itself. The live book
# spans EVERY date; plans are per date. Two covers today and last night's
# late finishes, which is the whole span over which "live" means anything -- a
# three-day-old open order is not live, it is stuck, and giving it a status
# would dress up a problem as a scoreboard.
_LIVE_STATUS_MAX_PLAN_DATES = 2


def _attach_open_bet_status(orders: list) -> list:
    """Decorate OPEN orders with the worker's live status and CLV mark.

    Returns new dicts rather than mutating: these came out of the execution
    ledger, and a display concern must never be able to write into a money
    record even by accident.

    Never raises. An unreadable plan leaves the cells blank -- the page's job is
    to render the book, and a decoration that can break it is worse than one
    that is absent.
    """
    open_orders = [o for o in orders if not o.get("outcome")]
    if not open_orders:
        return orders

    dates = sorted(
        {str(o.get("selected_date") or "").strip() for o in open_orders if o.get("selected_date")},
        reverse=True,
    )[:_LIVE_STATUS_MAX_PLAN_DATES]
    if not dates:
        return orders

    status_by_key: dict[str, dict] = {}
    mark_by_key: dict[str, dict] = {}
    try:
        from pipeline.portfolio_commit import read_portfolio_plan

        for date in dates:
            try:
                plan = read_portfolio_plan(date)
            except Exception:
                continue
            if not isinstance(plan, dict):
                continue
            for row in ((plan.get("bet_status") or {}).get("rows") or []):
                key = str(row.get("idempotency_key") or "")
                if key:
                    status_by_key.setdefault(key, row)
            for row in ((plan.get("live_marks") or {}).get("marks") or []):
                key = str(row.get("idempotency_key") or "")
                if key:
                    mark_by_key.setdefault(key, row)
    except Exception:
        _LOGGER.exception("OPEN_BET_STATUS_JOIN_FAILURE")
        return orders

    if not status_by_key and not mark_by_key:
        return orders

    decorated: list = []
    for order in orders:
        if order.get("outcome"):
            # A settled row has an outcome and a P&L; a live status on it would
            # be stale by definition and would compete with the real answer.
            decorated.append(order)
            continue
        key = str(order.get("idempotency_key") or "")
        status = status_by_key.get(key)
        mark = mark_by_key.get(key)
        if not status and not mark:
            decorated.append(order)
            continue
        row = dict(order)
        if status:
            row["live_status"] = {
                "status": status.get("status"),
                "current_value": status.get("current_value"),
                "line": status.get("line"),
                "margin": status.get("margin"),
                "unavailable_reason": status.get("unavailable_reason"),
                "as_of": status.get("as_of"),
                "value_kind": status.get("value_kind"),
            }
        if mark:
            row["live_mark"] = {
                "clv_pct": mark.get("clv_pct"),
                "current_price": mark.get("current_price"),
                "taken_price": mark.get("taken_price"),
                "reason": mark.get("reason"),
            }
        decorated.append(row)
    return decorated


# `?on=` takes a slate date, or this, which means the whole book.
_ALL_DATES = "all"


def _resolve_live_slate(raw: Any) -> tuple[str | None, bool]:
    """`?on=` -> (slate to show, showing-every-date flag).

    RESOLVED HERE RATHER THAN IN EACH ROUTE so `/portfolio` and
    `/api/portfolio/live` cannot drift into different defaults. An API that
    silently disagrees with the page it backs is a trap this repo has paid for
    more than once.

    Absent means TODAY `[user 2026-08-27]`, reversing the old never-filtered
    default. `all` means every date. Anything else is passed through unchanged,
    including a date the book has no rows on -- an empty slate is a real answer
    and the template says so without claiming the whole book is empty.
    """
    value = str(raw or "").strip()
    if not value:
        return central_today_iso(), False
    if value.lower() == _ALL_DATES:
        return None, True
    return value, False


# THE THREE STATES A VENUE FILTER HAS, and "" is not one of them. `?venue=`
# absent and `?venue=all` both mean the whole book; anything else names one
# venue. Kept as a constant so the template, the payload and the API cannot
# spell the all-venues token differently.
_VENUE_ALL = "all"


def _resolve_live_venue(raw: Any) -> str | None:
    """`?venue=` -> one venue name, or None for the whole book.

    LOWERCASED AND MATCHED AGAINST THE LEDGER'S OWN SPELLING, never validated
    against a hardcoded list. A venue this system starts trading tomorrow must
    appear in the filter the day its first order lands, not the day somebody
    remembers to add it to a tuple -- the same reason `date_options` is built
    from the book rather than from a calendar.
    """
    text = str(raw or "").strip().lower()
    if not text or text == _VENUE_ALL:
        return None
    return text


def _is_unknown_submit(order: Mapping[str, Any]) -> bool:
    """We sent it, the venue never answered, and we hold no order id.

    NOT A POSITION AND NOT A REFUSAL -- the third state, and until now the page
    had no word for it. `execution_guard.is_non_position` deliberately keeps
    these rows in the book because a 5xx or a timeout MAY have landed, which is
    the whole reason the write-ahead record exists. That is the right call for
    the day's budget and the wrong one for a table headed "positions":

      REFUSED   the venue answered 4xx. Certainly no position. Hidden already.
      POSITION  filled, or submitted and resting. Real money.
      UNKNOWN   sent into a 5xx. We do not know. THIS.

    `[user 2026-08-28]` "yesterday has 2 positions that were errors showing as
    an actual position." Measured on the live book the same morning: exactly
    two, both 2026-08-27, both `PolymarketUSAuthError: http_503 {"code":14}`
    (gRPC UNAVAILABLE), $8.21 of possible exposure between them, neither
    carrying a `venue_order_id`.

    THEY ARE MOVED, NOT DROPPED, and that distinction is the whole point.
    Polymarket publishes no route that can settle the question -- `GET
    /v1/orders` answers `501 UNIMPLEMENTED` and the per-order read needs the id
    we never got (`venue_settlement.probe_unknown_polymarket_positions` says so
    at length). Rendering them as ordinary positions overstates the book;
    deleting them would understate the exposure. They get their own block and
    their own words.
    """
    if str(order.get("status") or "") != "failed":
        return False
    if order.get("outcome"):
        # Something graded it, so it was a position after all. Whatever this
        # row is, it is no longer an open question.
        return False
    if str(order.get("venue_order_id") or "").strip():
        return False
    if order.get("operator_resolution"):
        # A HUMAN HAS ANSWERED IT. That is the only thing that can -- no read
        # available to us settles these -- so once they have looked at the
        # venue's own screen the question is closed and the banner must stop
        # asking. See `execution_ledger.resolve_unknown_submit`.
        return False
    from syndicate.features.shared.execution_guard import is_non_position

    return not is_non_position(order)


def _live_portfolio_payload(
    selected_date: str,
    *,
    show_all: bool = False,
    on_date: str | None = None,
    venue: str | None = None,
) -> dict[str, Any]:
    """Real money only. The mirror image of the paper page's builder (retired 2026-11-17).

    A SEPARATE PAGE RATHER THAN A FILTER ON THE PAPER ONE. The two answer the
    same questions about different things, and the whole reason `/portfolio` and
    `/portfolio/paper` are separate is that simulated positions shown beside
    real ones get mistaken for bets somebody placed. Adding a toggle would
    rebuild that confusion with better formatting.

    Everything here is `mode=live`. THE VIEW DEFAULTS TO TODAY'S SLATE
    `[user 2026-08-27]`, with `?on=all` for the whole book. That REVERSES this
    page's original default, and the guarantee the old default was protecting --
    "a page that hides yesterday's open bet is a page that will one day let one
    expire unwatched" -- now rests entirely on `hidden_open_dated`: whenever
    this view holds an OPEN position back, the page says how many and offers
    the way to all dates. That count stopped being decoration on 2026-08-27; it
    is the only thing between a default-today page and a forgotten live bet, so
    it renders in the DEFAULT view and not just under a hand-picked filter.
    """
    from syndicate.features.shared.execution_ledger import (
        LIVE,
        STATUS_SUBMITTED,
        execution_mode,
        live_execution_armed,
        read_execution_state,
        _load,
    )
    from syndicate.features.shared.execution_guard import kill_switch_engaged, limits
    from syndicate.features.shared.paper_settlement import settlement_summary
    from syndicate.features.shared.portfolio_periods import period_rollup
    from pipeline.execute_portfolio import execution_enabled

    on_date, all_dates = _resolve_live_slate(on_date)
    venue = _resolve_live_venue(venue)

    orders: list = []
    whole_book: list = []
    hidden_orders: list = []
    hidden_open_dated: list = []
    hidden_open_venue: list = []
    unknown_submits: list = []
    date_options: list = []
    venue_options: list = []
    periods: dict[str, Any] = {}
    ledger_error = None
    try:
        orders = [
            order
            for order in (_load().get("orders") or [])
            if str(order.get("mode") or "") == LIVE
        ]
        orders.sort(key=lambda item: str(item.get("submitted_at") or ""), reverse=True)
        # FROM THE WHOLE BOOK, BEFORE THE VIEW FILTER. The pivots answer "how
        # has this done", which is a question about every live order ever
        # placed -- not about whichever subset the `?show=` toggle is
        # displaying. A rollup that moved when a display toggle flipped would
        # be a rollup nobody could quote.
        periods = period_rollup(orders)
        # THE WHOLE BOOK, CAPTURED BEFORE ANY DISPLAY FILTER TOUCHES IT.
        # `periods` above already had this right; the settlement summary below
        # did not -- it ran on whatever `orders` had been narrowed to, so the
        # `?show=` toggle already moved the headline W/L and P&L, and the date
        # filter would have moved them a great deal more. A rollup that changes
        # when a display control flips is a rollup nobody can quote.
        whole_book = list(orders)
        # HIDDEN, NOT DROPPED, and COUNTED either way. A page that silently
        # omitted these would make "we placed nothing" and "we tried and were
        # refused" look identical -- the distinction this whole system keeps
        # paying to preserve.
        hidden_orders = [o for o in orders if _is_non_position(o)]
        if not show_all:
            orders = [o for o in orders if not _is_non_position(o)]

        # THE THIRD STATE, LIFTED OUT OF THE POSITIONS TABLE ALTOGETHER.
        # See `_is_unknown_submit`: these are neither positions nor refusals,
        # and `?show=all` is not the control for them -- that toggle answers
        # "show me what the venue turned down", which is a settled question.
        # This one is open, so it gets its own block rather than a toggle that
        # can leave it hidden.
        #
        # FROM THE WHOLE BOOK, NOT THE VIEW. An order we cannot account for is
        # exposure whatever slate or venue is on screen -- the same argument
        # `unreconciled` and `resting` already make below.
        unknown_submits = [o for o in whole_book if _is_unknown_submit(o)]
        unknown_keys = {id(o) for o in unknown_submits}
        orders = [o for o in orders if id(o) not in unknown_keys]

        # DID THE ACCOUNT MOVE WHEN THE SUBMIT FAILED? Attached here rather
        # than computed in the template, and taken from the SAME function the
        # worker's `UNKNOWN_ORDER_PROBE` uses so the banner and the log cannot
        # disagree about one order.
        #
        # NO VENUE CALL -- `balance_evidence_for_unknown_submits` reads the
        # stamped balance trail and does arithmetic. See its docstring for why
        # that matters on this service.
        #
        # WRAPPED, because this banner is the one that reports money we cannot
        # account for: if the evidence lookup fails the banner must still
        # render, minus the evidence. Losing the annotation is a degraded
        # answer; losing the warning is a silent one.
        if unknown_submits:
            try:
                from syndicate.features.shared.venue_settlement import (
                    balance_evidence_for_unknown_submits,
                )

                evidence = balance_evidence_for_unknown_submits(unknown_submits)
            except Exception:
                evidence = {}
            for order in unknown_submits:
                order["balance_evidence"] = evidence.get(
                    str(order.get("idempotency_key") or "").strip()
                )

        # THE VENUE FILTER `[user 2026-08-28]`, built from the book's own
        # spelling rather than a hardcoded tuple. Computed BEFORE the venue
        # filter narrows anything, or picking Kalshi once would remove
        # Polymarket from the control that put you there.
        venue_options = sorted(
            {str(o.get("venue") or "").strip().lower() for o in whole_book if o.get("venue")}
        )

        # THE DATE FILTER. DEFAULTS TO TODAY; `?on=all` IS THE WHOLE BOOK.
        #
        # It was opt-in and never-default until 2026-08-27, on the argument
        # that a book hiding yesterday's open bet will one day let one expire
        # unwatched. `[user 2026-08-27]` asked for today-by-default, so that
        # risk is now REAL rather than designed out, and `hidden_open_dated` is
        # what answers it: the count of OPEN positions this view is holding
        # back, stated in the default view exactly as under a picked date.
        #
        # KEEP THAT COUNT WIRED TO WHATEVER THE VIEW ACTUALLY HIDES. If it ever
        # silently reads zero the page looks calm and the guarantee is gone
        # with it -- an unfed field is indistinguishable from a working one at
        # every level except the data.
        #
        # `?on=` stays a separate parameter from `?date=` (which only builds
        # links). `date_options` is computed from the UNFILTERED orders so the
        # arrows and the picker can still reach every slate the book has.
        date_options = sorted(
            {str(o.get("selected_date") or "") for o in orders if o.get("selected_date")},
            reverse=True,
        )
        if on_date:
            hidden_open_dated = [
                o
                for o in orders
                if str(o.get("selected_date") or "") != on_date and not o.get("outcome")
            ]
            orders = [o for o in orders if str(o.get("selected_date") or "") == on_date]
        else:
            hidden_open_dated = []

        # THE VENUE FILTER, AND IT CARRIES THE SAME GUARANTEE THE DATE FILTER
        # DOES. A control that can hide an open position must say how many it
        # is holding back -- that count is the only thing standing between a
        # filtered page and a live bet nobody looks at again, and it is stated
        # here for exactly the reason `hidden_open_dated` is.
        #
        # APPLIED AFTER the date filter so the count is what THIS view hides on
        # top of the slate, not a second tally of the same rows.
        if venue:
            hidden_open_venue = [
                o
                for o in orders
                if str(o.get("venue") or "").strip().lower() != venue and not o.get("outcome")
            ]
            orders = [o for o in orders if str(o.get("venue") or "").strip().lower() == venue]
    except Exception as exc:
        # An unreadable ledger must never render as "no live positions". That
        # is the one absence this page cannot afford to get wrong.
        ledger_error = f"{type(exc).__name__}: {exc}"
        _LOGGER.exception("LIVE_LEDGER_READ_FAILURE")

    settlement = None
    settlement_error = None
    try:
        # THE TILES FOLLOW THE DATE SELECTION `[user 2026-08-27]`: "we need
        # tiles to match date selection. some tiles are ytd instead of matching
        # date."
        #
        # They were. Settled and Profit/loss ran over `whole_book` whatever the
        # picker said, so a one-slate view showed that slate's Positions beside
        # an all-time W/L and an all-time P&L. Labelling them "all dates" made
        # that honest but not useful -- the point of picking a date is to see
        # that date.
        #
        # SCOPED FROM `whole_book`, NOT FROM `orders`. `orders` has already had
        # the non-position rows dropped and, under `?show=all`, had them put
        # back; feeding that in would make the tiles move when the SHOW toggle
        # moved. `settlement_summary` does its own position bucketing, so it
        # wants the raw book for the dates in view and nothing else pre-removed.
        settlement_rows = (
            whole_book
            if all_dates
            else [o for o in whole_book if str(o.get("selected_date") or "") == on_date]
        )
        # AND THE VENUE SELECTION, for the reason the date note above gives.
        # The tiles follow the controls at the top of the page or they are not
        # the tiles for the view being looked at -- a one-venue table above a
        # both-venue P&L is the "some tiles are ytd instead of matching date"
        # complaint with the other control substituted in.
        #
        # THE PIVOTS BELOW DELIBERATELY DO NOT FOLLOW IT. They answer "how has
        # this done", which is a question about the whole book, and they carry
        # a per-venue breakdown of their own.
        if venue:
            settlement_rows = [
                o for o in settlement_rows
                if str(o.get("venue") or "").strip().lower() == venue
            ]
        settlement = settlement_summary(None, orders=settlement_rows)
    except Exception as exc:
        settlement_error = f"{type(exc).__name__}: {exc}"
        _LOGGER.exception("LIVE_SETTLEMENT_SUMMARY_FAILURE")

    # ------------------------------------------------------------------
    # A RESTING ORDER IS NOT AN UNKNOWN RESULT.
    # ------------------------------------------------------------------
    #
    # This was every `submitted` row, under the banner "sent with an unknown
    # result -- check them against the venue". REPORTED BY THE USER
    # 2026-08-26, who did check them against the venue: four Polymarket orders
    # the page called unknown were sitting at Polymarket as ordinary
    # good-till-cancelled limit orders, exactly as placed.
    #
    # They are different facts and they need different words:
    #
    #   UNKNOWN   we sent it and never read it back. A restart between submit
    #             and record leaves exactly this, and it is the case the
    #             write-ahead record exists for. Genuinely alarming.
    #   RESTING   the venue was asked, answered, and said the order is live and
    #             unfilled (`ORDER_STATE_NEW`). Completely healthy -- it is
    #             what a limit order does.
    #
    # `reconciled_at` is the discriminator and it already exists: it was added
    # 2026-08-24 precisely because "nothing changed" and "nothing was learned"
    # are different facts. A row carrying it HAS been read back.
    #
    # THE COLLAPSE POINTED THE ALARMING WAY, which is why it had to go. A
    # warning that fires on the system working correctly teaches the reader to
    # ignore the warning, and this one is the last line of defence against a
    # double-spend.
    # WHOLE BOOK, NEVER THE FILTERED VIEW, and this is not a stylistic choice.
    #
    # When the slate filter defaulted to "every date" (before 2026-08-27) the
    # distinction was invisible. It is not invisible now: a submitted row that
    # was never read back is an order we do not know the fate of, and a date
    # picker must not be able to hide one. The same argument as `resting`
    # below -- exposure is not a property of the slate you happen to be
    # looking at.
    submitted_rows = [o for o in whole_book if str(o.get("status") or "") == STATUS_SUBMITTED]
    unreconciled = [o for o in submitted_rows if not o.get("reconciled_at")]

    # THE VENUE AND THE SCOREBOARD DESCRIBING DIFFERENT POSITIONS.
    #
    # `paper_settlement._check_venue_grade` writes `grade_check` on the worker
    # every time it cross-examines a venue-stated outcome against the real game
    # result. This is a pure READ of that memo -- no resolver runs here, which
    # it could not anyway: web holds no boxscore feed and must not compute.
    #
    # WHOLE BOOK, and for a stronger reason than `resting` or `unreconciled`.
    # Those are about exposure, which is at least a property of open money. This
    # is about SETTLED rows being wrong, and a settled row's date is exactly
    # what a reader has stopped looking at. If it only rendered under the slate
    # that produced it, it would appear on the one day nobody reopens.
    #
    # `agrees is False` and NOT `not agrees`. The field is deliberately
    # three-valued -- False is a disagreement, None is "we could not read the
    # game", and folding the second into the first would turn every feed outage
    # into a wall of money alarms.
    all_grade_conflicts = [
        o
        for o in whole_book
        if isinstance(o.get("grade_check"), Mapping)
        and o["grade_check"].get("agrees") is False
    ]
    # UNACKNOWLEDGED IS THE ALARM; ACKNOWLEDGED IS A RECORD.
    #
    # `[user 2026-08-28]` "these items need to get resolved - we cant just keep
    # these as front facing errors." The banner was permanent by construction:
    # the venue paid what it paid and nothing re-grades it, so a count that can
    # never fall was going to sit red forever and teach the reader to skip it.
    #
    # Acknowledging changes NO money -- see `acknowledge_grade_conflict`. It
    # only separates "a human has looked at these three" from "a fourth has
    # appeared", which is the distinction the red state exists to carry.
    grade_conflicts = [
        o for o in all_grade_conflicts if not o["grade_check"].get("acknowledged_at")
    ]
    grade_conflicts_acknowledged = [
        o for o in all_grade_conflicts if o["grade_check"].get("acknowledged_at")
    ]

    # OPEN AT THE VENUE, from the venue's own answer -- NOT from our status.
    #
    # Counting `submitted` rows missed the partially filled ones. The user's
    # Polymarket Orders tab 2026-08-26 listed FIVE open orders (four Pending,
    # one Semi-filled at 7.11 of 9.60) against four here, because the
    # semi-filled row books as `filled` and left every count of what is still
    # working. It is both things at once, and `venue_open` is the field that
    # says so.
    #
    # `reconciled_at` is still required: an order we never read back is an
    # unknown, not a resting one, and it belongs in the banner above.
    # WHOLE BOOK for the reason given above: an order still working at the
    # venue is live money right now, whatever slate it was opened on.
    resting = [
        o
        for o in whole_book
        if o.get("reconciled_at")
        and (o.get("venue_open") or str(o.get("status") or "") == STATUS_SUBMITTED)
    ]

    # THE WORKER'S STATE, NOT THIS PROCESS'S. The switches and caps are env
    # vars on live-odds-worker; the web service has none of them, so reading
    # its own env reported `mode=paper armed=no job=off` and the DEFAULT caps
    # ($25/$100) on a book that was live, armed and capped at $10/$40. That is
    # the same defect the paper page had with "COMMIT JOB off", and the same
    # fix: the worker stamps its state, and the page says which source it is
    # showing rather than presenting web's environment as the truth.
    stamped = None
    try:
        stamped = read_execution_state()
    except Exception:
        _LOGGER.exception("EXECUTION_STATE_READ_FAILURE")

    if stamped:
        switch = stamped.get("kill_switch") or {}
        payload_state = {
            "execution_mode": stamped.get("execution_mode"),
            "live_armed": bool(stamped.get("live_armed")),
            "execution_enabled": bool(stamped.get("execution_enabled")),
            "kill_switch": switch,
            "limits": stamped.get("limits") or {},
            "state_source": "worker",
            "state_recorded_by": stamped.get("recorded_by"),
            "state_recorded_at": stamped.get("recorded_at"),
            "state_age_seconds": _seconds_since(stamped.get("recorded_at")),
        }
    else:
        # NEVER SILENTLY web's env. Absent a stamp we show this process's view
        # and label it, because "the worker has not reported" and "execution is
        # off" are different facts with opposite responses.
        try:
            switch = kill_switch_engaged()
        except Exception as exc:
            switch = {"engaged": True, "source": "read_failed", "detail": type(exc).__name__}
        payload_state = {
            "execution_mode": execution_mode(),
            "live_armed": live_execution_armed(),
            "execution_enabled": execution_enabled(),
            "kill_switch": switch,
            "limits": limits(LIVE),
            "state_source": "web_env",
            "state_recorded_by": None,
            "state_recorded_at": None,
            "state_age_seconds": None,
        }

    # WHERE EACH OPEN BET STANDS. A JOIN, NOT A COMPUTATION.
    #
    # `portfolio_commit` already writes both of these into
    # `portfolio_plan_<date>.json` on the worker every cycle, and that artifact
    # already crosses to web. Recomputing either here would be compute in a
    # request path, which is the one thing this service must not do.
    #
    #   live_marks  every order re-priced against the current board -- "has the
    #               market moved toward me". No per-sport resolver, so it
    #               populates broadly (82 of 442 marked, 2026-08-26T22:5xZ).
    #   bet_status  where the bet stands against the GAME -- "is it winning".
    #               Only MLB has a live resolver, so most rows carry a NAMED
    #               reason instead. That is deliberate and visible: this feature
    #               spent months raising `UnboundLocalError` every cycle and
    #               nobody saw it, because an unresolved status and a missing
    #               one both render as a blank.
    orders = _attach_open_bet_status(orders)

    # WHAT IS ACTUALLY IN THE ACCOUNTS, from the worker's stamp -- never from a
    # call here. Web holds no venue credential and must not; a page that hit
    # the venue per request would also be a second independent live caller,
    # which is a named incident class in this repo (`#139`/`#144`/`#148`).
    # `None` means the worker has not reported, and the page renders that as
    # unknown rather than as no money.
    balances = None
    try:
        from syndicate.features.shared.venue_balances import read_venue_balances

        balances = read_venue_balances()
    except Exception:
        _LOGGER.exception("VENUE_BALANCES_READ_FAILURE")
    if isinstance(balances, dict):
        balances = {**balances, "age_seconds": _seconds_since(balances.get("recorded_at"))}

    return {
        "date": selected_date,
        "orders": orders,
        "balances": balances,
        "hidden_count": len(hidden_orders),
        "show_all": bool(show_all),
        # THE FILTER'S OWN STATE, and the count that keeps its guarantee: a page
        # holding back an OPEN position must say how many.
        "on_date": on_date or None,
        # THE VENUE FILTER'S STATE AND ITS SAFETY COUNT, mirroring `on_date` /
        # `hidden_open_dated` exactly. None means the whole book.
        "venue": venue,
        "venue_options": venue_options,
        "hidden_open_venue": len(hidden_open_venue),
        # TRUE only for `?on=all`. The template needs to tell "every date" from
        # "a slate that happens to be today" -- `on_date is None` alone stopped
        # meaning "unfiltered" when today became the default.
        "all_dates": bool(all_dates),
        "hidden_open_dated": len(hidden_open_dated),
        "date_options": date_options,
        # SENT AND NEVER ANSWERED. Rows, not just a count -- the page has to
        # name the market and the money for each one, because the only thing
        # that settles them is a person opening the venue's own screen.
        "unknown_submits": unknown_submits,
        # Answered by a human, and no longer asking. Counted so the page can say
        # so rather than silently emptying -- an operator who resolved two
        # orders should see that they stayed resolved.
        "unknown_submits_resolved": len(
            [
                o
                for o in whole_book
                if o.get("operator_resolution")
                and str(o.get("venue_order_id") or "").strip() == ""
            ]
        ),
        "unknown_submit_dollars": round(
            sum(
                float(o.get("requested_stake_dollars") or 0.0)
                for o in unknown_submits
            ),
            2,
        ),
        # HOW BIG THE BOOK IS BEFORE ANY DISPLAY FILTER TOUCHES IT. The empty
        # state needs it: "no live positions on this slate" and "no live
        # position has ever been placed" are different sentences, and with a
        # date control at the top of the page the first one is now reachable
        # in one click. Printing the second over a filtered view would be the
        # page telling the reader the book is empty when it is not.
        "book_count": len(whole_book),
        # POSITIONS ACROSS EVERY DATE -- what the Positions tile compares its
        # own (filtered) count against, so the two tie off on the page.
        #
        # NOT `book_count`. That counts every live ORDER including the ones
        # that never opened a position, so using it here would put "41 of 202"
        # on a page whose own table says 88. `hidden_orders` is computed over
        # the whole book BEFORE the date filter, which is exactly the term that
        # makes this subtraction the position count rather than the order one.
        #
        # AND THE UNKNOWN SUBMITS COME OUT TOO, since 2026-08-28. They are no
        # longer rendered in the table this number is compared against, so
        # leaving them in would restore the same "41 against a table saying 39"
        # mismatch the `hidden_orders` term was added to remove.
        "position_count_all_dates": len(whole_book) - len(hidden_orders) - len(unknown_submits),
        # The arrows and the reset for that control. Computed here, not in
        # Jinja, because date arithmetic in a
        # template is where off-by-one-day bugs live.
        **_live_date_nav(date_options, on_date),
        "periods": periods,
        "health": _live_health(payload_state),
        "stale_after_seconds": _STATE_STALE_SECONDS,
        "ledger_error": ledger_error,
        "settlement": settlement,
        "settlement_error": settlement_error,
        "unreconciled": unreconciled,
        # SETTLED WRONG, not open. See the note beside `grade_conflicts`.
        "grade_conflicts": grade_conflicts,
        "grade_conflict_dollars": round(
            sum(abs(float(o.get("pnl_dollars") or 0.0)) for o in grade_conflicts), 2
        ),
        # Kept on the payload rather than dropped: a reviewed disagreement is
        # still a disagreement, and the count is what makes "three known" and
        # "three known plus a new one" different sentences.
        "grade_conflicts_acknowledged": len(grade_conflicts_acknowledged),
        # Shown as information, not as an error. See the note above.
        "resting": resting,
        **payload_state,
    }


def _live_date_nav(date_options: list, on_date: str | None) -> dict[str, Any]:
    """Arrows that step between slates THAT EXIST, not between calendar days.

    The retired paper page walked the calendar because its plan artifact
    is written every day whether or not anything was committed, so `date - 1`
    always names a real page. This book is SPARSE -- a live order exists only on
    a day somebody actually traded -- so a plus/minus-one-day arrow would spend
    most of its clicks landing on empty slates, which reads as a broken control.
    Stepping through `date_options` means every arrow goes somewhere with rows.

    ALL-DATES IS NOT A POSITION IN THE SEQUENCE, so there is nothing to step
    from: back enters at the newest slate, forward is dead. TODAY IS OFTEN NOT
    IN IT EITHER -- since 2026-08-27 the default view lands on today, which is
    a real state the book may have no rows on (nothing traded yet), and it
    takes the same path: back reaches the newest slate that does have rows.
    """
    options = [str(d) for d in (date_options or []) if d]
    nav = {"on_prev_date": options[0] if options else None, "on_next_date": None, "today_date": central_today_iso()}
    if not on_date:
        return nav
    try:
        # `date_options` is built newest-first, so "older" is the HIGHER index.
        index = options.index(str(on_date))
    except ValueError:
        # A date the book has no rows on -- reachable by typing one into the
        # input. It is not in the sequence, so it gets the unfiltered arrows.
        return nav
    nav["on_prev_date"] = options[index + 1] if index + 1 < len(options) else None
    nav["on_next_date"] = options[index - 1] if index > 0 else None
    return nav


def _seconds_since(stamp: Any) -> int | None:
    """Age of a UTC stamp in seconds, or None if unreadable.

    The age is what turns a stamp into a heartbeat: state from forty minutes
    ago is not current state, and a page that cannot tell the difference will
    show a dead worker's last known settings as though they were now.
    """
    from datetime import datetime, timezone as _tz

    text = str(stamp or "").strip()
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_tz.utc)
    return max(0, int((datetime.now(_tz.utc) - moment).total_seconds()))


@intelligence_bp.get("/api/portfolio/live")
def api_portfolio_live():
    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    show_all = str(request.args.get("show") or "").strip().lower() == "all"
    on_date = str(request.args.get("on") or "").strip() or None
    venue = request.args.get("venue")
    return _no_cache_response(
        jsonify(
            _live_portfolio_payload(
                selected_date, show_all=show_all, on_date=on_date, venue=venue
            )
        )
    )


@intelligence_bp.get("/portfolio/live")
def portfolio_live_page():
    """MERGED INTO `/portfolio`. This is now a redirect, not a page.

    [user decision 2026-08-26] "I want our live buying engine anchored to the
    primary portfolio page." The live book used to live here, one click off the
    nav, which meant the single surface that spends real money was the one
    nobody had open. Its whole body is now the first half of `portfolio.html`.

    A REDIRECT RATHER THAN A SECOND RENDER of the same payload, for the reason
    `portfolio_settings_page` gives immediately above: two renderings of the
    same fields drift, and the one nobody edits is the one somebody trusts. The
    URL is kept because it is bookmarked and linked from the paper page's
    history, and a 404 on a real-money book is a bad way to learn about a
    rename.

    The query string is carried through verbatim -- `?show=all`, `?period=`,
    `?venue=` and `?date=` all belong to the merged page and dropping them
    would silently reset the reader's view.
    """
    query = request.query_string.decode("utf-8", "replace")
    return redirect(f"/portfolio?{query}#live" if query else "/portfolio#live", code=302)


@intelligence_bp.get("/portfolio/paper")
def portfolio_paper_home():
    """RETIRED 2026-11-17 (see `PAPER_PAGE_RETIRED`). A redirect, as `/portfolio/live`
    is, so an old bookmark lands on the portfolio page instead of a 404."""
    return redirect("/portfolio", code=302)


@intelligence_bp.get("/portfolio")
def portfolio_home():
    """The primary portfolio page: the Kalshi + Polymarket live buying engine.

    ONE PORTFOLIO PER PAGE since 2026-09-10 [user request]. A dropdown switches
    between this book and the user's MANUAL books at
    `/portfolio/books/<id>` (`portfolio_books.py`). The prediction ledger's
    user-logged bets used to render as this page's second half; they are a
    manual book now ("Other books" by default), so this handler no longer reads
    that multi-MB ledger on every view. The wall the old layout kept still
    stands: every count here comes from the execution ledger and is never
    summed with another book.

    PAPER IS NOT SHOWN HERE, for the reason it always had its own page: simulated
    positions beside real ones get mistaken for wagers somebody placed. That page
    was retired 2026-11-17 (`PAPER_PAGE_RETIRED`); `/portfolio/paper` redirects here.

    STILL A PURE READ. The payload reads artifacts the workers wrote -- no
    simulation, no order placement, nothing recomputed in a request handler.
    """
    from syndicate.features.shared.execution_limits_settings import resolve_view
    from syndicate.features.shared.portfolio_settings import resolve_settings

    selected_date = str(request.args.get("date") or "").strip() or central_today_iso()
    show_all = str(request.args.get("show") or "").strip().lower() == "all"
    on_date = str(request.args.get("on") or "").strip() or None
    venue = request.args.get("venue")
    # THE CAPS AS *THIS* PROCESS RESOLVES THEM, which is not the same object as
    # the worker's stamped `limits` in the live payload. The form must edit the
    # values it will actually write, and the banner must keep reporting what the
    # worker last had in force -- if those two disagree, the page has to be able
    # to show both rather than pick one.
    try:
        execution_limits = resolve_view()
    except Exception as exc:
        _LOGGER.exception("EXECUTION_LIMITS_VIEW_FAILURE")
        execution_limits = {"store_error": f"{type(exc).__name__}: {exc}", "sources": {}, "ceiling_notes": []}
    return render_template(
        "portfolio.html",
        portfolio_settings=resolve_settings().as_dict(),
        execution_limits=execution_limits,
        live=_live_portfolio_payload(
            selected_date, show_all=show_all, on_date=on_date, venue=venue
        ),
    )


@intelligence_bp.post("/portfolio/live/unknown/<idempotency_key>/resolve")
def portfolio_unknown_submit_resolve(idempotency_key: str):
    """The operator tells us what the venue's screen showed. THE ONLY WAY OUT.

    A plain page-form action, matching `portfolio_bet_delete` immediately below
    -- `/portfolio` is server-rendered with no client-side JS, and adding a
    fetch flow for one button would be the odd one out.

    WRITES TO THE MONEY RECORD, so the finding is validated against a closed
    vocabulary in `resolve_unknown_submit` and an unrecognised one is refused
    rather than stored. The redirect carries the result so a refusal is visible
    on the page instead of being swallowed by a 303.
    """
    from syndicate.features.shared.execution_ledger import (
        OperatorResolutionError,
        resolve_unknown_submit,
    )

    finding = request.form.get("finding")
    note = request.form.get("note")
    try:
        resolve_unknown_submit(idempotency_key, finding, note=note)
        outcome = f"resolved={finding}"
    except OperatorResolutionError as exc:
        _LOGGER.warning("UNKNOWN_SUBMIT_RESOLVE_REFUSED %s", exc)
        outcome = f"refused={exc}"
    except Exception as exc:  # noqa: BLE001
        _LOGGER.exception("UNKNOWN_SUBMIT_RESOLVE_FAILED")
        outcome = f"failed={type(exc).__name__}"
    return redirect(f"/portfolio?resolve={quote(outcome)}#live", code=303)


@intelligence_bp.post("/portfolio/live/grade-conflict/<idempotency_key>/acknowledge")
def portfolio_grade_conflict_acknowledge(idempotency_key: str):
    """Mark a venue-vs-scoreboard disagreement as seen. Changes no money.

    The dollars stand -- they are what the venue actually moved, and rewriting
    them on our own reading is exactly what `_check_venue_grade` refuses to do.
    This only stops a known disagreement from being indistinguishable from a
    new one.
    """
    from syndicate.features.shared.execution_ledger import (
        OperatorResolutionError,
        acknowledge_grade_conflict,
    )

    note = request.form.get("note")
    try:
        acknowledge_grade_conflict(idempotency_key, note=note)
        outcome = "acknowledged"
    except OperatorResolutionError as exc:
        _LOGGER.warning("GRADE_CONFLICT_ACK_REFUSED %s", exc)
        outcome = f"refused={exc}"
    except Exception as exc:  # noqa: BLE001
        _LOGGER.exception("GRADE_CONFLICT_ACK_FAILED")
        outcome = f"failed={type(exc).__name__}"
    return redirect(f"/portfolio?resolve={quote(outcome)}#live", code=303)


@intelligence_bp.post("/portfolio/bets/<prediction_id>/delete")
def portfolio_bet_delete(prediction_id: str):
    # Plain page-form action, not a /api/ JSON endpoint -- /portfolio is
    # currently 100% server-rendered with no client-side JS at all, so a
    # plain HTML form fits its existing style better than adding a
    # fetch-based flow for just this one action. Manual escape hatch for
    # predictions that can never settle automatically (see
    # prediction_ledger.delete_prediction's own docstring).
    delete_prediction(prediction_id)
    return redirect("/portfolio", code=303)
