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
import ast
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
    # Amyn bets by hand from these pages (12-22): the shared grade, the Bet slip and
    # decision engine, the board and Suggested code, and the odds feed.
    "syndicate/features/shared/cell_grade",
    "syndicate/features/shared/graded_outcomes",
    "syndicate/features/shared/bet_slip",
    "syndicate/features/shared/decision_",
    "syndicate/features/shared/game_chip_",
    "syndicate/features/shared/layer2_",
    "syndicate/features/shared/response_",
    "syndicate/features/shared/odds",
    "syndicate/features/shared/segment_odds_fetch",
    "syndicate/features/shared/venue_daily_odds",
    "syndicate/features/shared/game_board_contract",
    "syndicate/features/shared/rank_board",
    "syndicate/blueprints/bet_slip",
    "syndicate/blueprints/opportunity_board",
    "syndicate/blueprints/rail_watch",
    "scripts/bet_slip",
    "scripts/grade_suggested_set",
    "scripts/inplay_suggested",
    "scripts/run_suggested_set",
    "scripts/refresh_odds_sources",
    "scripts/refresh_mlb_oddsapi",
    "scripts/refresh_nba_oddsapi",
    "scripts/refresh_ncaaf_oddsapi",
    "scripts/refresh_nfl_oddsapi",
    "scripts/fetch_",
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


_SCAN_RX = re.compile(r"r?glob\([^)\n]*\.py|os\.walk\(|ls-files")
_SOURCE_TOPS = ("scripts/", "syndicate/", "pipeline/")


def _scanning_script_stems() -> list[str]:
    """Stems of `scripts/*.py` modules that themselves READ THE SOURCE TREE (glob *.py, os.walk, git ls-files).

    A test that only imports one of these (test_probability_differential -> probability_differential.py's
    converter walk) never mentions a glob itself, so the test-file check below cannot see it. PR 393 added a
    `devig_pair` script and failed that test in the full run; PR 396's leaf rule would have let it through.
    Modules already on the full path (FULL_PREFIXES) are skipped: any change to them runs everything anyway.
    """
    stems = []
    root = os.path.join(REPO, "scripts")
    for dirpath, _dirs, names in os.walk(root):
        for n in names:
            if not n.endswith(".py"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, n), REPO).replace(os.sep, "/")
            stem = os.path.splitext(n)[0]
            if rel.startswith(FULL_PREFIXES) or len(stem) <= 3:
                continue
            try:
                with open(os.path.join(dirpath, n), encoding="utf-8", errors="replace") as fh:
                    if _SCAN_RX.search(fh.read()):
                        stems.append(stem)
            except OSError:
                continue
    return sorted(stems)


def scan_tests(tests: list[str], cache: dict) -> list[str]:
    """Test files that READ THE SOURCE TREE (glob *.py, os.walk, git ls-files) rather than import a module.

    Name matching and the reverse-import hop cannot see these: `test_ledger_writers_byte_safe` scans every
    ledger-touching script for translating IO, so PR 365 (an edit to session_worktree.py) passed its targeted
    run and left main red (2026-12-23). They are added whenever a source `.py` changes.
    """
    out = []
    for tst in tests:
        if tst not in cache:
            try:
                with open(os.path.join(REPO, tst), encoding="utf-8", errors="replace") as fh:
                    cache[tst] = fh.read()
            except OSError:
                cache[tst] = ""
        if _SCAN_RX.search(cache[tst]):
            out.append(tst)
    if "scan_stems" not in cache:
        cache["scan_stems"] = _scanning_script_stems()
    for tst in tests:
        if tst in out:
            continue
        for stem in cache["scan_stems"]:
            if re.search(r"(?m)^\s*(?:from\s+(?:scripts\.)?" + re.escape(stem) + r"\s+import|import\s+(?:scripts\.)?"
                         + re.escape(stem) + r"\b|from\s+scripts\s+import\s+[\w., ()]*\b" + re.escape(stem) + r"\b)",
                         cache[tst]):
                out.append(tst)
                break
    return out


def mentioned_elsewhere(path: str, cache: dict) -> bool:
    """True when another source `.py` file names this script (a subprocess call, a path string, an import).

    `importers` sees only import statements; a script another module launches by name would otherwise look unused.
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    importers(path, cache)  # fills cache["py_files"] and the per-file text cache
    rx = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(stem) + r"(?![A-Za-z0-9_])")
    for f in cache.get("py_files", []):
        if f != path and rx.search(cache.get("src:" + f, "")):
            return True
    return False


def importers(path: str, cache: dict) -> list[str]:
    """Non-test .py files that import the changed module (ONE reverse hop).

    Replay of 12-09..12-22 found the one real miss was an indirect dependent: a test of
    `surface_consistency_check.py`, which imports the changed `portfolio_monitor_probe`
    but never names it in the test. Name-matching alone cannot see that.
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    if not stem or stem == "__init__" or len(stem) <= 3:
        return []
    rx = re.compile(r"(?m)^\s*(?:from\s+[\w.]*\b" + re.escape(stem) + r"\b[\w.]*\s+import|import\s+[\w., ]*\b" + re.escape(stem) + r"\b|from\s+[\w.]+\s+import\s+[\w., ()]*\b" + re.escape(stem) + r"\b)")
    if "py_files" not in cache:
        found = []
        for top in ("scripts", "syndicate", "pipeline"):
            for dirpath, _dirs, names in os.walk(os.path.join(REPO, top)):
                for n in names:
                    if n.endswith(".py"):
                        found.append(os.path.relpath(os.path.join(dirpath, n), REPO).replace(os.sep, "/"))
        cache["py_files"] = found
    out = []
    for f in cache["py_files"]:
        if f == path:
            continue
        key = "src:" + f
        if key not in cache:
            try:
                with open(os.path.join(REPO, f), encoding="utf-8", errors="replace") as fh:
                    cache[key] = fh.read()
            except OSError:
                cache[key] = ""
        if rx.search(cache[key]):
            out.append(f)
    return out


def _is_leaf_script(f: str, cache: dict) -> bool:
    """A standalone `scripts/*.py` that no test names, no module imports and no other source file mentions.

    Nothing but the source-scan tests can reach it, so a full run adds only time. It must still parse: a syntax
    error keeps the file on the full path.
    """
    if not f.startswith("scripts/") or not f.endswith(".py"):
        return False
    path = os.path.join(REPO, f)
    if not os.path.exists(path):          # deleted or renamed: unknown readers, stay safe
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            ast.parse(fh.read(), filename=f)
    except SyntaxError:
        return False
    return not mentioned_elsewhere(f, cache)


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
    leaves: list[str] = []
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
        for imp in importers(f, cache):  # one reverse-import hop
            hits += [h for h in related_tests(imp, tests, cache) if h not in hits]
        if not hits:
            if _is_leaf_script(f, cache):
                leaves.append(f)   # no test, importer or caller: only the source-scan tests can see it
                continue
            return {"mode": "full", "tests": "", "reason": f"no test names {f}"}
        for h in hits:
            if h not in selected:
                selected.append(h)
    if not selected and not leaves:
        return {"mode": "skip", "tests": "", "reason": "no code or test change"}
    if len(selected) > 60:
        return {"mode": "full", "tests": "", "reason": f"{len(selected)} related test files"}
    scans: list[str] = []
    if any(f.endswith(".py") and f.startswith(_SOURCE_TOPS) for f in files):
        scans = [s for s in scan_tests(tests, cache) if s not in selected]
        selected = selected + scans
    if not selected:   # nothing to run is never "targeted": an empty list would not select zero tests
        return {"mode": "full", "tests": "", "reason": f"no test to run for {', '.join(leaves)}"}
    extra = f" ({len(leaves)} standalone script(s) no test, import or caller reaches)" if leaves else ""
    return {"mode": "targeted", "tests": " ".join(sorted(selected)),
            "reason": f"{len(selected) - len(scans)} related test file(s) + {len(scans)} source-scan test(s){extra}"}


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
