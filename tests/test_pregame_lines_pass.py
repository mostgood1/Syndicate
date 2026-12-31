"""Pregame lines-only pass: default off, ladder per game (late games keep it while an earlier one is live), hard cap,
balance check, each price keeps its own time."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd
import pytest

from syndicate.features.shared import pregame_lines_pass as p

NOW = 1_790_000_000.0
ON = {"SYNDICATE_PREGAME_LINES_PASS": "on"}


def _iso(offset):
    return datetime.fromtimestamp(NOW + offset, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _event(i, offset, key="basketball_nba"):
    return {"id": f"e{i}", "commence_time": _iso(offset), "home_team": "H", "away_team": "A", "_sport_key": key}


class FakeApi:
    def __init__(self, events, remaining=500000.0, last=3):
        self.events, self.remaining, self.last, self.calls = events, remaining, last, []

    def __call__(self, url, params):
        self.calls.append(url.replace(p.API_BASE, ""))
        headers = {"x-requests-remaining": str(self.remaining), "x-requests-last": str(self.last)}
        if url.endswith("/sports"):
            return [], {"x-requests-remaining": str(self.remaining)}
        if url.endswith("/events"):
            return [{k: v for k, v in e.items() if k != "_sport_key"} for e in self.events], {}
        return [
            {**{k: v for k, v in e.items() if k != "_sport_key"},
             "bookmakers": [{"key": "fanatics", "title": "Fanatics", "last_update": _iso(-90), "markets": [
                 {"key": "h2h", "last_update": _iso(-90), "outcomes": [{"name": "H", "price": -150}, {"name": "A", "price": 130}]},
                 {"key": "totals", "outcomes": [{"name": "Over", "price": -110, "point": 220.5}]}]}]}
            for e in self.events
        ], headers


@pytest.fixture(autouse=True)
def _clear(monkeypatch):
    p._EVENTS_CACHE.clear()
    yield
    p._EVENTS_CACHE.clear()


def _run(tmp_path, api, now=NOW, env=ON, **kw):
    quotes = []
    out = p.run_tick(api_key="k", now_epoch=now, http_get=api, state_dir=tmp_path,
                     append_quotes=lambda **a: quotes.append(a), env=env, merge_nba=lambda rows, d: "merged",
                     cfg=kw.pop("cfg", p.Config.from_env(env)), events_ttl=0, **kw)
    return out, quotes


@pytest.fixture(autouse=True)
def _central(monkeypatch):
    monkeypatch.setattr(p, "_state_dir", lambda: __import__("pathlib").Path("."))


def test_off_makes_no_request(tmp_path):
    api = FakeApi([_event(1, 600)])
    out, quotes = _run(tmp_path, api, env={})
    assert api.calls == [] and quotes == [] and out["skipped"]["_all"] == "off"
    assert p.start_pregame_lines_pass_loop({}) is False


def test_ladder_intervals():
    cfg = p.Config()
    assert p.wanted_interval(3600 * 5, cfg) is None
    assert p.wanted_interval(3600 * 2, cfg) == 900
    assert p.wanted_interval(20 * 60, cfg) == 300
    assert p.wanted_interval(-5, cfg) is None


def test_due_logic_late_game_keeps_ladder_when_early_game_is_live():
    cfg = p.Config()
    events = [{"commence_time": _iso(-1800)}, {"commence_time": _iso(1500)}]  # one live, one 25 min out
    assert p.is_due(events, NOW, NOW - 290, cfg)[0] is True      # 300 s ladder, 290 + slack
    assert p.is_due(events, NOW, NOW - 100, cfg)[0] is False
    assert p.is_due([{"commence_time": _iso(-1800)}], NOW, None, cfg)[0] is False


def test_on_pulls_once_spends_3_and_writes_book_time(tmp_path):
    api = FakeApi([_event(1, 7200)])
    out, quotes = _run(tmp_path, api, cfg=p.Config(sports=("nba",)))
    odds_calls = [c for c in api.calls if c.endswith("/odds")]
    assert out["credits"] == 3 and len(odds_calls) == 1
    rows = [r for r in quotes[0]["rows"] if r["bookmaker"] == "fanatics"]
    assert rows and all(r["kind"] == "game" for r in rows)
    assert rows[0]["snapshot_ts"] == _iso(-90)        # the book's own time, not the poll time
    ledger = json.loads(next(tmp_path.glob("ledger_*.json")).read_text())
    assert ledger["credits"] == 3


def test_daily_cap_is_hard(tmp_path):
    api = FakeApi([_event(1, 7200)])
    cfg = p.Config(daily_cap=5.0, sports=("nba",))
    _run(tmp_path, api, cfg=cfg)
    api2 = FakeApi([_event(1, 7200)])
    out, _ = _run(tmp_path, api2, now=NOW + 3600, cfg=cfg)       # 3 spent + 3 > 5
    assert out["skipped"].get("nba") == "daily_cap"
    assert not any(c.endswith("/odds") for c in api2.calls)


def test_balance_check_fails_closed(tmp_path):
    low = FakeApi([_event(1, 7200)], remaining=1000.0)
    out, _ = _run(tmp_path, low)
    assert not any(c.endswith("/odds") for c in low.calls) and "balance_low" in out["skipped"]["nba"]

    class NoHeader(FakeApi):
        def __call__(self, url, params):
            if url.endswith("/sports"):
                return [], {}
            return super().__call__(url, params)
    out, _ = _run(tmp_path, NoHeader([_event(1, 7200)]))
    assert out["skipped"]["nba"] == "balance_unreadable"


def test_merge_replaces_lines_only_and_props_keep_their_time():
    existing = pd.DataFrame([
        {"event_id": "e1", "market": "h2h", "price": -100, "snapshot_ts": "old"},
        {"event_id": "e1", "market": "player_points", "price": -110, "snapshot_ts": "old"},
        {"event_id": "e1", "market": "totals_q1", "price": -105, "snapshot_ts": "old"},
        {"event_id": "e2", "market": "h2h", "price": 120, "snapshot_ts": "old"},
    ])
    fresh = pd.DataFrame([{"event_id": "e1", "market": "h2h", "price": -150, "snapshot_ts": "new"}])
    merged = p.merge_game_lines(existing, fresh)
    by = {(r.event_id, r.market): (r.price, r.snapshot_ts) for r in merged.itertuples()}
    assert by[("e1", "h2h")] == (-150, "new")
    assert by[("e1", "player_points")] == (-110, "old")
    assert by[("e1", "totals_q1")] == (-105, "old")
    assert by[("e2", "h2h")] == (120, "old")


def test_soccer_is_a_separate_switch(tmp_path):
    api = FakeApi([_event(1, 7200, "soccer_epl")])
    _run(tmp_path, api, cfg=p.Config(sports=()))
    assert not any("soccer" in c for c in api.calls)
    api2 = FakeApi([_event(1, 7200, "soccer_epl")])
    out, _ = _run(tmp_path, api2, cfg=p.Config(sports=(), soccer=True))
    assert any("soccer_epl/odds" in c for c in api2.calls)


def test_cost_estimate():
    assert p.estimated_call_cost("a,b,c") == 3
    assert p.estimated_call_cost(",".join("b%d" % i for i in range(11))) == 6
    assert p.estimated_call_cost(None, "us") == 3


def test_college_lines_reach_the_book_grid_with_a_fresh_last_seen(tmp_path, monkeypatch):
    """End to end on a temp data root: the pass's quote rows (real `append_book_quotes`) land in the college shard,
    and the grid built from that shard carries them; a second pass with UNCHANGED prices writes no row but moves the
    last-seen clock, which is what the Bet slip / board staleness rules read."""
    from syndicate.features.shared import odds_book_quotes as obq
    from syndicate.features.shared.book_grid_artifact import build_book_grid_artifact

    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setattr(p, "_state_dir", lambda: tmp_path / "state")
    (tmp_path / "state").mkdir()
    for sport in ("ncaab", "wncaab"):
        p._EVENTS_CACHE.clear()
        key = "basketball_ncaab" if sport == "ncaab" else "basketball_wncaab"
        api = FakeApi([_event(1, 7200, key)])
        cfg = p.Config(sports=(sport,))
        out1 = p.run_tick(api_key="k", now_epoch=NOW, cfg=cfg, http_get=api, state_dir=tmp_path / "state", env=ON, events_ttl=0)
        assert out1["credits"] == 3
        start = datetime.fromtimestamp(NOW + 7200, tz=timezone.utc)
        date_str = p.central_date(NOW + 7200)
        seen1 = obq.read_quote_last_seen(sport, date_str)
        assert seen1, "the quote shard has no last-seen state"
        p._EVENTS_CACHE.clear()
        out2 = p.run_tick(api_key="k", now_epoch=NOW + 960, cfg=cfg, http_get=FakeApi([_event(1, 7200 - 960, key)]),
                          state_dir=tmp_path / "state", env=ON, events_ttl=0)
        assert out2["credits"] == 3
        seen2 = obq.read_quote_last_seen(sport, date_str)
        assert max(seen2.values()) > max(seen1.values())          # looked again, prices unchanged
        rows = (obq.book_quotes_path(sport, date_str)).read_text().splitlines()
        assert len(rows) == 3                                       # second pass: prices unchanged, no new rows
        grid = build_book_grid_artifact(sport, date_str)
        assert grid is not None and grid.get("rows"), "no grid built from the pass's quotes"


def test_default_cap_is_2000_and_near_games_get_what_is_left(tmp_path):
    assert p.Config().daily_cap == 2000.0
    cfg = p.Config(daily_cap=10.0, soft_fraction=0.5, sports=("nba", "nhl"))
    # 3 credits per call: first call (spent 0) fits; after it spent=3 and the soft line is 5
    events_far = _event(1, 7200)
    class Two(FakeApi):
        def __call__(self, url, params):
            if url.endswith("/events"):
                key = url.split("/sports/")[1].split("/")[0]
                lead = 600 if key == "icehockey_nhl" else 7200       # NHL game is inside the near window
                return [{k: v for k, v in _event(1, lead).items() if k != "_sport_key"}], {}
            return super().__call__(url, params)
    # nothing spent yet; both due; NHL served first (soonest), then NBA would pass the soft line -> skipped
    api = Two([_event(1, 7200)])
    out = p.run_tick(api_key="k", now_epoch=NOW, cfg=cfg, http_get=api, state_dir=tmp_path, append_quotes=lambda **a: None,
                     env=ON, events_ttl=0)
    odds = [c for c in api.calls if c.endswith("/odds")]
    assert odds and "icehockey_nhl" in odds[0]
    # force the spend over the soft line, then a near game still runs but a far one does not
    ledger = p.Ledger.open(NOW, tmp_path); ledger.record("nhl", 3.0, NOW - 3600)
    api2 = Two([_event(1, 7200)])
    out2 = p.run_tick(api_key="k", now_epoch=NOW + 400, cfg=cfg, http_get=api2, state_dir=tmp_path, append_quotes=lambda **a: None,
                      env=ON, events_ttl=0)
    odds2 = [c for c in api2.calls if c.endswith("/odds")]
    assert all("icehockey_nhl" in c for c in odds2)
    assert out2["skipped"].get("nba") in {"soft_cap_near_only", "daily_cap"}


# --- same books as the full game-line pull ---------------------------------------------------------------------

def test_request_matches_each_sports_full_pull_helpers():
    """Every sport: the pass asks for what the full pull's own helper builds, under the env the fleet widens with."""
    from syndicate.features.shared import odds_regions as orr

    widen = {"SYNDICATE_LIVE_ODDS_GAME_LINE_REGIONS": "eu,us_ex", "SYNDICATE_NFL_GAME_LINE_REGIONS": "eu",
             "SYNDICATE_SOCCER_GAME_LINE_REGIONS": "eu", "SYNDICATE_WNBA_ODDS_REGIONS": "us_ex"}
    for env in ({}, widen):
        assert p.game_line_request("nba", env) == {"bookmakers": orr.prop_bookmakers("nba", env=env)}
        assert "fanatics" in p.game_line_request("nba", env)["bookmakers"]
        assert p.game_line_request("wnba", env) == {"regions": orr.wnba_regions("us", env=env)}
        assert p.game_line_request("nfl", env) == {"regions": orr.sport_game_line_regions("nfl", "us", env=env)}
        assert p.game_line_request("ncaaf", env) == {"regions": orr.game_line_regions("us", env=env)}
        assert p.game_line_request("mlb", env) == {"regions": orr.game_line_regions("us", env=env)}
        assert p.game_line_request("soccer", env) == {"regions": orr.sport_game_line_regions("soccer", "us", env=env)}
        for plain in ("nhl", "ncaab", "wncaab"):
            assert p.game_line_request(plain, env) == {"regions": "us"}
    assert p.game_line_request("mlb", widen)["regions"] == "us,eu,us_ex"
    assert p.game_line_request("ncaaf", widen)["regions"] == "us,eu,us_ex"
    assert p.game_line_request("nfl", widen)["regions"] == "us,eu"
    assert p.estimated_call_cost(p.game_line_request("ncaaf", widen)) == 9
    assert p.estimated_call_cost(p.game_line_request("nba", {})) == 3


def test_every_sport_is_covered_by_a_request():
    for sport in list(p.SPORT_KEYS) + ["soccer"]:
        assert set(p.game_line_request(sport, {})) <= {"regions", "bookmakers"}


def test_fetchers_still_build_their_game_line_regions_with_the_same_helpers():
    """Drift guard: if a fetcher stops calling the helper this module mirrors, this fails and the list must be redone."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "scripts"
    expect = {
        "fetch_nfl_team_odds_local.py": 'sport_game_line_regions("nfl"',
        "fetch_ncaaf_oddsapi_game_lines.py": "game_line_regions(region)",
        "fetch_mlb_oddsapi_local.py": "game_line_regions(regions)",
        "fetch_soccer_oddsapi_odds_local.py": 'sport_game_line_regions("soccer"',
    }
    for name, needle in expect.items():
        assert needle in (root / name).read_text(encoding="utf-8"), name


def test_a_pass_refreshes_every_book_the_full_pull_wrote(tmp_path, monkeypatch):
    """Consensus: after a pass built with the pull's regions, no book keeps an old last-seen next to the fresh ones."""
    from syndicate.features.shared import odds_book_quotes as obq

    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setattr(p, "_state_dir", lambda: tmp_path / "state")
    (tmp_path / "state").mkdir()
    env = {**ON, "SYNDICATE_LIVE_ODDS_GAME_LINE_REGIONS": "eu,us_ex"}
    books_by_region = {"us": ["draftkings", "fanduel"], "eu": ["pinnacle"], "us_ex": ["novig"]}

    class ByRegion:
        def __init__(self): self.calls = []
        def __call__(self, url, params):
            if url.endswith("/sports"):
                return [], {"x-requests-remaining": "900000"}
            ev = {"id": "e1", "commence_time": _iso(7200), "home_team": "H", "away_team": "A"}
            if url.endswith("/events"):
                return [ev], {}
            self.calls.append(dict(params))
            books = [b for r in str(params.get("regions", "us")).split(",") for b in books_by_region.get(r, [])]
            return [{**ev, "bookmakers": [{"key": b, "title": b, "last_update": _iso(-30), "markets": [
                {"key": "h2h", "outcomes": [{"name": "H", "price": -120}, {"name": "A", "price": 100}]}]} for b in books]}], \
                {"x-requests-last": "9"}

    # the "full pull" seeded every book at T0
    date_str = p.central_date(NOW + 7200)
    full = ByRegion()
    cfg = p.Config(sports=("mlb",))
    p.run_tick(api_key="k", now_epoch=NOW, cfg=cfg, http_get=full, state_dir=tmp_path / "state", env=env, events_ttl=0)
    assert full.calls and full.calls[0]["regions"] == "us,eu,us_ex"
    p._EVENTS_CACHE.clear()
    api = ByRegion()
    p.run_tick(api_key="k", now_epoch=NOW + 960, cfg=cfg, http_get=api, state_dir=tmp_path / "state", env=env, events_ttl=0)
    seen = obq.read_quote_last_seen("mlb", date_str)
    by_book: dict[str, str] = {}
    for key, stamp in seen.items():
        book = key.split("|")[3]
        by_book[book] = max(by_book.get(book, ""), stamp)
    assert set(by_book) == {"draftkings", "fanduel", "pinnacle", "novig"}
    assert len(set(by_book.values())) == 1        # every book carries the same fresh last-seen
