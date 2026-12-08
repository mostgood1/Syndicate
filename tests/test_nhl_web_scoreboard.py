"""The NHL pages read the scoreboard from disk, never from the NHL API inside a request (todo #881).

Lane nhl-web-api-offload. Two switches, both absent = today:
- `SYNDICATE_NHL_WEB_SCOREBOARD_WRITE` (live-odds-worker): the NHL live-lens tick writes the `/v1/score`
  rows it already fetched to `live/nhl_scoreboard.json`;
- `SYNDICATE_NHL_WEB_DISK_ONLY` (web): `/nhl/api/scoreboard` and the live lens read that file (fresh) or
  the sweep's `scoreboard.csv`, and never construct `NhlWebClient`; the live lens drops its boxscore call.

The score games are the real `/v1/score/2026-11-29` shape (fetched 2026-11-30, trimmed to the keys read);
VAN @ BOS is set LIVE in P2 to stand for a tick during the game. The CSV is the fleet's 11-29 sweep
snapshot as an earlier sweep would have written it (VAN @ BOS still FUT).
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from syndicate.blueprints import nhl as nhl_bp
from syndicate.features.nhl import live_lens
from syndicate.features.nhl import live_resim as LR
from syndicate.features.nhl import sources
from syndicate.features.nhl import web_scoreboard as ws
from syndicate.local_nhl_odds import NhlWebClient

DATE = "2026-11-29"
NOW = datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc)

GAME_CHI = {
    "id": 2026020428, "gameState": "OFF", "startTimeUTC": "2026-11-29T19:00:00Z",
    "periodDescriptor": {"number": 3, "periodType": "REG", "maxRegulationPeriods": 3},
    "clock": {"timeRemaining": "00:00", "secondsRemaining": 0, "running": False, "inIntermission": False},
    "period": 3,
    "awayTeam": {"id": 30, "name": {"default": "Wild"}, "abbrev": "MIN", "score": 2},
    "homeTeam": {"id": 16, "name": {"default": "Blackhawks"}, "abbrev": "CHI", "score": 3},
}
GAME_BOS = {
    "id": 2026020429, "gameState": "LIVE", "startTimeUTC": "2026-11-29T22:00:00Z",
    "periodDescriptor": {"number": 2, "periodType": "REG", "maxRegulationPeriods": 3},
    "clock": {"timeRemaining": "12:34", "secondsRemaining": 754, "running": True, "inIntermission": False},
    "period": 2,
    "awayTeam": {"id": 23, "name": {"default": "Canucks"}, "abbrev": "VAN", "score": 0},
    "homeTeam": {"id": 6, "name": {"default": "Bruins"}, "abbrev": "BOS", "score": 2},
}
CSV = (
    "gamePk,gameDate,home,away,home_abbr,away_abbr,home_goals,away_goals,gameState,period,clock,home_team,away_team\n"
    "2026020428,2026-11-29T19:00:00Z,Chicago Blackhawks,Minnesota Wild,CHI,MIN,3.0,2.0,OFF,3,,Chicago Blackhawks,Minnesota Wild\n"
    "2026020429,2026-11-29T22:00:00Z,Boston Bruins,Vancouver Canucks,BOS,VAN,,,FUT,,,Boston Bruins,Vancouver Canucks\n"
)
FULL_NAMES = {2026020428: ("Minnesota Wild", "Chicago Blackhawks"), 2026020429: ("Vancouver Canucks", "Boston Bruins")}


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """Disk backend under tmp, both switches absent, the snapshot CSV under tmp, the tick's log memo reset."""
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("SYNDICATE_REFRESH_STATE_BACKEND", "filesystem")
    monkeypatch.delenv(ws.WRITE_ENV, raising=False)
    monkeypatch.delenv(ws.DISK_ONLY_ENV, raising=False)
    csv_dir = tmp_path / "scoreboard"
    csv_dir.mkdir()
    snap = lambda d: csv_dir / f"{d}.csv"
    monkeypatch.setattr(sources, "scoreboard_snapshot_path", snap)
    monkeypatch.setattr(live_lens, "scoreboard_snapshot_path", snap)
    monkeypatch.setattr(nhl_bp, "scoreboard_snapshot_path", snap)
    LR._WEB_SCOREBOARD_LAST_SIG[0] = None
    return csv_dir


def _write_csv(csv_dir: Path, text: str = CSV) -> None:
    (csv_dir / f"{DATE}.csv").write_text(text, encoding="utf-8")


def _write_tick(games=(GAME_CHI, GAME_BOS), *, at: datetime = NOW, names: bool = False, date: str = DATE) -> int:
    names_for = (lambda g: FULL_NAMES[g["id"]]) if names else None
    return ws.write_web_scoreboard(date, [copy.deepcopy(g) for g in games], names_for=names_for, now=at)


class _FakeClient:
    """Stands in for `NhlWebClient`: counts constructions, returns `/v1/schedule`-derived rows."""

    made = 0

    def __init__(self, *args, **kwargs):
        type(self).made += 1

    def scoreboard_day(self, date):
        return [{"gamePk": 2026020429, "gameDate": "2026-11-29T22:00:00Z", "home": "Boston Bruins",
                 "away": "Vancouver Canucks", "home_abbr": "BOS", "away_abbr": "VAN", "home_goals": 1,
                 "away_goals": 0, "gameState": "LIVE", "period": 1, "clock": None}]


@pytest.fixture
def fake_client():
    _FakeClient.made = 0
    with patch("syndicate.local_nhl_odds.NhlWebClient", _FakeClient):
        yield _FakeClient


# --- switches -------------------------------------------------------------------------------------------

def test_both_switches_absent_are_off():
    assert ws.web_scoreboard_write_enabled({}) is False
    assert ws.web_disk_only_enabled({}) is False
    assert ws.web_disk_only_enabled({ws.DISK_ONLY_ENV: "off"}) is False
    assert ws.web_scoreboard_write_enabled({ws.WRITE_ENV: "0"}) is False


@pytest.mark.parametrize("value", ["on", "1", "true", "YES"])
def test_both_switches_turn_on(value):
    assert ws.web_scoreboard_write_enabled({ws.WRITE_ENV: value}) is True
    assert ws.web_disk_only_enabled({ws.DISK_ONLY_ENV: value}) is True


# --- the row shape --------------------------------------------------------------------------------------

def test_a_score_game_becomes_a_scoreboard_day_row_key_for_key():
    """The converter's keys are `NhlWebClient.scoreboard_day`'s own, in its order -- read off the real function."""
    schedule = {"gameWeek": [{"date": DATE, "games": [{
        "id": 2026020429, "startTimeUTC": "2026-11-29T22:00:00Z", "gameState": "LIVE",
        "periodDescriptor": {"number": 2}, "clock": None,
        "homeTeam": {"placeName": {"default": "Boston"}, "commonName": {"default": "Bruins"}, "abbrev": "BOS", "score": 2},
        "awayTeam": {"placeName": {"default": "Vancouver"}, "commonName": {"default": "Canucks"}, "abbrev": "VAN", "score": 0},
    }]}]}
    client = NhlWebClient()
    with patch.object(client, "_get", return_value=schedule):
        fetched = client.scoreboard_day(DATE)
    assert tuple(fetched[0].keys()) == ws.SCOREBOARD_ROW_KEYS
    assert tuple(ws.scoreboard_row_from_score_game(GAME_BOS, DATE).keys()) == ws.SCOREBOARD_ROW_KEYS


def test_the_converter_reads_the_real_score_shape():
    row = ws.scoreboard_row_from_score_game(GAME_BOS, DATE)
    assert row == {
        "gamePk": 2026020429, "gameDate": "2026-11-29T22:00:00Z", "home": "Bruins", "away": "Canucks",
        "home_abbr": "BOS", "away_abbr": "VAN", "home_goals": 2, "away_goals": 0,
        "gameState": "LIVE", "period": 2, "clock": "12:34",
    }
    named = ws.scoreboard_row_from_score_game(GAME_BOS, DATE, ("Vancouver Canucks", "Boston Bruins"))
    assert (named["away"], named["home"]) == ("Vancouver Canucks", "Boston Bruins")


# --- the worker file ------------------------------------------------------------------------------------

def test_write_then_read_round_trips_while_fresh():
    assert _write_tick(names=True) == 2
    rows = ws.read_web_scoreboard(DATE, now=NOW + timedelta(seconds=60))
    assert [r["gamePk"] for r in rows] == [2026020428, 2026020429]
    assert rows[1]["away"] == "Vancouver Canucks" and rows[1]["gameState"] == "LIVE"


def test_read_refuses_another_date_a_stale_file_and_no_file():
    assert ws.read_web_scoreboard(DATE, now=NOW) is None
    _write_tick()
    assert ws.read_web_scoreboard("2026-11-30", now=NOW) is None
    assert ws.read_web_scoreboard(DATE, now=NOW + timedelta(seconds=ws.FRESH_SECONDS + 1)) is None
    assert ws.read_web_scoreboard(DATE, now=NOW + timedelta(seconds=ws.FRESH_SECONDS - 1)) is not None


def test_disk_rows_take_state_from_the_tick_and_names_from_the_csv(_isolated):
    _write_csv(_isolated)
    _write_tick(names=False)  # short names, as a game the slate features do not cover
    rows = ws.load_disk_scoreboard_rows(DATE, now=NOW + timedelta(seconds=30))
    bos = rows[1]
    assert (bos["away"], bos["home"], bos["away_abbr"], bos["home_abbr"]) == ("Vancouver Canucks", "Boston Bruins", "VAN", "BOS")
    assert (bos["gameState"], bos["period"], bos["clock"], bos["home_goals"], bos["away_goals"]) == ("LIVE", 2, "12:34", 2, 0)


def test_disk_rows_are_the_csv_exactly_when_the_tick_file_is_stale_absent_or_for_another_date(_isolated):
    _write_csv(_isolated)
    csv_only = ws._read_snapshot_csv(DATE)
    assert ws.load_disk_scoreboard_rows(DATE, now=NOW) == csv_only
    _write_tick(date="2026-11-28")
    assert ws.load_disk_scoreboard_rows(DATE, now=NOW) == csv_only
    _write_tick()
    assert ws.load_disk_scoreboard_rows(DATE, now=NOW + timedelta(seconds=ws.FRESH_SECONDS + 1)) == csv_only


def test_a_game_the_csv_lacks_keeps_the_tick_names(_isolated):
    _write_csv(_isolated, CSV.splitlines()[0] + "\n" + CSV.splitlines()[1] + "\n")
    _write_tick(names=True)
    rows = ws.load_disk_scoreboard_rows(DATE, now=NOW)
    assert rows[1]["away"] == "Vancouver Canucks" and rows[1]["gameState"] == "LIVE"


# --- /nhl/api/scoreboard (blueprints/nhl.py _load_scoreboard_rows) ---------------------------------------

def test_scoreboard_route_off_is_today_it_fetches_inside_the_request(_isolated, fake_client):
    _write_csv(_isolated)
    _write_tick(at=datetime.now(timezone.utc))
    with patch.object(nhl_bp, "central_today_iso", return_value=DATE):
        out = nhl_bp._load_scoreboard_rows(DATE)
    assert fake_client.made == 1
    assert [(r["gamePk"], r["gameState"], r["period"]) for r in out] == [(2026020429, "LIVE", 1)]


def test_scoreboard_route_on_makes_no_api_call_and_serves_the_tick(_isolated, fake_client, monkeypatch):
    monkeypatch.setenv(ws.DISK_ONLY_ENV, "on")
    _write_csv(_isolated)
    _write_tick(at=datetime.now(timezone.utc))
    with patch.object(nhl_bp, "central_today_iso", return_value=DATE):
        out = nhl_bp._load_scoreboard_rows(DATE)
    assert fake_client.made == 0
    assert [(r["gamePk"], r["gameState"], r["away"]) for r in out] == [
        (2026020428, "OFF", "Minnesota Wild"), (2026020429, "LIVE", "Vancouver Canucks")]


def test_scoreboard_route_on_for_a_past_date_is_the_same_csv_read_as_off(_isolated, fake_client, monkeypatch):
    _write_csv(_isolated)
    with patch.object(nhl_bp, "central_today_iso", return_value="2026-11-30"):
        off = nhl_bp._load_scoreboard_rows(DATE)
        monkeypatch.setenv(ws.DISK_ONLY_ENV, "on")
        on = nhl_bp._load_scoreboard_rows(DATE)
    assert off == on and fake_client.made == 0


def test_scoreboard_route_reachability_off_differs_from_on(_isolated, fake_client, monkeypatch):
    _write_csv(_isolated)
    _write_tick(at=datetime.now(timezone.utc))
    with patch.object(nhl_bp, "central_today_iso", return_value=DATE):
        off = nhl_bp._load_scoreboard_rows(DATE)
        monkeypatch.setenv(ws.DISK_ONLY_ENV, "on")
        on = nhl_bp._load_scoreboard_rows(DATE)
    assert off != on


# --- the live lens (nhl/live_lens.py) -------------------------------------------------------------------

def test_live_lens_scoreboard_off_fetches_on_reads_disk(_isolated, fake_client, monkeypatch):
    _write_csv(_isolated)
    _write_tick(at=datetime.now(timezone.utc))
    with patch.object(live_lens, "central_today_iso", return_value=DATE):
        off = live_lens._load_scoreboard_index(DATE)
        assert fake_client.made == 1
        monkeypatch.setenv(ws.DISK_ONLY_ENV, "on")
        on = live_lens._load_scoreboard_index(DATE)
    assert fake_client.made == 1
    assert on[("vancouver canucks", "boston bruins")]["gameState"] == "LIVE"
    assert on[("vancouver canucks", "boston bruins")]["period"] == 2
    assert off[("vancouver canucks", "boston bruins")]["period"] == 1


def test_live_lens_game_payload_on_drops_the_boxscore_call(monkeypatch):
    calls: list[str] = []
    game = {"gamePk": "2", "away": {"name": "Vancouver Canucks"}, "home": {"name": "Boston Bruins"}}
    row = ws.scoreboard_row_from_score_game(GAME_BOS, DATE, FULL_NAMES[2026020429])
    with patch.object(live_lens, "central_today_iso", return_value=DATE), \
         patch.object(live_lens, "_official_boxscore_payload", side_effect=lambda pk: calls.append(pk)):
        off = live_lens._live_game_payload(game, scoreboard_row=row, selected_date=DATE)
        monkeypatch.setenv(ws.DISK_ONLY_ENV, "on")
        on = live_lens._live_game_payload(game, scoreboard_row=row, selected_date=DATE)
    assert calls == ["2"]  # off: the row-counter fetch; on: none
    assert off == on  # that fetch never returned data, so the payload is unchanged
    assert (on["gameState"], on["period"], on["clock"]) == ("LIVE", 2, "12:34")


# --- the worker tick (nhl/live_resim.py build_live_lens_snapshot) ---------------------------------------

def _tick(monkeypatch, *, fetched=(GAME_CHI, GAME_BOS), budget_seconds=1.0, **kwargs):
    monkeypatch.setattr(LR, "fetch_score_rows", lambda d, **kw: [copy.deepcopy(g) for g in fetched])
    return LR.build_live_lens_snapshot(DATE, sims=10, budget_seconds=budget_seconds, slate_features=[],
                                       player_stats_fetch_json=lambda url: {}, **kwargs)


def test_tick_off_writes_nothing(monkeypatch):
    snap = _tick(monkeypatch)
    assert snap["coverage"]["slateRows"] == 2
    assert not ws.web_scoreboard_path().exists()


def test_tick_on_writes_the_rows_it_fetched(monkeypatch, capsys):
    monkeypatch.setenv(ws.WRITE_ENV, "on")
    off_monkey = _tick(monkeypatch)
    rows = ws.read_web_scoreboard(DATE)
    assert [(r["gamePk"], r["gameState"], r["clock"]) for r in rows] == [
        (2026020428, "OFF", "00:00"), (2026020429, "LIVE", "12:34")]
    assert "WEB_SCOREBOARD_WRITTEN date=2026-11-29 rows=2 live=1" in capsys.readouterr().out
    assert off_monkey["coverage"]["slateRows"] == 2


def test_tick_snapshot_is_the_same_with_the_switch_on(monkeypatch):
    """The write rides the tick; it changes nothing the tick publishes (generatedAt and timing aside)."""
    def _strip(s):
        return {k: v for k, v in s.items() if k not in {"generatedAt", "elapsedSeconds"}}
    # NO WALL-CLOCK BUDGET HERE (flaked once on CI, 2026-12-07): with 1 s, a slow runner can exhaust the budget on one
    # tick and not the other, so the two snapshots differ in which games were re-simmed, not in anything the switch
    # does. A budget no run can reach makes both ticks sim every game; the comparison is then about the switch alone.
    off = _tick(monkeypatch, budget_seconds=1e9)
    monkeypatch.setenv(ws.WRITE_ENV, "on")
    on = _tick(monkeypatch, budget_seconds=1e9)
    assert off["coverage"] == on["coverage"]  # same games simmed: neither tick ran out of budget
    for snap in (off, on):
        for game in snap["games"]:
            for lane in game["gameLens"]:
                lane.pop("liveStateAsOf", None)
    assert _strip(off) == _strip(on)


def test_tick_on_with_injected_rows_writes_nothing(monkeypatch):
    monkeypatch.setenv(ws.WRITE_ENV, "on")
    LR.build_live_lens_snapshot(DATE, sims=10, budget_seconds=1.0, score_rows=[GAME_CHI], slate_features=[])
    assert not ws.web_scoreboard_path().exists()


def test_tick_on_with_a_failed_fetch_keeps_the_last_file(monkeypatch):
    monkeypatch.setenv(ws.WRITE_ENV, "on")

    def _fail(d, **kw):
        raise LR.NhlSlateFetchFailed("HTTPError 503")

    monkeypatch.setattr(LR, "fetch_score_rows", _fail)
    snap = LR.build_live_lens_snapshot(DATE, sims=10, budget_seconds=1.0, slate_features=[],
                                       player_stats_fetch_json=lambda url: {})
    assert snap["coverage"]["slateError"]
    assert not ws.web_scoreboard_path().exists()


def test_tick_on_a_failing_write_is_one_log_line_and_the_tick_goes_on(monkeypatch, capsys):
    monkeypatch.setenv(ws.WRITE_ENV, "on")

    def _boom(*a, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(ws, "write_web_scoreboard", _boom)
    snap = _tick(monkeypatch)
    assert snap["coverage"]["slateRows"] == 2 and len(snap["games"]) == 2
    assert "WEB_SCOREBOARD_WRITE_FAILED date=2026-11-29 OSError: disk full" in capsys.readouterr().out


def test_tick_reachability_off_differs_from_on(monkeypatch):
    _tick(monkeypatch)
    off_exists = ws.web_scoreboard_path().exists()
    monkeypatch.setenv(ws.WRITE_ENV, "on")
    _tick(monkeypatch)
    assert off_exists is False and ws.web_scoreboard_path().exists() is True
