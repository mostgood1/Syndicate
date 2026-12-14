"""Selection rules of scripts/ledger_budget_trim.py (the trim itself is
trim_lane_narrative.py's, tested in test_trim_lane_narrative.py)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import ledger_budget_trim as L  # noqa: E402

EM = "—"


def _block(slug, status="OPEN", size=200, pointer=None):
    head = "### %s %s %s %s opened 2026-12-01 %s session x" % (slug, EM, status, EM, EM)
    body = ["- Goal: g"]
    if pointer:
        body.append("- **TRIMMED %s by `scripts/trim_lane_narrative.py`.** n" % pointer)
    pad = max(0, size - len(head) - sum(len(b) + 1 for b in body))
    body.append("- note " + "x" * pad)
    return "\n".join([head] + body) + "\n\n"


def test_selection_rules():
    text = ("## OPEN\n\n"
            + _block("small", size=100)
            + _block("big-fresh", size=900)
            + _block("big-auto", size=800, pointer="2026-12-07")
            + _block("big-hand", size=700, pointer="2026-10-04")
            + _block("window-1208-batch", size=950)
            + _block("big-closed", status="CLOSED", size=990)
            + "## Archived lanes\n")
    fresh, retrim, skipped = L.candidates(text, min_bytes=500)
    assert fresh == ["big-fresh"]
    assert retrim == ["big-auto"]
    assert dict(skipped) == {"window-1208-batch": "window checklist",
                             "big-hand": "hand-judged trim 2026-10-04"}


def test_a_block_with_both_hand_and_auto_pointers_is_hand_judged():
    text = _block("mixed", size=900, pointer="2026-10-04").replace(
        "- note", "- **TRIMMED 2026-12-07 by x.** n\n- note")
    fresh, retrim, skipped = L.candidates(text, min_bytes=500)
    assert not fresh and not retrim and skipped[0][0] == "mixed"


def test_largest_first():
    text = _block("b", size=600) + _block("a", size=900)
    assert L.candidates(text, min_bytes=500)[0] == ["a", "b"]
