"""READ-ONLY: does the scorecard's EARLIEST-sighting rule select which NCAAF pregame moneylines get a model grade?

Evaluation owner, 2026-12-04. `bucket_search.grade_population` grades the earliest sighting per (sport, key, phase);
p_model needs `me` on THAT record. Per game (kickoff >= --since), this counts: any pregame full h2h record /
earliest record carries `me` / any record carries `me`, plus how many hours before kickoff the earliest sighting
and the first `me`-carrying sighting were. Writes nothing.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import statistics
import sys


def _ts(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sport", default="ncaaf")
    ap.add_argument("--since", default="2026-11-06")
    a = ap.parse_args(argv)
    try:
        os.nice(19)
    except (AttributeError, OSError):
        pass
    from syndicate.features.shared import measured_bucket_skill as mbs
    from syndicate.features.shared.opportunity_population_ledger import parse_population_key, population_dir

    first = {}      # key -> (t, has_me)
    first_me = {}   # key -> t
    ct_of = {}
    for path in sorted(population_dir().glob(f"*__{a.sport}__part*.jsonl")):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                k = str(r.get("k") or "")
                ident = parse_population_key(k) or {}
                if ident.get("market") != "h2h" or ident.get("player_name"):
                    continue
                if str(ident.get("segment") or "full") not in ("full", "full_game"):
                    continue
                if str(r.get("ct") or "")[:10] < a.since:
                    continue
                if mbs._phase(r.get("gs"), sighted_at=r.get("t"), commence_time=r.get("ct")) != "pregame":
                    continue
                t = str(r.get("t") or "")
                ct_of[k] = r.get("ct")
                if k not in first or t < first[k][0]:
                    first[k] = (t, r.get("me") is not None)
                if r.get("me") is not None and (k not in first_me or t < first_me[k]):
                    first_me[k] = t
    games = collections.defaultdict(lambda: [False, False])
    lead_first, lead_me = [], []
    for k, (t, has) in first.items():
        ev = (parse_population_key(k) or {}).get("event_id")
        games[ev][0] |= has
        games[ev][1] |= k in first_me
        c = _ts(ct_of.get(k))
        if c and _ts(t):
            lead_first.append((c - _ts(t)).total_seconds() / 3600)
        if c and k in first_me and _ts(first_me[k]):
            lead_me.append((c - _ts(first_me[k])).total_seconds() / 3600)
    n = len(games)
    e = sum(1 for v in games.values() if v[0])
    anyme = sum(1 for v in games.values() if v[1])
    print(f"{a.sport} h2h full pregame, kickoff >= {a.since}: games {n}; earliest sighting carries me {e}; "
          f"any sighting carries me {anyme}")
    if lead_first:
        print(f"  hours before kickoff: earliest sighting median {statistics.median(lead_first):.1f}; "
              f"first me-carrying sighting median {statistics.median(lead_me):.1f}" if lead_me else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
