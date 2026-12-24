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


def test_manual_bet_pages_odds_feed_and_grade_are_full():
    for f in ("syndicate/features/shared/bet_slip.py", "syndicate/features/shared/cell_grades.py",
              "syndicate/features/shared/oddsapi_quota.py", "syndicate/features/shared/game_chip_scoreboard.py",
              "scripts/grade_suggested_set.py", "syndicate/blueprints/opportunity_board.py",
              "scripts/fetch_soccer_oddsapi_odds_local.py"):
        assert _c([f])["mode"] == "full", f


def test_full_baseline_gate_for_deploys():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    import deploy_preflight as dp

    sha = "a" * 40
    ok = lambda s: [{"name": "full-baseline", "conclusion": "success", "run_id": 7}]
    assert dp.full_baseline_problem(sha, "", ok)[0] is None
    # a PR-time job, a red job, or no job is NOT a full baseline on this exact commit
    for jobs in ([{"name": "pytest-targeted", "conclusion": "success"}],
                 [{"name": "full-baseline", "conclusion": "failure"}], []):
        assert dp.full_baseline_problem(sha, "", lambda s, j=jobs: j)[0]

    def boom(s):
        raise RuntimeError("no network")
    assert "could not read CI" in dp.full_baseline_problem(sha, "", boom)[0]  # fails CLOSED
    assert dp.full_baseline_problem(sha, "revert of abc", boom)[0] is None      # waiver
    assert dp.full_baseline_problem("", "", boom)[0] is None                    # no target: not this gate's call


def test_reverse_import_hop_finds_indirect_dependents():
    assert "scripts/surface_consistency_check.py" in sel.importers("scripts/portfolio_monitor_probe.py", {})


def test_a_source_edit_also_runs_the_tests_that_scan_the_source_tree():
    """PR 365 edited scripts/session_worktree.py; its targeted run missed tests/test_ledger_writers_byte_safe.py
    (it parametrizes over every script on disk and imports none), and main went red."""
    res = sel.classify(["scripts/session_worktree.py"])
    assert res["mode"] == "targeted", res
    assert "tests/test_ledger_writers_byte_safe.py" in res["tests"].split(), res
    assert "tests/test_session_worktree_land.py" in res["tests"].split(), res


def test_a_test_only_change_does_not_pull_in_the_scan_tests():
    res = sel.classify(["tests/test_ci_select_tests.py"])
    assert res["mode"] == "targeted" and res["tests"] == "tests/test_ci_select_tests.py", res


def _fake_repo(tmp_path, monkeypatch, files):
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
    monkeypatch.setattr(sel, "REPO", str(tmp_path))


SCAN = "from pathlib import Path\ndef test_x():\n    list(Path('scripts').glob('*.py'))\n"


def test_a_standalone_script_runs_only_the_scan_tests_not_the_full_suite(tmp_path, monkeypatch):
    _fake_repo(tmp_path, monkeypatch, {"scripts/read_thing.py": "print(1)\n", "tests/test_scan.py": SCAN,
                                       "tests/test_other.py": "def test_y():\n    pass\n"})
    res = sel.classify(["scripts/read_thing.py"], tests=["tests/test_scan.py", "tests/test_other.py"])
    assert res["mode"] == "targeted" and res["tests"] == "tests/test_scan.py", res


def test_a_script_another_file_names_or_imports_stays_full(tmp_path, monkeypatch):
    _fake_repo(tmp_path, monkeypatch, {"scripts/read_thing.py": "print(1)\n", "tests/test_scan.py": SCAN,
                                       "syndicate/runner.py": "import subprocess\nsubprocess.run(['python', 'scripts/read_thing.py'])\n"})
    assert sel.classify(["scripts/read_thing.py"], tests=["tests/test_scan.py"])["mode"] == "full"


def test_a_script_with_a_syntax_error_stays_full(tmp_path, monkeypatch):
    _fake_repo(tmp_path, monkeypatch, {"scripts/broken_thing.py": "def (:\n", "tests/test_scan.py": SCAN})
    assert sel.classify(["scripts/broken_thing.py"], tests=["tests/test_scan.py"])["mode"] == "full"


def test_an_unreferenced_module_outside_scripts_stays_full(tmp_path, monkeypatch):
    _fake_repo(tmp_path, monkeypatch, {"syndicate/features/x/lonely_module.py": "x = 1\n", "tests/test_scan.py": SCAN})
    assert sel.classify(["syndicate/features/x/lonely_module.py"], tests=["tests/test_scan.py"])["mode"] == "full"


def test_a_test_that_only_imports_a_scanning_script_is_a_scan_test(tmp_path, monkeypatch):
    """test_probability_differential imports a script whose own code walks every script for converters."""
    _fake_repo(tmp_path, monkeypatch, {
        "scripts/walker.py": "import os\nfor _ in os.walk('scripts'):\n    pass\n",
        "scripts/read_thing.py": "print(1)\n",
        "tests/test_uses_walker.py": "from scripts import walker\n\ndef test_x():\n    pass\n",
        "tests/test_other.py": "def test_y():\n    pass\n"})
    tests = ["tests/test_uses_walker.py", "tests/test_other.py"]
    res = sel.classify(["scripts/read_thing.py"], tests=tests)
    assert res["mode"] == "targeted" and res["tests"] == "tests/test_uses_walker.py", res


def test_the_real_probability_differential_test_is_a_scan_test():
    assert "tests/test_probability_differential.py" in sel.scan_tests(sel._test_files(), {})
