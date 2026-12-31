"""Fanatics live NBA prop, DISPLAY ONLY and default off.

Held here: flag off is byte-identical to today (no fanatics keys, no `fanatics` in the request), flag on carries Fanatics'
own line/price/age beside the row and leaves the consensus lines, prices and book counts exactly as they were, and a prop
Fanatics does not offer says so. Reachability first: off != on.
"""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from syndicate.features.nba.live_tick import tick as mod

EVENT_ID = "evt-nba-1"
REQUESTED: list[str] = []


def _resp(obj):
    import requests

    r = requests.models.Response()
    r.status_code = 200
    r._content = json.dumps(obj).encode("utf-8")
    r.headers["content-type"] = "application/json"
    return r


def _mk(key, player, point, over=-115, under=-105, lu="2026-12-30T01:00:00Z"):
    return {"key": key, "last_update": lu, "outcomes": [
        {"name": "Over", "description": player, "price": over, "point": point},
        {"name": "Under", "description": player, "price": under, "point": point}]}


def _fake_get(url, params=None, headers=None, timeout=None):
    if url.endswith("/events"):
        return _resp([{"id": EVENT_ID, "home_team": "Detroit Pistons", "away_team": "New Orleans Pelicans",
                       "commence_time": "2026-12-30T00:10:00Z"}])
    books = str((params or {}).get("bookmakers") or "")
    if url.endswith(f"/events/{EVENT_ID}/markets"):
        REQUESTED.append(books)
        return _resp({"bookmakers": [{"key": "draftkings", "markets": [{"key": "player_points"}, {"key": "player_rebounds"}]}]})
    if url.endswith(f"/events/{EVENT_ID}/odds"):
        REQUESTED.append(books)
        bks = [
            {"key": "draftkings", "last_update": "2026-12-30T01:00:00Z", "markets": [
                _mk("player_points", "Cade Cunningham", 24.5), _mk("player_rebounds", "Jalen Duren", 10.5)]},
            {"key": "fanduel", "last_update": "2026-12-30T01:00:00Z", "markets": [
                _mk("player_points", "Cade Cunningham", 25.5), _mk("player_rebounds", "Jalen Duren", 10.5)]},
        ]
        if "fanatics" in books:
            # Fanatics offers Cade's points at its own line and nothing on Duren.
            bks.append({"key": "fanatics", "last_update": "2026-12-30T01:00:30Z", "markets": [
                _mk("player_points", "Cade Cunningham", 26.5, over=-125, under=-105, lu="2026-12-30T01:00:30Z")]})
        return _resp({"id": EVENT_ID, "bookmakers": bks})
    raise AssertionError(f"unexpected request {url}")


def _run(monkeypatch, tmp_path, flag: bool):
    REQUESTED.clear()
    mod._live_oddsapi_player_props_cache.clear()
    monkeypatch.setenv("ODDS_API_KEY", "test-key-not-real")
    monkeypatch.setenv("LIVE_PLAYER_PROP_BOOKMAKERS", "fanduel,draftkings")
    monkeypatch.setenv("LIVE_PLAYER_PROPS_FANATICS_DISPLAY", "1" if flag else "0")
    monkeypatch.setattr(mod, "DATA_PROCESSED_DIR", tmp_path / ("on" if flag else "off"))
    monkeypatch.setattr(mod.requests, "get", _fake_get)
    return mod._live_oddsapi_player_props_for_game("2026-12-30", "DET", "NOP")


def test_off_means_no_fanatics_anywhere(monkeypatch, tmp_path):
    out = _run(monkeypatch, tmp_path, False)
    assert out.get("lines"), out
    assert "fanatics" not in out and "fanatics_short" not in out
    assert all("fanatics" not in b for b in REQUESTED)


def test_on_is_reachable_and_does_not_touch_the_consensus(monkeypatch, tmp_path):
    off = _run(monkeypatch, tmp_path, False)
    on = _run(monkeypatch, tmp_path, True)
    assert any("fanatics" in b for b in REQUESTED), REQUESTED  # off != on: the fifth book is asked for
    fan = on["fanatics"]
    assert fan and any(v["line"] == 26.5 and v["over"] == -125.0 for v in fan.values()), fan
    # The consensus is exactly what it was without Fanatics: same lines, prices, book counts, spans.
    for k in ("lines", "prices", "short_lines", "short_prices", "points_n_by_key", "points_span_by_key",
              "short_points_n_by_key", "all_lines", "all_prices"):
        assert on[k] == off[k], k
    assert not any(v == 26.5 for v in on["lines"].values())  # Fanatics' 26.5 is not in the median


def test_row_fields_offered_and_not_offered():
    fan = {"CADE|pts": {"line": 26.5, "over": -125.0, "under": -105.0, "as_of": "2026-12-30T01:00:30Z"}}
    now = datetime(2026, 12, 30, 1, 1, 0)
    row = mod._fanatics_live_row(fan, {}, "CADE", "pts", now)
    assert row["offered"] is True and row["line"] == 26.5 and row["price_over"] == -125.0 and row["age_sec"] == 30.0
    gone = mod._fanatics_live_row(fan, {}, "DUREN", "reb", now)
    assert gone == {"offered": False, "label": "not offered at Fanatics"}


def test_flag_defaults_off(monkeypatch):
    monkeypatch.delenv("LIVE_PLAYER_PROPS_FANATICS_DISPLAY", raising=False)
    assert mod._fanatics_live_prop_display_enabled() is False
