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
         "side": "home", "label": "Boston Celtics to win", "stage": stage, "p_market": 0.6, "p_use": 0.6, "best_price": -150,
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
    assert out[0]["text"].startswith("Boston Celtics to win")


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


def _live_root(root):
    (root / "scenario" / "ask_funnel.json").write_text('{"on": true}')
    return root


def test_best_bets_answer_says_none_reached_place_and_that_it_is_unproven(root):
    r = _live_root(root)
    out = F.answer(r, "what are the best nba bets")
    t = " ".join(b["text"] for b in out)
    assert "0 reached Opportunity" in t and "0 reached Place this bet" in t
    assert "not by an edge" in t and "none of this is a recommendation" in t
    assert "Celtics to win" in t


def test_is_x_good_at_a_price_uses_the_list_and_claims_no_edge(root):
    r = _live_root(root)
    out = F.answer(r, "is Celtics to win a good bet at -160")
    t = " ".join(b["text"] for b in out)
    assert "needs 62% to break even" in t and "no edge is proven" in t and "It is not on Place this bet" in t
    better = " ".join(b["text"] for b in F.answer(r, "is Celtics to win a good bet at +120"))
    assert "better price than any book" in better
    assert F.answer(r, "is Zzzz zzzz good at +120")[0]["text"].startswith("I can't find that")


def test_parlay_from_the_list_is_built_from_best_legs_and_never_ends_in_nothing_qualifies(root):
    r = _live_root(root)
    out = F.answer(r, "build a 3 leg parlay from the best scored legs")
    t = " ".join(b["text"] for b in out)
    assert "Closest I can build" in t and "not a recommendation" in t and "qualifies" not in t


def test_unrelated_questions_fall_through_and_off_means_off(root, monkeypatch):
    r = _live_root(root)
    assert F.answer(r, "who wins the bears game") is None
    (r / "scenario" / "ask_funnel.json").write_text('{"on": false}')
    monkeypatch.delenv("SYNDICATE_ASK_FUNNEL", raising=False)
    assert F.answer(r, "what are the best bets") is None


def test_record_placed_ask_writes_one_row_with_an_ask_id_and_refuses_bad_input(tmp_path):
    from syndicate.features import prediction_ledger as pl
    from syndicate.features.shared import ask_bets as AB
    path = tmp_path / "ledger.json"
    AB.record_placed_ask(sport="nba", market="h2h", selection="Boston Celtics to win", price=-110, stake=20, book="DraftKings", ref="r1", line_key="k1", game_key="g",
                         stage="all", p_use=0.6, ledger_path=path)
    AB.record_placed_ask(sport="nba", market="h2h", selection="Boston Celtics to win", price=-105, stake=20, book="draftkings", ref="r1", line_key="k1", ledger_path=path)   # same ref: replaces
    rows = pl.load_all_predictions(ledger_path=path)
    assert len(rows) == 1 and rows[0]["id"] == "ask:r1" and rows[0]["features_snapshot"]["source"] == "ask" and rows[0]["features_snapshot"]["line_key"] == "k1"
    assert rows[0]["stake"] == 20 and rows[0]["odds"] == -105 and rows[0]["bet_type"] == "straight"
    for bad in ({"price": 50, "stake": 20}, {"price": -110, "stake": 0}, {"price": -110, "stake": 20000}, {"price": -110, "stake": 20, "book": "nowhere"}):
        with pytest.raises(ValueError):
            AB.record_placed_ask(**{"sport": "nba", "market": "h2h", "selection": "x", "ledger_path": path, **bad})
    AB.record_placed_ask(sport="nfl", market="parlay", selection="3-leg", price=450, stake=10, ref="t1", boosted=True, joint_p=0.2, ledger_path=path,
                         legs=[{"pick_id": "p1", "sport": "nfl", "game_date": "2026-12-27", "american_price": -120}, {"pick_id": "p2", "sport": "nfl", "game_date": "2026-12-27"}])
    t = [r for r in pl.load_all_predictions(ledger_path=path) if r["id"] == "ask:t1"][0]
    assert t["bet_type"] == "parlay" and len(t["legs"]) == 2 and t["features_snapshot"]["boosted"] is True


def test_the_signal_scoring_grader_reads_what_ask_writes(tmp_path):
    from syndicate.features.shared import ask_bets as AB
    from syndicate.features.shared import ask_parlay_grade as G
    path = tmp_path / "ledger.json"
    AB.record_placed_ask(sport="nfl", market="parlay", selection="2-leg", price=300, stake=10, ref="t1", joint_p=0.3, ledger_path=path,
                         legs=[{"pick_id": "a", "sport": "nfl", "game_date": "2026-12-27", "american_price": -120, "result": "won"}, {"pick_id": "b", "sport": "nfl", "game_date": "2026-12-27", "result": "lost"}])
    g = G.grade_parlay(G.ask_records(ledger_path=path)[0])
    assert g["legs"] == 2 and g["legs_won"] == 1 and g["legs_lost"] == 1


def test_log_and_stage_routes(root, monkeypatch):
    from syndicate.app import app
    from syndicate.features import prediction_ledger as pl
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(root))
    monkeypatch.delenv("SYNDICATE_ASK_LOG_BETS", raising=False)
    (root / "scenario" / "ask_funnel.json").write_text('{"on": true}')
    c = app.test_client()
    body = {"key": "k1", "game_key": "g", "price": "-110", "stake": "20", "ref": "abc"}
    assert c.post("/api/ask/funnel/log", json=body).get_json()["enabled"] is False          # logging has its own switch
    (root / "scenario" / "ask_log_bets.json").write_text('{"on": true}')
    r = c.post("/api/ask/funnel/log", json=body).get_json()
    assert "Logged:" in r["blocks"][0]["text"] and "does not change what the app bets" in r["blocks"][0]["text"]
    rows = pl.load_all_predictions(ledger_path=__import__("syndicate.features.shared.ask_bets", fromlist=["x"]).ask_ledger_path())
    assert [x["id"] for x in rows] == ["ask:abc"] and rows[0]["features_snapshot"]["line_key"] == "k1" and rows[0]["stake"] == 20
    bad = c.post("/api/ask/funnel/log", json={**body, "price": "-50"}).get_json()
    assert "did not log it" in bad["blocks"][0]["text"]
    st = c.post("/api/ask/funnel/stages", json={"watch": [{"key": "k1", "game_key": "g"}, {"key": "nope", "game_key": "g"}]}).get_json()
    assert st["stages"]["k1"]["stage"] == "all" and "nope" not in st["stages"]


def test_cashout_and_hedge_rows_tell_the_true_result(tmp_path):
    from syndicate.features import prediction_ledger as pl
    from syndicate.features.shared import ask_bets as AB
    path = tmp_path / "ledger.json"
    AB.record_placed_ask(sport="nba", market="parlay", selection="3-leg", price=195, stake=125, ref="t9", ledger_path=path, joint_p=0.3, legs=[{"pick_id": "a"}, {"pick_id": "b"}])
    AB.record_hedge(ref="t9", n=1, side="under", line=18.5, player="Jokic", stake=200, price=-120, ledger_path=path)
    r = AB.record_cashout(ref="t9", amount=150, ledger_path=path)
    rows = {x["id"]: x for x in pl.load_all_predictions(ledger_path=path)}
    assert r["pnl"] == 25.0 and r["outcome"] == "win"
    assert rows["ask:t9"]["features_snapshot"]["exit"]["kind"] == "cashout" and rows["ask:t9"]["result"]["pnl"] == 25.0
    h = rows["ask:t9:h1"]
    assert h["features_snapshot"]["hedge_of"] == "ask:t9" and h["odds"] == -120 and h["stake"] == 200 and h["bet_type"] == "straight"
    with pytest.raises(ValueError):
        AB.record_cashout(ref="nope", amount=10, ledger_path=path)
    AB.record_placed_ask(sport="nba", market="parlay", selection="x", price=100, stake=50, ref="t10", ledger_path=path, legs=[{"pick_id": "a"}], joint_p=0.5)
    assert AB.record_cashout(ref="t10", amount=20, ledger_path=path)["outcome"] == "loss"


def test_rules_route_off_missing_and_present(root, monkeypatch):
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(root))
    monkeypatch.delenv("SYNDICATE_ASK_FUNNEL", raising=False)
    c = app.test_client()
    assert c.get("/api/ask/funnel/rules").get_json() == {"ok": True, "enabled": False}
    (root / "scenario" / "ask_funnel.json").write_text('{"on": true}')
    r = c.get("/api/ask/funnel/rules").get_json()
    assert r["enabled"] and r["available"] is False and r["message"] == "not available"
    doc = {"version": 3, "rules": [{"id": "r1", "text": "x"}]}
    (root / "signal_score" / "rules.json").write_text(json.dumps(doc))
    r = c.get("/api/ask/funnel/rules").get_json()
    assert r["available"] is True and r["rules"] == doc


def test_watch_stage_only_when_the_files_carry_it(root):
    ov = F.overview(root)
    assert [f["stage"] for f in ov["funnel"]] == ["all", "opportunity", "place"]
    cp = root / "signal_score" / "counts.json"
    c = json.loads(cp.read_text()); c["stages"][0]["watch"] = 3; cp.write_text(json.dumps(c))
    F._CACHE.clear()
    ov = F.overview(root)
    assert [f["stage"] for f in ov["funnel"]] == ["all", "opportunity", "place", "watch"]
    assert ov["funnel"][3]["n"] == 3 and ov["lists"]["watch"] == []
    blocks = F.bet_blocks(_line(stage="watch"))
    assert "Watch list" in blocks[0]["text"] or "Watch" in blocks[0]["text"]


def test_page_reads_past_the_top_rows_filters_and_caps(root, monkeypatch):
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(root))
    monkeypatch.delenv("SYNDICATE_ASK_FUNNEL", raising=False)
    c = app.test_client()
    assert c.get("/api/ask/funnel/list").get_json() == {"ok": True, "enabled": False}
    (root / "scenario" / "ask_funnel.json").write_text('{"on": true}')
    lines = [_line(key=f"p{i}", p_use=0.5 + i / 1000, type="prop" if i % 2 else "game", phase="live" if i % 3 == 0 else "pregame", sport="nba" if i < 30 else "nhl") for i in range(60)]
    (root / "signal_score" / "games" / "g2.json").write_text(json.dumps({"lines": lines}))
    F._CACHE.clear()
    r = c.get("/api/ask/funnel/list?limit=500").get_json()
    assert r["limit"] == 50 and r["total"] >= 60 and len(r["items"]) == 50 and r["items"][0]["p"] >= r["items"][1]["p"]
    r2 = c.get("/api/ask/funnel/list?limit=10&offset=55").get_json()
    assert r2["offset"] == 55 and len(r2["items"]) == r["total"] - 55 if r["total"] - 55 < 10 else len(r2["items"]) == 10
    only = c.get("/api/ask/funnel/list?sport=nhl&type=prop&phase=pregame&limit=50").get_json()
    assert only["total"] > 0 and all(x["sport"] == "nhl" and x["type"] == "prop" and x["phase"] == "pregame" for x in only["items"])
    assert c.get("/api/ask/funnel/list?offset=999999").get_json()["offset"] == F.MAX_OFFSET
    assert c.get("/api/ask/funnel/list?stage=bogus").get_json()["stage"] == "all"
    # the default overview is unchanged: still the top five
    assert all(len(v) <= F.TOP_N for v in c.get("/api/ask/funnel").get_json()["lists"].values())
