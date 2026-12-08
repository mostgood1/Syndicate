"""Live maker-only pause (lane live-paper-first-gate): off is the old executor; on takes nothing, the pilot still posts."""
from __future__ import annotations

import pytest

from syndicate.features.shared import kalshi_maker_pilot as mp
from syndicate.features.shared import live_maker_only
from tests.test_kalshi_maker_pilot import _isolated, _run_live  # noqa: F401  (autouse fixture)


@pytest.fixture(autouse=True)
def _switch_clean(monkeypatch):
    monkeypatch.delenv(live_maker_only.MODE_ENV, raising=False)
    yield


@pytest.mark.parametrize("raw,on", [(None, False), ("", False), ("1", False), ("true", False), ("on", True),
                                    (" ON ", True)])
def test_only_the_exact_word_on_switches_it(monkeypatch, raw, on):
    if raw is not None:
        monkeypatch.setenv(live_maker_only.MODE_ENV, raw)
    assert live_maker_only.enabled() is on


def test_off_takes_as_before(monkeypatch):
    result, taker, maker = _run_live(monkeypatch, pilot=False)
    assert len(taker) == 1 and not maker


def test_on_refuses_the_taker_by_name_and_writes_nothing(monkeypatch, capsys):
    from syndicate.features.shared.execution_ledger import _load

    monkeypatch.setenv(live_maker_only.MODE_ENV, "on")
    result, taker, maker = _run_live(monkeypatch, pilot=False)
    assert not taker and not maker
    assert "LIVE_TAKER_PAUSED" in capsys.readouterr().out
    assert not [o for o in _load().get("orders") or [] if o.get("mode") == "live"]
    assert (result.get("refused") or {}).get(live_maker_only.REFUSAL) == 1


def test_on_still_lets_the_maker_pilot_post(monkeypatch):
    monkeypatch.setenv(live_maker_only.MODE_ENV, "on")
    result, taker, maker = _run_live(monkeypatch, pilot=True)
    assert not taker and len(maker) == 1 and maker[0].execution_style == "maker_pilot"


def test_on_refuses_what_the_pilot_declines(monkeypatch):
    """The pilot declines (here: its day budget is spent), which used to fall through to a taker order."""
    monkeypatch.setenv(live_maker_only.MODE_ENV, "on")
    monkeypatch.setattr(mp, "refusal", lambda *a, **k: "day_cap")
    result, taker, maker = _run_live(monkeypatch, pilot=True)
    assert not taker and not maker
    assert (result.get("refused") or {}).get(live_maker_only.REFUSAL) == 1


def test_the_arm_is_untouched_so_exits_stay_armed(monkeypatch):
    from syndicate.features.shared import execution_exits

    monkeypatch.setenv(live_maker_only.MODE_ENV, "on")
    monkeypatch.setenv("SYNDICATE_EXECUTION_LIVE_ARMED", "1")
    monkeypatch.setenv("SYNDICATE_EXIT_LIVE_ARMED", "1")
    assert execution_exits.exit_live_armed() is True
