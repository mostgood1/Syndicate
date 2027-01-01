import json
from pathlib import Path

from syndicate.features.shared import funnel_stage_counts as fsc


def _row(player, market, side, stage=None, number=True, fors=0, ev="e1", same=None):
    r = {"event_id": ev, "player": player, "market": market, "side": side, "line": 1.5, "check": {"p_model": 0.5 if number else None}}
    if stage:
        r["funnel_stage"] = stage
        r["funnel_context"] = [{"kind": "role", "stance": "for"}] * fors + [{"kind": "x", "stance": "neutral"}]
    if same:
        r["funnel_same_bet_of"] = same
    return r


def _put(root: Path, rel, doc):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc))


def _on(root):
    _put(root, "scenario/funnel_gate.json", {"on": True})


def test_off_without_the_switch_file(tmp_path):
    assert fsc.refresh(tmp_path, "2026-12-31") == {"status": "off"}
    assert not (tmp_path / "signal_score" / "funnel.json").exists()


def test_each_bet_once_at_its_stage_and_unbuilt_apart(tmp_path):
    _on(tmp_path)
    rows = [_row("A", "POINTS", "over", "all", number=True, fors=0), _row("B", "POINTS", "under", "watch", fors=2), _row("B", "POINTS", "under", "watch", same="B|POINTS|under|2.5"),
            _row("C", "ASSISTS", "over", "opportunity", fors=1), _row("D", "SOG", "over", "all", number=False, fors=1), _row("Z", "Rushing Yards", "over", None)]
    _put(tmp_path, "cheatsheets/nhl/2026-12-31.json", {"rows": rows})
    _put(tmp_path, "signal_score/rules.json", {"rows": [{"bet_key": "k1", "sport": "ncaab", "stage": "watch"}, {"bet_key": "k1", "sport": "ncaab", "stage": "watch"},
                                                       {"bet_key": "k2", "sport": "ncaab", "stage": "opportunity"}]})
    out = fsc.refresh(tmp_path, "2026-12-31")
    doc = json.loads((tmp_path / "signal_score" / "funnel.json").read_text())
    assert out["status"] == "written"
    nhl = doc["sports"]["nhl"]
    assert nhl["at"] == {"looked_at": 4, "has_reason": 3, "watch": 1, "opportunity": 1, "place": 0}
    assert nhl["reached"] == {"looked_at": 4, "has_reason": 3, "watch": 2, "opportunity": 1, "place": 0}
    assert nhl["with_number"] == {"looked_at": 3, "has_reason": 2, "watch": 2, "opportunity": 1, "place": 0}      # D has no number: it stays counted, just not "with number"
    assert doc["sports"]["ncaab"]["reached"] == {"looked_at": 2, "has_reason": 2, "watch": 2, "opportunity": 1, "place": 0}
    assert doc["totals"]["at"]["looked_at"] == 6 and doc["totals"]["at"]["place"] == 0 and doc["warnings"] == []
    for b in [nhl, doc["totals"]]:
        v = [b["reached"][k] for k in fsc.STAGES]
        assert v == sorted(v, reverse=True)
    assert doc["no_reasons_built"] == {"nhl": {"bets": 1, "by_market": {"Rushing Yards": 1}}}
    assert "eligible" not in json.dumps(doc["stages"]) and "has_number" not in doc["stages"]


def test_a_watch_without_a_reason_or_opportunity_without_a_number_warns(tmp_path):
    _on(tmp_path)
    rows = [_row("A", "POINTS", "over", "watch", fors=0), _row("B", "POINTS", "over", "opportunity", number=False, fors=1)]
    _put(tmp_path, "cheatsheets/nhl/2026-12-31.json", {"rows": rows})
    doc = fsc.build(tmp_path, "2026-12-31")
    assert doc["totals"]["off_chain"] == 2 and doc["warnings"]


def test_a_missing_or_broken_sheet_is_skipped_not_zeroed(tmp_path):
    _on(tmp_path)
    (tmp_path / "cheatsheets" / "nba").mkdir(parents=True)
    (tmp_path / "cheatsheets" / "nba" / "2026-12-31.json").write_text("{bad")
    doc = fsc.build(tmp_path, "2026-12-31")
    assert doc["sports"] == {} and doc["totals"]["at"]["looked_at"] == 0
