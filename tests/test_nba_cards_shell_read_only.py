"""SYNDICATE_NBA_CARDS_SHELL_READ_ONLY (2026-12-10): `/nba` renders its shell from the cached context, uncopied."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import syndicate.blueprints.nba as nba_bp
import syndicate.features.nba.cards as nba_cards


@pytest.fixture()
def client():
    from syndicate.app import create_app

    return create_app().test_client()


def _wire(monkeypatch):
    seen = []

    def fake_build(selected_date, **kw):
        seen.append(nba_cards._CARDS_CONTEXT_READ_ONLY.get())
        return {"games": []}

    rendered = []

    def fake_render(name, **ctx):
        rendered.append((name, nba_cards._CARDS_CONTEXT_READ_ONLY.get()))
        return "ok"

    monkeypatch.setattr(nba_bp, "build_cards_page_context", fake_build)
    monkeypatch.setattr(nba_bp, "render_template", fake_render)
    monkeypatch.setattr(nba_bp.board_game_picks, "attach_board_picks", lambda ctx, sport: ctx)
    return seen, rendered


def test_off_by_default_copies_as_before(monkeypatch, client):
    monkeypatch.delenv("SYNDICATE_NBA_CARDS_SHELL_READ_ONLY", raising=False)
    seen, rendered = _wire(monkeypatch)
    assert client.get("/nba").status_code == 200
    assert seen == [False] and rendered == [("nba/cards_source.html", False)]


def test_on_reads_and_renders_inside_the_read_only_scope(monkeypatch, client):
    monkeypatch.setenv("SYNDICATE_NBA_CARDS_SHELL_READ_ONLY", "1")
    seen, rendered = _wire(monkeypatch)
    assert client.get("/nba").status_code == 200
    assert seen == [True] and rendered == [("nba/cards_source.html", True)]
    assert nba_cards._CARDS_CONTEXT_READ_ONLY.get() is False  # the scope is reset after the request


def test_board_client_keeps_its_copy_even_when_on(monkeypatch, client):
    monkeypatch.setenv("SYNDICATE_NBA_CARDS_SHELL_READ_ONLY", "1")
    seen, rendered = _wire(monkeypatch)
    assert client.get("/nba/cards?client=board").status_code == 200
    assert seen == [False] and rendered == [("shared/game_cards_board.html", False)]


def test_the_shell_template_never_writes_into_its_context():
    src = (Path(__file__).resolve().parents[1] / "syndicate/templates/nba/cards_source.html").read_text(encoding="utf-8")
    jinja = " ".join(re.findall(r"{[{%].*?[%}]}", src, flags=re.S))
    for bad in ("{% do", ".update(", ".append(", ".pop(", ".setdefault(", ".extend(", ".clear("):
        assert bad not in jinja, bad


def test_api_cards_on_never_writes_the_cached_games(monkeypatch, client):
    import copy

    cached = {"date": "2026-12-10", "games": [{"away_team": "A", "home_team": "B", "market_tiles": [{"label": "sim"}]}]}
    before = copy.deepcopy(cached)
    seen = []

    def fake_payload(selected_date, **kw):
        seen.append(nba_cards._CARDS_CONTEXT_READ_ONLY.get())
        return {"date": cached["date"], "games": cached["games"]}  # shares the cached games, as the real builder does

    def fake_attach(payload, sport):
        for g in payload["games"]:
            g["market_tiles"] = [{"label": "Board pick"}, *g["market_tiles"]]
            g["board_picks"] = []
        payload["board_view"] = {}
        return payload

    monkeypatch.setenv("SYNDICATE_NBA_CARDS_SHELL_READ_ONLY", "1")
    monkeypatch.setattr(nba_bp, "build_cards_api_payload", fake_payload)
    monkeypatch.setattr(nba_bp.board_game_picks, "attach_board_picks", fake_attach)
    body = client.get("/nba/api/cards").get_json()
    assert seen == [True]
    assert body["games"][0]["market_tiles"][0] == {"label": "Board pick"}
    assert cached == before
