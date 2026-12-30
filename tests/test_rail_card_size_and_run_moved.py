"""Rail card size control and the "score has moved since the run" rule (display only; Amyn 2026-12-30)."""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess

import pytest

from syndicate.features.shared import live_rail_rows as lrr

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_TPL = (_ROOT / "syndicate/templates/intelligence.html").read_text(encoding="utf-8")
_CSS = (_ROOT / "syndicate/static/shared/board_cards.css").read_text(encoding="utf-8")


def test_trim_row_carries_the_run_state_when_the_card_has_it():
    row = lrr.trim_row({"kind": "game", "live_gameline": {"as_of": "2026-12-30T19:00:00+00:00", "state_home_score": 28,
                                                          "state_away_score": 25, "state_period": 3, "state_clock_seconds": 600.0}})
    assert row["live_run"] == {"as_of": "2026-12-30T19:00:00+00:00", "home": 28, "away": 25, "period": 3, "clock_s": 600.0}
    assert "live_run" not in lrr.trim_row({"kind": "game", "live_gameline": {"as_of": None}})
    assert "live_run" not in lrr.trim_row({"kind": "game"})


def _moved(run, home, away, now, sport="wncaab"):
    a = _TPL.index("  const RUN_MOVED_LIMITS")
    b = _TPL.index("  function liveRailSummary(")
    js = ("const liveRailNum=(v)=>{const n=Number(v);return v===null||v===undefined||!Number.isFinite(n)?null:n;};\n" + _TPL[a:b]
          + f"\nconsole.log(JSON.stringify(liveRunMoved({{live_run:{json.dumps(run)}}},"
            f"{{sport:{json.dumps(sport)},home:{{score:{home}}},away:{{score:{away}}}}},Date.parse({json.dumps(now)}))));")
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-500:]
    return json.loads(out.stdout)


RUN = {"as_of": "2026-12-30T18:58:00Z", "home": 28, "away": 25, "period": 3, "clock_s": 600}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_moved_by_four_points_or_by_time_but_not_when_fresh_and_level():
    assert _moved(RUN, 28, 25, "2026-12-30T18:58:30Z") is None            # nothing has happened
    assert _moved(RUN, 28, 29, "2026-12-30T18:58:30Z")["points"] == 4     # Creighton's run: 4 points
    assert _moved(RUN, 28, 27, "2026-12-30T18:58:30Z") is None            # 2 points, fresh
    assert _moved(RUN, 28, 27, "2026-12-30T19:00:30Z") is not None        # 2 points and 2.5 minutes old
    assert _moved(RUN, 28, 25, "2026-12-30T19:00:30Z") is None            # 2.5 minutes, score level: still fine
    assert _moved(RUN, 28, 25, "2026-12-30T19:04:00Z") is not None        # 6 minutes old, whatever the score
    assert _moved(RUN, 28, 29, "2026-12-30T18:58:30Z", sport="mlb") is None  # sports without limits are not judged


def test_page_wiring():
    assert 'data-rail-size="${railSize}"' in _TPL and "syndicate:rail-size" in _TPL
    assert "score has moved, wait for the next update" in _TPL
    assert "Compact" in _TPL and "Detailed" in _TPL
    assert '.game-card-strip[data-rail-size="compact"]' in _CSS and "--rail-card-w" in _CSS and "align-items: flex-start" in _CSS


def test_main_page_step_one_wiring():
    # Top by sport: a positive edge only; plain market words; the book named on a Top plays price; counts skip finals and far-off games.
    assert "shownEdge > 0" in _TPL and "No pick with a positive edge under these filters." in _TPL
    assert "function plainMarket(market)" in _TPL and "plainMarket(market)" in _TPL
    assert 'bookWords(item) || "book not named"' in _TPL
    assert "function railCountable(game, nowMs)" in _TPL and "RAIL_COUNT_HORIZON_MS = 72 * 3600 * 1000" in _TPL
    assert 'graded === "yellow" && s === "ncaab" && marketKey === "h2h"' in _TPL
