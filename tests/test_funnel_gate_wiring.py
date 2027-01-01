from syndicate.features.shared import funnel_gate as fg
from syndicate.features.shared import funnel_gate_wiring as fw


def _on(tmp_path):
    (tmp_path / "scenario").mkdir(exist_ok=True)
    (tmp_path / "scenario" / "funnel_gate.json").write_text('{"on": true}')


def test_switch_file(tmp_path):
    assert not fg.enabled(tmp_path)
    _on(tmp_path)
    assert fg.enabled(tmp_path)
    (tmp_path / "scenario" / "funnel_gate.json").write_text("{bad")
    assert not fg.enabled(tmp_path)


def test_default_off_and_no_rows(monkeypatch, tmp_path):
    monkeypatch.setenv(fg.ENV_SWITCH, "on")     # the environment no longer turns the hook on
    sheet = {"rows": [{"side": "under", "player": "A", "market": "m", "line": 1}]}
    assert fw.stamp_sheet(sheet, "nba", tmp_path) == {} and "funnel_stage" not in sheet["rows"][0]
    _on(tmp_path)
    assert fw.stamp_sheet({"rows": []}, "nba", tmp_path) == {}
    assert fw.stamp_sheet(sheet, "soccer", tmp_path) == {}


def test_missing_inputs_are_gaps_not_zero(monkeypatch, tmp_path):
    _on(tmp_path)
    sheet = {"date": "2026-12-31", "rows": [{"side": "over", "player": "A", "market": "POINTS", "line": 0.5, "check": {}, "adv": {}}]}
    out = fw.stamp_sheet(sheet, "nhl", tmp_path)          # no extras_dir: no time-on-ice table
    assert out["all"] == 1 and sheet["rows"][0]["funnel_stage"] == "all" and sheet["rows"][0]["funnel_context"] == []


def test_same_bet_shown_once_and_plays_linked():
    mk = lambda pl, mkt, side, line, stage="watch": {"player": pl, "market": mkt, "side": side, "line": line, "event_id": "e", "funnel_stage": stage}
    rows = [mk("B", "rush", "under", 7.5), mk("B", "rush", "under", 8.5), mk("L", "POINTS", "over", 0.5), mk("L", "ASSISTS", "over", 0.5), mk("Z", "x", "over", 1, "all")]
    fw.link_plays(rows)
    assert rows[1]["funnel_same_bet_primary"] and rows[1]["funnel_same_bet_lines"] == [7.5, 8.5]       # the higher line is the better under
    assert rows[0]["funnel_same_bet_of"].endswith("8.5")
    assert rows[2]["funnel_linked"] == ["ASSISTS over 0.5"] and rows[3]["funnel_linked"] == ["POINTS over 0.5"]
    assert "funnel_linked" not in rows[4]
