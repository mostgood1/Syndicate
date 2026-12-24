import importlib, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
m = importlib.import_module("live_edge_prereg_1224_rules")


def flag(family, progress, edge=4.0, rec="2026-12-25T01:00:00+00:00", asof="2026-12-25T00:59:30+00:00", qage=5.0, phase="late"):
    return {"sport": "ncaab", "segment": "full", "family": family, "phase": phase, "progress": progress, "edge_pp": edge, "date": "2026-12-25",
            "recorded_at": rec, "live_state_as_of": asof, "quote_age_seconds": qage, "event_id": "e", "espn_event_id": "e", "side": "home",
            "home_team": "A", "away_team": "B", "line": 140.5}


def test_r1_last_four_minutes_only():
    assert m.r1(flag("total", 0.92)) and not m.r1(flag("total", 0.85)) and not m.r1(flag("spread", 0.95))


def test_r2_first_four_minutes_gap_band():
    assert m.r2(flag("spread", 0.05, 4.0)) and not m.r2(flag("spread", 0.05, 7.0)) and not m.r2(flag("spread", 0.20, 4.0))


def test_freshness_and_start_gates():
    assert not m.r1(flag("total", 0.95, asof="2026-12-25T00:55:00+00:00"))   # state 300 s old
    assert not m.r1(flag("total", 0.95, qage=45.0))
    assert not m.r1(flag("total", 0.95, rec="2026-12-24T10:00:00+00:00"))    # before registration
    assert not m.r1(flag("total", 0.95, phase="ot"))


def test_read_refused_before_date():
    assert m.main(["--context", "x", "--today", "2027-01-11"]) == 2
