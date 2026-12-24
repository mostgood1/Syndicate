"""Fail when a tracked text file still holds git merge-conflict markers.

WHY (2026-12-24). A PR branch briefly had committed markers in syndicate/blueprints/intelligence.py. Nothing in CI
looked for them: the ledger checker reads `lanes.md` only, and a marker in a string or comment can pass import and
every test. A real marker pair is a `<<<<<<< ` line and a later `>>>>>>> ` line in one file; a lone `=======` is
ignored (markdown headings and tables use it).

    python scripts/check_conflict_markers.py            # exit 1 and list file:line when any file has a pair

`data/` (a lossy mirror of production artifacts) and binary files are skipped. FIXTURES: files that carry markers
on purpose (a test that proves a checker rejects them) are listed in ALLOWED with the reason.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLOWED = {
    "tests/test_check_lane_invariants.py": "a CONFLICTED lanes.md fixture string proving the checker refuses it",
}
SKIP_PREFIXES = ("data/",)
OPEN_RX = re.compile(r"^<{7} ", re.M)
CLOSE_RX = re.compile(r"^>{7} ", re.M)


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    return [f for f in out.split("\0") if f and not f.startswith(SKIP_PREFIXES)]


def markers_in(text: str) -> list[int]:
    """Line numbers of the `<<<<<<< ` lines that have a `>>>>>>> ` line after them; [] when the file is clean."""
    opens = [text.count("\n", 0, m.start()) + 1 for m in OPEN_RX.finditer(text)]
    closes = [text.count("\n", 0, m.start()) + 1 for m in CLOSE_RX.finditer(text)]
    return [o for o in opens if any(c > o for c in closes)]


def scan(files: list[str]) -> dict[str, list[int]]:
    bad: dict[str, list[int]] = {}
    for rel in files:
        if rel in ALLOWED:
            continue
        try:
            with open(os.path.join(REPO, rel), "rb") as fh:
                raw = fh.read()
        except OSError:
            continue
        if b"\0" in raw[:4096]:
            continue
        hits = markers_in(raw.decode("utf-8", errors="replace"))
        if hits:
            bad[rel] = hits
    return bad


def main() -> int:
    bad = scan(tracked_files())
    if not bad:
        print("no merge-conflict markers in tracked files")
        return 0
    print("MERGE-CONFLICT MARKERS committed:")
    for rel, lines in sorted(bad.items()):
        print(f"  {rel}: line(s) {', '.join(map(str, lines[:5]))}")
    print("Resolve the conflict and remove the marker lines; the checker lists real pairs only.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
