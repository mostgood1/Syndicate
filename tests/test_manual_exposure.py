"""SYNDICATE_PORTFOLIO_MANUAL_EXPOSURE: manual sportsbook bets join the live event-concentration held book."""
from types import SimpleNamespace

from syndicate.features.shared import event_concentration as ec
from syndicate.features.shared import manual_exposure as mx

EV = "evt-1"


def _bet(**kw):
    base = dict(id="m1", book="draftkings", event_id=EV, sport="nba", market="spreads", segment="full", side="home",
                line=-4.5, player_name=None, stake_dollars=40.0, american_price=-110, status="open")
    base.update(kw)
    return base


def _req(market="spreads", side="away", stake=10.0, line=4.5):
    return SimpleNamespace(event_id=EV, market=market, segment="full", side=side, line=line, player_name=None,
                           requested_stake_dollars=stake, requested_price=-110, position_key=f"auto|{market}|{side}",
                           legacy_position_key=None)


def test_off_by_absence(monkeypatch):
    monkeypatch.delenv(mx.MODE_ENV, raising=False)
    assert mx.mode() == "off"
    monkeypatch.setenv(mx.MODE_ENV, "maybe")
    assert mx.mode() == "off" and mx.mode_invalid() == "maybe"


def test_open_bet_becomes_a_held_leg_on_its_game_only():
    legs = mx.manual_held_legs(EV, [_bet(), _bet(id="m2", event_id="other")])
    assert len(legs) == 1 and legs[0]["position_key"] == "manual:m1" and legs[0]["venue"] == "manual_draftkings"
    assert legs[0]["requested_stake_dollars"] == 40.0


def test_settled_void_unplaceable_bets_are_not_held():
    for bad in (_bet(status="settled"), _bet(status="void"), _bet(status="cashed_out"), _bet(event_id=""),
                _bet(market=""), _bet(stake_dollars=0), _bet(stake_dollars="x")):
        assert mx.manual_held_legs(EV, [bad]) == []


def test_manual_leg_blocks_an_automated_leg_on_the_same_axis():
    """A manual DK spread on the game blocks an automated spread OR moneyline on it (one margin axis)."""
    legs = mx.manual_held_legs(EV, [_bet()])
    for market in ("spreads", "h2h"):
        v = ec.verdict_for(_req(market=market), legs, cap=50.0)
        assert v.action == "refuse" and v.reason == ec.REFUSAL_AXIS_HELD and v.blocking_key == "manual:m1"


def test_manual_dollars_count_toward_the_game_cap():
    """A different axis (total) is allowed, but only up to the room the manual stake leaves under the cap."""
    legs = mx.manual_held_legs(EV, [_bet(stake_dollars=45.0)])
    v = ec.verdict_for(_req(market="totals", side="over", line=220.5, stake=10.0), legs, cap=50.0)
    assert v.action in ("trim", "refuse") and v.held_dollars == 45.0
    assert v.action == "refuse" or v.stake <= 5.0


def test_no_manual_bets_changes_nothing():
    v = ec.verdict_for(_req(), mx.manual_held_legs(EV, []), cap=50.0)
    assert v.action == "pass"


def test_missing_source_reads_as_no_legs(monkeypatch):
    monkeypatch.setattr(mx, "SOURCE_MODULE", "syndicate.features.shared.no_such_module_xyz")
    mx._WARNED.discard("source")
    assert mx.manual_held_legs(EV) == []


# --------------------------------------------------------------------------
# Reachability through the live executor: off != on (reuses the concentration test harness).
# --------------------------------------------------------------------------
import pytest  # noqa: E402

from tests import test_event_concentration as tec  # noqa: E402
from tests.test_event_concentration import _isolated  # noqa: E402,F401  (autouse: isolated ledger + env)


@pytest.fixture
def _manual_okc(monkeypatch):
    """A $40 manual DraftKings bet on OKC@SAS's margin, from the decision engine's log."""
    event = tec._pos("probe")["event_id"]
    rows = [_bet(event_id=event, market="spreads", side="away", line=-3.5, stake_dollars=40.0)]
    monkeypatch.setattr(mx, "_source_bets", lambda: rows)
    return rows


@pytest.mark.usefixtures("_manual_okc")
def test_executor_off_ignores_the_manual_bet(monkeypatch):
    monkeypatch.delenv(mx.MODE_ENV, raising=False)
    results, sent = tec._passes(monkeypatch, [tec._PASS1], mode="on")
    assert results[0]["placed"] == 1 and len(sent) == 1


@pytest.mark.usefixtures("_manual_okc")
def test_executor_on_refuses_the_same_axis_and_writes_nothing(monkeypatch, capsys):
    monkeypatch.setenv(mx.MODE_ENV, "on")
    results, sent = tec._passes(monkeypatch, [tec._PASS1], mode="on")
    assert results[0]["placed"] == 0 and results[0]["refused"] == {ec.REFUSAL_AXIS_HELD: 1}, results
    assert sent == [] and "blocking_key=manual:m1" in capsys.readouterr().out


@pytest.mark.usefixtures("_manual_okc")
def test_executor_shadow_logs_and_places(monkeypatch, capsys):
    monkeypatch.setenv(mx.MODE_ENV, "shadow")
    results, sent = tec._passes(monkeypatch, [tec._PASS1], mode="on")
    out = capsys.readouterr().out
    assert results[0]["placed"] == 1 and len(sent) == 1
    assert "MANUAL_EXPOSURE_SHADOW" in out and "would=refuse" in out
