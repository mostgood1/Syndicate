"""HOST_PRESSURE: the supervisor's host memory-stall line (fleet-ops lead (d), 2026-12-03)."""
from __future__ import annotations

import json
from pathlib import Path

from scripts import local_production as lp

SAMPLE = (
    "some avg10=13.31 avg60=8.92 avg300=2.84 total=3470189057\n"
    "full avg10=13.31 avg60=8.89 avg300=2.83 total=3277764877\n"
)


def _reading(path: Path, text: str) -> dict:
    path.write_text(text, encoding="ascii")
    return lp.read_host_pressure(path)


def test_read_parses_both_lines(tmp_path):
    r = _reading(tmp_path / "memory", SAMPLE)
    assert r == {"some_avg10": 13.31, "some_total_us": 3470189057,
                 "full_avg10": 13.31, "full_total_us": 3277764877}


def test_read_unreadable_or_garbage_is_none(tmp_path):
    assert lp.read_host_pressure(tmp_path / "missing") is None
    assert _reading(tmp_path / "memory", "nonsense\n") is None


def test_line_prints_on_a_stall_with_its_size():
    prev = {"full_total_us": 1_000_000, "some_total_us": 2_000_000}
    cur = {"full_total_us": 521_800_000, "some_total_us": 600_000_000, "full_avg10": 80.0, "some_avg10": 90.0}
    line = lp.host_pressure_line(prev, cur, 540.0, "MemAvailable=300MB")
    assert line and line.startswith("HOST_PRESSURE ")
    body = json.loads(line.split(" ", 1)[1])
    assert body["full_stall_ms"] == 520800.0
    assert body["some_stall_ms"] == 598000.0
    assert body["window_s"] == 540.0
    assert body["mem"] == "MemAvailable=300MB"


def test_line_silent_when_calm():
    prev = {"full_total_us": 1_000_000, "some_total_us": 1_000_000}
    cur = {"full_total_us": 1_500_000, "some_total_us": 1_900_000}
    assert lp.host_pressure_line(prev, cur, 60.0, "x") is None


def test_unknown_delta_is_neither_calm_nor_stall():
    cur = {"full_total_us": 9_000_000_000}
    assert lp.host_pressure_line(None, cur, 60.0, "x") is None
    assert lp.host_pressure_line(cur, None, 60.0, "x") is None
    # counter went backwards (host reboot between readings)
    assert lp.host_pressure_line({"full_total_us": 9_000_000_000}, {"full_total_us": 5}, 60.0, "x") is None
    assert lp.host_pressure_line({"some_total_us": 1}, {"some_total_us": 9}, 60.0, "x") is None
