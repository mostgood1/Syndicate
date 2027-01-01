"""The grader's guard: refuse predictions written at or after the start; flag numbers that beat the line implausibly."""
import importlib.util, os, sys

_here = os.path.join(os.path.dirname(__file__), "..", "scripts", "evaluation_feeds", "pregame_gap_grader.py")
_argv = sys.argv; sys.argv = [_argv[0]]
_spec = importlib.util.spec_from_file_location("pregame_gap_grader_under_test", _here)
G = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(G); sys.argv = _argv


def _frame(i, gen, kick, ours, actual, line):
    snap = {bk: {"spread": (-line, -110, -110)} for bk in ("fanatics", "draftkings", "fanduel")}
    return dict(game=str(i), gen_at=gen, kick=kick, model_margin=ours, margin=actual, snap={"pub": snap, "close": {}})


def test_guard_drops_predictions_written_after_the_start():
    frames = [_frame(1, 100, 200, 3, 5, 4), _frame(2, 250, 200, 3, 5, 4), _frame(3, 200, 200, 3, 5, 4)]
    kept, dropped, flags = G.guard(frames)
    assert [f["game"] for f in kept] == ["1"] and dropped == 2 and flags == []


def test_guard_flags_a_number_that_beats_the_line_by_too_much():
    frames = [_frame(i, 100, 200, 10 + (i % 3), 10 + (i % 3), 0) for i in range(120)]   # ours exactly right, line is 10 away
    kept, dropped, flags = G.guard(frames)
    assert dropped == 0 and any("IMPLAUSIBLE margin" in f for f in flags)


def test_guard_is_quiet_for_an_ordinary_number():
    frames = [_frame(i, 100, 200, 5, 5 + (i % 7) - 3, 5) for i in range(120)]
    assert G.guard(frames)[2] == []
