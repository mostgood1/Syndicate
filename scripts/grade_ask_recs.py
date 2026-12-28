"""Grade every ticket Ask showed (`<root>/ask_recs/recs_*.jsonl`) against the final box scores, recommended legs and typed legs kept apart.

    PYTHONPATH=. python scripts/grade_ask_recs.py [--root <data root>] [--write]

Prints one line per ticket and the per-origin table (legs decided/won, our average chance and Brier, the book's average chance and Brier). `--write` saves the report to
`<root>/ask_recs/graded.json`. Record only, betting change: no.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    if a.root:
        os.environ["SYNDICATE_DATA_ROOT"] = a.root
    from syndicate.features.scenario import ask_leg_grade as G
    from syndicate.features.scenario import ask_recs as R
    from syndicate.features.shared.refresh_state_store import data_root

    root = Path(a.root) if a.root else Path(data_root())
    rep = R.grade(root, G.final_games(root))
    for t in rep["tickets"]:
        legs = "; ".join(f"{x['label']} [{x['origin']}] ours {x.get('p_ours') if x.get('p_ours') is None else round(x['p_ours'], 2)} book {x.get('p_book') if x.get('p_book') is None else round(x['p_book'], 2)} -> {x['result'] or 'open'}" for x in t["legs"])
        print(f"{t['game']} {t['origin']} ticket {t['result']}: {legs}", flush=True)
    print(json.dumps({k: rep[k] for k in ("recommended", "typed", "ticket_results")}), flush=True)
    if a.write:
        (root / "ask_recs").mkdir(parents=True, exist_ok=True)
        (root / "ask_recs" / "graded.json").write_text(json.dumps(rep, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
