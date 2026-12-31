"""The rail's 15-second rows carry the run they were priced on, and a row without one is never shown as current (display only; Amyn 2026-12-30).

Measured 2026-12-30 23:17Z: the in-play overlay cards have no `live_gameline`, so 0 of 295 rows from `/api/board/live-rail` carried `live_run`
and the page's "score has moved" rule could never fire after its first 15-second swap. The fixtures here are real: 75 overlay rows of two
college basketball games and the newest ledger record of each, read from production at that time.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess

import pytest

from syndicate.features.shared import live_rail_rows as lrr

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_TPL = (_ROOT / "syndicate/templates/intelligence.html").read_text(encoding="utf-8")
_FIX = _ROOT / "tests/fixtures"
_ROWS = json.loads((_FIX / "rail_overlay_rows_2026-12-30.json").read_text(encoding="utf-8"))
_LEDGER = (_FIX / "rail_ledger_tail_2026-12-30.jsonl").read_text(encoding="utf-8")
WOFFORD = "836f799712f830b9b358c7b5be9b69ef"
PROVIDENCE = "2764240820c0c005cef65215754e7a2a"


def _fresh_rows(tmp_path, monkeypatch, ledger=True):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    lrr._LEDGER_CACHE.clear()
    if ledger:
        folder = tmp_path / "ncaab_source" / "data" / "live_gameline_ledger"
        folder.mkdir(parents=True)
        (folder / "live_gameline_ledger_2026-12-30.jsonl").write_text(_LEDGER, encoding="utf-8")
    rows = [dict(r) for r in _ROWS]
    assert not any("live_run" in r for r in rows)
    return rows


def test_rows_get_the_games_own_run_from_the_ledger(tmp_path, monkeypatch):
    rows = _fresh_rows(tmp_path, monkeypatch)
    assert lrr.fill_live_runs(rows, "2026-12-30") == len(rows)
    runs = {r["event_id"]: r["live_run"] for r in rows}
    assert runs[WOFFORD]["home"] == 15 and runs[WOFFORD]["away"] == 12
    assert runs[PROVIDENCE]["home"] == 13 and runs[PROVIDENCE]["away"] == 12
    assert runs[PROVIDENCE]["as_of"] and runs[PROVIDENCE]["period"] is not None and runs[PROVIDENCE]["clock_s"] is not None


def test_a_row_that_already_has_a_run_keeps_it_and_no_ledger_means_no_run(tmp_path, monkeypatch):
    rows = _fresh_rows(tmp_path, monkeypatch, ledger=False)
    assert lrr.fill_live_runs(rows, "2026-12-30") == 0 and not any("live_run" in r for r in rows)
    rows = _fresh_rows(tmp_path / "x", monkeypatch)
    rows[0]["live_run"] = {"as_of": "x", "home": 1, "away": 1, "period": 1, "clock_s": 1}
    lrr.fill_live_runs(rows, "2026-12-30")
    assert rows[0]["live_run"]["home"] == 1


def _node(js):
    out = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-800:]
    return json.loads(out.stdout)


def _harness():
    a = _TPL.index("const CLUB_AFFIXES")
    b = _TPL.index("// `layer2-board-chip-race`. The FIRST call to `renderGameCards`", a)
    c = _TPL.index("// ===== LIVE RAIL LINES -- BEGIN")
    d = _TPL.index("// ===== LIVE RAIL LINES -- END")
    stubs = ('const window={}; const document={querySelector:()=>null,querySelectorAll:()=>[],getElementById:()=>null};'
             'const LIVE_PRICE_STALE_AFTER_SECONDS=300; const escapeHtml=(v)=>String(v??"");'
             'function formatAge(s){return s==null?"":Math.round(s)+"s";}')
    chip_a = _TPL.index("  function chipIntervals(chip, omit)")
    chip_b = _TPL.index("\n  }\n", _TPL.index("return box + line;", chip_a)) + 5
    t = _TPL.index("  function trimClubAffixes(name)")
    t2 = _TPL.index("\n  }\n", t) + 5
    return stubs + _TPL[a:b] + _TPL[t:t2] + _TPL[c:d] + _TPL[chip_a:chip_b] + ";"


def _summaries(rows, scores, now="2026-12-30T23:19:00Z", board_rows=None):
    js = _harness() + f"""
const rows = {json.dumps(rows)};
const board = {json.dumps(board_rows if board_rows is not None else [])};
const scores = {json.dumps(scores)};
const merged = board.length ? mergeLiveRailFresh(board, {{ rows, newest: null, fetchedAt: 0 }}) : rows;
const out = {{}};
for (const ev of [...new Set(merged.map((r) => r.event_id))]) {{
  const rs = merged.filter((r) => r.event_id === ev);
  const chip = {{ sport: "ncaab", state: "live", home: {{ abbr: "H", score: scores[ev][0] }}, away: {{ abbr: "A", score: scores[ev][1] }}, intervals: null }};
  const s = liveRailSummary(rs, chip, {{ read_at: {json.dumps(now)} }}, Date.parse({json.dumps(now)}));
  out[ev] = {{ markets: s.markets.map((m) => ({{ key: m.key, segment: m.segment, ours: m.ours, wait: m.wait, kind: m.waitKind, edge: Boolean(m.edge) }})) }};
}}
console.log(JSON.stringify(out));
"""
    return _node(js)


SCORES = {WOFFORD: [15, 12], PROVIDENCE: [16, 14]}   # Wofford level with its run; Providence 5 points past its run (13-12 -> 16-14)
pytestmark_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


@pytestmark_node
def test_after_the_poll_merge_the_moved_game_says_wait_and_the_level_game_does_not(tmp_path, monkeypatch):
    rows = _fresh_rows(tmp_path, monkeypatch)
    board = [{k: v for k, v in r.items() if k != "live_run"} for r in rows]
    for b in board:
        b["price_grid_generated_at"] = "2026-12-30T22:00:00Z"   # the board's copy is older, so the fresh rows are swapped in
    lrr.fill_live_runs(rows, "2026-12-30")
    out = _summaries(rows, SCORES, board_rows=board)
    prov = out[PROVIDENCE]["markets"]
    assert any(m["wait"] and m["kind"] == "moved" for m in prov)          # the page now says "score has moved"
    assert not any(m["kind"] == "unconfirmed" for m in prov)
    wof = out[WOFFORD]["markets"]
    assert not any(m["wait"] for m in wof)                                # a level game is not held
    assert any(m["edge"] for m in wof)                                    # and its suggestion still shows


@pytestmark_node
def test_a_row_with_no_run_is_not_shown_as_current(tmp_path, monkeypatch):
    rows = _fresh_rows(tmp_path, monkeypatch, ledger=False)     # what the live page was doing: no run on any row
    out = _summaries(rows, SCORES)
    for ev in (WOFFORD, PROVIDENCE):
        markets = out[ev]["markets"]
        assert any(m["wait"] and m["kind"] == "unconfirmed" for m in markets), ev
        assert not any(m["edge"] for m in markets if m["wait"])


@pytestmark_node
def test_one_number_per_card_the_projection_line_leaves_out_what_ours_shows():
    chip = {"sport": "ncaab", "state": "live", "home": {"abbr": "H"}, "away": {"abbr": "A"},
            "intervals": {"source": "live_resim", "periods": [{"label": "1H", "away": 30, "home": 33, "state": "in_progress"}],
                          "final": {"away": 70, "home": 80, "total": 150.3, "home_margin": 9.7, "home_win_prob": 0.77}}}
    js = _harness() + f"""
const chip = {json.dumps(chip)};
console.log(JSON.stringify({{ both: chipIntervals(chip), none: chipIntervals(chip, {{ total: true, winner: true }}),
  owns: ownsNumbers({{ markets: [{{ key: "totals", segment: "full", ours: "155.9" }}, {{ key: "h2h", segment: "full", ours: null }}] }}) }}));
"""
    out = _node(js)
    assert "O/U 150.3" in out["both"] and "77%" in out["both"]
    assert "O/U" not in out["none"] and "77%" not in out["none"] and "H −9.7" not in out["none"]
    assert out["owns"] == {"total": True, "winner": False}


def _moved(run, home, away, now, sport="wncaab"):
    a = _TPL.index("  const RUN_MOVED_LIMITS")
    b = _TPL.index("  // Which numbers the card's own live lines already show")
    js = ("const liveRailNum=(v)=>{const n=Number(v);return v===null||v===undefined||!Number.isFinite(n)?null:n;};\n" + _TPL[a:b]
          + f"\nconsole.log(JSON.stringify(liveRunMoved({{live_run:{json.dumps(run)}}},"
            f"{{sport:{json.dumps(sport)},home:{{score:{home}}},away:{{score:{away}}}}},Date.parse({json.dumps(now)}))));")
    return _node(js)


RUN = {"as_of": "2026-12-30T18:58:00Z", "home": 28, "away": 25, "period": 3, "clock_s": 600}


@pytestmark_node
def test_moved_by_four_points_or_by_time_but_not_when_fresh_and_level():
    # The thresholds of the "score has moved" rule (kept here so the bundle's own CI covers them).
    assert _moved(RUN, 28, 25, "2026-12-30T18:58:30Z") is None
    assert _moved(RUN, 28, 29, "2026-12-30T18:58:30Z")["points"] == 4
    assert _moved(RUN, 28, 27, "2026-12-30T18:58:30Z") is None
    assert _moved(RUN, 28, 27, "2026-12-30T19:00:30Z") is not None
    assert _moved(RUN, 28, 25, "2026-12-30T19:00:30Z") is None
    assert _moved(RUN, 28, 25, "2026-12-30T19:04:00Z") is not None
    assert _moved(RUN, 28, 29, "2026-12-30T18:58:30Z", sport="mlb") is None   # sports without limits are not judged
    assert _moved(RUN, 28, 25, "2026-12-30T18:58:30Z", sport="nhl") is None
    assert _moved(None, 28, 25, "2026-12-30T18:58:30Z").get("unconfirmed") is True   # no run on a limited sport: cannot be confirmed
