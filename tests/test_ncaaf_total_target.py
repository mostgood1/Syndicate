"""`SYNDICATE_NCAAF_TOTAL_TARGET` (default off): the sim's average total lands on a target built from our own
earlier games, with no betting line in it. Off must be byte-identical to today."""
from __future__ import annotations

import pytest

import scripts.generate_smartsim2_ncaaf_projections as gen
from syndicate.features.ncaaf import total_target as tt

SP = {"auburn": (30.0, 22.0), "utah": (28.0, 24.0), "alabama": (35.0, 15.0), "ohio st": (36.0, 14.0)}


def _proj(seeds=40, **kw):
    return gen.build_projection(
        season=2026, week=5, home_team="Auburn", away_team="Utah", game_id="g", ppa_index={},
        rating_source="t", seeds=seeds, sp_index=SP, sp_means=gen.sp_league_means(SP), **kw)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in (tt.MODE_ENV, tt.FLAT_ENV, tt.ALPHA_ENV):
        monkeypatch.delenv(k, raising=False)


def _g(season, start, home, away, hp, ap, hc="fbs", ac="fbs"):
    return dict(season=season, startDate=start, homeTeam=home, awayTeam=away, homePoints=hp, awayPoints=ap,
                completed=True, homeClassification=hc, awayClassification=ac)


GAMES = [
    _g(2025, "2025-10-01T00:00Z", "Auburn", "Utah", 40, 30),       # prior season, half weight
    _g(2026, "2026-09-05T00:00Z", "Auburn", "Alabama", 20, 30),
    _g(2026, "2026-09-12T00:00Z", "Utah", "Ohio State", 10, 40),
    _g(2026, "2026-09-12T00:00Z", "Utah", "Tiny FCS", 70, 0, ac="fcs"),   # not FBS vs FBS: ignored
    _g(2026, "2026-10-03T00:00Z", "Auburn", "Utah", 99, 99),       # on/after asof: must not leak
]


def test_default_is_off_and_garbage_is_off(monkeypatch):
    assert tt.target_mode() == "off"
    monkeypatch.setenv(tt.MODE_ENV, "maybe")
    assert tt.target_mode() == "off"
    monkeypatch.setenv(tt.MODE_ENV, "OWN")
    assert tt.target_mode() == "own"


def test_table_is_leak_free_fbs_only_and_weights_last_season():
    t = tt.build_team_table(GAMES, season=2026, asof_iso="2026-10-03T00:00Z", norm=gen.norm)
    a = t["teams"][gen.norm("Auburn")]
    # Auburn: this season 1 game (20 scored, 30 allowed, weight 1) + last season 1 game (40, 30, weight .5)
    assert a[2] == pytest.approx(1.5)
    utah = t["teams"][gen.norm("Utah")]
    assert utah[2] == pytest.approx(1.5)   # Ohio State game + last season at half weight; FCS and the 99-99 game are out
    assert "tinyfcs" not in t["teams"]
    assert all(v[0] < 60 for v in t["teams"].values()), "the 99-99 or the 70-0 game leaked in"


def test_own_target_formula_and_missing_team():
    table = {"league_total": 50.0, "teams": {"a": [30.0, 20.0, 5.0], "b": [24.0, 26.0, 5.0]}}
    norm = lambda s: s  # noqa: E731
    assert tt.own_target(table, "a", "b", norm) == pytest.approx((30 + 26) / 2 + (24 + 20) / 2)
    assert tt.own_target(table, "a", "zzz", norm) is None
    assert tt.own_target(None, "a", "b", norm) is None


def test_off_is_byte_identical(monkeypatch):
    base = _proj()
    monkeypatch.setenv(tt.MODE_ENV, "off")
    off = _proj(total_target_table={"league_total": 50.0, "teams": {"auburn": [1.0, 1.0, 9.0]}})
    assert (off.home_score_mean, off.away_score_mean, off.margin_mean, off.total_mean, off.home_win_rate) == (
        base.home_score_mean, base.away_score_mean, base.margin_mean, base.total_mean, base.home_win_rate)


def test_REACHABILITY_own_moves_the_total_toward_the_target_and_leaves_margin_alone(monkeypatch):
    base = _proj(seeds=120)
    target = base.total_mean + 5.0
    table = {"league_total": 50.0, "teams": {gen.norm("Auburn"): [target / 2, target / 2, 9.0],
                                             gen.norm("Utah"): [target / 2, target / 2, 9.0]}}
    monkeypatch.setenv(tt.MODE_ENV, "own")
    on = _proj(seeds=120, total_target_table=table)
    assert on.total_mean != base.total_mean, "own mode did not reach the projection"
    assert abs(on.total_mean - target) < 2.5, (on.total_mean, target)
    assert abs(on.margin_mean - base.margin_mean) < 1.5
    assert abs(on.home_win_rate - base.home_win_rate) < 0.10


def test_own_without_a_table_leaves_the_scores_untouched(monkeypatch):
    base = _proj()
    monkeypatch.setenv(tt.MODE_ENV, "own")
    on = _proj(total_target_table=None)
    assert (on.home_score_mean, on.away_score_mean) == (base.home_score_mean, base.away_score_mean)


def test_flat_zero_is_a_no_op_and_flat_shift_moves_the_level(monkeypatch):
    base = _proj(seeds=120)
    monkeypatch.setenv(tt.MODE_ENV, "flat")
    assert _proj(seeds=120).total_mean == base.total_mean
    assert tt.flat_rating_shift(99) == tt.flat_rating_shift(8)   # capped
    monkeypatch.setenv(tt.FLAT_ENV, "6")
    on = _proj(seeds=120)
    # Measured at 600 seeds on 6 games: +3/+6/+9 points asked gave +3.0/+6.3/+8.3 (slope 28). At 120 seeds one game's
    # response carries about +-1.2 of seed noise, so the band is wide; the precise delivery is the measurement's job.
    assert 3.0 < on.total_mean - base.total_mean < 9.5
    assert abs(on.margin_mean - base.margin_mean) < 0.01  # margin held


def test_close_anchor_takes_precedence(monkeypatch):
    monkeypatch.setenv(tt.MODE_ENV, "flat")
    monkeypatch.setenv(tt.FLAT_ENV, "5")
    monkeypatch.setenv("SYNDICATE_NCAAF_TOTAL_CLOSE_ANCHOR", "1")
    base_anchor_only = _proj(seeds=60, market_total=None)
    monkeypatch.delenv(tt.MODE_ENV)
    assert _proj(seeds=60, market_total=None).total_mean == base_anchor_only.total_mean


def test_hold_margin_pins_the_mean_margin_to_the_unshifted_sim(monkeypatch):
    base = _proj()
    monkeypatch.setenv(tt.MODE_ENV, "flat")
    monkeypatch.setenv(tt.FLAT_ENV, "6")
    held = _proj()
    assert abs(held.margin_mean - base.margin_mean) < 0.01           # held exactly (rounding only)
    assert held.total_mean > base.total_mean + 1.0                    # and the total still moved
    monkeypatch.setenv(tt.HOLD_ENV, "off")
    raw = _proj()
    assert raw.total_mean == pytest.approx(held.total_mean, abs=0.01)  # same total either way
    assert abs(raw.margin_mean - base.margin_mean) > 0.01              # REACHABLE: off != on
