#!/usr/bin/env python3
"""Decide how much of the pytest suite a PR needs, so CI minutes follow risk.

Prints ONE line of ``key=value`` pairs for ``$GITHUB_OUTPUT``:

    mode=skip|targeted|full     skip = ledger/docs only (the cheap `test` job keeps
                                the ledger checks); targeted = run `tests=`;
                                full = the whole baseline gate
    tests=<space separated test files>      (targeted only)
    reason=<short text>

FAIL-SAFE. Anything this cannot classify is `full`: a changed file it cannot map
to a test, a changed dependency pin, CI config, conftest, or ANY path in
``FULL_PREFIXES`` (the betting and money paths). A wrong `targeted` could hide a
regression, so every ambiguity resolves to the slow, safe answer.

    python scripts/ci_select_tests.py --base origin/main          # PR diff
    python scripts/ci_select_tests.py --files a.py b.md           # explicit
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Never `skip` or `targeted`: anything that can change which live bets are
# placed, sized, held or exited, or that changes the test environment itself.
FULL_PREFIXES = (
    "pipeline/",
    "syndicate/features/shared/live_",
    "syndicate/features/shared/execution_",
    "syndicate/features/shared/kalshi_",
    "syndicate/features/shared/polymarket_",
    "syndicate/features/shared/venue_",
    "syndicate/features/shared/portfolio_",
    "syndicate/features/shared/clv_",
    "syndicate/features/shared/cell_calibration.py",
    "syndicate/features/shared/inplay_",
    "syndicate/features/portfolio_summary.py",
    "syndicate/features/bankroll_manager.py",
    "syndicate/features/simulation_engine.py",
    "syndicate/blueprints/portfolio",
    "scripts/execute_",
    "scripts/local_production",
    "scripts/fleet_",
    "scripts/deploy_",
    "scripts/betting_change",
    "scripts/pytest_baseline",
    "scripts/ci_select_tests",
    ".github/",
    ".claude/hooks/",
    "tests/conftest.py",
    "tests/pytest_baseline.json",
    "requirements",
    "pytest.ini",
    "pyproject.toml",
    "setup.cfg",
    "syndicate/app.py",
)

LEDGER_PREFIXES = (".syndicate/", "docs/")


def _is_ledger(path: str) -> bool:
    return path.startswith(LEDGER_PREFIXES) or path.endswith(".md")


def changed_files(base: str) -> list[str]:
    out = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def _test_files() -> list[str]:
    root = os.path.join(REPO, "tests")
    return sorted(
        os.path.join("tests", n) for n in os.listdir(root)
        if n.startswith("test_") and n.endswith(".py")
    )


def related_tests(path: str, tests: list[str], cache: dict) -> list[str]:
    """Test files that import or name the changed module."""
    stem = os.path.splitext(os.path.basename(path))[0]
    dotted = os.path.splitext(path)[0].replace("/", ".")
    needles = [dotted]
    if stem and stem != "__init__" and len(stem) > 3:
        needles.append(stem)
    hits = []
    for t in tests:
        if t not in cache:
            try:
                with open(os.path.join(REPO, t), encoding="utf-8", errors="replace") as fh:
                    cache[t] = fh.read()
            except OSError:
                cache[t] = ""
        text = cache[t]
        if any(re.search(r"(?<![A-Za-z0-9_])" + re.escape(n) + r"(?![A-Za-z0-9_])", text) for n in needles):
            hits.append(t)
    return hits


def classify(files: list[str], tests: list[str] | None = None) -> dict:
    if not files:
        return {"mode": "full", "tests": "", "reason": "no changed files read"}
    if all(_is_ledger(f) for f in files):
        return {"mode": "skip", "tests": "", "reason": "ledger/docs only"}
    for f in files:
        if f.startswith(FULL_PREFIXES):
            return {"mode": "full", "tests": "", "reason": f"full-baseline path {f}"}
    tests = tests if tests is not None else _test_files()
    selected: list[str] = []
    cache: dict = {}
    for f in files:
        if _is_ledger(f):
            continue
        if f.startswith("tests/") and f.endswith(".py"):
            if os.path.basename(f).startswith("test_"):
                if f not in selected and os.path.exists(os.path.join(REPO, f)):
                    selected.append(f)
                continue
            return {"mode": "full", "tests": "", "reason": f"shared test helper {f}"}
        if not f.endswith(".py"):
            return {"mode": "full", "tests": "", "reason": f"non-python file {f}"}
        hits = related_tests(f, tests, cache)
        if not hits:
            return {"mode": "full", "tests": "", "reason": f"no test names {f}"}
        for h in hits:
            if h not in selected:
                selected.append(h)
    if not selected:
        return {"mode": "skip", "tests": "", "reason": "no code or test change"}
    if len(selected) > 60:
        return {"mode": "full", "tests": "", "reason": f"{len(selected)} related test files"}
    return {"mode": "targeted", "tests": " ".join(sorted(selected)),
            "reason": f"{len(selected)} related test file(s)"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--files", nargs="*")
    args = ap.parse_args(argv)
    try:
        files = args.files if args.files is not None else changed_files(args.base)
    except subprocess.CalledProcessError as exc:  # fail-safe: unknown diff = full
        print(f"mode=full\ntests=\nreason=git diff failed ({exc.returncode})")
        return 0
    res = classify(files)
    for k in ("mode", "tests", "reason"):
        print(f"{k}={res[k]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
