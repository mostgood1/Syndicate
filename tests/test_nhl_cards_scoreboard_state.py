"""NHL cards carry each game's real state and start time from the scoreboard snapshot (lane nhl-cards-game-state, #877).

Measured 2026-11-29 23:05:42Z on the fleet, read-only. `/nhl/api/cards` served `status: "Scheduled"` for MIN @ CHI
(final 3-2) and VAN @ BOS (live). The page showed "PUCK DROP 11/28, 6:00 PM CST" for both, plus a stale "FUT" badge.
The snapshot below is that day's, row for row in the columns `local_nhl_odds.write_scoreboard_snapshot` writes
(`gameState`, `gameDate`). The bundle join read `game_state` / `scheduled_start_utc`, which are never there, and the
API cards never joined the snapshot at all.

Behind `SYNDICATE_NHL_CARDS_SCOREBOARD_STATE` (absent = today). The off tests pin today's output; the
reachability test is `off != on` on the same files.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from syndicate.features.nhl import cards

DATE = "2026-11-29"
ENV = cards.NHL_CARDS_SCOREBOARD_STATE_ENV

_PRED_HEADER = "date,home,away,proj_home_goals,proj_away_goals,model_total,model_spread,p_home_ml,p_away_ml\n"
_PRED_ROWS = [
    (DATE, "Chicago Blackhawks", "Minnesota Wild", "2.73", "3.29", "6.02", "-0.56", "0.45", "0.55"),
    (DATE, "Boston Bruins", "Vancouver Canucks", "3.66", "2.59", "6.25", "1.08", "0.62", "0.38"),
    (DATE, "Pittsburgh Penguins", "New York Rangers", "3.1", "3.0", "6.1", "0.1", "0.51", "0.49"),  # not in the snapshot
]

_SNAP_HEADER = ("gamePk,gameDate,home,away,home_abbr,away_abbr,home_goals,away_goals,gameState,period,clock,"
                "home_team,away_team,market_type,entity,line,market_id\n")
_SNAP_ROWS = [  # the fleet's 2026-11-29 snapshot as written at 22:54:17Z
    "2026020428,2026-11-29T19:00:00Z,Chicago Blackhawks,Minnesota Wild,CHI,MIN,3.0,2.0,OFF,3,,Chicago Blackhawks,"
    "Minnesota Wild,scoreboard,GAME,5.0,NHL:2026-11-29:MIN@CHI:scoreboard:game:5",
    "2026020429,2026-11-29T22:00:00Z,Boston Bruins,Vancouver Canucks,BOS,VAN,2.0,0.0,LIVE,1,,Boston Bruins,"
    "Vancouver Canucks,scoreboard,GAME,2.0,NHL:2026-11-29:VAN@BOS:scoreboard:game:2",
]


MEASURED_AT = datetime(2026, 11, 29, 23, 10, 53, tzinfo=timezone.utc)   # when the fixture snapshot was read


@pytest.fixture(autouse=True)
def _pin_clock(monkeypatch):
    """The stale-live rule reads the clock; pin it to the fixture's own read time so a LIVE row stays live."""
    monkeypatch.setattr(cards, "_now_utc", lambda: MEASURED_AT)


def _write(root: Path, *, snap_rows: list[str] | None = None, pred_rows=None) -> None:
    rows = _PRED_ROWS if pred_rows is None else pred_rows
    (root / f"predictions_{DATE}.csv").write_text(_PRED_HEADER + "".join(",".join(r) + "\n" for r in rows), encoding="utf-8")
    snap = _SNAP_ROWS if snap_rows is None else snap_rows
    if snap is not False:
        (root / "scoreboard").mkdir(exist_ok=True)
        (root / "scoreboard" / f"{DATE}.csv").write_text(_SNAP_HEADER + "".join(r + "\n" for r in snap), encoding="utf-8")


def _patched(root: Path):
    return (
        patch.object(cards, "processed_path", side_effect=lambda *parts: root.joinpath(*parts)),
        patch.object(cards, "scoreboard_snapshot_path", side_effect=lambda d: root / "scoreboard" / f"{d}.csv"),
        patch.object(cards, "source_available_dates", return_value=[DATE]),
    )


def _context(root: Path, monkeypatch, value: str | None) -> dict:
    if value is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, value)
    p1, p2, p3 = _patched(root)
    with p1, p2, p3:
        return cards.build_cards_page_context(DATE)


def _bundle(root: Path, monkeypatch, value: str | None) -> list[dict]:
    if value is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, value)
    p1, p2, p3 = _patched(root)
    with p1, p2, p3:
        rows, _ = cards._prediction_bundle_rows(DATE)
    return rows


def _by_teams(games: list[dict]) -> dict[tuple[str, str], dict]:
    return {(g.get("away_name") or g.get("away"), g.get("home_name") or g.get("home")): g for g in games}


@pytest.mark.parametrize("value,expected", [(None, False), ("", False), ("off", False), ("0", False), ("no", False),
                                            ("on", True), ("1", True), ("true", True), ("YES", True), (" On ", True)])
def test_the_switch_reads_only_explicit_on_values(value, expected):
    env = {} if value is None else {ENV: value}
    assert cards.cards_scoreboard_state_enabled(env) is expected


def test_off_is_today_the_join_is_never_called_and_the_cards_still_say_scheduled(tmp_path, monkeypatch):
    _write(tmp_path)

    def _boom(*_a, **_k):
        raise AssertionError("_apply_scoreboard_state ran with the switch off")

    monkeypatch.setattr(cards, "_apply_scoreboard_state", _boom)
    ctx = _context(tmp_path, monkeypatch, None)
    games = _by_teams(ctx["games"])
    assert games[("Minnesota Wild", "Chicago Blackhawks")]["status"] == "Scheduled"
    assert games[("Vancouver Canucks", "Boston Bruins")]["shared_is_live"] is False
    assert [item["status"] for item in ctx["scoreboard_items"]] == ["Scheduled", "Scheduled", "Scheduled"]


def test_on_a_final_game_reads_final_with_its_score_and_real_start(tmp_path, monkeypatch):
    _write(tmp_path)
    game = _by_teams(_context(tmp_path, monkeypatch, "on")["games"])[("Minnesota Wild", "Chicago Blackhawks")]
    assert game["status"] == "Final"
    assert game["detail"] == "Final"
    assert game["live_state"]["final"] is True and game["live_state"]["in_progress"] is False
    assert game["shared_game_state"]["final"] is True and game["shared_is_live"] is False
    assert (game["away"]["score"], game["home"]["score"]) == (2.0, 3.0)
    assert game["startTime"] == "2026-11-29T19:00:00Z"
    assert game["odds"]["commence_time"] == "2026-11-29T19:00:00Z"
    assert game["shared_game_state"]["startTime"] == "2026-11-29T19:00:00Z"


def test_on_a_live_game_reads_live_and_is_live_through_the_board_contract(tmp_path, monkeypatch):
    _write(tmp_path)
    ctx = _context(tmp_path, monkeypatch, "on")
    game = _by_teams(ctx["games"])[("Vancouver Canucks", "Boston Bruins")]
    assert game["status"] == "Live"
    assert game["detail"] == "P1"
    assert game["live_state"]["in_progress"] is True and game["live_state"]["period"] == "1"
    assert game["shared_game_state"]["live"] is True and game["shared_is_live"] is True
    assert [item["status"] for item in ctx["scoreboard_items"]][:2] == ["Final", "P1"]


def test_reachability_off_differs_from_on_on_the_same_files(tmp_path, monkeypatch):
    _write(tmp_path)
    off = _context(tmp_path, monkeypatch, None)
    on = _context(tmp_path, monkeypatch, "on")
    assert [g["status"] for g in off["games"]] == ["Scheduled", "Scheduled", "Scheduled"]
    assert [g["status"] for g in on["games"]] == ["Final", "Live", "Scheduled"]


def test_on_leaves_game_identity_and_an_unmatched_game_alone(tmp_path, monkeypatch):
    _write(tmp_path)
    off = _by_teams(_context(tmp_path, monkeypatch, None)["games"])
    on = _by_teams(_context(tmp_path, monkeypatch, "on")["games"])
    assert [on[k]["gamePk"] for k in on] == [off[k]["gamePk"] for k in off]   # the board's identity is untouched
    unmatched = ("New York Rangers", "Pittsburgh Penguins")
    assert on[unmatched] == off[unmatched]


def test_on_with_no_snapshot_is_a_no_op(tmp_path, monkeypatch):
    _write(tmp_path, snap_rows=False)
    off = _context(tmp_path, monkeypatch, None)
    on = _context(tmp_path, monkeypatch, "on")
    assert on["games"] == off["games"]


def test_the_writers_midnight_placeholder_is_not_a_start_time(tmp_path, monkeypatch):
    snap = [_SNAP_ROWS[1].replace("2026-11-29T22:00:00Z", f"{DATE}T00:00:00Z")]
    _write(tmp_path, snap_rows=snap)
    game = _by_teams(_context(tmp_path, monkeypatch, "on")["games"])[("Vancouver Canucks", "Boston Bruins")]
    assert game["status"] == "Live"
    assert "startTime" not in game
    rows = _by_teams(_bundle(tmp_path, monkeypatch, "on"))
    assert rows[("Vancouver Canucks", "Boston Bruins")]["start_time_utc"] == DATE


def test_a_future_game_stays_scheduled_and_keeps_its_detail(tmp_path, monkeypatch):
    snap = [_SNAP_ROWS[1].replace("2026-11-29T22:00:00Z", "2099-01-01T00:30:00Z").replace(",LIVE,1,", ",FUT,,")
            .replace(",2.0,0.0,", ",,,")]
    _write(tmp_path, snap_rows=snap)
    off = _by_teams(_context(tmp_path, monkeypatch, None)["games"])[("Vancouver Canucks", "Boston Bruins")]
    on = _by_teams(_context(tmp_path, monkeypatch, "on")["games"])[("Vancouver Canucks", "Boston Bruins")]
    assert on["status"] == "Scheduled" and on["detail"] == off["detail"]
    assert on["shared_is_live"] is False and on["startTime"] == "2099-01-01T00:30:00Z"
    assert "score" not in on["away"]


def test_a_renamed_team_still_matches_on_its_tri_code(tmp_path, monkeypatch):
    snap = [_SNAP_ROWS[0].replace("Chicago Blackhawks", "Chicago Black Hawks")]
    _write(tmp_path, snap_rows=snap)
    game = _by_teams(_context(tmp_path, monkeypatch, "on")["games"])[("Minnesota Wild", "Chicago Blackhawks")]
    assert game["status"] == "Final"


def test_bundle_off_is_today_fut_and_a_date_only_start(tmp_path, monkeypatch):
    _write(tmp_path)
    rows = _by_teams(_bundle(tmp_path, monkeypatch, None))
    live = rows[("Vancouver Canucks", "Boston Bruins")]
    assert live["game_state"] == "FUT"
    assert live["start_time_utc"] == DATE and live["scheduled_start_utc"] == DATE
    assert live["gamePk"] == "2026020429"                       # the join already matched; only the names were wrong


def test_bundle_on_reads_the_snapshots_own_column_names(tmp_path, monkeypatch):
    _write(tmp_path)
    off = _by_teams(_bundle(tmp_path, monkeypatch, None))
    on = _by_teams(_bundle(tmp_path, monkeypatch, "on"))
    final, live = on[("Minnesota Wild", "Chicago Blackhawks")], on[("Vancouver Canucks", "Boston Bruins")]
    assert (final["game_state"], live["game_state"]) == ("OFF", "LIVE")
    assert final["start_time_utc"] == "2026-11-29T19:00:00Z" and final["scheduled_start_utc"] == "2026-11-29T19:00:00Z"
    assert live["start_time_utc"] == "2026-11-29T22:00:00Z"
    unmatched = ("New York Rangers", "Pittsburgh Penguins")
    assert on[unmatched] == off[unmatched]
    changed = {k for k in on[("Vancouver Canucks", "Boston Bruins")] if on[("Vancouver Canucks", "Boston Bruins")][k] != off[("Vancouver Canucks", "Boston Bruins")][k]}
    assert changed == {"game_state", "start_time_utc", "scheduled_start_utc"}


def test_off_bundle_and_context_do_not_depend_on_the_join_helpers(tmp_path, monkeypatch):
    """Off must be byte-for-byte today: the same output whether or not the new helpers exist."""
    _write(tmp_path)
    ctx_off = copy.deepcopy(_context(tmp_path, monkeypatch, None))
    rows_off = copy.deepcopy(_bundle(tmp_path, monkeypatch, None))
    for name in ("_scoreboard_start_utc", "_scoreboard_game_state", "_scoreboard_effective_state", "_scoreboard_stale_live"):
        monkeypatch.setattr(cards, name, lambda *_a, **_k: (_ for _ in ()).throw(AssertionError(name)))
    assert _context(tmp_path, monkeypatch, None) == ctx_off
    assert _bundle(tmp_path, monkeypatch, None) == rows_off


# ---- follow-up (findings section 7): a past date's snapshot freezes at its last write ----------------------------

def test_a_live_state_frozen_long_past_its_start_reads_final_with_no_score(tmp_path, monkeypatch):
    """11-28's last write (05:42:17Z 11-29) left a 03:00Z game at CRIT. Read the next morning, it is over."""
    _write(tmp_path)
    monkeypatch.setattr(cards, "_now_utc", lambda: datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc))
    game = _by_teams(_context(tmp_path, monkeypatch, "on")["games"])[("Vancouver Canucks", "Boston Bruins")]
    assert game["status"] == "Final" and game["detail"] == "Final"
    assert game["live_state"]["final"] is True and game["live_state"]["in_progress"] is False
    assert game["live_state"]["stale_snapshot_state"] == "LIVE"
    assert game["live_state"]["away_pts"] is None and "score" not in game["away"]   # a frozen 0-2 is not the final
    assert game["shared_is_live"] is False and game["shared_game_state"]["final"] is True
    rows = _by_teams(_bundle(tmp_path, monkeypatch, "on"))
    assert rows[("Vancouver Canucks", "Boston Bruins")]["game_state"] == "OFF"


def test_the_stale_rule_waits_eight_hours_and_never_touches_off_or_fut(tmp_path, monkeypatch):
    _write(tmp_path)
    start = datetime(2026, 11, 29, 22, 0, tzinfo=timezone.utc)
    for hours, expected in ((7.9, "Live"), (8.0, "Final")):
        monkeypatch.setattr(cards, "_now_utc", lambda h=hours: start + timedelta(hours=h))
        game = _by_teams(_context(tmp_path, monkeypatch, "on")["games"])[("Vancouver Canucks", "Boston Bruins")]
        assert game["status"] == expected, (hours, game["status"])
    final = _by_teams(_context(tmp_path, monkeypatch, "on")["games"])[("Minnesota Wild", "Chicago Blackhawks")]
    assert (final["away"]["score"], final["home"]["score"]) == (2.0, 3.0)      # a real OFF keeps its score
    assert "stale_snapshot_state" not in final["live_state"]


def test_the_stale_rule_is_off_with_the_switch(tmp_path, monkeypatch):
    _write(tmp_path)
    monkeypatch.setattr(cards, "_now_utc", lambda: datetime(2026, 12, 5, tzinfo=timezone.utc))
    games = _by_teams(_context(tmp_path, monkeypatch, None)["games"])
    assert games[("Vancouver Canucks", "Boston Bruins")]["status"] == "Scheduled"
    assert "live_state" not in games[("Vancouver Canucks", "Boston Bruins")]
