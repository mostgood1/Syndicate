"""The board's skill label reads the shared cell grade (lane board-memory-owner, 2026-12-11)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from syndicate.features.shared import cell_grades, projection_skill

ENV = cell_grades.READERS_ENV


def _doc(rows):
    return {"generated_at": "2026-12-10T12:45:00Z",
            "expires_at": (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(), "rows": rows}


def _grade(cell, status):
    return {"cell_key": cell, "rule": "scorecard", "status": status, "status_basis": "brier",
            "metrics": {"brier_skill": {"value": -0.009, "ci95": [-0.014, -0.004]}},
            "sample": {"games": 140}, "source": {"as_of": "2026-12-10"}}


def _grid():
    return [
        {"market": "SOG", "segment": "full", "projection": {"projected": 2.4, "model_prob_over": 0.55}},
        {"market": "player_points", "segment": "full", "projection": {"projected": 0.8, "model_prob_over": 0.5}},
        {"market": "GOALS", "segment": "full", "projection": {"projected": 0.3}},
    ]


def _run(monkeypatch, mode, rows):
    if mode is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, f"board={mode}")
    monkeypatch.setattr(cell_grades, "load_latest", lambda *a, **k: _doc(rows))
    grid = _grid()
    cov = projection_skill.attach_projection_skill(grid, sport="nhl")
    return grid, cov


ROWS = [_grade("nhl|sog|full|pregame", "PROVEN_LOSES"), _grade("nhl|player_points|full|pregame", "PARITY")]


def test_off_by_default_changes_nothing(monkeypatch):
    grid, cov = _run(monkeypatch, None, ROWS)
    assert all(r["projection"]["model_skill"]["status"] == "unmeasured" for r in grid)
    assert all("grade" not in r["projection"]["model_skill"] for r in grid)
    assert "cell_grade_mode" not in cov


def test_shadow_adds_the_grade_but_keeps_status(monkeypatch):
    grid, cov = _run(monkeypatch, "shadow", ROWS)
    sog = grid[0]["projection"]["model_skill"]
    assert sog["status"] == "unmeasured" and "verdict_class" not in sog
    assert sog["grade"]["status"] == "PROVEN_LOSES" and sog["grade"]["cell"] == "nhl|sog|full|pregame"
    assert "Proven to lose" in sog["grade"]["line"]
    assert grid[1]["projection"]["model_skill"]["grade"]["status"] == "PARITY"
    assert "grade" not in grid[2]["projection"]["model_skill"]
    assert cov["cell_grade_rows"] == 2 and cov["cell_grade_relabelled_rows"] == 0


def test_on_relabels_unmeasured_rows_from_the_grade(monkeypatch):
    grid, cov = _run(monkeypatch, "on", ROWS)
    sog = grid[0]["projection"]["model_skill"]
    assert sog["status"] == "measured" and sog["verdict_class"] == "loses_to_market"
    assert sog["verdict"].startswith("Proven to lose")
    assert grid[1]["projection"]["model_skill"]["verdict_class"] == "parity"
    assert grid[2]["projection"]["model_skill"]["status"] == "unmeasured"
    assert cov["cell_grade_relabelled_rows"] == 2


def test_on_never_overwrites_an_existing_measurement(monkeypatch):
    monkeypatch.setenv(ENV, "board=on")
    monkeypatch.setattr(cell_grades, "load_latest", lambda *a, **k: _doc(ROWS))
    grid = [{"market": "SOG", "projection": {"model_skill": {"status": "measured", "verdict": "own",
                                                             "verdict_class": "parity"}}}]
    projection_skill.attach_projection_skill(grid, sport="nhl")
    note = grid[0]["projection"]["model_skill"]
    assert note["verdict"] == "own" and note["verdict_class"] == "parity"
    assert note["grade"]["status"] == "PROVEN_LOSES"


def test_expired_or_absent_doc_is_reported_not_fatal(monkeypatch):
    monkeypatch.setenv(ENV, "board=on")
    monkeypatch.setattr(cell_grades, "load_latest", lambda *a, **k: None)
    grid = _grid()
    cov = projection_skill.attach_projection_skill(grid, sport="nhl")
    assert cov["cell_grade_doc"] == "absent_or_expired"
    assert all(r["projection"]["model_skill"]["status"] == "unmeasured" for r in grid)


def test_nfl_display_label_matches_the_scorecard_key(monkeypatch):
    monkeypatch.setenv(ENV, "board=shadow")
    monkeypatch.setattr(cell_grades, "load_latest",
                        lambda *a, **k: _doc([_grade("nfl|passing yards|full|pregame", "PROVEN_LOSES")]))
    grid = [{"market": "Passing Yards", "segment": "full", "projection": {"projected": 240.0}}]
    projection_skill.attach_projection_skill(grid, sport="nfl")
    assert grid[0]["projection"]["model_skill"]["grade"]["status"] == "PROVEN_LOSES"
