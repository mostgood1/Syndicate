"""READ-ONLY: why does the scorecard grade so few NCAAF pregame full-game moneyline games?

Evaluation owner, 2026-12-04, on the football owner's coverage flag (466295d36). The scorecard's p_model is
`fair + me/100` (`me` = the board's model_edge_pct on the population record), so a game is model-graded only when a
pregame full-game h2h record carries `me`. This counts, per date, the pregame full h2h games recorded, those with `me`
present, `me` == 0 (model == market), and `mp` (the raw sim) present. Writes nothing.

    bash scripts/evaluation_feeds/run.sh ncaaf_h2h_coverage.py [--sport ncaaf] [--market h2h]
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sport", default="ncaaf")
    ap.add_argument("--market", default="h2h")
    a = ap.parse_args(argv)
    try:
        os.nice(19)
    except (AttributeError, OSError):
        pass
    from syndicate.features.shared import measured_bucket_skill as mbs  # the scorecard's phase rule
    from syndicate.features.shared.opportunity_population_ledger import parse_population_key, population_dir

    rows = collections.defaultdict(lambda: collections.defaultdict(set))
    for path in sorted(population_dir().glob(f"*__{a.sport}__part*.jsonl")):
        day = path.name.split("__")[0]
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                ident = parse_population_key(str(r.get("k") or "")) or {}
                if ident.get("market") != a.market or str(ident.get("segment") or "full") not in ("full", "full_game"):
                    continue
                if ident.get("player_name"):
                    continue
                phase = mbs._phase(r.get("gs"), sighted_at=r.get("t"), commence_time=r.get("ct"))
                if phase != "pregame":
                    continue
                ev = ident.get("event_id")
                rows[day]["games"].add(ev)
                me = r.get("me")
                if me is not None:
                    rows[day]["me"].add(ev)
                    if abs(float(me)) < 1e-9:
                        rows[day]["me_zero"].add(ev)
                if r.get("mp") is not None:
                    rows[day]["mp"].add(ev)
    tot = collections.Counter()
    print(f"{a.sport} {a.market} full pregame, per recorder date: games / with me / me==0 / with mp")
    for day in sorted(rows):
        c = {k: len(v) for k, v in rows[day].items()}
        tot.update(c)
        print(f"  {day}  {c.get('games', 0):4} {c.get('me', 0):4} {c.get('me_zero', 0):4} {c.get('mp', 0):4}")
    print(f"TOTAL games {tot['games']} with_me {tot['me']} me_zero {tot['me_zero']} with_mp {tot['mp']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
