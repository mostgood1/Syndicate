"""The NHL live-lens page links each game by its real NHL id (#877 follow-up, lane nhl-cards-game-state, findings s6).

Measured 2026-11-29 23:52:34Z: the served `/nhl/live-lens` linked "Open game detail" to `/nhl/game/1` and
`/nhl/game/2`. That route redirects to `/nhl/cards?gamePk=1`, whose cards carry the real ids (2026020428 / 2026020429),
so the link opened the slate with no game selected. The cards game's `gamePk` is a row counter; the matched scoreboard
row has the real id.

Behind `SYNDICATE_NHL_CARDS_SCOREBOARD_STATE` (absent = today). The API's live games (`_live_game_payload`) keep the
row counter on purpose: for today's date that function fetches the official boxscore by id INSIDE the web request, and a
real id would start one NHL API call per live game per poll (findings section 6).
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from syndicate.features.nhl import cards
from syndicate.features.nhl import live_lens

DATE = "2026-11-29"
ENV = cards.NHL_CARDS_SCOREBOARD_STATE_ENV

_PRED = ("date,home,away,proj_home_goals,proj_away_goals,model_total,model_spread,p_home_ml,p_away_ml\n"
         f"{DATE},Chicago Blackhawks,Minnesota Wild,2.73,3.29,6.02,-0.56,0.45,0.55\n"
         f"{DATE},Boston Bruins,Vancouver Canucks,3.66,2.59,6.25,1.08,0.62,0.38\n"
         f"{DATE},Pittsburgh Penguins,New York Rangers,3.1,3.0,6.1,0.1,0.51,0.49\n")
_SNAP = ("gamePk,gameDate,home,away,home_abbr,away_abbr,home_goals,away_goals,gameState,period,clock,home_team,away_team\n"
         "2026020428,2026-11-29T19:00:00Z,Chicago Blackhawks,Minnesota Wild,CHI,MIN,3.0,2.0,OFF,3,,Chicago Blackhawks,Minnesota Wild\n"
         "2026020429,2026-11-29T22:00:00Z,Boston Bruins,Vancouver Canucks,BOS,VAN,2.0,0.0,LIVE,2,,Boston Bruins,Vancouver Canucks\n")


def _page(root: Path, monkeypatch, value):
    if value is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, value)
    (root / f"predictions_{DATE}.csv").write_text(_PRED, encoding="utf-8")
    (root / "scoreboard").mkdir(exist_ok=True)
    (root / "scoreboard" / f"{DATE}.csv").write_text(_SNAP, encoding="utf-8")
    snap = lambda d: root / "scoreboard" / f"{d}.csv"
    with patch.object(cards, "processed_path", side_effect=lambda *parts: root.joinpath(*parts)), \
         patch.object(cards, "scoreboard_snapshot_path", side_effect=snap), \
         patch.object(cards, "source_available_dates", return_value=[DATE]), \
         patch.object(cards, "_now_utc", return_value=cards.datetime(2026, 11, 29, 23, 52, tzinfo=cards.timezone.utc)), \
         patch.object(live_lens, "scoreboard_snapshot_path", side_effect=snap), \
         patch.object(live_lens, "team_odds_snapshot_path", side_effect=lambda d: root / "no_odds" / f"{d}.csv"), \
         patch.object(live_lens, "central_today_iso", return_value="2099-01-01"), \
         patch.object(live_lens, "slate_summaries", return_value=[]):
        return live_lens.build_live_lens_page_context(DATE)


def _links(ctx) -> dict[str, str]:
    cards_ = ctx.get("rank_cards") or ctx.get("cards") or []
    return {c["title"]: c["href"] for c in cards_}


def test_off_is_today_the_links_carry_the_row_counter(tmp_path, monkeypatch):
    ctx = _page(tmp_path, monkeypatch, None)
    assert _links(ctx) == {
        "MIN @ CHI": f"/nhl/game/1?date={DATE}",
        "VAN @ BOS": f"/nhl/game/2?date={DATE}",
        "NYR @ PIT": f"/nhl/game/3?date={DATE}",
    }


def test_on_a_matched_game_links_by_its_real_nhl_id_and_an_unmatched_one_keeps_the_counter(tmp_path, monkeypatch):
    ctx = _page(tmp_path, monkeypatch, "on")
    assert _links(ctx) == {
        "MIN @ CHI": f"/nhl/game/2026020428?date={DATE}",
        "VAN @ BOS": f"/nhl/game/2026020429?date={DATE}",
        "NYR @ PIT": f"/nhl/game/3?date={DATE}",
    }


def test_the_api_live_games_keep_the_row_counter_so_no_boxscore_fetch_starts(tmp_path, monkeypatch):
    off = _page(tmp_path, monkeypatch, None)
    on = _page(tmp_path, monkeypatch, "on")
    assert [g.get("gamePk") for g in on["games"]] == [g.get("gamePk") for g in off["games"]] == ["1", "2", "3"]


def test_reachability_off_differs_from_on(tmp_path, monkeypatch):
    assert _links(_page(tmp_path, monkeypatch, None)) != _links(_page(tmp_path, monkeypatch, "on"))
