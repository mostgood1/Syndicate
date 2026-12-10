"""Quarter (Asian) line grading behind SYNDICATE_SCORECARD_ASIAN_GRADING: off = today's binary grade, on = two
half-stake legs (half_win / half_loss at half the units) through layer2_live_scorecard and bucket_search."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sc = _load("layer2_live_scorecard")


def _r(market, side, line):
    return {"sport": "soccer", "market": market, "side": side, "line": line}


@pytest.mark.parametrize("rec,away,home,binary,asian", [
    (_r("totals", "over", 2.75), 1, 2, "win", "half_win"),      # 3 goals: 2.5 wins, 3.0 pushes
    (_r("totals", "over", 2.25), 1, 1, "loss", "half_loss"),    # 2 goals: 2.0 pushes, 2.5 loses
    (_r("totals", "under", 2.25), 1, 1, "win", "half_win"),
    (_r("totals", "over", 2.25), 2, 1, "win", "win"),           # 3 goals: both legs win
    (_r("spreads", "home", -0.25), 1, 1, "loss", "half_loss"),  # draw: 0 pushes, -0.5 loses
    (_r("spreads", "away", 0.25), 1, 1, "win", "half_win"),
    (_r("spreads", "home", -0.75), 0, 1, "win", "half_win"),    # wins by 1: -0.5 wins, -1 pushes
    (_r("spreads", "home", -0.5), 0, 1, "win", "win"),          # half line unchanged
    (_r("totals", "over", 3.0), 1, 2, "push", "push"),          # whole line unchanged
])
def test_quarter_lines_split(rec, away, home, binary, asian):
    assert sc.grade(rec, away, home) == binary
    assert sc.grade_asian(rec, away, home) == asian


def test_pnl_is_half_the_stake():
    assert sc.result_pnl("half_win", 100) == pytest.approx(0.5)
    assert sc.result_pnl("half_loss", -150) == -0.5
    assert sc.result_pnl("win", 100) == pytest.approx(1.0)


def test_switch_reads_absent_as_off():
    assert not sc.asian_grading_on({})
    assert not sc.asian_grading_on({"SYNDICATE_SCORECARD_ASIAN_GRADING": "shadow"})
    assert sc.asian_grading_on({"SYNDICATE_SCORECARD_ASIAN_GRADING": "on"})


def test_bucket_search_off_differs_from_on(monkeypatch):
    bsrch = _load("bucket_search")
    rec = _r("totals", "over", 2.75)
    monkeypatch.delenv("SYNDICATE_SCORECARD_ASIAN_GRADING", raising=False)
    off = bsrch.settle_from_score(rec, 1, 2)
    monkeypatch.setenv("SYNDICATE_SCORECARD_ASIAN_GRADING", "on")
    on = bsrch.settle_from_score(rec, 1, 2)
    assert (off, on) == ("win", "half_win")


def test_summarize_counts_half_results_in_their_direction():
    rows = [{"k": "a", "result": "half_win", "pnl": 0.5, "game": "g1"},
            {"k": "a", "result": "loss", "pnl": -1.0, "game": "g2"}]
    cell = sc.summarize(rows, ["k"])[0]
    assert cell["w_l_p"] == "1-1-0" and cell["units"] == -0.5
