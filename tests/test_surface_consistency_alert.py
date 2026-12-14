"""scripts/surface_consistency_alert.py: the email that replaced the daily Claude task (2026-12-14)."""

from __future__ import annotations

import json

from scripts import surface_consistency_alert as alert


def _root(tmp_path, today, previous=None, latest=None):
    rows = [r for r in (previous, today) if r]
    (tmp_path / "history.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    (tmp_path / "latest.json").write_text(json.dumps(latest or {"date": today["date"]}), encoding="utf-8")
    (tmp_path / "latest.txt").write_text("line a\nline b\n", encoding="utf-8")
    return tmp_path


def test_rc0_sends_nothing(tmp_path):
    assert alert.compose("0", _root(tmp_path, {"date": "2026-12-14", "rc": 0, "checks": {}})) is None


def test_rc1_names_each_over_check_with_examples_and_previous(tmp_path):
    today = {"date": "2026-12-14", "rc": 1, "checks": {"a": {"n": 10, "bad": 2, "verdict": "OVER"},
                                                        "b": {"n": 5, "bad": 0, "verdict": "OK"}}}
    prev = {"date": "2026-12-13", "rc": 0, "checks": {"a": {"verdict": "OK"}}}
    latest = {"date": "2026-12-14", "checks": {"a": {"examples": ["x" * 500, {"k": 1}, "e3", "e4"]}}}
    subject, body = alert.compose("1", _root(tmp_path, today, prev, latest))
    assert "1 of 2 checks OVER" in subject
    assert "a: bad 2 of 10" in body and "b:" not in body
    assert body.count("e.g.") == 3 and ("x" * 201) not in body
    assert "previous run (2026-12-13): OK" in body and "Owner: lane surface-consistency-oversight" in body


def test_rc2_twice_says_so(tmp_path):
    today = {"date": "2026-12-14", "rc": 2, "fetch_errors": {"board": "timeout"}}
    subject, body = alert.compose("2", _root(tmp_path, today, {"date": "2026-12-13", "rc": 2}))
    assert "INCOMPLETE" in subject and "board: timeout" in body and "two runs in a row" in body


def test_timeout_carries_the_tail(tmp_path):
    subject, body = alert.compose("TIMEOUT", _root(tmp_path, {"date": "2026-12-14", "rc": 2}))
    assert "NO READING" in subject and "line b" in body
