"""Append-only model snapshot: rungs listed game by game each get frozen once, at their first sighting before the drop."""
from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "snapappend", Path(__file__).resolve().parents[1] / "scripts" / "nhl_club_saves_model_snapshot_append.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)

NOW = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)


def row(slug, p, at="x"):
    return {"slug": slug, "game_date": "2026-12-27", "club": "bos", "gte_n": 21, "anchored_starter_mean": 24.0,
            "sim_starter_mean": 23.5, "model_p_yes": p, "model_p_yes_no_relief": p, "puck_drop": "d", "captured_at": at}


def test_later_listed_rungs_are_appended_and_earlier_rows_never_change(tmp_path):
    out = tmp_path / "m" / "2026-12-27.csv"
    r1 = A.run_once(tmp_path, "2026-12-27", out, NOW, snap=lambda *a: ([row("a-gte21", 0.30, "t1")], {}))
    assert r1["appended"] == 1
    # later pass: game A re-priced (must NOT overwrite), game B newly listed (must be added)
    r2 = A.run_once(tmp_path, "2026-12-27", out, NOW,
                    snap=lambda *a: ([row("a-gte21", 0.99, "t2"), row("b-gte21", 0.40, "t2")], {}))
    assert r2["appended"] == 1
    rows = A.read_rows(out)
    assert [(r["slug"], r["model_p_yes"], r["captured_at"]) for r in rows] == [("a-gte21", "0.3", "t1"), ("b-gte21", "0.4", "t2")]


def test_an_empty_pass_writes_nothing(tmp_path):
    out = tmp_path / "2026-12-27.csv"
    assert A.run_once(tmp_path, "2026-12-27", out, NOW, snap=lambda *a: ([], {"listed": 0}))["appended"] == 0
    assert not out.exists()


def test_a_second_identical_pass_is_a_noop(tmp_path):
    out = tmp_path / "2026-12-27.csv"
    snap = lambda *a: ([row("a-gte21", 0.3)], {})  # noqa: E731
    A.run_once(tmp_path, "2026-12-27", out, NOW, snap=snap)
    before = out.read_bytes()
    assert A.run_once(tmp_path, "2026-12-27", out, NOW, snap=snap)["appended"] == 0
    assert out.read_bytes() == before
