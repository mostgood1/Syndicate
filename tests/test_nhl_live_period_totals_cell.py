import math

from syndicate.features.nhl import live_period_totals_cell as r


def test_off_by_default_and_on_values(monkeypatch):
    monkeypatch.delenv(r.ENV, raising=False)
    assert r.enabled() is False
    for v in ("1", "on", "true", "yes"):
        assert r.enabled({r.ENV: v}) is True


def test_p_over_matches_poisson():
    # 1 goal so far, line 1.5: over needs >= 1 more; lam = 2.0 * 300/1200 = 0.5
    assert math.isclose(r.p_over(1.5, 1, 2.0, 300), 1 - math.exp(-0.5), rel_tol=1e-9)
    assert r.p_over(1.5, 2, 2.0, 300) == 1.0          # already over
    assert r.p_over(0.5, 0, 2.0, 0) == 0.0            # no time left, no goals
    assert math.isclose(r.p_over(1.5, 0, 1.0, 0, whole_period=True), 1 - math.exp(-1) * 2, rel_tol=1e-9)


def test_cell_edges():
    ok = dict(state_period=2, quote_period=2, seconds_left=600, seconds_since_last_goal=180, state_age_seconds=30)
    assert r.in_cell(**ok)
    assert not r.in_cell(**{**ok, "seconds_left": 601})
    assert not r.in_cell(**{**ok, "seconds_since_last_goal": 179})
    assert not r.in_cell(**{**ok, "seconds_since_last_goal": None})
    assert not r.in_cell(**{**ok, "state_age_seconds": 91})
    assert not r.in_cell(**{**ok, "quote_period": 3})


def test_row_note_gated_by_env(monkeypatch):
    row = dict(state_period=3, quote_period=3, seconds_left=300, seconds_since_last_goal=400, state_age_seconds=10,
               line=1.5, goals_so_far=1, lam_period=2.0)
    monkeypatch.delenv(r.ENV, raising=False)
    assert r.row_note(row) is None
    monkeypatch.setenv(r.ENV, "1")
    note = r.row_note(row)
    assert note["display_only"] and 0 < note["p_over"] < 1
