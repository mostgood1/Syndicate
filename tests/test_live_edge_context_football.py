"""scripts/live_edge_context_football.py: drive parsing, state at a flag (clock and wallclock), orientation."""
from __future__ import annotations

from scripts import live_edge_context_football as fb


def _play(period, clock, off, text, *, yards=0, home=0, away=0, down=1, yte=75, end_team=None,
          wall="2026-11-28T17:00:00Z", turnover=False):
    return {"period": {"number": period}, "clock": {"displayValue": clock}, "type": {"text": text},
            "statYardage": yards, "homeScore": home, "awayScore": away, "isTurnover": turnover,
            "wallclock": wall, "start": {"team": {"id": off}},
            "end": {"team": {"id": end_team or off}, "down": down, "yardsToEndzone": yte}}


def _summary():
    return {"drives": {"previous": [
        {"plays": [
            _play(1, "15:00", "H", "Rush", yards=10, down=1, yte=65, wall="2026-11-28T17:00:00Z"),
            _play(1, "14:30", "H", "Pass Reception", yards=50, down=1, yte=15, wall="2026-11-28T17:01:00Z"),
            _play(1, "14:00", "H", "Passing Touchdown", yards=15, home=7, down=1, yte=75,
                  end_team="A", wall="2026-11-28T17:02:00Z"),
        ]},
        {"plays": [
            _play(1, "13:00", "A", "Rush", yards=2, home=7, down=3, yte=73, wall="2026-11-28T17:04:00Z"),
            _play(1, "12:30", "A", "Pass Interception Return", yards=0, home=7, turnover=True,
                  end_team="H", down=1, yte=30, wall="2026-11-28T17:05:00Z"),
        ]},
    ]}}


def test_threat_and_clock():
    assert fb.threat_of(20) == 1.0 and fb.threat_of(21) == 0.5 and fb.threat_of(41) == 0.0 and fb.threat_of(None) == 0
    assert fb.elapsed_seconds(1, 900) == 0 and fb.elapsed_seconds(4, 0) == 3600 and fb.elapsed_seconds(5, 600) == 3900


def test_state_by_clock_and_by_wallclock_agree():
    g = fb.FootballGame(fb.parse_plays(_summary(), "H", "A"))
    by_clock = g.state(g.index_at_clock(fb.elapsed_seconds(1, 14 * 60 + 15)))
    assert by_clock["ball"] == "home" and by_clock["threat"] == 1.0  # 15 yards out
    by_wall = g.state(g.index_at_wall(fb._ts("2026-11-28T17:01:30Z")))
    assert by_wall == by_clock
    late = g.state(g.index_at_clock(fb.elapsed_seconds(1, 12 * 60)))
    assert late["home_pts"] == 7 and late["away"].get("turnovers") == 1
    assert late["ball"] == "home" and late["threat"] == 0.5
    assert g.state(g.index_at_clock(fb.elapsed_seconds(1, 12 * 60 + 45)))["late_down"] == 1


def test_orientation():
    g = fb.FootballGame(fb.parse_plays(_summary(), "H", "A"))
    s = g.state(g.index_at_clock(fb.elapsed_seconds(1, 12 * 60)))
    home = fb.flag_features({"family": "spread", "side": "home", "line": -3.5}, s, {})
    away = fb.flag_features({"family": "spread", "side": "away", "line": -3.5}, s, {})
    assert home["has_ball"] == 1 and away["has_ball"] == -1
    assert home["threat"] == 0.5 and away["threat"] == -0.5
    assert home["turnover_diff"] == 1 and away["turnover_diff"] == -1
    assert home["margin_for_flag"] == 7 and away["margin_for_flag"] == -7
    over = fb.flag_features({"family": "total", "side": "over", "line": 50.0}, s, {"plays_per_game": 130, "ypp": 6})
    under = fb.flag_features({"family": "total", "side": "under", "line": 50.0}, s, {"plays_per_game": 130, "ypp": 6})
    assert over["threat"] == 0.5 and under["threat"] == -0.5
    assert "scoring_pace_vs_line" not in over  # under 5 minutes played: no pace yet
