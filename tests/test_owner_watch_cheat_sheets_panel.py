"""Owner Watch cheat-sheets panel: renders from a synthetic data root, flags what it should, never raises."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "owner_watch" / "cheat_sheets_panel.py"
_spec = importlib.util.spec_from_file_location("cheat_sheets_panel_under_test", _PATH)
panel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(panel)

NOW = dt.datetime(2026, 12, 2, 18, 0, tzinfo=dt.timezone.utc)  # 12:00 PM CST


def _sheet(games: int, board: int, rules: int = 9, locked: int = 3, at: str = "2026-12-02T13:30:00Z") -> dict:
    return {"generated_at": at, "section_rules": rules, "games": [{}] * games, "groups_on_board": board,
            "groups_built": board // 2, "rows": [{}] * 10, "primary_lock": {f"p{i}|pts": {} for i in range(locked)},
            "game_lines": [{}] * 4, "picks": [{}] * 2, "picks_refreshed_at": "2026-12-02T17:00:00Z",
            "sections": {"value": [{}], "matchup_spots_trend": [{}]}}


def _root(tmp_path: Path) -> Path:
    data = tmp_path / "syndicate-prod" / "data"
    code = tmp_path / "Syndicate" / "syndicate" / "features" / "shared"
    code.mkdir(parents=True)
    (code / "cheat_sheets.py").write_text("SECTION_RULES = 9\n", encoding="utf-8")
    cs = data / "cheatsheets"
    for sp in ("nba", "nhl"):
        (cs / sp).mkdir(parents=True)
    (cs / "nba" / "2026-12-01.json").write_text(json.dumps(_sheet(8, 344)), encoding="utf-8")
    (cs / "nba" / "2026-12-02.json").write_text(json.dumps(_sheet(11, 40)), encoding="utf-8")   # 4/game vs 43
    (cs / "nhl" / "2026-12-01.json").write_text(json.dumps(_sheet(9, 671)), encoding="utf-8")
    (cs / "nhl" / "2026-12-02.json").write_text(json.dumps(_sheet(3, 198, rules=8)), encoding="utf-8")
    (cs / "nba" / "2026-12-01.reconciled.json").write_text(json.dumps(
        {"reconciled_at": "2026-12-02T12:53:35+00:00", "counts": {"props": 249, "props_graded": 245},
         "void": {"x": "dnp_void"}, "lines": {}}), encoding="utf-8")
    (cs / "nba" / "2026-12-01.postmortem.jsonl").write_text('{"result": {"y": 1.0}}\n', encoding="utf-8")
    (cs / "scorecard").mkdir()
    (cs / "scorecard" / "latest.json").write_text(json.dumps({
        "generated_at": "2026-12-02T12:54:00+00:00",
        "record_check": {"checked": 228, "matched": 228, "mismatches": []},
        "close_pooled": {"from": "2026-11-13", "rows": [
            {"section": "value", "n": 300, "with_close": 298, "games": 120, "ev_shown_pct": 4.1, "move_pts": -0.5,
             "move_ci": [-0.8, -0.2], "ev_close_pct": 2.48, "ev_close_ci": [2.0, 2.99], "verdict": "beats the close",
             "retired": None},
            {"section": "matchup_spots", "n": 400, "with_close": 390, "games": 150, "ev_close_pct": -0.4,
             "ev_close_ci": [-1.0, 0.2], "verdict": "within noise", "retired": "2026-12-01"}]}}), encoding="utf-8")
    return data


def test_panel_renders_and_flags(tmp_path: Path) -> None:
    root = _root(tmp_path)
    html = panel.render({"root": str(root), "now": NOW}, tmp_path / "out")
    assert "failed" not in html
    assert "rules v8, code is v9" in html                      # NHL built on old rules
    assert "collapsed?" in html                                 # NBA 40 groups on 11 games vs 344 on 8
    assert html.count("collapsed?") == 1                        # NHL 198/3 = 66 a game vs 75: not a collapse
    assert "98%" in html                                        # 245 of 249, the reconcile's own counts
    assert "3 open" in html                                     # 249 - 245 graded - 1 void with a reason
    assert "beats the close" in html and "Value at the best price" in html
    assert "(retired 12-01)" in html and "reading: within noise" in html
    assert (tmp_path / "out" / "cache" / "cheat_sheets_panel.json").exists()


def test_scorecard_without_close_table_says_so(tmp_path: Path) -> None:
    root = _root(tmp_path)
    p = root / "cheatsheets" / "scorecard" / "latest.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d.pop("close_pooled")
    p.write_text(json.dumps(d), encoding="utf-8")
    html = panel.close_table(str(root), NOW)
    assert "no close table" in html and "228/228" in html


def test_missing_data_root_never_raises(tmp_path: Path) -> None:
    html = panel.render({"root": str(tmp_path / "nowhere"), "now": NOW}, tmp_path / "out")
    assert "No season scorecard" in html
