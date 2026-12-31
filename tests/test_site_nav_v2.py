"""The new top menu (display only): Home, Games, Board, Syndicate, My bets, Cheat Sheets.

Old links must keep working: every sport page, the Betting Board, Portfolio and Cheat Sheets are all
still one tap away, and `SYNDICATE_NAV_V2=off` brings the old menu back.
"""
from __future__ import annotations

import re

import pytest


@pytest.fixture()
def client():
    from syndicate.app import app

    app.config.update(TESTING=True)
    return app.test_client()


def _nav(html: str) -> str:
    m = re.search(r"<nav class=\"site-nav[\s\S]*?</nav>", html)
    assert m, "no site menu on the page"
    return m.group(0)


def test_new_menu_has_the_six_items_in_order(client):
    nav = _nav(client.get("/market-board").get_data(as_text=True))
    labels = re.findall(r"<(?:a|button)\b[^>]*>(Home|Games|Board|Syndicate|My bets|Cheat Sheets)(?: &#9662;)?</", nav)
    assert labels == ["Home", "Games", "Board", "Syndicate", "My bets", "Cheat Sheets"]


def test_every_old_destination_is_still_linked(client):
    nav = _nav(client.get("/market-board").get_data(as_text=True))
    for href in ('href="/"', 'href="/market-board', 'href="/ask"', 'href="/cheatsheets', 'href="/portfolio"'):
        assert href in nav, href
    from syndicate.app import app

    for sport in app.config["SYNDICATE_SPORTS"]:
        assert f'href="/{sport["slug"]}' in nav, sport["slug"]


def test_date_is_kept_on_board_and_cheat_sheets(client):
    nav = _nav(client.get("/market-board?date=2026-12-31").get_data(as_text=True))
    assert 'href="/market-board?date=2026-12-31"' in nav
    assert 'href="/cheatsheets?date=2026-12-31"' in nav


def test_board_is_the_active_item_on_the_board_pages(client):
    nav = _nav(client.get("/market-board").get_data(as_text=True))
    board = re.search(r"<a class=\"[^\"]*\" href=\"/market-board[^\"]*\"[^>]*>Board</a>", nav)
    assert board and "cards-nav-pill--active" in board.group(0)


def test_the_switch_restores_the_old_menu(client, monkeypatch):
    monkeypatch.setenv("SYNDICATE_NAV_V2", "off")
    nav = _nav(client.get("/market-board").get_data(as_text=True))
    assert ">Betting Board<" in nav and ">Portfolio<" in nav
    assert "data-nav-v2" not in nav


def test_old_urls_still_answer(client):
    for path in ("/portfolio", "/cheatsheets", "/market-board", "/nba", "/ask"):
        assert client.get(path).status_code in (200, 302, 401, 403), path


def test_both_headers_render_the_same_new_menu():
    from flask import render_template_string

    from syndicate.app import app

    with app.test_request_context("/nhl"):
        base = render_template_string('{% extends "shared/base.html" %}')
        standalone = render_template_string('{% include "shared/_standalone_app_header.html" %}', active_sport_slug="nhl")
    want = ["Home", "Games", "Board", "Syndicate", "My bets", "Cheat Sheets"]
    for html in (base, standalone):
        nav = _nav(html)
        got = re.findall(r"<(?:a|button)\b[^>]*>(Home|Games|Board|Syndicate|My bets|Cheat Sheets)(?: &#9662;)?</", nav)
        assert got == want
        assert 'data-sport="nhl"' in nav
