import copy

from syndicate.features.nhl import live_resim as lr


def _row(goals, period=2, clock="08:30", home="CHI", away="OTT", hs=1, as_=1):
    return {"id": 2026020577, "gameState": "LIVE",
            "homeTeam": {"abbrev": home, "score": hs, "name": {"default": "Blackhawks"}},
            "awayTeam": {"abbrev": away, "score": as_, "name": {"default": "Senators"}},
            "periodDescriptor": {"number": period, "periodType": "REG"},
            "clock": {"timeRemaining": clock, "inIntermission": False, "running": True}, "goals": goals}


def _g(period, t, team):
    return {"period": period, "timeInPeriod": t, "teamAbbrev": team, "periodDescriptor": {"number": period}}


def _state(row):
    st = lr.live_state_from_score_row(row)
    assert not isinstance(st, lr.NhlResimRefusal), st
    return st


def test_off_by_default(monkeypatch):
    monkeypatch.delenv(lr.LIVE_PERIOD_STATE_ENV, raising=False)
    row = _row([_g(1, "05:18", "OTT")])
    assert lr.live_period_state(row, _state(row)) is None


def test_values(monkeypatch):
    monkeypatch.setenv(lr.LIVE_PERIOD_STATE_ENV, "1")
    # P2, 8:30 left => 11:30 elapsed in P2. Goals: P1 05:18 away, P2 02:00 home, P2 10:30 away.
    row = _row([_g(1, "05:18", "OTT"), _g(2, "02:00", "CHI"), _g(2, "10:30", "OTT")], hs=1, as_=2)
    out = lr.live_period_state(row, _state(row))
    assert out["period"] == 2 and out["secondsLeft"] == 510
    assert (out["goalsThisPeriod"], out["goalsThisPeriodHome"], out["goalsThisPeriodAway"]) == (2, 1, 1)
    assert out["secondsSinceLastGoal"] == 60            # 11:30 - 10:30


def test_no_goal_counts_from_puck_drop_and_other_periods(monkeypatch):
    monkeypatch.setenv(lr.LIVE_PERIOD_STATE_ENV, "1")
    row = _row([], period=3, clock="05:00", hs=0, as_=0)
    out = lr.live_period_state(row, _state(row))
    assert out["goalsThisPeriod"] == 0 and out["secondsSinceLastGoal"] == 2 * 1200 + 900


def test_unreadable_goal_or_ot_says_nothing(monkeypatch):
    monkeypatch.setenv(lr.LIVE_PERIOD_STATE_ENV, "1")
    row = _row([{"period": 1, "teamAbbrev": "OTT"}])
    assert lr.live_period_state(row, _state(row)) is None
    row = _row([], period=4)
    st = lr.live_state_from_score_row(row)
    if not isinstance(st, lr.NhlResimRefusal):
        assert lr.live_period_state(row, st) is None


def test_build_game_lens_off_equals_baseline_and_on_adds_one_key():
    row = _row([_g(1, "05:18", "OTT")])
    st = _state(row)
    res = {"home_win_prob": 0.23, "sims_run": 200, "home_margin_mean": -0.8, "total_mean": 5.6}
    base = lr.build_game_lens(st, copy.deepcopy(res), live_state_as_of="t")
    none = lr.build_game_lens(st, copy.deepcopy(res), live_state_as_of="t", period_state=None)
    on = lr.build_game_lens(st, copy.deepcopy(res), live_state_as_of="t", period_state={"period": 2})
    assert base == none
    assert set(on[0]) - set(base[0]) == {"livePeriodState"}
    assert {k: v for k, v in on[0].items() if k != "livePeriodState"} == base[0]


def test_off_by_default_snapshot_carries_no_key(monkeypatch):
    monkeypatch.delenv(lr.LIVE_PERIOD_STATE_ENV, raising=False)
    row = _row([_g(1, "05:18", "OTT")])
    lens = lr.build_game_lens(_state(row), {"home_win_prob": 0.5, "sims_run": 10, "total_mean": 6.0, "home_margin_mean": 0.0}, live_state_as_of="t",
                              period_state=lr.live_period_state(row, _state(row)))
    assert "livePeriodState" not in lens[0]
