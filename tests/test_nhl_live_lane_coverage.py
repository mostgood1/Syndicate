"""`scripts/nhl_live_lane_coverage.py` reconstructs live NHL coverage from the evidence log (lane nhl-live-lane-flicker).

The log writes a `live_resim` lane every tick but a refusal only when it changes, so a refusal must persist until
the game's next row. These pin that reconstruction on a hand-built log whose answer is known.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("nhl_live_lane_coverage", ROOT / "scripts" / "nhl_live_lane_coverage.py")
COV = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(COV)


def _r(minute, source, refusal=None, game=("A", "H"), extra=None):
    row = {"t": f"2026-11-19T18:{minute:02d}:00-06:00", "away": game[0], "home": game[1], "source": source,
           "refusal": refusal}
    if extra:
        row["extra"] = extra
    return row


def test_a_refusal_persists_until_the_next_row_and_ticks_are_weighted_by_duration():
    rows = [
        _r(0, "pregame_only", "game_not_started"),
        _r(10, "live_resim"), _r(11, "live_resim"),
        _r(12, "pregame_only", "in_intermission"),          # written once, holds 12..15
        _r(13, "live_resim", game=("B", "H2")),              # another game's ticks keep the clock moving
        _r(14, "live_resim", game=("B", "H2")),
        _r(15, "live_resim"),
        _r(16, "pregame_only", "game_final"),
        _r(17, "live_resim", game=("B", "H2")),
    ]
    res = COV.coverage(rows)
    # Game A: live_resim 10-12 (2 min) + 15-16 (1 min); intermission 12-15 (3 min). Game B: live_resim 13-14
    # (1 min) and 14-15 (1 min), then refusal-free gaps where B wrote nothing after a live_resim lane: counted as
    # gap_after_resim, never as model time.
    assert res["minutes"]["in_intermission"] == 3.0
    assert res["minutes"]["live_resim"] == 5.0
    assert res["gap_after_resim"] > 0
    assert res["games_live"] == 2


def test_minutes_resumed_from_an_intermission_are_counted_on_their_own():
    rows = [_r(0, "live_resim"), _r(1, "live_resim", extra={"liveIntermission": {"afterPeriod": 1}}),
            _r(2, "live_resim", extra={"liveIntermission": {"afterPeriod": 1}}), _r(3, "pregame_only", "game_final")]
    res = COV.coverage(rows)
    assert res["minutes"]["live_resim"] == 3.0
    assert res["minutes"]["intermission_resumed"] == 2.0
    assert res["with_model_share"] == 1.0


def test_a_gap_in_the_log_is_capped_not_counted_as_game_time():
    rows = [_r(0, "live_resim"), _r(59, "pregame_only", "budget_exhausted"), _r(59, "live_resim", game=("B", "H2"))]
    res = COV.coverage(rows)
    assert res["minutes"]["live_resim"] == 5.0                     # 59 minutes of silence count as 300 s


def test_the_cli_reads_the_date_file_under_the_root(tmp_path, capsys):
    d = tmp_path / "live_evidence" / "nhl"
    d.mkdir(parents=True)
    (d / "2026-11-19.jsonl").write_text("\n".join(json.dumps(r) for r in [
        _r(0, "live_resim"), _r(1, "pregame_only", "budget_exhausted"), _r(2, "live_resim"),
        _r(3, "pregame_only", "game_final")]) + "\n", encoding="utf-8")
    assert COV.main(["--date", "2026-11-19", "--date", "2026-11-20", "--root", str(tmp_path), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["2026-11-19"]["with_model_share"] == round(2 / 3, 4)
    assert "missing" in out["2026-11-20"]
