"""`session_worktree.py land --lane X` must find lane X in whichever worktree holds it.

MEASURED 2026-09-28. A worktree is named after the lane that OPENED it, and a
session opened a second lane inside it. `land --lane lane-open-marker-primary-tree`
died with `FATAL: no worktree at .../lane-open-marker-primary-tree`, run from
inside the worktree that held that lane's commit, because `land` only looked at
`<root>/<slug>`. The commit reached main only when landed under the FIRST lane's
name.

These use a real bare origin, a real primary tree and real worktrees. Only the
two ledger checkers are stubbed, because they are repo scripts the fixture does
not have.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "session_worktree.py"
EM = chr(0x2014)


def _load():
    spec = importlib.util.spec_from_file_location("session_worktree_land_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(*args, cwd) -> str:
    done = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
    return done.stdout.strip()


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    (base / "gitconfig").write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(base / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key in ("GIT_AUTHOR", "GIT_COMMITTER"):
        monkeypatch.setenv(f"{key}_NAME", "test")
        monkeypatch.setenv(f"{key}_EMAIL", "test@example.invalid")
    r = SimpleNamespace(origin=base / "origin.git", main=base / "main", sessions=base / "sessions")
    _git("init", "-q", "--bare", "-b", "main", str(r.origin), cwd=base)
    _git("init", "-q", "-b", "main", str(r.main), cwd=base)
    (r.main / ".syndicate").mkdir()
    (r.main / ".syndicate" / "lanes.md").write_text("# Lanes\n\n## OPEN\n\n", encoding="utf-8")
    _git("add", "-A", cwd=r.main)
    _git("commit", "-q", "-m", "c0", cwd=r.main)
    _git("remote", "add", "origin", str(r.origin), cwd=r.main)
    _git("push", "-q", "-u", "origin", "main", cwd=r.main)
    r.sessions.mkdir()
    mod = _load()
    monkeypatch.setattr(mod, "REPO_ROOT", r.main)
    monkeypatch.setattr(mod, "_run_checkers", lambda cwd: [])
    r.mod = mod
    return r


def _open(repo, slug: str) -> Path:
    path = repo.sessions / slug
    _git("worktree", "add", "-q", "-b", f"session/{slug}", str(path), "origin/main", cwd=repo.main)
    return path


def _add_lane(tree: Path, slug: str) -> None:
    """Open a lane inside `tree` and commit it, as lane_open.py + a commit would."""
    lanes = tree / ".syndicate" / "lanes.md"
    lanes.write_text(lanes.read_text(encoding="utf-8")
                     + f"### {slug} {EM} OPEN {EM} opened 2026-09-28 {EM} session s\n"
                     + "- Goal: g\n- Files: x.py\n\n", encoding="utf-8")
    (tree / ".syndicate" / f"{slug}.txt").write_text("work\n")
    _git("add", "-A", cwd=tree)
    _git("commit", "-q", "-m", f"work for {slug}", cwd=tree)


def test_second_lane_lands_from_the_worktree_that_holds_it(repo, capsys):
    """THE REPRODUCTION."""
    first = _open(repo, "first-lane")
    _add_lane(first, "second-lane")

    rc = repo.mod.cmd_land(Namespace(lane="second-lane", root=repo.sessions,
                                     dry_run=False, allow_duplicate_ids=False))

    assert rc == 0, capsys.readouterr().out
    assert "lands from worktree" in capsys.readouterr().out
    assert "work for second-lane" in _git("log", "--oneline", "main", cwd=repo.origin)


def test_exact_worktree_name_still_wins(repo):
    exact = _open(repo, "the-lane")
    other = _open(repo, "other-lane")
    _add_lane(other, "the-lane")
    path, branch = repo.mod._land_target("the-lane", repo.sessions, cwd=other)
    assert (path.resolve(), branch) == (exact.resolve(), "session/the-lane")


def test_the_worktree_you_are_in_wins_when_several_carry_the_lane(repo):
    """Every worktree rebased after a lane lands carries its block."""
    a, b = _open(repo, "wt-a"), _open(repo, "wt-b")
    _add_lane(a, "shared-lane")
    _add_lane(b, "shared-lane")
    path, branch = repo.mod._land_target("shared-lane", repo.sessions, cwd=b / ".syndicate")
    assert (path, branch) == (b.resolve(), "session/wt-b")


def test_several_candidates_and_none_is_yours_refuses(repo):
    a, b = _open(repo, "wt-a"), _open(repo, "wt-b")
    _add_lane(a, "shared-lane")
    _add_lane(b, "shared-lane")
    with pytest.raises(SystemExit, match="2 session worktrees"):
        repo.mod._land_target("shared-lane", repo.sessions, cwd=repo.main)


def test_unknown_lane_is_still_fatal(repo):
    _open(repo, "wt-a")
    with pytest.raises(SystemExit, match="no worktree at"):
        repo.mod._land_target("no-such-lane", repo.sessions, cwd=repo.main)


# ---- `land` pushes straight to main, so it lands the ledger only; code goes through a PR (2026-12-23) ----

def _commit_file(tree: Path, rel: str, msg: str) -> None:
    f = tree / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("x = 1\n", encoding="utf-8")
    _git("add", "-A", cwd=tree)
    _git("commit", "-q", "-m", msg, cwd=tree)


def _land(repo, lane, **kw):
    ns = dict(lane=lane, root=repo.sessions, dry_run=False, allow_duplicate_ids=False)
    ns.update(kw)
    return repo.mod.cmd_land(Namespace(**ns))


def test_land_refuses_code_and_points_to_a_pull_request(repo, capsys):
    wt = _open(repo, "code-lane")
    _commit_file(wt, "docs/ai_context/note.md", "docs ok")
    _commit_file(wt, "syndicate/features/nhl/live_resim.py", "runtime code")
    before = _git("rev-parse", "main", cwd=repo.origin)

    rc = _land(repo, "code-lane")

    out = capsys.readouterr().out
    assert rc == 1 and "REFUSING" in out and "syndicate/features/nhl/live_resim.py" in out
    assert "docs/ai_context/note.md" not in out.split("REFUSING")[1].split("pull request:")[1].split("Land only")[0]
    assert "pull request" in out and "claude/code-lane-" in out
    assert _git("rev-parse", "main", cwd=repo.origin) == before, "nothing may reach main"


def test_land_still_lands_ledger_docs_and_reports(repo, capsys):
    wt = _open(repo, "ledger-lane")
    _commit_file(wt, ".syndicate/findings_x.md", "finding")
    _commit_file(wt, "docs/ai_context/todo.md", "todo")
    _commit_file(wt, "reports/x/history.jsonl", "report")

    rc = _land(repo, "ledger-lane")

    assert rc == 0, capsys.readouterr().out
    log = _git("log", "--oneline", "main", cwd=repo.origin)
    assert "finding" in log and "todo" in log and "report" in log


def test_land_code_only_with_a_stated_reason(repo, capsys):
    wt = _open(repo, "revert-lane")
    _commit_file(wt, "scripts/fix.py", "revert")

    assert _land(repo, "revert-lane", allow_code="") == 1
    rc = _land(repo, "revert-lane", allow_code="revert: bad load")

    out = capsys.readouterr().out
    assert rc == 0 and "ALLOW-CODE" in out and "revert: bad load" in out
    assert "revert" in _git("log", "--oneline", "main", cwd=repo.origin)
    record = _git("show", "main:.syndicate/land_allow_code.md", cwd=repo.origin)
    assert "revert-lane" in record and "revert: bad load" in record and "scripts/fix.py" in record


def test_a_code_refusal_holds_under_dry_run_too(repo, capsys):
    wt = _open(repo, "dry-lane")
    _commit_file(wt, "tests/test_new.py", "a test")
    assert _land(repo, "dry-lane", dry_run=True) == 1
    assert "REFUSING" in capsys.readouterr().out


# ---- main is protected (2026-12-23): against a GitHub origin `land` opens a PR, waits for checks, merges ----

def _fake_gh(monkeypatch, repo, conclusions):
    calls = []

    def gh(*args, stdin=None):
        calls.append(args)
        text = " ".join(args)
        out = ""
        if "-X POST" in text and "/pulls" in text:
            out = "77"
        elif "check-runs" in text:
            out = json.dumps([[n, "completed", c] for n, c in conclusions])
        return subprocess.CompletedProcess(args, 0, out, "")

    monkeypatch.setattr(repo.mod, "_github_slug", lambda path: "owner/repo")
    monkeypatch.setattr(repo.mod, "_gh", gh)
    return calls


def test_land_against_github_opens_a_pr_and_merges_on_green(repo, monkeypatch, capsys):
    wt = _open(repo, "pr-lane")
    _commit_file(wt, ".syndicate/findings_pr.md", "finding")
    calls = _fake_gh(monkeypatch, repo, [("plan", "success"), ("test", "success"), ("pytest-baseline", "skipped")])
    before = _git("rev-parse", "main", cwd=repo.origin)

    rc = _land(repo, "pr-lane")

    out = capsys.readouterr().out
    assert rc == 0 and "through PR 77" in out, out
    assert _git("rev-parse", "main", cwd=repo.origin) == before, "main moves only through the PR merge"
    assert any("merge" in " ".join(c) and "merge_method=squash" in " ".join(c) for c in calls)


def test_land_against_github_does_not_merge_on_a_red_check(repo, monkeypatch, capsys):
    wt = _open(repo, "red-lane")
    _commit_file(wt, ".syndicate/findings_red.md", "finding")
    calls = _fake_gh(monkeypatch, repo, [("plan", "success"), ("test", "failure")])

    rc = _land(repo, "red-lane")

    assert rc == 1 and "CHECKS FAILED" in capsys.readouterr().out
    assert not any("merge_method" in " ".join(c) for c in calls)
