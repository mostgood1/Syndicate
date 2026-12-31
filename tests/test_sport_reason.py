import json
from syndicate.features.shared import sport_reason as sr
from syndicate.features.shared import signal_rules as rules


def _hill(**kw):
    r = {"event_id": "e1", "team": "BAL", "team_name": "Baltimore Ravens", "player": "Justice Hill", "opponent": "CIN",
         "market": "Rushing Attempts", "side": "under", "line": 8.5, "injury": None,
         "dvp": {"stat": "carries", "per_game": 20.4, "rank_fewest": 7, "nth_most": 26, "of": 32, "games": 15},
         "check": {"p_model": 0.84, "p_market": 0.537, "price": -130, "book": "draftkings",
                   "form5": {"games": 5, "hits": 4}, "form10": {"games": 10, "hits": 8, "values": [16, 7, 4, 8, 6, 3, 9, 3, 3, 0]},
                   "reasons": ["model loses to the book in this market (measured, +4.4% worse)"]},
         "vs_opponent": {"games": 5, "hits": 4}}
    r.update(kw)
    return r


def test_hill_under_is_supported_by_all_four_and_shows_the_grade():
    out = sr.nfl_prop_reason(_hill(), game={"underdog_by": 11.0, "total": 51.5}, line_history=[5.5])
    assert out["side_supported"] is True
    kinds = {f["kind"] for f in out["facts"] if f["stance"] == "for"}
    assert {"role", "matchup", "line_history"} <= kinds
    assert "script" not in kinds                       # shown, but neutral until a measured sign exists
    assert next(f for f in out["facts"] if f["kind"] == "script")["stance"] == "neutral"
    price = next(f for f in out["facts"] if f["kind"] == "against" and f["label"] == "Price")
    assert price["value"].startswith("at -130 you need 56.5%") and "53.7%" in price["value"]
    num = next(f for f in out["facts"] if f["kind"] == "number")
    assert "graded worse than the books" in num["value"]
    assert [f["label"] for f in out["facts"] if f["stance"] == "against"] == ["Price"]     # the only thing against it
    assert all(set(f) >= {"kind", "stance", "label", "value", "n"} for f in out["facts"])


def test_matchup_or_role_against_blocks_support():
    over = _hill(side="over", line=3.5)               # avg 5.9 is past 3.5, but CIN allows few carries: matchup argues against
    out = sr.nfl_prop_reason(over, game={"underdog_by": -7.0}, line_history=[2.5])
    assert out["side_supported"] is False


def test_unknown_when_fewer_than_two_kinds_have_data():
    r = _hill(dvp=None)
    r["check"]["form10"] = {"games": 2, "values": [1, 2]}
    out = sr.nfl_prop_reason(r, game=None, line_history=None)
    assert out["side_supported"] is None


def test_history_and_number_never_count():
    facts = [{"kind": "history", "stance": "for"}, {"kind": "number", "stance": "for"}, {"kind": "role", "stance": "for"}]
    assert sr.evaluate(facts) is None                  # only one counted kind has data
    facts.append({"kind": "script", "stance": "for"})
    assert sr.evaluate(facts) is True
    assert sr.evaluate(facts + [{"kind": "matchup", "stance": "against"}]) is False


def test_worst_price_uses_the_market_and_shows_ours_beside():
    w = sr.worst_price(0.537, 0.84)
    assert w["worst_price"] == -111 and w["worst_line"] is None and w["break_even_on_our_number"] == -525
    assert sr.worst_price(None) is None


def test_group_key_ties_hill_under_and_henry_over():
    a, b = _hill(), _hill(player="Derrick Henry", side="over")
    assert sr.group_key(a) == sr.group_key(b) == "e1|BAL|run"
    assert sr.group_key(_hill(market="Anytime TD")) is None


def test_stamp_is_off_by_default_and_logs_once(tmp_path, monkeypatch):
    sheet = {"date": "2026-12-31", "rows": [_hill()], "game_lines": []}
    monkeypatch.delenv(sr.ENV_SWITCH, raising=False)
    assert sr.stamp_nfl_sheet(sheet, tmp_path) == {} and "sport_reason" not in sheet["rows"][0]
    monkeypatch.setenv(sr.ENV_SWITCH, "on")
    log = tmp_path / "log.jsonl"
    c = sr.stamp_nfl_sheet(sheet, tmp_path, log_path=log)
    assert c["rows"] == 1 and "sport_reason" in sheet["rows"][0] and sheet["rows"][0]["sport_reason_real"] in (True, False)
    before = log.read_text() if log.exists() else ""
    sr.stamp_nfl_sheet(sheet, tmp_path, log_path=log)
    assert (log.read_text() if log.exists() else "") == before     # first-sighting price stays, no duplicate


def test_registry_has_the_rule_registered_first():
    d = rules.load()["definitions"]["sport_reason_rule"]
    assert d["forward_paper_test"]["min_graded_plays_per_sport_and_kind"] == sr.MIN_GRADED_PLAYS
    assert d["thresholds"]["role_margin_of_line"] == sr.ROLE_MARGIN and d["display_only"] is True


def test_take_up_to_price_allowance_and_next_line_only_if_still_backed():
    row = {**_hill(), "book_prices": {"draftkings": -130, "fanatics": -125}}
    out = sr.take_up_to(row, lambda r: sr.nfl_prop_reason(r, game={"underdog_by": 11.0}, line_history=[5.5]), [6.5, 7.5, 8.5, 9.5])
    assert out["best_price_now"] == -125 and out["price"] == -135 and out["book"] == "fanatics"
    assert out["line"] == 7.5                           # next worse line for an under is lower, and it is still backed
    out2 = sr.take_up_to(row, lambda r: {"side_supported": False}, [7.5])
    assert out2["line"] == 8.5
    assert sr._worse_by(105, 10) == -105 and sr._worse_by(-105, 10) == -115
