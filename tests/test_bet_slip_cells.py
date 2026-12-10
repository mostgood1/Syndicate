"""Per-cell Bet slip record (scripts/evaluation_feeds/bet_slip_cells.py): grades at the shown book price and counts
the gaps (overdue, void, no price, pregame shown after start)."""
import datetime as dt
import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "bet_slip_cells", Path(__file__).resolve().parents[1] / "scripts" / "evaluation_feeds" / "bet_slip_cells.py")
bsc = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bsc)

NOW = dt.datetime(2026, 12, 10, 18, 0, tzinfo=dt.timezone.utc)


def _pick(pid, price=150, level="lean", start="2026-12-09T00:00:00Z", shown="2026-12-08T20:00:00Z", **kw):
    return {"pick_id": pid, "rule_id": "P_nhl_assists", "level": level, "phase": "pregame", "sport": "nhl",
            "kind": "prop", "market": "assists", "segment": "full", "event_id": kw.get("ev", "e1"), "price": price,
            "commence_time": start, "shown_at": shown}


def _write(tmp_path, picks, track=None, box=None):
    d = tmp_path / "reports" / "intelligence" / "bet_slip"
    d.mkdir(parents=True)
    (d / "picks_nhl_2026-12-08.jsonl").write_text("\n".join(json.dumps(p) for p in picks) + "\n")
    (d / "track_nhl_2026-12-08.json").write_text(json.dumps(track or {}))
    (d / "box_nhl_2026-12-08.json").write_text(json.dumps(box or {}))
    return str(tmp_path)


def test_grades_at_the_shown_price_and_counts_gaps(tmp_path):
    picks = [_pick("a", 150), _pick("b", -120), _pick("c", None), _pick("d"), _pick("e"),
             _pick("f", shown="2026-12-09T00:01:00Z"), _pick("s", level="shadow")]
    root = _write(tmp_path, picks,
                  track={"a": {"result": "won", "clv_pct": 2.0}, "b": {"result": "lost"}},
                  box={"c": {"result": "won"}, "d": {"result": None, "reason": "dnp_void"},
                       "f": {"result": "push"}})
    rep = bsc.report(root, NOW)
    a = rep["all"]
    assert a["shown"] == 6  # the shadow pick is never shown
    assert (a["won"], a["lost"], a["push"], a["graded"]) == (1, 1, 1, 3)  # c has no price: not graded
    assert a["units"] == 0.5  # +1.5 at +150, -1 at -120, 0 push
    assert a["void"] == 1 and a["overdue"] == 1 and a["no_price"] == 1 and a["late_shown"] == 1
    assert a["clv_pct"] == 2.0 and a["clv_n"] == 1
    assert list(rep["cells"]) == ["nhl|assists|full|pregame"]


def test_render_names_the_gaps(tmp_path):
    root = _write(tmp_path, [_pick("a")], track={"a": {"result": "won"}})
    html = bsc.render(root, NOW)
    assert "nhl|assists|full|pregame" in html and "0 ungraded" in html and "0 without a book price" in html
