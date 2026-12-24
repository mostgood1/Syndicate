"""Reuse a PR's green test run when a push changed only ledger files.

WHY (2026-12-24). A full baseline takes ~30-36 min and every push to a PR cancels and restarts it. Open owner PRs
all append to `.syndicate/lanes.md`, so each merge to main makes the rest conflict there; resolving it means
merging main into the branch and pushing, and that push restarted a green run for a change that touched no code
(PR 389, 16:40Z). The tests did not change, so there is nothing to learn from running them again.

RULE. On a `synchronize` push, the new head REUSES the previous head's result when ALL of:
  * the previous head's `pytest-baseline` or `pytest-targeted` check concluded `success` (a cancelled, running or
    failed run is never reused), and
  * every file that differs between the previous head and the new head is a ledger path (the selector's own
    `_is_ledger`: `.syndicate/`, `docs/`, any `.md`).
A merge of main that brings in ANY code, or an owner edit to code, makes the diff non-ledger, so the normal
selector decides and the full tests run. Fails safe: anything unreadable means "do not reuse".

    python scripts/ci_reuse_green.py --before <sha> --head <sha>      # prints reuse=yes|no and why
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ci_select_tests as sel  # noqa: E402

TEST_CHECKS = ("pytest-baseline", "pytest-targeted")


def decide(files: list[str], check_runs: list[dict]) -> tuple[bool, str]:
    """Pure decision: (reuse?, reason)."""
    green = [c for c in check_runs if c.get("name") in TEST_CHECKS and c.get("conclusion") == "success"]
    if not green:
        return False, "the previous head has no successful pytest-baseline or pytest-targeted run"
    if not files:
        return True, f"no file differs; reusing {green[0]['name']} from the previous head"
    code = [f for f in files if not sel._is_ledger(f)]
    if code:
        return False, f"{len(code)} non-ledger file(s) changed since the green run, e.g. {code[0]}"
    return True, f"only {len(files)} ledger file(s) changed since the green {green[0]['name']}"


def _git(*args: str) -> str | None:
    done = subprocess.run(["git", *args], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def _check_runs(repo: str, sha: str) -> list[dict]:
    done = subprocess.run(["gh", "api", f"repos/{repo}/commits/{sha}/check-runs?per_page=100"],
                          capture_output=True, text=True)
    if done.returncode != 0:
        return []
    try:
        return json.loads(done.stdout).get("check_runs", [])
    except ValueError:
        return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--before", default="")
    ap.add_argument("--head", required=True)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    args = ap.parse_args(argv)
    before = args.before.strip()
    if not before or set(before) == {"0"}:
        print("reuse=no\nwhy=no previous head")
        return 0
    if _git("cat-file", "-e", before) is None or _git("cat-file", "-e", args.head) is None:
        print("reuse=no\nwhy=the previous head is not in this clone (force-push?)")
        return 0
    diff = _git("diff", "--name-only", before, args.head)
    if diff is None or not args.repo:
        print("reuse=no\nwhy=could not read the diff or the repository")
        return 0
    ok, why = decide([f for f in diff.splitlines() if f.strip()], _check_runs(args.repo, before))
    print(f"reuse={'yes' if ok else 'no'}\nwhy={why}\nprevious={before}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
