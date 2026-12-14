import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "strict_live_cells", Path(__file__).resolve().parents[1] / "scripts" / "evaluation_feeds" / "strict_live_cells.py")
s = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s)


def test_strict_filter():
    assert s.strict_ok({"live_state_as_of": "2026-12-01T01:00:00Z", "quote_updated_at": "2026-12-01T01:00:05Z"})
    assert not s.strict_ok({"live_state_as_of": "2026-12-01T01:00:09Z", "quote_updated_at": "2026-12-01T01:00:05Z"})
    assert not s.strict_ok({"live_state_as_of": None, "quote_updated_at": "2026-12-01T01:00:05Z"})


def test_outcomes_away_frame_spreads():
    assert s.outcome("spreads", 80, 70, 5.5) == 1.0      # home fav by 5.5, wins by 10
    assert s.outcome("spreads", 70, 72, -3.5) == 1.0     # away fav by 3.5, home loses by 2
    assert s.outcome("spreads", 66, 72, -3.5) == 0.0
    assert s.outcome("totals", 80, 70, 149.5) == 1.0 and s.outcome("totals", 80, 70, 150) is None
    assert s.outcome("h2h", 3, 2, None) == 1.0 and s.outcome("h2h", 2, 2, None) is None


def test_grade_pass_bar():
    rows = []
    for g in range(80):
        for i in range(3):
            rows.append({"ev": g, "d": f"2026-11-{(g % 8) + 10}", "p": 0.8, "f": 0.6, "y": 1.0})
    out = s.grade(rows)
    assert out["pass"] is True and out["brier_diff"] < 0 and out["games"] == 80
    assert s.grade(rows[:30])["pass"] is None  # 10 games < report floor


def test_strict_ok_parses_mixed_time_formats():
    # college quotes use a space separator; a string compare called every same-day row stale
    assert s.strict_ok({"live_state_as_of": "2026-12-08T00:02:56+00:00", "quote_updated_at": "2026-12-08 00:03:16+00:00"})
    assert not s.strict_ok({"live_state_as_of": "2026-12-08T00:03:56+00:00", "quote_updated_at": "2026-12-08 00:03:16+00:00"})
    assert s.strict_ok({"live_state_as_of": "2026-12-05T17:09:30.414158+00:00", "quote_updated_at": "2026-12-05T17:12:02Z"})
    assert not s.strict_ok({"live_state_as_of": None, "quote_updated_at": "2026-12-05T17:12:02Z"})
