"""git_commit(): HEAD when git works, `.deployed_commit` when it does not, "" when both are missing (2026-12-22)."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

from scripts import local_production as lp

SHA = "0123456789abcdef0123456789abcdef01234567"


def _git_returns(monkeypatch, stdout):
    monkeypatch.setattr(lp.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=stdout, returncode=0))


def _git_missing(monkeypatch):
    def boom(*a, **k):
        raise FileNotFoundError("git")
    monkeypatch.setattr(lp.subprocess, "run", boom)


def test_git_present_wins_even_with_a_file(monkeypatch, tmp_path):
    (tmp_path / ".deployed_commit").write_text("f" * 40, encoding="utf-8")
    monkeypatch.setattr(lp, "REPO_ROOT", tmp_path)
    _git_returns(monkeypatch, SHA + "\n")
    assert lp.git_commit() == SHA


def test_git_missing_reads_the_file(monkeypatch, tmp_path):
    (tmp_path / ".deployed_commit").write_text(SHA + "  archive of main\n", encoding="utf-8")
    monkeypatch.setattr(lp, "REPO_ROOT", tmp_path)
    _git_missing(monkeypatch)
    assert lp.git_commit() == SHA


def test_git_prints_nothing_not_a_repo_reads_the_file(monkeypatch, tmp_path):
    (tmp_path / ".deployed_commit").write_text(SHA, encoding="utf-8")
    monkeypatch.setattr(lp, "REPO_ROOT", tmp_path)
    _git_returns(monkeypatch, "")
    assert lp.git_commit() == SHA


def test_both_missing_is_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(lp, "REPO_ROOT", tmp_path)
    _git_missing(monkeypatch)
    assert lp.git_commit() == ""


def test_malformed_file_is_empty(monkeypatch, tmp_path):
    for text in ("not-a-sha", "ABCDEF" * 7, "", "abc123"):
        (tmp_path / ".deployed_commit").write_text(text, encoding="utf-8")
        monkeypatch.setattr(lp, "REPO_ROOT", tmp_path)
        _git_missing(monkeypatch)
        assert lp.git_commit() == ""
