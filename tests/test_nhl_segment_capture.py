"""NHL P1-P3 capture (lane `nhl-period-lines`): off by default, 12 keys when on, rows tagged by period.

No network: the per-event segment call goes through a fake `requests.get`.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest

from syndicate import local_nhl_odds as lno
from syndicate.features.shared import segment_odds_fetch as sof

NOW = datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc)
KICKOFF = "2026-12-05T00:00:00Z"  # 2 h out: pregame tier


def _event(event_id: str = "e1", sport_key: str = lno.NHL_REGULAR_SPORT_KEY) -> dict:
    return {"id": event_id, "sport_key": sport_key, "commence_time": KICKOFF,
            "home_team": "Boston Bruins", "away_team": "Toronto Maple Leafs"}


def _segment_payload(event: dict) -> dict:
    return {**event, "bookmakers": [{
        "key": "draftkings", "title": "DraftKings", "last_update": "2026-12-04T21:59:00Z",
        "markets": [
            {"key": "totals_p2", "outcomes": [{"name": "Over", "price": -110, "point": 1.5},
                                               {"name": "Under", "price": -110, "point": 1.5}]},
            {"key": "h2h_3_way_p1", "outcomes": [{"name": "Boston Bruins", "price": 180},
                                                  {"name": "Toronto Maple Leafs", "price": 220},
                                                  {"name": "Draw", "price": 120}]},
        ]}]}


class _Resp:
    def __init__(self, payload, url):
        self._payload = payload
        self.url = url
        self.headers = {}
        self.status_code = 200
        self.text = ""

    def json(self):
        return self._payload


class _Session:
    def __init__(self, events):
        self.by_id = {e["id"]: e for e in events}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        event_id = url.rstrip("/").split("/")[-2]
        return _Resp(_segment_payload(self.by_id[event_id]), url)


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    for key in ("MARKETS", "BASES", "LIVE_WINDOW_SECONDS", "PREGAME_INTERVAL_SECONDS", "LIVE_INTERVAL_SECONDS"):
        monkeypatch.delenv(f"SYNDICATE_NHL_SEGMENT_{key}", raising=False)
    monkeypatch.setattr("syndicate.features.shared.oddsapi_quota.record_oddsapi_quota", lambda *a, **k: None)


def test_absent_means_off_and_on_means_twelve_period_keys():
    assert sof.segment_markets_for("nhl", env={}) == {}
    keys = sof.segment_markets_for("nhl", env={"SYNDICATE_NHL_SEGMENT_MARKETS": "all"})
    assert len(keys) == 12
    assert keys["h2h_3_way_p1"] == ("p1", "h2h_3_way")
    assert keys["totals_p3"] == ("p3", "totals")
    assert {seg for seg, _ in keys.values()} == {"p1", "p2", "p3"}
    # NFL's bases are unchanged by the NHL default.
    assert not any(k.startswith("h2h_3_way") for k in sof.segment_markets_for("nfl", env={}))


def test_nhl_cadence_defaults_and_pregame_only_switch():
    assert sof.pregame_interval_seconds("nhl", env={}) == 1800
    assert sof.live_interval_seconds("nhl", env={}) == 600
    live_event = {"id": "x", "commence_time": "2026-12-04T21:00:00Z"}  # 1 h in
    scoped, stats = sof.events_in_window([live_event], sport="nhl", now=NOW, env={})
    assert stats["live"] == 1 and len(scoped) == 1
    scoped, stats = sof.events_in_window([live_event], sport="nhl", now=NOW,
                                         env={"SYNDICATE_NHL_SEGMENT_LIVE_WINDOW_SECONDS": "0"})
    assert scoped == [] and stats["out_of_window"] == 1


def test_off_makes_no_call_and_on_tags_rows_by_period():
    events = [_event("e1"), _event("pre1", lno.NHL_PRESEASON_SPORT_KEY)]
    session = _Session(events)
    rows, stats = lno.collect_nhl_segment_rows(events, api_key="k", session=session, now=NOW, env={})
    assert rows == [] and session.calls == [] and stats["enabled"] is False

    env = {"SYNDICATE_NHL_SEGMENT_MARKETS": "all"}
    rows, stats = lno.collect_nhl_segment_rows(events, api_key="k", session=session, now=NOW, env=env)
    assert len(session.calls) == 1  # the preseason event is not asked
    url, params = session.calls[0]
    assert url.endswith("/sports/icehockey_nhl/events/e1/odds")
    assert len(params["markets"].split(",")) == 12 and params["regions"] == "us"
    segs = {(r["market"], r["outcome_name"]): lno._nhl_segment_of(r["market"]) for r in rows}
    assert segs[("totals_p2", "Over")] == ("p2", "totals")
    assert segs[("h2h_3_way_p1", "Draw")] == ("p1", "h2h_3_way")
    assert stats["rows"] == 5


def test_reachability_collect_and_write_routes_periods_to_quote_log_only(monkeypatch, tmp_path):
    """off != on through the real entry point the refresh script calls."""
    from datetime import timedelta

    soon = (datetime.now(tz=timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    event = {**_event("e1"), "commence_time": soon}

    class _Client:
        api_key = "k"

        def event_odds(self, sport_key, event_id, markets=None):
            return {**event, "bookmakers": []}, {}

    session = _Session([event])
    monkeypatch.setattr(lno, "OddsApiClient", _Client)
    monkeypatch.setattr(lno, "list_nhl_events", lambda client, **kw: [event])
    monkeypatch.setattr("requests.get", session.get)
    seen: list[pd.DataFrame] = []
    monkeypatch.setattr(lno, "_append_nhl_book_quotes", lambda frame, **kw: seen.append(frame) or {})
    monkeypatch.setattr(lno, "_write_quote_shard_report", lambda **kw: None)
    written: list[pd.DataFrame] = []
    monkeypatch.setattr(lno, "write_team_odds", lambda frame, **kw: written.append(frame) or {})

    off = lno.collect_and_write_team_odds(artifact_root=tmp_path, date="2026-12-04")
    assert off["segment_rows"] == 0 and session.calls == []

    monkeypatch.setenv("SYNDICATE_NHL_SEGMENT_MARKETS", "all")
    on = lno.collect_and_write_team_odds(artifact_root=tmp_path, date="2026-12-04")
    assert on["segment_rows"] == 5 and len(session.calls) == 1
    quoted = seen[-1]
    assert set(quoted["market"]) == {"totals_p2", "h2h_3_way_p1"}
    # The team-odds CSV keeps full-game names only.
    assert written[-1].empty
