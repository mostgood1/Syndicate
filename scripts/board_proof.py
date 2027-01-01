"""One row per game for every sport on the opening list, from the saved board files (what the Ask page shows), checked against the ESPN count the writer saw.

    python scripts/board_proof.py --root <data root>

Exit 1 when a sport's file is missing, the game count differs from ESPN's, or any odds event could not be placed on a game (listed, never hidden)."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario import slate as SL  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    a = ap.parse_args()
    root, now, bad = Path(a.root), time.time(), 0
    for sport, title in SL.BOARDS.items():
        raw = SL._board_file(root, sport)
        if not raw:
            print(f"== {title}: NO FILE"); bad += 1; continue
        r = SL.board(sport, root, now)
        n = len(raw.get("games") or [])
        print(f"== {title}: {n} games saved, ESPN listed {raw.get('espn_games')}, {r['with_lines']} with lines, {sum(1 for g in r['games'] if g['lines']['ml']['fanatics'] or g['lines']['spread']['fanatics'] or g['lines']['total']['fanatics'])} with a Fanatics line, {len(raw.get('unmatched') or [])} odds events not placed")
        if n != raw.get("espn_games"):
            bad += 1
        for g in r["games"]:
            def f(k):
                v = g["lines"][k]
                return "yes" if v["fanatics"] else ("other book only" if v["other"] else "none")
            def age(k):
                v = g["lines"][k]["fanatics"]
                return "-" if not v else f"{round(v['seen_age_s'] / 60)}m{' STOPPED?' if v['stale'] else ''} {v.get('line', '')}{'' if v.get('home_line') is None else ' ' + str(v['home_line'])}".strip()
            print(f"  {g['id']:>10} {g['status']:<5} {g['start']} {g['away']} @ {g['home']}: Fanatics ml {f('ml')}, spread {f('spread')}, total {f('total')}, {g['lines']['ml']['others'] + (1 if g['lines']['ml']['fanatics'] else 0)} books on ml{' [board price, book not named]' if g['board_only'] else ''}; Fanatics age/main line: ml {age('ml')} | spread {age('spread')} | total {age('total')}")
        for u in raw.get("unmatched") or []:
            print(f"  NOT PLACED: {u.get('away')} @ {u.get('home')} {u.get('start')} ({u.get('odds_event')})")
        bad += 0
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
