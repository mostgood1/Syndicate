"""`scripts/ci_select_tests.py` fails SAFE: anything unclassified is `full`."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import ci_select_tests as sel  # noqa: E402

TESTS = ["tests/test_a.py", "tests/test_b.py"]


def _c(files):
    return sel.classify(files, tests=TESTS)


def test_ledger_and_docs_only_skip():
    assert _c([".syndicate/lanes.md", "docs/ai_context/todo.md", "README.md"])["mode"] == "skip"


def test_empty_diff_is_full():
    assert _c([])["mode"] == "full"


def test_betting_paths_always_full():
    for f in ("pipeline/execute_portfolio.py", "syndicate/features/shared/live_gameline_join.py",
              "syndicate/features/shared/kalshi_catalogue.py", "scripts/local_production.py",
              ".github/workflows/ci.yml", "requirements.txt", "tests/conftest.py"):
        assert _c([f])["mode"] == "full", f


def test_mixed_ledger_and_betting_is_full():
    assert _c([".syndicate/lanes.md", "pipeline/portfolio_commit.py"])["mode"] == "full"


def test_unmapped_code_file_is_full():
    assert _c(["syndicate/features/nhl/zzz_unreferenced_module.py"])["mode"] == "full"


def test_non_python_file_is_full():
    assert _c(["syndicate/static/app.js"])["mode"] == "full"


def test_changed_test_file_is_targeted():
    res = _c(["tests/test_ci_select_tests.py"])
    assert res["mode"] == "targeted" and "tests/test_ci_select_tests.py" in res["tests"]


def test_shared_test_helper_is_full():
    assert _c(["tests/helpers_shared.py"])["mode"] == "full"


def test_subset_gate_ignores_unrun_baselined_failures(tmp_path):
    """A targeted run never saw most baselined failures: that must not read as 'fixed'."""
    import json
    import pytest_baseline as pb

    base = tmp_path / "b.json"
    base.write_text(json.dumps({"failing": ["tests.test_x::test_known"]}))
    junit = tmp_path / "j.xml"
    junit.write_text('<testsuites><testsuite><testcase classname="tests.test_y" name="test_ok"/></testsuite></testsuites>')
    args = ["--baseline", str(base), "--junit", str(junit)]
    assert pb.main(args) == pb.EXIT_BASELINE_STALE
    assert pb.main(args + ["--subset"]) == pb.EXIT_OK
    junit.write_text('<testsuites><testsuite><testcase classname="tests.test_y" name="test_new"><failure/></testcase></testsuite></testsuites>')
    assert pb.main(args + ["--subset"]) == pb.EXIT_NEW_FAILURES
