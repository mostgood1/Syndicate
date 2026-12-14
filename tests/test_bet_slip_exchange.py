"""Bet slip exchange prices (SYNDICATE_BET_SLIP_EXCHANGE_PRICES): off != on, display only, never breaks the slip."""
from __future__ import annotations

import sys
import types
from datetime import timedelta

import pytest

from syndicate.features.shared import bet_slip as bs
from tests.test_bet_slip import DAY, NOW, ON, nhl_assists, root, run  # noqa: F401  (fixture)

EX_ON = {**ON, bs.EXCHANGE_ENV: "on"}


@pytest.fixture
def fake_vlp(monkeypatch):
    """Stand-in for execution's `venue_line_probs` (PR 204): keyed by the row the slip builds."""
    seen: list[dict] = []
    mod = types.ModuleType("syndicate.features.shared.venue_line_probs")

    def read_venue_line_probs(day):
        return {"kalshi": {}, "polymarket": {}, "_day": day}

    def venue_line_probs_for(row, day=None, *, doc=None):
        seen.append(dict(row))
        return {"kalshi": {"prob": 0.41, "american": 140, "contract": "KXNHLAST-X", "venue_side": "yes", "at": "t"}}

    mod.read_venue_line_probs = read_venue_line_probs
    mod.venue_line_probs_for = venue_line_probs_for
    monkeypatch.setitem(sys.modules, "syndicate.features.shared.venue_line_probs", mod)
    import syndicate.features.shared as pkg

    monkeypatch.setattr(pkg, "venue_line_probs", mod, raising=False)
    return seen


def _slip(env):
    built = NOW - timedelta(hours=3)
    run([nhl_assists()], sport="nhl", now=built)
    return bs.read_slip([DAY], now=built + timedelta(minutes=5), env=env)


def test_off_reads_nothing_and_adds_nothing(root, fake_vlp):
    out = _slip(ON)
    assert "exchange" not in out and all("exchange" not in p for p in out["picks"]) and not fake_vlp


def test_on_puts_the_exchange_price_on_the_pick(root, fake_vlp):
    out = _slip(EX_ON)
    (p,) = out["picks"]
    assert p["exchange"]["kalshi"]["american"] == 140 and "polymarket" not in p["exchange"]
    assert out["exchange"] == {"available": True, "matched": 1, "picks": 1}
    row = fake_vlp[0]
    assert row["player_name"] == p["player"] and row["market"] == p["market"] and row["side"] == p["side"]
    assert row["event_id"] == p["event_id"] and row["segment"] == "full"


def test_on_without_the_reader_says_so_and_still_shows_the_pick(root, monkeypatch):
    monkeypatch.setitem(sys.modules, "syndicate.features.shared.venue_line_probs", None)  # import fails
    out = _slip(EX_ON)
    assert out["exchange"] == {"available": False, "matched": 0, "picks": 1}
    assert len(out["picks"]) == 1 and "exchange" not in out["picks"][0]


def test_a_broken_reader_never_breaks_the_slip(root, fake_vlp, monkeypatch):
    mod = sys.modules["syndicate.features.shared.venue_line_probs"]
    monkeypatch.setattr(mod, "venue_line_probs_for", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    out = _slip(EX_ON)
    assert len(out["picks"]) == 1 and out["exchange"]["matched"] == 0


def test_the_page_renders_the_exchange_line():
    from pathlib import Path

    html = Path("syndicate/templates/bet_slip.html").read_text(encoding="utf-8")
    assert "exchangeHtml(p)" in html and "Exchanges, same bet, before fees" in html
