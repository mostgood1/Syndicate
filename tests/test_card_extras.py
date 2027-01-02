"""card_extras: team-trends and the game page's facts are ADDED to an available card, and a missing or broken file never breaks it."""
import json

from syndicate.features.scenario import card_extras as CX


def _root(tmp_path, trends=None, board=True):
    sc = tmp_path / "scenario"
    (sc / "team_trends").mkdir(parents=True)
    if board:
        (sc / "slate_board_nba.json").write_text(json.dumps({"games": [{"id": "E1", "home_id": "30", "away_id": "5", "home": "Charlotte Hornets", "away": "Cleveland Cavaliers", "start": "2027-01-02T18:00Z"}]}))
    if trends is not None:
        (sc / "team_trends" / "team_trends_nba.json").write_text(trends if isinstance(trends, str) else json.dumps(trends))
    return tmp_path


DOC = {"built_ok": True, "built_at": "2027-01-02T04:00:00Z", "teams": {"30": {"name": "Charlotte Hornets", "n_games": 34}, "5": {"name": "Cleveland Cavaliers", "n_games": 33}},
       "today": [{"espn_event_id": "E1", "home_id": "30", "away_id": "5", "h2h": {"this_season": {"w": 1, "l": 0}}}]}


def test_trends_are_attached_by_espn_team_id_and_event(tmp_path, monkeypatch):
    monkeypatch.setattr(CX, "_page_facts", lambda *a, **k: None)
    card = CX.attach({"available": True, "game": {}}, "nba", _root(tmp_path, DOC), "E1")
    assert card["trends"]["home"]["name"] == "Charlotte Hornets" and card["trends"]["away"]["n_games"] == 33
    assert card["trends"]["today"]["h2h"]["this_season"] == {"w": 1, "l": 0} and card["trends"]["built_ok"] is True
    assert "page" not in card


def test_a_missing_or_broken_file_leaves_the_card_as_it_was(tmp_path, monkeypatch):
    monkeypatch.setattr(CX, "_page_facts", lambda *a, **k: None)
    for root in (_root(tmp_path / "a", None), _root(tmp_path / "b", "{not json"), _root(tmp_path / "c", DOC, board=False)):
        card = CX.attach({"available": True, "n": 1}, "nba", root, "E1")
        assert card == {"available": True, "n": 1}


def test_an_unavailable_card_is_not_touched_and_a_failing_builder_never_raises(tmp_path, monkeypatch):
    root = _root(tmp_path, DOC)
    off = {"available": False}
    assert CX.attach(off, "nba", root, "E1") == {"available": False}

    def boom(*a, **k):
        raise RuntimeError("game page builder broke")
    monkeypatch.setattr(CX, "page_facts", boom)
    card = CX.attach({"available": True}, "nba", root, "E1")
    assert "trends" in card and "page" not in card            # trends still arrive; the broken extra is skipped


def test_page_facts_come_from_the_game_pages_own_builder(tmp_path, monkeypatch):
    from syndicate.features.shared import game_page as gp
    root = _root(tmp_path, DOC)
    monkeypatch.setattr(gp, "shared_projection", lambda *a, **k: {})
    monkeypatch.setattr(gp, "build", lambda sport, eid, root, **k: {"available": True, "ours": {"available": True, "total": {"text": "217.5"}}, "gap_note": "A big gap", "avail": {"teams": []}, "college": {"shape": {"x": 1}}})
    out = CX.page_facts(root, "nba", "E1", 0.0)
    assert out == {"ours": {"available": True, "total": {"text": "217.5"}}, "gap_note": "A big gap", "avail": {"teams": []}, "shape": {"x": 1}}
    assert CX.page_facts(root, "soccer", "E1", 0.0) is None          # soccer has no game-page builder wired here


def test_page_facts_are_cached_for_twenty_seconds(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(CX, "_page_facts", lambda *a, **k: calls.append(1) or {"ours": {"n": len(calls)}})
    CX._PAGE.clear()
    root = _root(tmp_path, DOC)
    first = CX.page_facts(root, "nba", "E1", 100.0)
    assert CX.page_facts(root, "nba", "E1", 110.0) == first and len(calls) == 1      # inside 20 s: no second build
    assert CX.page_facts(root, "nba", "E1", 125.0) != first and len(calls) == 2      # past it: built again
