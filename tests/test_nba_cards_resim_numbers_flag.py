import re
from pathlib import Path

from syndicate.blueprints import nba

JS = Path("syndicate/static/nba/cards_source.js").read_text(encoding="utf-8")


def test_flag_default_off(monkeypatch):
    monkeypatch.delenv(nba.NBA_CARDS_RESIM_NUMBERS_ENV, raising=False)
    assert not nba.nba_cards_resim_numbers_enabled()
    for on in ("1", "true", "on", "yes"):
        monkeypatch.setenv(nba.NBA_CARDS_RESIM_NUMBERS_ENV, on)
        assert nba.nba_cards_resim_numbers_enabled()


def test_page_renders_flag_false_then_true(monkeypatch):
    from syndicate.app import app

    monkeypatch.delenv(nba.NBA_CARDS_RESIM_NUMBERS_ENV, raising=False)
    assert b"__NBA_CARDS_RESIM_NUMBERS__ = false" in app.test_client().get("/nba/cards").data
    monkeypatch.setenv(nba.NBA_CARDS_RESIM_NUMBERS_ENV, "1")
    assert b"__NBA_CARDS_RESIM_NUMBERS__ = true" in app.test_client().get("/nba/cards").data


def test_js_override_is_gated_and_refuses_stale_lanes():
    assert "if (window.__NBA_CARDS_RESIM_NUMBERS__ && liveState.in_progress)" in JS
    assert re.search(r"RESIM_MAX_AGE_SECONDS = 180", JS)
    # a missing / refused / stale / non-live_resim lane yields no number, never a fallback to the formula
    assert "lane.source !== 'live_resim' || lane.liveResimRefusal" in JS
    assert "resimNote = 'No live number';" in JS


def test_null_lane_numbers_are_not_zero_and_age_is_shown():
    assert "lane.modelHomeWinProb == null" in JS  # Number(null) is 0: a null probability must be 'no number'
    assert "statusLabel: resimNote ?" in JS
