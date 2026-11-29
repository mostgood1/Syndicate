"""Read-only, fleet host: the day's live verdict document (`live_verdict_<date>`, store only), for
`surface_consistency_check.py`'s `live_tag_follows_verdict`.

Run by `portfolio_monitor_probe.ALIGN_SH` (refresh-worker's interpreter, its store address, nice 19, cwd = the fleet
checkout), exactly like `portfolio_alignment_reader.py`. The path is built here rather than imported from
`live_verdict`, so this reads a fleet checkout that predates that module too (and then finds no document).

STDOUT CARRIES THE JSON DOCUMENT AND NOTHING ELSE; the fleet code's own print() lines go to stderr.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys

from portfolio_alignment_reader import fleet_environ


def read_verdict(pid: str, day: str) -> dict:
    os.environ.update(fleet_environ(pid))  # the store backend and its address; never printed
    sys.path.insert(0, os.getcwd())
    from syndicate.features.shared.refresh_state_store import read_json_file, reports_root

    suffix = str(day).strip().replace("-", "_")
    doc = read_json_file(reports_root() / "intelligence" / f"live_verdict_{suffix}.json")
    return {"date": day, "doc": doc if isinstance(doc, dict) else None}


def main() -> int:
    out_stream = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        out = read_verdict(sys.argv[1], sys.argv[2])
    out_stream.write(json.dumps(out, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
