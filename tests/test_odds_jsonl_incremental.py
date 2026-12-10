"""SYNDICATE_ODDS_JSONL_INCREMENTAL (2026-12-10): a grown odds-events file is read from where the last read ended.

The rows must be exactly what a full read returns, after every kind of change a file can see: an append, an
append that ends mid-line, a line with no newline yet, a rewrite (compaction), a shrink, a blank or bad line,
and more rows than the per-file bound.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import syndicate.features.shared.odds_lifecycle as ol


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    ol._JSONL_ROWS_CACHE.clear()
    ol._JSONL_TAIL_STATE.clear()
    monkeypatch.setattr(ol, "_MAX_JSONL_ROWS_PER_FILE", 5)
    yield
    ol._JSONL_ROWS_CACHE.clear()
    ol._JSONL_TAIL_STATE.clear()


def _line(i: int) -> bytes:
    return (json.dumps({"seq": i, "market_id": f"m{i % 3}"}) + "\n").encode()


def _full(path: Path, monkeypatch) -> list:
    monkeypatch.delenv("SYNDICATE_ODDS_JSONL_INCREMENTAL", raising=False)
    ol._JSONL_ROWS_CACHE.clear()
    return ol._load_jsonl_rows(path)


def _inc(path: Path, monkeypatch) -> list:
    monkeypatch.setenv("SYNDICATE_ODDS_JSONL_INCREMENTAL", "on")
    ol._JSONL_ROWS_CACHE.clear()  # the mtime cache can hold within one clock tick; the tail state must carry it
    return ol._load_jsonl_rows(path)


def _append(path: Path, data: bytes) -> None:
    with path.open("ab") as fh:
        fh.write(data)


def test_appends_match_a_full_read(tmp_path, monkeypatch):
    f = tmp_path / "2026-12-09.jsonl"
    f.write_bytes(b"".join(_line(i) for i in range(3)))
    assert _inc(f, monkeypatch) == _full(f, monkeypatch)
    for step in range(6):
        _append(f, b"".join(_line(100 + step * 10 + j) for j in range(step + 1)))
        assert _inc(f, monkeypatch) == _full(f, monkeypatch)
    assert [r["seq"] for r in _inc(f, monkeypatch)] == [151, 152, 153, 154, 155]


def test_partial_line_blank_and_bad_lines(tmp_path, monkeypatch):
    f = tmp_path / "d.jsonl"
    f.write_bytes(_line(1) + b"\n" + b"not json\n" + _line(2))
    assert _inc(f, monkeypatch) == _full(f, monkeypatch)
    half = _line(3)
    _append(f, half[:7])  # a writer mid-line
    assert _inc(f, monkeypatch) == _full(f, monkeypatch)
    _append(f, half[7:] + _line(4))
    assert _inc(f, monkeypatch) == _full(f, monkeypatch)
    _append(f, json.dumps({"seq": 5}).encode())  # a complete last line with no newline yet
    got = _inc(f, monkeypatch)
    assert got == _full(f, monkeypatch) and got[-1] == {"seq": 5}
    _append(f, b"\n" + _line(6))  # ... which the state did not keep, so it is not counted twice
    assert _inc(f, monkeypatch) == _full(f, monkeypatch)


def test_rewrite_and_shrink_read_the_whole_file(tmp_path, monkeypatch):
    f = tmp_path / "d.jsonl"
    f.write_bytes(b"".join(_line(i) for i in range(8)))
    _inc(f, monkeypatch)
    f.write_bytes(b"".join(_line(i) for i in range(50, 53)))  # compaction: smaller
    assert _inc(f, monkeypatch) == _full(f, monkeypatch)
    data = b"".join(_line(i) for i in range(60, 63))
    f.write_bytes(data)
    _inc(f, monkeypatch)
    with f.open("r+b") as fh:  # same inode, same length, bytes before the end changed, then grown
        fh.write(_line(70)[: len(_line(60))])
    _append(f, _line(71))
    assert _inc(f, monkeypatch) == _full(f, monkeypatch)


def test_off_by_default_keeps_no_tail_state(tmp_path, monkeypatch):
    f = tmp_path / "d.jsonl"
    f.write_bytes(_line(1))
    monkeypatch.delenv("SYNDICATE_ODDS_JSONL_INCREMENTAL", raising=False)
    ol._load_jsonl_rows(f)
    assert ol._JSONL_TAIL_STATE == {}
    assert ol._jsonl_incremental_enabled() is False


def test_incremental_reads_only_the_new_bytes(tmp_path, monkeypatch):
    f = tmp_path / "d.jsonl"
    f.write_bytes(b"".join(_line(i) for i in range(1000)))
    _inc(f, monkeypatch)
    calls = []
    real = ol._parse_jsonl_line
    monkeypatch.setattr(ol, "_parse_jsonl_line", lambda raw, b: (calls.append(raw), real(raw, b)))
    _append(f, _line(1000) + _line(1001))
    rows = _inc(f, monkeypatch)
    assert [r["seq"] for r in rows][-2:] == [1000, 1001]
    assert len([c for c in calls if c]) == 2  # two new lines parsed, not 1,002
