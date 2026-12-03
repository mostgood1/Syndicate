"""`publish_model_scorecard.repair_chip_scores`: a final chip with null scores is filled from ESPN's completed event.

Evaluation owner, 2026-12-02: every NBA chip of 2026-11-25 was served `final` with null scores (1,618 game-line rows
ungraded as `final_score_unparseable`). Off != on: without the repair the grader sees None; with it, the ESPN final.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location("publish_model_scorecard_t", ROOT / "scripts" / "publish_model_scorecard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeEspn:
    def __init__(self, events):
        self.events = events
        self.reads = 0

    def _scoreboard(self, sport, day):
        self.reads += 1
        return self.events

    def _team_key(self, sport, names):
        found = {str(n).strip().lower()[:3] for n in names if n}
        return next(iter(found)) if len(found) == 1 else None


def _chip(state="final", away_score=None, home_score=None, sport="nba"):
    return {"sport": sport, "state": state, "matchup": "MIN @ OKC",
            "away": {"abbr": "MIN", "name": "min", "score": away_score},
            "home": {"abbr": "OKC", "name": "okc", "score": home_score}}


def _event(completed=True, away=113.0, home=106.0, swap=False):
    a, h = ({"names": ["min"], "score": away}, {"names": ["okc"], "score": home})
    if swap:
        a, h = h, a
    return {"completed": completed, "away": a, "home": h}


def test_final_chip_without_scores_is_filled_from_espn():
    mod = _load()
    out, counts = mod.repair_chip_scores([_chip()], "2026-11-25", FakeEspn([_event()]), mode="on")
    assert counts["repaired"] == 1
    assert (out[0]["away"]["score"], out[0]["home"]["score"]) == (113, 106)
    assert out[0]["score_source"] == "espn_scoreboard"


def test_off_vs_on_reaches_the_grader_input():
    mod = _load()
    bs = mod.bs if hasattr(mod, "bs") else None
    chip = _chip()
    from importlib import util as _u  # noqa: F401
    sc_spec = importlib.util.spec_from_file_location("l2s_t", ROOT / "scripts" / "layer2_live_scorecard.py")
    l2s = importlib.util.module_from_spec(sc_spec)
    sc_spec.loader.exec_module(l2s)
    off = l2s.index_chips([chip])["nba"][0]["scores"]
    on = l2s.index_chips(mod.repair_chip_scores([chip], "d", FakeEspn([_event()]), mode="on")[0])["nba"][0]["scores"]
    assert off is None and on == (113, 106)
    del bs


def test_chips_left_alone_when_they_should_be():
    mod = _load()
    espn = FakeEspn([_event()])
    scored = _chip(away_score=1, home_score=2)
    live = _chip(state="in_progress")
    mlb = _chip(sport="mlb")
    out, counts = mod.repair_chip_scores([scored, live, mlb], "d", espn)
    assert out == [scored, live, mlb] and counts["repaired"] == 0 and espn.reads == 0


def test_not_completed_swapped_or_ambiguous_events_do_not_fill():
    mod = _load()
    for events, reason in (([_event(completed=False)], "not_completed"), ([_event(swap=True)], "unmatched"),
                           ([_event(), _event()], "unmatched"), ([], "unmatched")):
        out, counts = mod.repair_chip_scores([_chip()], "d", FakeEspn(events), mode="on")
        assert counts[reason] == 1 and out[0]["away"]["score"] is None, reason


def test_board_read_failure_leaves_chips_as_served():
    mod = _load()

    class Broken(FakeEspn):
        def _scoreboard(self, sport, day):
            raise OSError("down")

    out, counts = mod.repair_chip_scores([_chip()], "d", Broken([]), mode="on")
    assert out[0]["away"]["score"] is None and counts["unmatched"] == 1


def test_repair_is_outside_the_hashed_grader_core():
    """A change here must not reset scorecard history: grader_signature hashes only the core functions."""
    import inspect
    src = inspect.getsource(_load().grader_signature)
    assert "repair_chip_scores" not in src and "fetch_chips" not in src


def test_absent_switch_is_shadow_counts_but_leaves_chips(monkeypatch):
    mod = _load()
    monkeypatch.delenv(mod.CHIP_SCORE_REPAIR_SWITCH, raising=False)
    assert mod.chip_score_repair_mode() == "shadow"
    chip = _chip()
    out, counts = mod.repair_chip_scores([chip], "d", FakeEspn([_event()]))
    assert counts["repaired"] == 1 and out == [chip] and out[0]["away"]["score"] is None


def test_switch_on_fills(monkeypatch):
    mod = _load()
    monkeypatch.setenv(mod.CHIP_SCORE_REPAIR_SWITCH, "on")
    out, _ = mod.repair_chip_scores([_chip()], "d", FakeEspn([_event()]))
    assert out[0]["away"]["score"] == 113
