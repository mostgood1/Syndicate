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


# ---- real git history: a rebase or force-push must not carry an old green result onto a different base ----

import subprocess  # noqa: E402


def _g(repo, *args):
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
                                "GIT_COMMITTER_EMAIL": "t@x", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _commit(repo, rel, text, msg):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _g(repo, "add", "-A")
    _g(repo, "commit", "-q", "-m", msg)
    return _g(repo, "rev-parse", "HEAD")


def _repo(tmp_path, monkeypatch):
    _g(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, "code.py", "x = 1\n", "base")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(reuse, "_check_runs", lambda repo, sha: GREEN)
    return tmp_path


def _decide(capsys, before, head):
    assert reuse.main(["--before", before, "--head", head, "--repo", "o/r"]) == 0
    return capsys.readouterr().out


def test_merge_of_a_ledger_only_main_reuses_the_green_run(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, monkeypatch)
    _g(repo, "checkout", "-q", "-b", "pr")
    green = _commit(repo, "feature.py", "y = 1\n", "pr work")
    _g(repo, "checkout", "-q", "main")
    _commit(repo, ".syndicate/lanes.md", "lane\n", "main: ledger only")
    _g(repo, "checkout", "-q", "pr")
    _g(repo, "merge", "-q", "--no-edit", "main")
    assert "reuse=yes" in _decide(capsys, green, _g(repo, "rev-parse", "HEAD"))


def test_merge_of_a_main_that_brought_code_runs_the_tests(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, monkeypatch)
    _g(repo, "checkout", "-q", "-b", "pr")
    green = _commit(repo, "feature.py", "y = 1\n", "pr work")
    _g(repo, "checkout", "-q", "main")
    _commit(repo, "other.py", "z = 1\n", "main: code")
    _g(repo, "checkout", "-q", "pr")
    _g(repo, "merge", "-q", "--no-edit", "main")
    out = _decide(capsys, green, _g(repo, "rev-parse", "HEAD"))
    assert "reuse=no" in out and "other.py" in out


def test_a_rebase_onto_a_main_with_code_does_not_reuse(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, monkeypatch)
    _g(repo, "checkout", "-q", "-b", "pr")
    green = _commit(repo, "feature.py", "y = 1\n", "pr work")
    _g(repo, "checkout", "-q", "main")
    _commit(repo, "other.py", "z = 1\n", "main: code")
    _g(repo, "checkout", "-q", "pr")
    _g(repo, "rebase", "-q", "main")                   # rewrites the PR's commit: a force-push on GitHub
    assert "reuse=no" in _decide(capsys, green, _g(repo, "rev-parse", "HEAD"))


def test_a_previous_head_missing_from_the_clone_does_not_reuse(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, monkeypatch)
    head = _commit(repo, "feature.py", "y = 1\n", "pr work")
    assert "reuse=no" in _decide(capsys, "1" * 40, head)
