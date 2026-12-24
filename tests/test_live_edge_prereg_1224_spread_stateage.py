import importlib, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
m = importlib.import_module("live_edge_prereg_1224_spread_stateage")


def flag(eid, rec, asof, team_line=1.5):
    return {"sport": "ncaab", "family": "spread", "segment": "full", "date": "2026-12-23", "edge_pp": 12.0,
            "quote_age_seconds": 5.0, "recorded_at": rec, "live_state_as_of": asof, "event_id": eid,
            "espn_event_id": eid, "side": "home", "home_team": "A", "away_team": "B", "line": team_line}


def test_split_at_120_seconds():
    fl = [flag("1", "2026-12-23T01:00:00+00:00", "2026-12-23T00:59:00+00:00"),      # 60 s fresh
          flag("2", "2026-12-23T01:00:00+00:00", "2026-12-23T00:58:00+00:00"),      # 120 s stale
          flag("3", "2026-12-23T01:00:00+00:00", None)]                              # unknown
    fresh, stale, unknown, _ = m.split(fl)
    assert [f["event_id"] for f in fresh] == ["1"] and [f["event_id"] for f in stale] == ["2"] and unknown == 1


def test_refuses_grade_before_date(capsys):
    assert m.main(["--context", "x", "--today", "2027-01-04"]) == 2
