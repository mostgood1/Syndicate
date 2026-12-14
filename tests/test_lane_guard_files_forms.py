"""`lane-guard.py` must read every shape a Files declaration is actually written in.

Measured on the real `.syndicate/lanes.md`, 2026-08-18: 32 of 37 Files
declarations used `- Files:` and 5 used `- **Files (...):**`. The bold five
matched nothing, so they declared files no hook could see -- the worst available
state, because the ledger says a file is held and the guard lets anyone edit it.

The second, subtler gap: a declaration WRAPPED across lines puts its paths on
continuation lines that begin with a word rather than a `-`, and the claim loop
only read `-` bullets. `syndicate/features/shared/clv_join.py` looked guarded
only because the same basename appears in prose further down under a `-` that
the unbounded block ran into. An accidental claim from prose is not protection:
it moves the moment someone edits the prose.

Both directions are asserted here. Over-claiming is not the safe side of this
trade -- it blocks sessions from files nobody holds -- so the terminator and the
disclaimer skip are pinned too.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
GUARD = REPO_ROOT / ".claude" / "hooks" / "lane-guard.py"


@pytest.fixture(scope="module")
def guard():
    """Import the hook. It ends in `sys.exit(main())`, so importing RUNS it."""
    spec = importlib.util.spec_from_file_location("lane_guard_under_test", GUARD)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except SystemExit:
        pass
    assert hasattr(module, "_claims"), "guard loaded without _claims -- exit moved earlier"
    return module


def claims(guard, text):
    return set(guard._claims(text))


BOLD = """\
### demo-lane — OPEN — opened 2026-08-18 — session: demo
- **Goal (single testable outcome):** something measurable.
- **Files (exclusive to this lane):** `syndicate/features/shared/thing.py`,
  `tests/test_thing.py` (new). Collision check RUN: CLEAR.
- **DELIBERATELY OUT OF SCOPE — a collision I am not going to work around.**
  `syndicate/features/shared/not_mine.py` is held by another lane.
"""

PLAIN_WRAPPED = """\
### demo-lane — OPEN — opened 2026-08-18 — session: demo
- Files (claimed 2026-08-15 22:0xZ, collision check CLEAR via `lane-guard.py`'s
  own `_claims()`): `syndicate/features/shared/clv_join.py`,
  `tests/test_clv_close_timing.py` (new).
- **DEFECT FIXED AND VERIFIED — web `4316c907` live.**
  Recomputed the mean from the rows: `-0.3077` both ways, n=131.
"""


def test_bold_files_declaration_is_read(guard):
    """The five blocks in the real ledger that declared files nothing could see."""
    got = {p for _, p in claims(guard, BOLD)}
    assert "syndicate/features/shared/thing.py" in got
    assert "tests/test_thing.py" in got


def test_bold_field_terminates_the_block(guard):
    """The dangerous half: teaching FILES_RE the bold form without FIELD_RE
    would run the block into every later bullet and claim files nobody holds."""
    got = {p for _, p in claims(guard, BOLD)}
    assert "syndicate/features/shared/not_mine.py" not in got


def test_wrapped_continuation_lines_are_read(guard):
    """Paths on lines that begin with a word, not a `-`."""
    got = {p for _, p in claims(guard, PLAIN_WRAPPED)}
    assert "syndicate/features/shared/clv_join.py" in got
    assert "tests/test_clv_close_timing.py" in got


def test_prose_after_the_block_is_not_claimed(guard):
    """`-0.3077` was a real claim under the old parser. Numbers are not files."""
    got = {p for _, p in claims(guard, PLAIN_WRAPPED)}
    assert not any(p.startswith("-0.") for p in got), got


def test_closed_lane_claims_nothing(guard):
    closed = BOLD.replace("— OPEN —", "— CLOSED —")
    assert claims(guard, closed) == set()


def test_disclaimer_bullet_is_still_skipped(guard):
    """2026-08-15: "NOT claimed, deliberately" was parsed AS a claim, blocking
    the lane that actually owned the file. Scanning more lines must not undo it."""
    text = """\
### demo-lane — OPEN — opened 2026-08-18 — session: demo
- Files: `syndicate/features/shared/mine.py`
  - **NOT claimed, deliberately:** `syndicate/features/shared/theirs.py` -- held
    by OPEN lane `other-lane`.
"""
    got = {p for _, p in claims(guard, text)}
    assert "syndicate/features/shared/mine.py" in got
    assert "syndicate/features/shared/theirs.py" not in got


def test_read_only_reference_disclaimer_is_skipped(guard):
    """Measured live 2026-08-19: `nfl-player-props-calibration-fix` wrote
    "Read-only reference: `docs/ai_context/todo.md`" -- an explicit disclaimer,
    phrased differently from the already-recognized "Read-only dependency:" --
    and it was read as a genuine claim, blocking `nhl-model-owner` from
    editing `todo.md`, a file every lane edits as a shared append-only
    ledger."""
    text = """\
### demo-lane — OPEN — opened 2026-08-19 — session: demo
- Files: `syndicate/features/shared/mine.py`
- Read-only reference: `docs/ai_context/todo.md`
"""
    got = {p for _, p in claims(guard, text)}
    assert "syndicate/features/shared/mine.py" in got
    assert "docs/ai_context/todo.md" not in got


def test_the_real_ledger_parses_and_claims_something(guard):
    """A parser change that silently returned nothing would pass every unit test
    above while unguarding the entire repo."""
    lanes = (REPO_ROOT / ".syndicate" / "lanes.md").read_text(encoding="utf-8-sig")
    got = claims(guard, lanes)

    # NO FIXED FLOOR. This asserted `> 50` and went red on 2026-08-30 at 22
    # claims -- not because the parser broke, but because the LEDGER SHRANK
    # legitimately: lanes closed, and a phantom sweep released 121 of 133 file
    # claims held by sessions that no longer exist. A threshold on total claims
    # tracks how much work happens to be open, which is not a property of the
    # parser and drops every time somebody tidies up.
    #
    # The stated intent -- catching a parser that silently returns NOTHING --
    # is kept, and strengthened past `> 0` by requiring several DISTINCT lanes
    # to contribute: a parser that found only the first block, or only one
    # form of `Files:` line, would satisfy a bare non-empty check and fail
    # this one. Lane count is bounded below by the protocol (a repo with fewer
    # than three open lanes is not the state this guard exists for) without
    # being coupled to how many paths each lane happens to list.
    assert got, "the parser returned NO claims from the real ledger"
    assert any(p.endswith(".py") for _, p in got)
    assert len({slug for slug, _ in got}) >= 3, (
        f"only {len({s for s, _ in got})} distinct lane(s) contributed claims; "
        "a parser that reads one block and stops would look like this"
    )


def test_disclaimer_on_the_initial_files_line_is_also_skipped(guard):
    """2026-08-18: `basketball-model-owner` wrote its entire Files declaration
    plus a trailing collision-check disclaimer on ONE physical line, no colon
    before "Files:". `[^:]*:?(.*)$` then stops at the FIRST colon in the whole
    line (the one inside "Collision check:") and hands `_paths_in` everything
    after it, disclaimer included -- so "lanes.md", mentioned only as the file
    that got grepped to RUN the collision check, was read as a claim on
    `.syndicate/lanes.md` itself. Continuation lines already run through
    `_claimable_prefix` for exactly this reason; the initial line must too."""
    text = """\
### demo-lane — OPEN — opened 2026-08-18 — session: demo
- Files: `syndicate/features/shared/mine.py` (new). Collision check: no other \
OPEN lane claims any `data/wnba_source/**` path (grepped `lanes.md`, clean).
"""
    got = {p for _, p in claims(guard, text)}
    assert "syndicate/features/shared/mine.py" in got
    assert "lanes.md" not in got


def test_does_not_touch_present_tense_is_not_claimed(guard):
    """2026-08-19: `basketball-model-owner` wrote "Does NOT touch
    board_enrichment.py, run_live_odds_refresh_worker.py, or
    wnba_fixture_identity.py (held by ...)." -- the recognized marker "held by"
    sits AFTER the filenames, so the old marker set ("not touched" but not
    "not touch") had nothing earlier to cut at and read all three as claims.
    That blocked an unrelated lane from editing a file this sentence explicitly
    disclaims."""
    text = """\
### demo-lane — OPEN — opened 2026-08-18 — session: demo
- Files: `syndicate/features/shared/mine.py`. Does NOT touch \
`syndicate/features/shared/theirs.py`, `other_file.py`, or `third_file.py` \
(held by some-other-lane / another-lane).
"""
    got = {p for _, p in claims(guard, text)}
    assert "syndicate/features/shared/mine.py" in got
    assert "syndicate/features/shared/theirs.py" not in got
    assert "other_file.py" not in got
    assert "third_file.py" not in got


def test_worktree_relative_syndicate_path_is_exempt():
    """2026-08-18: the `.syndicate`/`.claude` exemption checked a path relative
    to `CLAUDE_PROJECT_DIR`, which only ever equals ".syndicate/..." for edits
    made IN the primary tree. A worktree session editing the same logical
    `.syndicate/lanes.md` (`session_worktree.py`'s
    `C:/tmp/syndicate-sessions/<lane>/.syndicate/lanes.md`) gets a `rel` full
    of leading `../..` segments that never starts with ".syndicate", so the
    exemption silently failed to apply -- combined with the disclaimer bug
    above, this is what let a phantom claim block a worktree session from
    ever closing its own lane. Runs the hook as a real subprocess (it exits at
    import time, so it cannot be exercised via `_claims` alone)."""
    payload = {
        "tool_name": "Edit",
        "session_id": "test-worktree-exempt",
        "tool_input": {
            "file_path": str(
                Path("C:/tmp/syndicate-sessions/some-other-lane/.syndicate/lanes.md")
            )
        },
    }
    result = subprocess.run(
        [sys.executable, str(GUARD)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(REPO_ROOT)},
    )
    assert result.returncode == 0, result.stderr


def test_a_disclaimer_about_the_guards_own_prior_enforcement_is_not_a_counter_claim(guard):
    """2026-08-19, the real incident. `wnba-edge-263` correctly got blocked
    from `scripts/refresh_wnba_oddsapi_props.py` (owned by
    `basketball-model-owner`) and recorded that in its own Files block as
    "BLOCKED, not taken" -- a disclaimer about a file it does NOT hold. Before
    "not taken" was a recognized marker, that sentence re-read as
    `wnba-edge-263`'s own claim on the path, and blocked the file's ACTUAL
    owner (`basketball-model-owner`) from editing their own file. Reproduces
    the exact wording from `.syndicate/lanes.md` at the time.
    """
    text = """\
### wnba-edge-263 — OPEN — opened 2026-08-19 — session: wnba-edge-263
- Files:
  - **BLOCKED, not taken: `scripts/refresh_wnba_oddsapi_props.py`.**
    `lane-guard` caught this live -- `basketball-model-owner`'s Files block
    explicitly holds WRITE on this exact file. **Not editing it.**
"""
    got = {p for _, p in claims(guard, text)}
    assert "scripts/refresh_wnba_oddsapi_props.py" not in got


def test_a_claim_release_note_written_marker_first_is_not_a_counter_claim(guard):
    """2026-08-19, the real incident, found while fixing the "not taken" one
    above. `soccer-odds-capture-cadence-gap` released `basketball-model-
    owner`'s completed-but-unclosed claim on `artifact_publisher.py` (that
    lane's own header already said "no further action identified as ready")
    and recorded the release inside `basketball-model-owner`'s OWN Files
    block. **First attempt put the path BEFORE the marker** ("`path` claim
    RELEASED...") and still failed even after "released" was added to
    `_DISCLAIMER_MARKERS` -- `_claimable_prefix` cuts a line AT the marker
    and keeps everything BEFORE it, so a marker that comes AFTER the path
    protects nothing. Every existing marker in this file works because it
    PRECEDES the path ("NOT claimed: `path`", "BLOCKED, not taken: `path`").
    This is the correct, marker-first phrasing.
    """
    text = """\
### basketball-model-owner — OPEN — opened 2026-08-18 — session: basketball-model-owner
- Files: scripts/basketball_sim_input_checklist.py (new).
  **RELEASED, no longer claimed: `syndicate/features/shared/artifact_publisher.py`**
  -- released 2026-08-19 by `soccer-odds-capture-cadence-gap`, not this
  session. `#462`/`#471`'s own additions are SHIPPED and this lane's own
  header already says "no further action identified as ready" here.
"""
    got = {p for _, p in claims(guard, text)}
    assert "syndicate/features/shared/artifact_publisher.py" not in got


def test_a_loan_is_honoured_for_a_session_worktree_path():
    """Lead 2026-10-07 (intelligence-evidence-coverage): a borrower editing from a
    `session_worktree.py` tree was blocked although `loan_is_honoured` named the
    lender, because the path was matched as `../../tmp/syndicate-sessions/...`.
    `tree_relative` (2026-11-14) makes the path tree-relative first; this pins the
    whole chain the hook runs: tree_relative -> loan_is_honoured_among."""
    sys.path.insert(0, str(REPO_ROOT / ".claude" / "hooks"))
    import lane_claims as lc

    text = (
        "## OPEN\n\n"
        "### lender — OPEN — opened 2026-10-01\n"
        "- Files: pipeline/intelligence_state.py\n\n"
        "### borrower — OPEN — opened 2026-10-02\n"
        "- Files: pipeline/intelligence_state.py (LOAN from lender, one helper only)\n"
    )
    for path in ("C:/tmp/syndicate-sessions/borrower/pipeline/intelligence_state.py",
                 "/home/u/Syndicate/.claude/worktrees/w1/pipeline/intelligence_state.py"):
        rel = lc.tree_relative(path, ())
        assert rel == "pipeline/intelligence_state.py", path
        holders = [(s, f) for s, f in lc._claims(text)]
        assert lc.loan_is_honoured_among(list(lc._loan_entries(text)), holders,
                                         "borrower", rel) == "lender"
    # the exact spelling the 10-07 lead quoted (relative to the primary tree)
    # resolves to the same tree-relative path, so it is honoured too
    old = "../../../../../tmp/syndicate-sessions/borrower/pipeline/intelligence_state.py"
    assert lc.tree_relative(old, ()) == "pipeline/intelligence_state.py"
    # control: a path in no tree at all is not invented into one
    assert lc.tree_relative("../../elsewhere/pipeline/intelligence_state.py", ()) is None
