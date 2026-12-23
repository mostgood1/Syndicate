"""Falsification suite for `.claude/hooks/deploy-guard.py`.

A guard is only worth having if it can be shown to BLOCK the thing it exists to
stop and to ALLOW the thing it must never touch. Both directions are asserted
here, because the predecessor failed each way at least once:

  * it BLOCKED reads -- `sed -n '1,22p' scripts/<entrypoint>.py` was refused as a
    deploy, and so was the edit that would have fixed it, because the pattern was
    a bare substring of the script's own name;
  * it BLOCKED everything -- once the coordinator session was archived, the
    allow-branch (`session_id in coordinator.id`) became unreachable and no
    session could deploy at all.

The hook is executed as a subprocess with a JSON payload on stdin, exactly the
way Claude Code invokes it, so these tests exercise the real entrypoint rather
than imported internals.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOK = REPO_ROOT / ".claude" / "hooks" / "deploy-guard.py"

ALLOW, BLOCK = 0, 2
SESSION = "test-session-0001"
LANE = "test-lane"

DEPLOY_CMD = "python scripts/render_deploy.py --service web --commit abc1234"


def hook_env(tmp_root: Path, **overrides: str) -> dict:
    """The real environment, minus anything that would pre-empt the guard.

    It must inherit PATH: the render.yaml branch shells out to `git`, and an
    empty PATH makes that raise, which the guard reads as "cannot prove the push
    carries render.yaml" and allows. That is correct behaviour for the guard and
    a silently vacuous test -- the blocking branch never ran at all.
    """
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(tmp_root))
    env.pop("SYNDICATE_DEPLOY_GUARD", None)
    env.update(overrides)
    return env


def run_hook(tmp_root: Path, command: str, session_id: str = SESSION,
             cwd: "Path | None" = None, **env_overrides: str) -> subprocess.CompletedProcess:
    payload = {"tool_name": "Bash", "session_id": session_id,
               "tool_input": {"command": command}}
    if cwd is not None:
        payload["cwd"] = str(cwd)
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(payload).encode("utf-8"),
        capture_output=True,
        env=hook_env(tmp_root, **env_overrides),
        timeout=60,
    )


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    """A throwaway repo root: lane marker set, no claims and no receipts."""
    (tmp_path / ".syndicate").mkdir()
    (tmp_path / ".syndicate" / (".current-lane." + SESSION)).write_text(LANE, encoding="utf-8")
    return tmp_path


def give_claim(root: Path, service: str = "web", holder: str = LANE,
               age_seconds: float = 0.0, ttl: float = 2700.0) -> None:
    d = root / ".syndicate" / "deploy_claims"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{service}.json").write_text(json.dumps(
        {"holder": holder, "acquired_at": time.time() - age_seconds, "ttl_seconds": ttl}),
        encoding="utf-8")


def give_receipt(root: Path, service: str = "web", verdict: str = "CLEAR",
                 age_seconds: float = 0.0, target_commit: str | None = "abc1234") -> None:
    d = root / ".syndicate" / "deploy" / "preflight"
    d.mkdir(parents=True, exist_ok=True)
    payload = {"service": service, "verdict": verdict,
               "written_at": time.time() - age_seconds}
    if target_commit is not None:
        payload["target_commit"] = target_commit
    (d / f"{service}.json").write_text(json.dumps(payload), encoding="utf-8")


# --------------------------------------------------------------------------
# It must ALLOW. These are the false positives that get a guard deleted.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "sed -n '1,22p' scripts/render_deploy.py",
    "cat scripts/render_deploy.py",
    "grep -n 'SERVICE_IDS' scripts/render_deploy.py",
    "wc -l scripts/render_deploy.py",
    "git log --oneline -- scripts/render_deploy.py",
])
def test_reading_the_entrypoint_is_not_a_deploy(root, command):
    """The exact regression that blocked this file's own rewrite."""
    assert run_hook(root, command).returncode == ALLOW


@pytest.mark.parametrize("command", [
    "python scripts/render_events.py --service web",
    "python scripts/render_logs.py --service refresh-worker --limit 50",
    "python scripts/check_deploy_safety.py",
    "curl -s -H \"Authorization: Bearer $K\" https://api.render.com/v1/services/srv-d88ahvrbc2fs73eodu30/deploys",
])
def test_render_api_reads_are_never_blocked(root, command):
    """Read paths hit the API constantly; a guard that blocks them gets disabled."""
    assert run_hook(root, command).returncode == ALLOW


def test_ordinary_push_is_not_a_deploy(root):
    assert run_hook(root, "git push origin main").returncode == ALLOW


# --------------------------------------------------------------------------
# It must BLOCK. Without these the guard is decorative.
# --------------------------------------------------------------------------

def test_deploy_without_any_locks_is_blocked(root):
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == BLOCK
    assert b"NOT HELD by anyone" in result.stderr


def test_block_message_names_the_command_that_clears_it(root):
    """Every refusal must be self-serve -- this is the whole point of the redesign."""
    stderr = run_hook(root, DEPLOY_CMD).stderr.decode()
    assert "deploy_claim.py acquire --service web" in stderr
    assert "deploy_preflight.py --service web" in stderr
    assert LANE in stderr


def test_claim_alone_is_not_enough(root):
    give_claim(root)
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == BLOCK
    assert b"no preflight has been run" in result.stderr


def test_preflight_alone_is_not_enough(root):
    give_receipt(root)
    assert run_hook(root, DEPLOY_CMD).returncode == BLOCK


def test_foreign_claim_blocks_and_names_the_holder(root):
    give_claim(root, holder="some-other-lane")
    give_receipt(root)
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == BLOCK
    assert b"some-other-lane" in result.stderr
    assert b"--force" in result.stderr


def test_expired_claim_does_not_count_as_held(root):
    give_claim(root, age_seconds=3600, ttl=2700)      # 60 min old, 45 min ttl
    give_receipt(root)
    assert run_hook(root, DEPLOY_CMD).returncode == BLOCK


def test_stale_preflight_does_not_count(root):
    give_claim(root)
    give_receipt(root, age_seconds=3600)              # 60 min old, 15 min limit
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == BLOCK
    assert b"min old" in result.stderr


def test_hold_verdict_does_not_count_as_clear(root):
    give_claim(root)
    give_receipt(root, verdict="HOLD")
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == BLOCK
    assert b"not CLEAR" in result.stderr


def test_corrupt_claim_blocks_rather_than_reading_as_free(root):
    """An unknown must not land on the permissive branch."""
    d = root / ".syndicate" / "deploy_claims"
    d.mkdir(parents=True, exist_ok=True)
    (d / "web.json").write_text("{not json", encoding="utf-8")
    give_receipt(root)
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == BLOCK
    assert b"does not parse" in result.stderr


# --------------------------------------------------------------------------
# Python/JS POSTs to the deploys endpoint. Lane `deploy-guard-python-post`.
# Before it, a urllib POST matched the endpoint, failed the curl-only POST
# intent, and was ALLOWED UNCHECKED -- both web deploys of 2026-09-15 were that
# shape. Each block test has an allow twin, so neither direction is vacuous.
# --------------------------------------------------------------------------

WEB_DEPLOYS_URL = "https://api.render.com/v1/services/srv-d88ahvrbc2fs73eodu30/deploys"

# The exact shape of the two 2026-09-15 web deploy commands (heredoc, urllib).
PY_DEPLOY_AS_RUN = (
    "( cd /c/tmp/syndicate-sessions/x && py -3 - --commit abc1234 <<'EOF'\n"
    "# POST " + WEB_DEPLOYS_URL + "  commitId abc1234 (web)\n"
    "import json, subprocess, sys, urllib.request\n"
    "req = urllib.request.Request(\n"
    "    \"" + WEB_DEPLOYS_URL + "\",\n"
    "    data=json.dumps({\"commitId\": full}).encode(), method=\"POST\",\n"
    "    headers={\"Authorization\": \"Bearer \" + key},\n"
    ")\n"
    "EOF\n)"
)


def test_a_python_urllib_deploy_is_guarded(root):
    result = run_hook(root, PY_DEPLOY_AS_RUN)
    assert result.returncode == BLOCK
    assert b"Python/JS POST" in result.stderr


def test_requests_post_to_deploys_is_guarded(root):
    cmd = ("python -c \"import requests; requests.post('" + WEB_DEPLOYS_URL + "', "
           "json={'commitId': 'abc1234'})\"")
    assert run_hook(root, cmd).returncode == BLOCK


def test_a_urllib_request_with_a_body_is_a_post_even_without_method(root):
    cmd = ("python -c \"import urllib.request as u; "
           "u.urlopen(u.Request('" + WEB_DEPLOYS_URL + "', data=b'{}'))\"")
    assert run_hook(root, cmd).returncode == BLOCK


@pytest.mark.parametrize("command", [
    # List deploys, then read one: GETs, no body, no method.
    "python -c \"import urllib.request as u; u.urlopen(u.Request('" + WEB_DEPLOYS_URL + "?limit=3', "
    "headers={'Authorization': 'Bearer k'}))\"",
    "python -c \"import urllib.request as u; u.urlopen('" + WEB_DEPLOYS_URL + "/dep-abc123')\"",
    # A comment naming the endpoint is not a POST.
    "py -3 - <<'EOF'\n# POST " + WEB_DEPLOYS_URL + " was the deploy\nprint('reading only')\nEOF",
])
def test_python_reads_of_the_deploys_endpoint_are_never_blocked(root, command):
    assert run_hook(root, command).returncode == ALLOW


def test_a_post_elsewhere_beside_a_deploys_read_is_not_a_deploy(root):
    """The measurement-script shape: GET the deploy list, POST to the app."""
    cmd = ("py -3 - <<'EOF'\n"
           "import json, urllib.request\n"
           "r = urllib.request.Request('" + WEB_DEPLOYS_URL + "?limit=3', headers={'Authorization': 'Bearer k'})\n"
           "print(urllib.request.urlopen(r).read())\n"
           "q = urllib.request.Request('https://syndicate-an21.onrender.com/api/intelligence/query', "
           "data=json.dumps({'q': 1}).encode(), method='POST')\n"
           "EOF")
    assert run_hook(root, cmd).returncode == ALLOW


def test_a_python_deploy_with_both_locks_is_allowed(root):
    """off != on for the block tests above."""
    give_claim(root)
    give_receipt(root)
    cmd = ("python -c \"import urllib.request as u; u.urlopen(u.Request('" + WEB_DEPLOYS_URL + "', "
           "data=b'{\\\"commitId\\\": \\\"abc1234\\\"}', method='POST'))\"")
    result = run_hook(root, cmd)
    assert result.returncode == ALLOW, result.stderr


def test_a_python_deploys_commit_id_is_bound_to_the_receipt(root):
    """A CLEAR for one SHA must not authorise a Python deploy of another."""
    give_claim(root)
    give_receipt(root, target_commit="fff0000")
    cmd = ("py -3 - <<'EOF'\n"
           "import json, urllib.request\n"
           "req = urllib.request.Request(\n"
           "    '" + WEB_DEPLOYS_URL + "',\n"
           "    data=json.dumps({\"commitId\": \"abc1234\"}).encode(), method='POST')\n"
           "EOF")
    result = run_hook(root, cmd)
    assert result.returncode == BLOCK
    assert b"but this deploys abc1234" in result.stderr


# --------------------------------------------------------------------------
# Deploys made by a SCRIPT FILE the command runs. Lane `deploy-guard-file-scripts`.
# The guard read command text only, so `py -3 deploy.py` passed unchecked. Every
# block test has an allow twin, and the repo's own read-only scripts are copied
# in and run for real, so the allow side is not vacuous.
# --------------------------------------------------------------------------

PY_DEPLOY_FILE = (
    "import json, urllib.request\n"
    "req = urllib.request.Request(\n"
    "    '" + WEB_DEPLOYS_URL + "',\n"
    "    data=json.dumps({'commitId': 'abc1234'}).encode(), method='POST')\n"
    "urllib.request.urlopen(req)\n"
)

# The graft builder's read, verbatim in shape: a GET, then an ASSIGNMENT named data.
PY_GET_THEN_DATA_ASSIGNMENT = (
    "import json, urllib.request\n"
    "req = urllib.request.Request(\n"
    "    '" + WEB_DEPLOYS_URL + "?limit=5',\n"
    "    headers={'Authorization': 'Bearer k', 'Accept': 'application/json'})\n"
    "data = json.loads(urllib.request.urlopen(req, timeout=60).read().decode())\n"
)


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("runner", ["py -3 deploy_it.py", "python deploy_it.py", "py -3 -u deploy_it.py",
                                    "cd somewhere && python3 deploy_it.py --flag x"])
def test_a_script_file_that_deploys_is_guarded(root, runner):
    _write(root, "deploy_it.py", PY_DEPLOY_FILE)
    result = run_hook(root, runner)
    assert result.returncode == BLOCK, result.stderr
    assert b"script file" in result.stderr


def test_a_script_file_run_by_absolute_path_is_guarded(root):
    path = _write(root, "sub/deploy_it.py", PY_DEPLOY_FILE)
    assert run_hook(root, "py -3 " + path.as_posix()).returncode == BLOCK


@pytest.mark.skipif(os.name != "nt", reason="Git Bash drive paths exist only on Windows")
def test_a_git_bash_drive_path_is_resolved(root):
    path = _write(root, "sub/deploy_it.py", PY_DEPLOY_FILE).as_posix()
    bash_path = "/" + path[0].lower() + path[2:]
    assert run_hook(root, "py -3 " + bash_path).returncode == BLOCK


def test_a_shell_script_with_a_curl_post_is_guarded(root):
    _write(root, "ship.sh", "#!/bin/sh\ncurl -X POST -H \"Authorization: Bearer $K\" \\\n  " + WEB_DEPLOYS_URL + "\n")
    assert run_hook(root, "bash ship.sh").returncode == BLOCK


@pytest.mark.parametrize("files,command", [
    ({"read_it.py": PY_GET_THEN_DATA_ASSIGNMENT}, "py -3 read_it.py"),
    ({}, "py -3 not_there.py"),
    ({"ship_read.sh": "curl -s -H \"Authorization: Bearer $K\" " + WEB_DEPLOYS_URL + "\ncurl -X POST -d '{}' https://example.com/hook\n"},
     "bash ship_read.sh"),
])
def test_read_only_or_missing_script_files_are_allowed(root, files, command):
    for rel, text in files.items():
        _write(root, rel, text)
    assert run_hook(root, command).returncode == ALLOW


def test_a_script_over_the_size_cap_is_allowed(root):
    _write(root, "big.py", PY_DEPLOY_FILE + "#" * (600 * 1024) + "\n")
    assert run_hook(root, "py -3 big.py").returncode == ALLOW


@pytest.mark.parametrize("rel,command", [
    ("scripts/deploy_preflight.py", "py -3 scripts/deploy_preflight.py --service web --holder x"),
    ("tests/test_deploy_guard.py", "py -3 -m pytest -q tests/test_deploy_guard.py"),
])
def test_the_repos_own_read_only_scripts_are_allowed(root, rel, command):
    """Copied from the repo and resolved for real -- not a missing-file pass."""
    _write(root, rel, (REPO_ROOT / rel).read_text(encoding="utf-8"))
    assert run_hook(root, command).returncode == ALLOW


def test_an_inline_data_assignment_after_a_deploys_get_is_not_a_post(root):
    assert run_hook(root, "py -3 - <<'EOF'\n" + PY_GET_THEN_DATA_ASSIGNMENT + "EOF").returncode == ALLOW


def test_a_script_deploy_with_both_locks_is_allowed(root):
    _write(root, "deploy_it.py", PY_DEPLOY_FILE)
    give_claim(root)
    give_receipt(root, target_commit="abc1234")
    result = run_hook(root, "py -3 deploy_it.py")
    assert result.returncode == ALLOW, result.stderr


def test_a_script_files_commit_id_is_bound_to_the_receipt(root):
    _write(root, "deploy_it.py", PY_DEPLOY_FILE)
    give_claim(root)
    give_receipt(root, target_commit="fff0000")
    result = run_hook(root, "py -3 deploy_it.py")
    assert result.returncode == BLOCK
    assert b"but this deploys abc1234" in result.stderr


def test_curl_post_to_deploys_endpoint_is_guarded(root):
    cmd = ("curl -X POST -H \"Authorization: Bearer $K\" "
           "https://api.render.com/v1/services/srv-d88ahvrbc2fs73eodu30/deploys")
    assert run_hook(root, cmd).returncode == BLOCK


# --------------------------------------------------------------------------
# Alias handling. `deploy_claim.py` and `deploy_preflight.py` both accept
# `web` and `syndicate` for one service, so a naive lookup lets two sessions
# each hold "the" web lock under a different name.
# --------------------------------------------------------------------------

def test_foreign_claim_under_the_other_alias_still_blocks(root):
    """`syndicate.json` and `web.json` are the SAME service."""
    give_claim(root, service="syndicate", holder="some-other-lane")
    give_receipt(root)
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == BLOCK
    assert b"some-other-lane" in result.stderr


def test_receipt_filed_under_the_other_alias_is_found(root):
    give_claim(root)
    give_receipt(root, service="syndicate")
    assert run_hook(root, DEPLOY_CMD).returncode == ALLOW


def test_newest_receipt_wins_not_the_most_permissive(root):
    """A fresh HOLD must revoke an older CLEAR filed under the sibling alias."""
    give_claim(root)
    give_receipt(root, service="syndicate", verdict="CLEAR", age_seconds=300)
    give_receipt(root, service="web", verdict="HOLD", age_seconds=0)
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == BLOCK
    assert b"not CLEAR" in result.stderr


# --------------------------------------------------------------------------
# The happy path, and the escape hatches.
# --------------------------------------------------------------------------

def test_claim_plus_fresh_preflight_allows_the_deploy(root):
    give_claim(root)
    give_receipt(root)
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == ALLOW
    assert b"DEPLOY GUARD: clear" in result.stderr
    assert b"release --service web" in result.stderr


def test_env_off_switch_stands_the_guard_down(root):
    """Proven against a command that is otherwise BLOCKED -- see the test above."""
    result = run_hook(root, DEPLOY_CMD, SYNDICATE_DEPLOY_GUARD="off")
    assert result.returncode == ALLOW


def test_break_glass_grant_allows_and_announces_itself(root):
    d = root / ".syndicate" / "deploy" / "grants"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{SESSION}.json").write_text(json.dumps(
        {"expires_epoch": time.time() + 600, "service": "web", "note": "testing"}),
        encoding="utf-8")
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == ALLOW
    assert b"BREAK-GLASS" in result.stderr


def test_expired_grant_is_not_a_grant(root):
    d = root / ".syndicate" / "deploy" / "grants"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{SESSION}.json").write_text(json.dumps(
        {"expires_epoch": time.time() - 1, "service": "web"}), encoding="utf-8")
    assert run_hook(root, DEPLOY_CMD).returncode == BLOCK


def test_malformed_payload_fails_open(root):
    result = subprocess.run(
        [sys.executable, str(HOOK)], input=b"not json at all",
        capture_output=True, timeout=60, env=hook_env(root),
    )
    assert result.returncode == ALLOW


def test_undeterminable_service_fails_open_loudly(root):
    """Ignorance allows -- but never silently."""
    cmd = ("curl -X POST -H \"Authorization: Bearer $K\" "
           "https://api.render.com/v1/services/srv-unknown999/deploys")
    result = run_hook(root, cmd)
    assert result.returncode == ALLOW
    assert b"could not determine the target service" in result.stderr


# --------------------------------------------------------------------------
# The receipt is bound to a SHA. Without this, one CLEAR authorises any deploy
# for 15 minutes -- including a commit that is off main, which is precisely
# what preflight's OFF_MAIN verdict exists to refuse.
# --------------------------------------------------------------------------

def test_receipt_for_a_different_commit_does_not_authorise_this_one(root):
    give_claim(root)
    give_receipt(root, target_commit="deadbee")
    result = run_hook(root, DEPLOY_CMD)            # deploys abc1234
    assert result.returncode == BLOCK
    assert b"is for deadbee" in result.stderr


def test_receipt_with_no_target_commit_vouches_for_nothing(root):
    give_claim(root)
    give_receipt(root, target_commit=None)
    result = run_hook(root, DEPLOY_CMD)
    assert result.returncode == BLOCK
    assert b"without --target-commit" in result.stderr


# Since 2026-11-16 (lane render-retirement, todo #766 D3') a render.yaml push is
# refused outright unless the override carries a REASON; the locks still apply after.
RENDER_YAML_REASON = {"SYNDICATE_ALLOW_RENDER_YAML_PUSH": "test: a deliberate blueprint change"}


def test_abbreviated_and_full_sha_are_the_same_commit(root):
    give_claim(root)
    give_receipt(root, target_commit="abc1234def5678901234567890abcdef12345678")
    result = run_hook(root, DEPLOY_CMD)            # deploys abc1234
    assert result.returncode == ALLOW


def test_render_yaml_push_needs_no_commit_binding(git_root):
    """A blueprint push carries no --commit; the binding must not block it."""
    _commit(git_root, "render.yaml", "services:\n  - name: web\n")
    for service in ("web", "refresh-worker", "live-odds-worker"):
        give_claim(git_root, service=service)
        give_receipt(git_root, service=service, target_commit=None)
    assert run_hook(git_root, "git push origin main", **RENDER_YAML_REASON).returncode == ALLOW


# --------------------------------------------------------------------------
# The render.yaml push branch, in a throwaway git repo.
#
# Ported from `.claude/hooks/test_deploy_guard_render_yaml.py`, which was
# deleted with the coordinator role it tested. Its point survives the redesign
# and is worth keeping: proving only the ALLOW direction of this branch ("a
# push with no render.yaml") is indistinguishable from the branch never running.
# `blueprint_sync` is the incident this path exists for.
# --------------------------------------------------------------------------

@pytest.fixture()
def git_root(tmp_path: Path) -> Path:
    def git(*args):
        return subprocess.run(["git", *args], cwd=tmp_path, capture_output=True, text=True)

    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / ".syndicate").mkdir()
    (tmp_path / ".syndicate" / (".current-lane." + SESSION)).write_text(LANE, encoding="utf-8")

    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD").stdout.strip()
    git("update-ref", "refs/remotes/origin/main", base)
    return tmp_path


def _commit(root: Path, name: str, body: str) -> None:
    (root / name).write_text(body, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
    subprocess.run(["git", "commit", "-qm", name], cwd=root, capture_output=True)


def test_push_of_code_only_is_allowed(git_root):
    _commit(git_root, "app.py", "x = 2\n")
    assert run_hook(git_root, "git push origin main").returncode == ALLOW


def _move_origin_main_with_render_yaml(root: Path) -> None:
    """origin/main gains a render.yaml commit AFTER this branch was cut (PR 349, 2026-12-23)."""
    def git(*a):
        return subprocess.run(["git", *a], cwd=root, capture_output=True, text=True)
    here = git("rev-parse", "HEAD").stdout.strip()
    git("checkout", "-q", "--detach", here)
    (root / "render.yaml").write_text("services:\n  - name: web\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "main moves: render.yaml")
    moved = git("rev-parse", "HEAD").stdout.strip()
    git("update-ref", "refs/remotes/origin/main", moved)
    git("checkout", "-q", "--detach", here)


def test_push_is_not_blocked_by_a_render_yaml_change_that_landed_on_main_after_the_branch_was_cut(git_root):
    """The compare base is the merge-base, not the tip of origin/main. A two-dot diff against a moved
    origin/main reported main's own render.yaml commit as part of the push and blocked a new branch
    that touched only lanes.md (NCAAF games lane, 2026-12-23)."""
    _move_origin_main_with_render_yaml(git_root)
    (git_root / "app.py").write_text("x = 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=git_root, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "code only"], cwd=git_root, capture_output=True)
    assert run_hook(git_root, "git push -u origin HEAD:refs/heads/new-branch").returncode == ALLOW


def test_push_still_blocks_when_the_branch_itself_carries_render_yaml_and_main_moved(git_root):
    _move_origin_main_with_render_yaml(git_root)
    _commit(git_root, "render.yaml", "services:\n  - name: web\n  - name: worker\n")
    result = run_hook(git_root, "git push -u origin HEAD:refs/heads/new-branch")
    assert result.returncode == BLOCK
    assert b"blueprint_sync" in result.stderr


def _worktree_of(root: Path, tmp_path: Path) -> Path:
    """A second checkout of `root`'s repo, the way a session worktree sits beside the primary tree."""
    wt = tmp_path.parent / (tmp_path.name + "-wt")
    subprocess.run(["git", "worktree", "add", "-q", "--detach", str(wt), "HEAD"], cwd=root, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=wt, capture_output=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=wt, capture_output=True)
    return wt


def test_guard_reads_the_pushing_worktree_not_the_primary_tree(git_root, tmp_path):
    """CLAUDE_PROJECT_DIR is the primary tree (clean, behind); the render.yaml commit is in the worktree."""
    wt = _worktree_of(git_root, tmp_path)
    _commit(wt, "render.yaml", "services:\n  - name: web\n")
    result = run_hook(git_root, "git push -u origin HEAD:refs/heads/new-branch", cwd=wt)
    assert result.returncode == BLOCK
    assert b"blueprint_sync" in result.stderr


def test_clean_worktree_is_allowed_when_the_primary_tree_looks_dirty(git_root, tmp_path):
    """The primary tree carries a render.yaml commit of its own; the pushing worktree does not."""
    wt = _worktree_of(git_root, tmp_path)
    _commit(git_root, "render.yaml", "services:\n  - name: web\n")
    (wt / "app.py").write_text("x = 3\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=wt, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "code only"], cwd=wt, capture_output=True)
    assert run_hook(git_root, "git push -u origin HEAD:refs/heads/new-branch", cwd=wt).returncode == ALLOW


@pytest.mark.parametrize("form", ["cd {wt} && git push -u origin HEAD:refs/heads/b",
                                  "git -C {wt} push -u origin HEAD:refs/heads/b",
                                  "cd '{wt}' ; git push origin HEAD:refs/heads/b",
                                  "git -C \"{wt}\" push origin HEAD:refs/heads/b"])
def test_a_push_that_names_its_folder_is_read_in_that_folder(git_root, tmp_path, form):
    """The shell starts in the (clean) primary tree; the command pushes the worktree that carries render.yaml."""
    wt = _worktree_of(git_root, tmp_path)
    _commit(wt, "render.yaml", "services:\n  - name: web\n")
    result = run_hook(git_root, form.format(wt=wt), cwd=git_root)
    assert result.returncode == BLOCK, form
    assert b"blueprint_sync" in result.stderr


@pytest.mark.parametrize("form", ["cd {wt} && git push origin HEAD:refs/heads/b",
                                  "git -C {wt} push origin HEAD:refs/heads/b"])
def test_a_named_clean_folder_is_allowed_even_when_the_shell_folder_carries_render_yaml(git_root, tmp_path, form):
    wt = _worktree_of(git_root, tmp_path)
    _commit(git_root, "render.yaml", "services:\n  - name: web\n")
    (wt / "app.py").write_text("x = 4\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=wt, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "code only"], cwd=wt, capture_output=True)
    assert run_hook(git_root, form.format(wt=wt), cwd=git_root).returncode == ALLOW


@pytest.mark.parametrize("form", ["cd $WT && git push origin HEAD:refs/heads/b",
                                  "git -C $(pwd)/../wt push origin HEAD:refs/heads/b",
                                  "cd /no/such/folder && git push origin HEAD:refs/heads/b",
                                  "git --git-dir=/x/.git push origin HEAD:refs/heads/b",
                                  "GIT_DIR=/x/.git git push origin HEAD:refs/heads/b"])
def test_a_push_whose_folder_cannot_be_resolved_is_blocked(git_root, form):
    """Cannot tell which tree is pushed -> block (unlike a diff git cannot run in a KNOWN tree)."""
    result = run_hook(git_root, form, cwd=git_root)
    assert result.returncode == BLOCK, form


def test_push_carrying_render_yaml_is_blocked(git_root):
    _commit(git_root, "render.yaml", "services:\n  - name: web\n")
    result = run_hook(git_root, "git push origin main")
    assert result.returncode == BLOCK
    assert b"blueprint_sync" in result.stderr


def test_render_yaml_push_is_blocked_even_with_all_three_locks(git_root):
    """The locks order deploys; they do not make a render.yaml push wanted."""
    _commit(git_root, "render.yaml", "services:\n  - name: web\n")
    for service in ("web", "refresh-worker", "live-odds-worker"):
        give_claim(git_root, service=service)
        give_receipt(git_root, service=service)
    result = run_hook(git_root, "git push origin main")
    assert result.returncode == BLOCK
    assert b"SYNDICATE_ALLOW_RENDER_YAML_PUSH" in result.stderr
    assert b"local_production.env" in result.stderr, "the refusal must name the fleet's real env path"


@pytest.mark.parametrize("bare", ["1", "true", "yes", "on"])
def test_a_bare_yes_is_not_a_reason(git_root, bare):
    _commit(git_root, "render.yaml", "services:\n  - name: web\n")
    for service in ("web", "refresh-worker", "live-odds-worker"):
        give_claim(git_root, service=service)
        give_receipt(git_root, service=service)
    result = run_hook(git_root, "git push origin main", SYNDICATE_ALLOW_RENDER_YAML_PUSH=bare)
    assert result.returncode == BLOCK


def test_the_retired_drift_override_does_nothing(git_root):
    """`SYNDICATE_ALLOW_BLUEPRINT_DRIFT=1` belonged to the retired Render drift check."""
    _commit(git_root, "render.yaml", "services:\n  - name: web\n")
    for service in ("web", "refresh-worker", "live-odds-worker"):
        give_claim(git_root, service=service)
        give_receipt(git_root, service=service)
    assert run_hook(git_root, "git push origin main", SYNDICATE_ALLOW_BLUEPRINT_DRIFT="1").returncode == BLOCK


def test_render_yaml_push_requires_all_three_services(git_root):
    """blueprint_sync rewrites env on EVERY service, so one lock is not enough."""
    _commit(git_root, "render.yaml", "services:\n  - name: web\n")
    give_claim(git_root, service="web")
    give_receipt(git_root, service="web")
    # A reason does not waive the locks.
    result = run_hook(git_root, "git push origin main", **RENDER_YAML_REASON)
    assert result.returncode == BLOCK
    stderr = result.stderr.decode()
    assert "refresh-worker" in stderr and "live-odds-worker" in stderr


def test_render_yaml_push_allowed_with_a_reason_and_all_three_locks(git_root):
    _commit(git_root, "render.yaml", "services:\n  - name: web\n")
    for service in ("web", "refresh-worker", "live-odds-worker"):
        give_claim(git_root, service=service)
        give_receipt(git_root, service=service)
    result = run_hook(git_root, "git push origin main", **RENDER_YAML_REASON)
    assert result.returncode == ALLOW
    assert b"a deliberate blueprint change" in result.stderr, "the reason must be echoed for the record"


# ---- the guard's own path handling: Windows / Git Bash spellings, and an honest message when it cannot tell ----

def _guard_namespace():
    """The hook's functions without running main(): everything above the final `try: sys.exit(main())`."""
    src = HOOK.read_text(encoding="utf-8").split("\ntry:\n    sys.exit(main())")[0]
    ns = {"__name__": "deploy_guard_under_test"}
    exec(compile(src, str(HOOK), "exec"), ns)
    return ns


@pytest.mark.parametrize("raw,expect", [
    ("/c/Users/me/work", "C:\\Users\\me\\work"),
    ("/mnt/d/proj dir/x", "D:\\proj dir\\x"),
    ("C:\\Users\\me", "C:\\Users\\me"),
    ("C:/Users/me", "C:\\Users\\me"),
])
def test_windows_and_git_bash_folders_resolve_to_the_native_spelling(raw, expect):
    assert _guard_namespace()["_to_native_path"](raw, nt=True) == expect


def test_home_spellings_expand(monkeypatch):
    monkeypatch.setenv("HOME", "/home/me")
    f = _guard_namespace()["_to_native_path"]
    assert f("~/work", nt=False) == "/home/me/work"
    assert f("$HOME/work", nt=False).endswith("/work") and "$" not in f("$HOME/work", nt=False)


@pytest.mark.parametrize("arg", ["$WT", "$(pwd)/x", "`pwd`/x", "%WT%\\x"])
def test_other_variables_stay_unresolvable(arg):
    assert _guard_namespace()["_folder_is_unresolvable"](arg) is True


def test_a_folder_name_that_contains_push_is_read_whole(git_root, tmp_path):
    """`seg.split("push")` cut `-C /x/a_push_b` at the first `push`, so the folder looked missing and a real
    render.yaml change was blocked for the wrong reason (and a clean one was too)."""
    wt = tmp_path.parent / "a_push_b_wt"
    subprocess.run(["git", "worktree", "add", "-q", "--detach", str(wt), "HEAD"], cwd=git_root, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=wt, capture_output=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=wt, capture_output=True)
    (wt / "app.py").write_text("x = 5\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=wt, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "code only"], cwd=wt, capture_output=True)
    assert run_hook(git_root, f"git -C {wt} push origin HEAD:refs/heads/b", cwd=git_root).returncode == ALLOW


def test_an_unplaceable_push_is_blocked_with_an_honest_message(git_root):
    """Blocked, but it says it cannot tell which folder, and suggests a plain push from inside the worktree,
    instead of claiming the push carries render.yaml."""
    result = run_hook(git_root, "cd /no/such/folder && git push origin HEAD:refs/heads/b", cwd=git_root)
    assert result.returncode == BLOCK
    err = result.stderr.decode()
    assert "cannot tell which folder" in err and "plain `git push`" in err
    assert "carries `render.yaml`" not in err
