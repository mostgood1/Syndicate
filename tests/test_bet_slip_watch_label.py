"""The Bet slip 'Watch' line on college totals picks: display only, ON by default (off with 0/off/false/no), never removes a pick."""
import pathlib

from flask import Flask

from syndicate.blueprints.bet_slip import bet_slip_bp

TEMPLATES = pathlib.Path(__file__).resolve().parents[1] / "syndicate" / "templates"


def _page(monkeypatch, watch):
    monkeypatch.setenv("SYNDICATE_BET_SLIP", "on")
    if watch is None:
        monkeypatch.delenv("SYNDICATE_BET_SLIP_WATCH_LABEL", raising=False)
    else:
        monkeypatch.setenv("SYNDICATE_BET_SLIP_WATCH_LABEL", watch)
    app = Flask(__name__, template_folder=str(TEMPLATES))
    app.register_blueprint(bet_slip_bp)
    return app.test_client().get("/bet-slip").get_data(as_text=True)


def test_default_on_and_off_switch(monkeypatch):
    assert "const WATCH_ON = true;" in _page(monkeypatch, None)
    assert "const WATCH_ON = true;" in _page(monkeypatch, "on")
    for off in ("0", "off", "false", "no"):
        assert "const WATCH_ON = false;" in _page(monkeypatch, off)


def test_wording_and_yellow_match_the_rail(monkeypatch):
    html = _page(monkeypatch, None)
    assert "Watch: not proven at prices you can bet." in html            # the rail's LIVE_RAIL_WATCH_TEXT
    assert "color:#f5c84c; background:rgba(245,200,76,0.18)" in html     # the rail's yellow badge (board_cards.css edge-badge--yellow)


def test_only_the_three_college_totals_rules_and_nothing_is_hidden(monkeypatch):
    html = _page(monkeypatch, "on")
    assert 'const WATCH_RULES = ["L_ncaab_totals_first", "L_ncaab_totals_2h", "L_ncaaf_totals"];' in html
    assert "not proven at prices you can bet" in html
    # the line is added beside the pick, never instead of it
    assert "${watchHtml(p)}" in html and "picks.map((p) =>" in html and ".filter(" not in html.split("const WATCH_ON")[1].split("list.innerHTML")[0]
