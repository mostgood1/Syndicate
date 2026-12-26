"""Nightly grader for the parlay engine's logged tickets (`most_likely/tickets_<day>.jsonl`). NBA player props only for now.
A ticket hits when EVERY leg hits; a leg with no box score (DNP, 0 minutes) or a push DROPS OUT (the ticket is graded on the rest, like a book parlay).
Writes `most_likely/tickets_graded.json` (per ticket + the record by sport, legs and same-game or not) beside the log. Plain code, no AI.
Usage: python scripts/grade_tickets.py [--data-root ~/syndicate-prod/data]
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import study_prop_inputs as sp


def _dec(px):
    return 1 + px / 100 if px > 0 else 1 + 100 / -px


def grade(data_root: str) -> dict:
    root = os.path.join(data_root, "most_likely")
    actual = {}
    for f in glob.glob(os.path.join(data_root, "nba_source", "data", "processed", "recon_props_*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            try:
                actual[(r["date"], sp.nk(r["player_name"]))] = {k: float(r[k] or 0) for k in sp.NUM}
            except (KeyError, ValueError):
                continue
    tickets = {}
    for f in sorted(glob.glob(os.path.join(root, "tickets_2*.jsonl"))):
        for line in open(f, encoding="utf-8"):
            try:
                t = json.loads(line)
            except ValueError:
                continue
            tickets.setdefault(t["id"], t)
    graded, pending = [], 0
    for t in tickets.values():
        results, decs = [], []
        for leg in t["legs"]:
            if leg["sport"] != "nba" or not leg.get("player"):
                results = None
                break
            stat = sp.STATS.get(leg["market"])
            ct = datetime.fromisoformat(str(leg["commence_time"]).replace("Z", "+00:00")) - timedelta(hours=6)
            a = actual.get((ct.strftime("%Y-%m-%d"), sp.nk(leg["player"])))
            if not a:
                results.append(None) if results is not None else None
                continue
            if a["min"] <= 0 or stat is None:
                continue  # did not play: the leg drops out
            x, line = a[stat], float(leg["line"])
            if x == line:
                continue  # push: the leg drops out
            results.append(1 if ((x > line) == (leg["side"] == "over")) else 0)
            if leg.get("price") is not None:
                decs.append(_dec(float(leg["price"])))
        if results is None or any(r is None for r in results):
            pending += 1
            continue
        if not results:
            continue
        hit = all(results)
        d = 1.0
        for x in decs:
            d *= x
        graded.append({"id": t["id"], "n_legs": t["n_legs"], "same_game": t["same_game"], "hit": hit, "our_chance": t["our_chance"],
                       "market_chance": t["market_chance"], "return": (d - 1 if hit else -1.0) if len(decs) == len(results) else None, "legs_graded": len(results)})
    rec = defaultdict(list)
    for g in graded:
        rec[f"nba|{g['n_legs']}_legs|{'same_game' if g['same_game'] else 'multi_game'}"].append(g)
    summary = {k: {"tickets": len(v), "hit_rate": round(sum(x["hit"] for x in v) / len(v), 4), "our_claimed": round(sum(x["our_chance"] for x in v) / len(v), 4),
                   "books_claimed": round(sum(x["market_chance"] for x in v) / len(v), 4),
                   "return_per_dollar": (round(sum(x["return"] for x in v if x["return"] is not None) / max(1, sum(1 for x in v if x["return"] is not None)), 4))}
               for k, v in rec.items()}
    out = {"graded_at": datetime.now(timezone.utc).isoformat(), "graded": len(graded), "pending": pending, "record": summary, "tickets": graded}
    os.makedirs(root, exist_ok=True)
    json.dump(out, open(os.path.join(root, "tickets_graded.json"), "w"), indent=1)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", default=os.path.expanduser("~/syndicate-prod/data"))
    res = grade(ap.parse_args().data_root)
    print(json.dumps({k: res[k] for k in ("graded", "pending", "record")}, indent=1))
