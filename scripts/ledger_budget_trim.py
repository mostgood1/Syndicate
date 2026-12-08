#!/usr/bin/env python3
"""Keep `lanes.md` under its budget by trimming the biggest OPEN blocks' history.

WHY. `lanes.md` grows ~15-20 KB an hour on a busy day (measured 2026-12-07/08:
392 KB at 16:51Z -> 455 KB at 11:40Z). Every trim so far was a hand run of
`trim_lane_narrative.py` after the session digest already read LEDGER INCOHERENT.
This picks the blocks and runs that tool, so a scheduled task can call it.

WHAT IT DOES. Nothing below ``--threshold`` x the ENFORCED cap (read from
`.claude/hooks/ledger_caps.py`, never a local copy). Above it, every OPEN block over
``--min-bytes`` is a candidate, except:

  - slugs starting ``window-`` (a betting-change window's live checklist), and
  - a block carrying a TRIMMED pointer dated before ``AUTO_SINCE``. Such a pointer
    marks a HAND-JUDGED keep set (`trim_lane_narrative.py` "a previous trim's
    judgement is binding"). Pointers from ``AUTO_SINCE`` on were written by this
    same keep policy, so re-running it on them only moves what was added since;
    those are retrimmed.

All verification is `trim_lane_narrative.py`'s own (verbatim move, claim set identical,
OPEN count unchanged, Area/Cross-area kept). Dry run unless ``--apply``.

    py -3 scripts/ledger_budget_trim.py            # dry run
    py -3 scripts/ledger_budget_trim.py --apply

Exit 0 when nothing to do or done; otherwise the trim tool's exit code.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, ".claude", "hooks"))
sys.path.insert(0, os.path.join(REPO, "scripts"))

AUTO_SINCE = "2026-12-07"
HEADER = re.compile(r"(?m)^### (\S+) — (\S+)")
POINTER = re.compile(r"\*\*TRIMMED (\d{4}-\d{2}-\d{2})")


def candidates(text: str, min_bytes: int, auto_since: str = AUTO_SINCE):
    """([fresh slugs], [retrim slugs], [(slug, reason) skipped]), largest first."""
    heads = [(m.start(), m.group(1), m.group(2)) for m in HEADER.finditer(text)]
    nxt = re.compile(r"(?m)^(### |## )")
    rows = []
    for start, slug, status in heads:
        m = nxt.search(text, start + 4)
        end = m.start() if m else len(text)
        if status != "OPEN":
            continue
        body = text[start:end]
        size = len(body.encode("utf-8"))
        if size <= min_bytes:
            continue
        rows.append((size, slug, POINTER.findall(body)))
    rows.sort(reverse=True)
    fresh, retrim, skipped = [], [], []
    for _size, slug, dates in rows:
        if slug.startswith("window-"):
            skipped.append((slug, "window checklist"))
        elif not dates:
            fresh.append(slug)
        elif min(dates) >= auto_since:
            retrim.append(slug)
        else:
            skipped.append((slug, "hand-judged trim %s" % min(dates)))
    return fresh, retrim, skipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.85,
                    help="act only above this fraction of the enforced cap (default 0.85)")
    ap.add_argument("--min-bytes", type=int, default=15000)
    args = ap.parse_args(argv)

    from ledger_caps import cap
    import trim_lane_narrative as tln

    lanes = os.path.join(REPO, ".syndicate", "lanes.md")
    text = open(lanes, encoding="utf-8", newline="").read()
    size, limit = len(text.encode("utf-8")), cap("lanes.md")
    print("lanes.md %d B, cap %d B, act above %d B" % (size, limit, int(limit * args.threshold)))
    if size <= limit * args.threshold:
        print("under threshold; nothing to do")
        return 0
    fresh, retrim, skipped = candidates(text, args.min_bytes)
    for slug, why in skipped:
        print("skip %s (%s)" % (slug, why))
    if not fresh and not retrim:
        print("no candidate over %d B" % args.min_bytes)
        return 0
    tail = ["--apply"] if args.apply else []
    note = ["--note", "by scripts/ledger_budget_trim.py"]
    for group, extra in ((fresh, []), (retrim, ["--retrim"])):
        if group:
            rc = tln.main(group + extra + note + tail)
            if rc:
                return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
