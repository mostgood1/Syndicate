import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import ci_reuse_green as reuse  # noqa: E402

GREEN = [{"name": "pytest-baseline", "conclusion": "success"}, {"name": "test", "conclusion": "success"}]


def test_ledger_only_since_a_green_run_is_reused():
    ok, why = reuse.decide([".syndicate/lanes.md", "docs/ai_context/todo.md"], GREEN)
    assert ok, why


def test_any_code_since_the_green_run_is_not_reused():
    ok, why = reuse.decide([".syndicate/lanes.md", "syndicate/features/nba/props.py"], GREEN)
    assert not ok and "syndicate/features/nba/props.py" in why


def test_a_run_that_was_not_green_is_never_reused():
    for state in (None, "failure", "cancelled", "skipped"):
        runs = [{"name": "pytest-baseline", "conclusion": state}]
        assert not reuse.decide([".syndicate/lanes.md"], runs)[0], state


def test_only_the_test_jobs_count_as_green():
    assert not reuse.decide([".syndicate/lanes.md"], [{"name": "test", "conclusion": "success"}])[0]


def test_targeted_green_counts_too():
    assert reuse.decide(["README.md"], [{"name": "pytest-targeted", "conclusion": "success"}])[0]


def test_unreadable_inputs_do_not_reuse(capsys):
    assert reuse.main(["--before", "", "--head", "abc"]) == 0
    assert "reuse=no" in capsys.readouterr().out
    assert reuse.main(["--before", "0" * 40, "--head", "abc"]) == 0
    assert "reuse=no" in capsys.readouterr().out
