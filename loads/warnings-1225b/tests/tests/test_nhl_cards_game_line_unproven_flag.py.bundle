from syndicate.blueprints import nhl


def test_flag_on_by_default_and_off_key(monkeypatch):
    monkeypatch.delenv(nhl.NHL_GAME_LINE_UNPROVEN_ENV, raising=False)
    assert nhl.nhl_game_line_unproven_enabled() is True
    for off in ("off", "0", "false", "no"):
        monkeypatch.setenv(nhl.NHL_GAME_LINE_UNPROVEN_ENV, off)
        assert nhl.nhl_game_line_unproven_enabled() is False


def test_cards_template_carries_the_flag_and_tag():
    t = open("syndicate/templates/nhl/cards_source.html", encoding="utf-8").read()
    assert "window.__GAME_LINE_UNPROVEN__" in t and t.count("${unprovenTag}") == 3
