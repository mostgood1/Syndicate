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


def test_final_for_matches_school_only_name_and_refuses_ambiguity():
    from scripts.evaluation_feeds.strict_live_cells import final_for as _ff, norm
    final_for = lambda *a: _ff(*a, loose=True)
    fin = {"2026-11-28": [(norm("Utah"), norm("Iowa"), 24.0, 17.0),
                          (norm("Miami"), norm("Ohio"), 10.0, 3.0),
                          (norm("Miami (OH)"), norm("Ohio"), 31.0, 28.0)]}
    assert final_for(fin, "2026-11-28", "Utah Utes", "Iowa Hawkeyes") == (24.0, 17.0)
    # "miami" is a prefix of "miamioh": the longer shared name wins; an unresolvable pair returns None, never a guess
    assert final_for(fin, "2026-11-28", "Miami (OH) RedHawks", "Ohio Bobcats") == (31.0, 28.0)
    assert final_for(fin, "2026-11-28", "Miami Hurricanes", "Ohio Bobcats") == (10.0, 3.0)
    fin["2026-11-28"].append((norm("Miami"), norm("Ohio"), 7.0, 6.0))  # two finals the names cannot tell apart
    assert final_for(fin, "2026-11-28", "Miami Hurricanes", "Ohio Bobcats") is None


def test_loose_matching_is_off_by_default():
    fin = {"2026-11-28": [(s.norm("Utah"), s.norm("Iowa"), 24.0, 17.0)]}
    assert s.final_for(fin, "2026-11-28", "Utah Utes", "Iowa Hawkeyes") is None
    assert s.final_for(fin, "2026-11-28", "Utah Utes", "Iowa Hawkeyes", loose=True) == (24.0, 17.0)


def test_unconfirmed_cells_cannot_pass_from_the_feed():
    passing = {"pass": True, "brier_diff": -0.02, "games": 90}
    held = s.hold_unconfirmed("ncaaf|totals|full|live", passing)
    assert held["pass"] is False and held["pass_computed"] is True and "held" in held
    assert s.hold_unconfirmed("G5_ncaaf_totals_any", passing)["pass"] is False
    assert s.hold_unconfirmed("ncaab|totals|full|live", passing) == passing        # other cells untouched
    assert s.hold_unconfirmed("ncaaf|totals|full|live", {"pass": False})["pass"] is False
