"""todo `#880`, lane `web-request-stall-fix` (child of `board-memory-owner`): two request-path stalls
behind default-off switches.

MEASURED ON THE FLEET 2026-11-29 (deploys.md 2026-11-30 13:47:29Z): 6 web `WORKER TIMEOUT` kills,
stalls up to 60.67 s. The stall dumps named:

1. `json.loads` in `_decompress_oversized_values`, reached from the combined board's per-date read,
   which decodes every window date's whole state on every rebuild of every cache key.
   `SYNDICATE_COMBINED_READ_DECODE_MEMO` decodes it once per file version.
2. `glibc_mallinfo2()` in the growth capture on request teardown, which takes the malloc locks.
   `SYNDICATE_GROWTH_EPISODE_SKIP_MALLINFO` keeps it off that path.

NO READER IS STUBBED for (1): the state goes through the real writer (aliased + compressed) and the
real reader, as in `test_combined_read_skip_shortlist.py`. These pin: off != on in the work done
(decodes counted at zlib), the served board is identical with the memo on and off, a new file
version is decoded again, the memo does not change between two full board builds (nothing mutates
the rows it shares), and absent switches mean the old behaviour.
"""

from __future__ import annotations

import json
import os
import time
import zlib
from pathlib import Path
from unittest.mock import patch

import pytest

from pipeline import intelligence_state as S
from syndicate.features.shared import memory_observability as MO

DATE = "2026-06-15"
STAMP = "2026-06-15T01:54:49Z"
STAMP2 = "2026-06-15T02:10:00Z"
SCRUB = {"served_at", "server_time", "read_at", "age_seconds", "newest_age_seconds", "age_s", "now"}


def _row(index: int, sport: str = "mlb") -> dict:
    return {"sport": sport, "candidate_type": "game", "market": "h2h", "selection": f"Team {index}",
            "game_id": f"g{index}", "detail": {"note": f"{index}-" + "x" * 8000, "legs": [{"i": index}]}}


def _state(rows: list[dict], stamp: str = STAMP) -> dict:
    return {
        "ok": True,
        "selected_date": DATE,
        "requested_sport": "all",
        "state_last_updated": stamp,
        "candidate_count": len(rows),
        "recommendations": list(rows),
        "top_opportunities": list(rows),
        "by_sport": {"mlb": [r for r in rows if r["sport"] == "mlb"],
                     "nba": [r for r in rows if r["sport"] == "nba"]},
        "analysis": None,
        "portfolio": {},
        "parlays": [],
        "layer2_shortlist": {"rows": [{"game_id": f"g{i}", "note": "y" * 120} for i in range(2000)]},
    }


def _rows() -> list[dict]:
    return [_row(i) for i in range(30)] + [_row(100 + i, "nba") for i in range(20)]


@pytest.fixture
def worker_disk(tmp_path: Path, monkeypatch):
    monkeypatch.delenv(S._COMBINED_READ_MEMO_ENV, raising=False)
    monkeypatch.delenv(S._COMBINED_READ_SKIP_ENV, raising=False)
    S._COMBINED_INTELLIGENCE_RESPONSE_CACHE.clear()
    S._INTELLIGENCE_STATE_SERVICE._snapshots.clear()
    S._COMBINED_READ_MEMO.clear()
    with patch.object(S, "reports_root", return_value=tmp_path), patch.object(
        S, "central_today_iso", return_value="2026-06-14"
    ), patch.object(S, "STATE_PATH", tmp_path / "query_state_cache.json"), patch.object(
        S, "BOARD_SNAPSHOT_PATH", tmp_path / "board_snapshot.json"
    ), patch.object(
        S, "INTELLIGENCE_STATE_PATH", tmp_path / "intelligence_state.json"
    ), patch.object(
        S, "INTELLIGENCE_HISTORY_PATH", tmp_path / "intelligence" / "intelligence_state_history.jsonl"
    ), patch.object(S, "board_l2a_fallback_enabled", return_value=False), patch.object(
        S, "_refresh_layer2_live_state", return_value=0
    ):
        assert S.write_latest_intelligence_state(_state(_rows())) is not None
        yield tmp_path
    S._COMBINED_INTELLIGENCE_RESPONSE_CACHE.clear()
    S._COMBINED_READ_MEMO.clear()


def _combined() -> dict:
    S._COMBINED_INTELLIGENCE_RESPONSE_CACHE.clear()
    return S.read_combined_intelligence_response(dates=[DATE], sport="all")


def _comparable(out: dict) -> str:
    def scrub(value):
        if isinstance(value, dict):
            return {k: scrub(v) for k, v in value.items() if k not in SCRUB}
        if isinstance(value, list):
            return [scrub(v) for v in value]
        return value
    return json.dumps(scrub(out), sort_keys=True, default=str)


def _count_decodes(fn) -> int:
    real = zlib.decompress
    calls: list[int] = []

    def spy(data, *a, **k):
        calls.append(1)
        return real(data, *a, **k)

    with patch.object(S.zlib, "decompress", spy):
        fn()
    return len(calls)


def test_the_precondition_the_day_state_is_compressed(worker_disk):
    raw = json.loads(S._intelligence_state_daily_paths(DATE)["state"].read_text(encoding="utf-8-sig"))
    assert any(isinstance(v, dict) and S._COMPRESSED_VALUE_KEY in v for v in raw.values())


def test_off_decodes_on_every_rebuild_on_decodes_once(worker_disk, monkeypatch):
    off = _count_decodes(lambda: [_combined() for _ in range(3)])
    monkeypatch.setenv(S._COMBINED_READ_MEMO_ENV, "1")
    on = _count_decodes(lambda: [_combined() for _ in range(3)])
    assert off > 0
    # The first rebuild with the memo decodes like the old read; the next two decode nothing.
    assert on == off // 3, (off, on)


def test_the_served_board_is_identical_with_the_memo_on_and_off(worker_disk, monkeypatch):
    off = _combined()
    monkeypatch.setenv(S._COMBINED_READ_MEMO_ENV, "on")
    first = _combined()
    second = _combined()          # served from the memo
    assert off["by_date"][DATE]["candidate_count"] == 50
    assert _comparable(first) == _comparable(off)
    assert _comparable(second) == _comparable(off)


def test_a_new_file_version_is_decoded_again(worker_disk, monkeypatch, capsys):
    monkeypatch.setenv(S._COMBINED_READ_MEMO_ENV, "1")
    _combined()
    rows = _rows()[:10]
    time.sleep(0.01)
    assert S.write_latest_intelligence_state(_state(rows, stamp=STAMP2)) is not None
    out = _combined()
    assert out["by_date"][DATE]["candidate_count"] == 10
    log = capsys.readouterr().out
    assert log.count("COMBINED_READ_MEMO_MISS") == 2


def test_the_memo_keeps_only_what_the_combined_read_uses(worker_disk, monkeypatch):
    monkeypatch.setenv(S._COMBINED_READ_MEMO_ENV, "1")
    _combined()
    (_, slim), = S._COMBINED_READ_MEMO.values()
    assert set(slim) == {"by_sport", "candidate_count", "state_last_updated"}


def test_two_board_builds_do_not_change_what_the_memo_holds(worker_disk, monkeypatch):
    """The rows are shared with the memo, so anything that mutated them in place would carry into
    the next rebuild. The combine loop copies each row first; this pins that it stays so."""
    monkeypatch.setenv(S._COMBINED_READ_MEMO_ENV, "1")
    _combined()
    (_, slim), = S._COMBINED_READ_MEMO.values()
    before = json.dumps(slim, sort_keys=True, default=str)
    _combined()
    S._read_single_date_response_for_combining(DATE)["by_sport"]["mlb"].append({"junk": 1})
    assert json.dumps(slim, sort_keys=True, default=str) == before


def test_a_zero_candidate_day_is_a_miss_with_the_memo_too(worker_disk, monkeypatch):
    # The writer refuses empty-over-good, so put the zero-candidate day on disk directly.
    path = S._intelligence_state_daily_paths(DATE)["state"]
    path.write_text(json.dumps({**_state([], stamp=STAMP2), "layer2_shortlist": None}), encoding="utf-8")
    off = S._read_single_date_response_for_combining(DATE)
    monkeypatch.setenv(S._COMBINED_READ_MEMO_ENV, "1")
    assert off is None
    assert S._read_single_date_response_for_combining(DATE) is None
    assert S._read_single_date_response_for_combining(DATE) is None


@pytest.mark.parametrize("raw, expected", [
    ("", False), ("0", False), ("off", False), ("typo", False),
    ("1", True), ("true", True), ("YES", True), ("on", True),
])
def test_the_memo_switch(monkeypatch, raw, expected):
    monkeypatch.setenv(S._COMBINED_READ_MEMO_ENV, raw)
    assert S._combined_read_memo_enabled() is expected


def test_the_memo_switch_absent_is_off(monkeypatch):
    monkeypatch.delenv(S._COMBINED_READ_MEMO_ENV, raising=False)
    assert S._combined_read_memo_enabled() is False


# --- (2) glibc_mallinfo2 off the request path -------------------------------------------------

def _capture_with(monkeypatch, value: str | None) -> tuple[dict | None, int]:
    if value is None:
        monkeypatch.delenv("SYNDICATE_GROWTH_EPISODE_SKIP_MALLINFO", raising=False)
    else:
        monkeypatch.setenv("SYNDICATE_GROWTH_EPISODE_SKIP_MALLINFO", value)
    calls: list[int] = []

    def fake_mallinfo2():
        calls.append(1)
        return {"available": True, "glibc_total_mb": 321.0}

    with patch.object(MO, "_process_anon_mb", return_value=900.0), patch.object(
        MO, "glibc_mallinfo2", fake_mallinfo2
    ), patch.object(MO, "log_pymalloc_arena_stats", return_value={"arena_mb": 100.0}):
        capture = MO._growth_capture()
    return capture, len(calls)


def test_mallinfo_absent_switch_calls_it_as_before(monkeypatch):
    capture, calls = _capture_with(monkeypatch, None)
    assert calls == 1 and capture["glibc"] == 321.0


def test_mallinfo_switch_on_never_calls_it(monkeypatch):
    capture, calls = _capture_with(monkeypatch, "1")
    assert calls == 0
    assert capture["glibc"] is None
    assert capture["anon"] == 900.0 and capture["pymalloc"] == 100.0


def test_a_skipped_glibc_term_reads_incomplete_not_attributed():
    before = {"t": 0.0, "anon": 900.0, "glibc": None, "pymalloc": 100.0}
    after = {"t": 60.0, "anon": 950.0, "glibc": None, "pymalloc": 120.0}
    assert MO.build_growth_episode(before, after, {}, None)["reads_as"] == "incomplete"


@pytest.mark.parametrize("raw, expected", [("", False), ("0", False), ("x", False), ("on", True), ("TRUE", True)])
def test_the_mallinfo_switch(monkeypatch, raw, expected):
    monkeypatch.setenv("SYNDICATE_GROWTH_EPISODE_SKIP_MALLINFO", raw)
    assert MO.growth_capture_skips_mallinfo() is expected
