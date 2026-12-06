"""Per-game NFL player series whose Kalshi title omits "Player" register only behind
SYNDICATE_KALSHI_EXTRA_PROP_SERIES (default off) [2026-12-06, lane portfolio-monitor]."""
from syndicate.features.shared import kalshi_catalogue as kc

TITLES = {
    "KXNFLREC": "Pro Football Player Receptions",
    "KXNFLRECYDS": "Pro Football Receiving Yards",
    "KXNFLRSHYDS": "Pro Football Rushing Yards",
    "KXNFLTD": "Pro Football Touchdowns",
    "KXNFLGAMEFG": "Pro Football Field Goals",
}


def test_absent_is_todays_discovery(monkeypatch):
    monkeypatch.delenv(kc.EXTRA_PROP_SERIES_ENV, raising=False)
    found = kc.auto_series_from_catalogue(TITLES)
    assert "KXNFLRECYDS" not in found and "KXNFLRSHYDS" not in found


def test_on_registers_listed_measured_series_only(monkeypatch):
    monkeypatch.setenv(kc.EXTRA_PROP_SERIES_ENV, "on")
    found = kc.auto_series_from_catalogue(TITLES)
    assert found.get("KXNFLRECYDS") == "nfl" and found.get("KXNFLRSHYDS") == "nfl"
    # Team/game counts never register, and a measured series the catalogue does not list today stays out.
    assert "KXNFLTD" not in found and "KXNFLGAMEFG" not in found
    assert "KXNFLPASSYDS" not in found


def test_off_differs_from_on(monkeypatch):
    monkeypatch.setenv(kc.EXTRA_PROP_SERIES_ENV, "0")
    off = kc.auto_series_from_catalogue(TITLES)
    monkeypatch.setenv(kc.EXTRA_PROP_SERIES_ENV, "1")
    assert off != kc.auto_series_from_catalogue(TITLES)
