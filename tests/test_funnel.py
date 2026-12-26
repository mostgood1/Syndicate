"""The funnel at the front of Ask: read-only, default off, honest when the stages are empty or the list is old."""
import json
import time
from datetime import datetime, timezone

import pytest

from syndicate.features.scenario import funnel as F


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _line(key="k1", stage="all", **kw):
    d = {"key": key, "game_key": "nba|2026-12-26|a@b", "sport": "nba", "phase": "pregame", "type": "game", "market": "h2h",
         "side": "home", "label": "B to win", "stage": stage, "p_market": 0.6, "p_use": 0.6, "best_price": -150,
         "best_book": "fanduel", "reason_code": "no_proven_signal", "signals": [], "missing": [], "drop_if": [{"condition": "quote_older_than_s", "value": 1800}], "prices": []}
    d.update(kw)
    return d


@pytest.fixture
def root(tmp_path):
    ss = tmp_path / "signal_score"
    (ss / "games").mkdir(parents=True)
    now = time.time()
    (ss / "counts.json").write_text(json.dumps({"updated_at": _iso(now - 5), "proven": {"any": False}, "reason_text": {"no_proven_signal": "No signal is proven yet."},
        "stages": [{"sport": "nba", "phase": "pregame", "type": "game", "all_lines": 10, "with_sim": 10, "eligible": 10, "opportunity": 0, "place": 0,
                    "blocked": {"opportunity": "no_proven_signal", "place": "no_opportunity"}}]}))
    (ss / "top.json").write_text(json.dumps({"updated_at": _iso(now - 5), "lists": [{"sport": "nba", "phase": "pregame", "type": "game", "stage": "all", "items": [_line()]}]}))
    (ss / "games" / "g.json").write_text(json.dumps({"lines": [_line()]}))
    (tmp_path / "scenario").mkdir()
    return tmp_path


def test_off_by_default_and_switch(root, monkeypatch):
    monkeypatch.delenv("SYNDICATE_ASK_FUNNEL", raising=False)
    assert not F.enabled(root)
    (root / "scenario" / "ask_funnel.json").write_text('{"on": true}')
    assert F.enabled(root)


def test_age_phrase_units():
    assert F.age_phrase(30) == "30 seconds old"
    assert F.age_phrase(600) == "10 minutes old"
    assert F.age_phrase(7200) == "2 hours old"
    assert F.age_phrase(86400 * 3) == "3 days old"


def test_overview_three_stages_and_empty_reason(root):
    r = F.overview(root, None, None, None)
    assert [f["stage"] for f in r["funnel"]] == ["all", "opportunity", "place"]
    assert r["funnel"][0]["n"] == 10 and r["funnel"][1]["n"] == 0
    assert r["unproven"] is True
    assert r["why_empty"]["opportunity"]
    assert "Opportunity" in r["why_empty"]["place"]


def test_overview_without_files_is_unavailable(tmp_path):
    assert not F.overview(tmp_path, None, None, None).get("available")


def test_stale_list_is_flagged(root):
    old = time.time() - 4000
    p = root / "signal_score" / "counts.json"
    d = json.loads(p.read_text()); d["updated_at"] = _iso(old); p.write_text(json.dumps(d))
    assert F.overview(root, None, None, None)["stale"] is True


def test_bet_blocks_lead_with_reason_and_offer_why_not_place(root):
    line = F.find_line(root, "k1", "g")
    assert line is None or line["key"] == "k1"
    line = _line()
    blocks = F.bet_blocks(line, unproven=True)
    assert "Unproven" in blocks[0]["text"]
    assert blocks[-1]["type"] == "buttons"
    assert any("older than 30 minutes" in b.get("text", "") for b in blocks)


def test_why_not_place_names_the_reason():
    out = F.why_not_place(_line())
    assert out[0]["text"].startswith("B to win")


def test_routes_off_then_on(root, monkeypatch):
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(root))
    monkeypatch.delenv("SYNDICATE_ASK_FUNNEL", raising=False)
    c = app.test_client()
    assert c.get("/api/ask/funnel").get_json()["enabled"] is False
    (root / "scenario" / "ask_funnel.json").write_text('{"on": true}')
    r = c.get("/api/ask/funnel").get_json()
    assert r["enabled"] and r["funnel"][0]["n"] == 10
    b = c.get("/api/ask/funnel/bet?key=k1&game_key=g").get_json()
    assert b["blocks"]
    w = c.get("/api/ask/funnel/bet?key=k1&game_key=g&why=place").get_json()
    assert w["blocks"][0]["type"] == "text"
