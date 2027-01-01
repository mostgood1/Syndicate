"""Grade Ask's logged NFL bets from the final box scores. Dry run by default; `--write` records each decided ticket once.

    PYTHONPATH=. python scripts/grade_ask_legs.py [--root <data root>] [--write]

Reads `<root>/scenario/live_box_nfl.json` (final games only) and the manual ledger's open `ask:` NFL rows (`syndicate.features.scenario.ask_leg_grade`). Prints
one line per open row: id, result, pnl, and whether it is waiting on a half score. Record only; places, sizes, holds and exits nothing. Not started by
anything: running it with `--write` on the fleet is the owner's yes.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", help="data root (default SYNDICATE_DATA_ROOT)")
    ap.add_argument("--write", action="store_true", help="record decided tickets in the ledger (default: print only)")
    a = ap.parse_args(argv)
    if a.root:
        os.environ["SYNDICATE_DATA_ROOT"] = a.root
    from syndicate.features.scenario import ask_leg_grade as G
    from syndicate.features.shared.refresh_state_store import data_root

    rows = G.settle(Path(a.root) if a.root else Path(data_root()), write=a.write)
    for r in rows:
        pnl = "-" if r.get("pnl") is None else f"{r['pnl']:+.2f}"
        print(f"{r['id']}  {r['result']:<10} pnl {pnl:>9}  {'WRITTEN' if r.get('written') else ''}{' needs_half_score' if r.get('needs_half_score') else ''}".rstrip(), flush=True)
    print(f"{len(rows)} open NFL Ask row(s); {sum(1 for r in rows if r['result'] in ('won', 'lost', 'push'))} decided; {sum(1 for r in rows if r.get('written'))} written", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
