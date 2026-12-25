"""Back-test of the parlay engine on NBA player props: the tickets it WOULD have recommended on each past day, graded.

Legs are picked by OUR-DATA chance only (`our_chance_model.json`, no price), one leg per player, then the ticket is priced at the prices of the day
(the sheet's best price for each leg). Held-out days only (the model was fitted on earlier dates). Same rules as the live engine: multi-game tickets take at most
one leg per game; same-game tickets take every leg from ONE game. Reports hit rate, return per $1 and the chance the engine claimed, with a bootstrap by day.
Usage: python scripts/backtest_tickets.py SHEET_DIR RECON_DIR [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

import numpy as np

import study_prop_inputs as sp
from fit_our_chance import FEATURES, predict


def dec(px):
    return 1 + px / 100 if px > 0 else 1 + 100 / -px


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sheets"); ap.add_argument("recon"); ap.add_argument("--json", default="")
    ap.add_argument("--model", default=str(Path(__file__).resolve().parents[1] / "syndicate/features/shared/our_chance_model.json"))
    a = ap.parse_args()
    m = json.load(open(a.model))
    b, mu, sd = np.array(m["coef"]), m["mu"], m["sd"]
    rows = [r for r in sp.build(a.sheets, a.recon) if r["date"] >= m["train_before"] and r.get("price") is not None and r["feats"].get("form10") is not None and r["feats"].get("projection") is not None]
    for r in rows:
        r["our"] = predict(b, mu, sd, {k: v for k, v in r["feats"].items() if k in FEATURES})
    days = defaultdict(list)
    for r in rows:
        days[r["date"]].append(r)
    results = defaultdict(list)  # (kind, legs) -> [(date, hit, ret, our_claim, market_claim)]
    for day, rs in sorted(days.items()):
        rs.sort(key=lambda r: -r["our"])
        for n in (2, 3, 4):
            # multi-game: best legs, one per game, one per player
            chosen, games, players = [], set(), set()
            for r in rs:
                if r["event"] in games or r["who"] in players:
                    continue
                chosen.append(r); games.add(r["event"]); players.add(r["who"])
                if len(chosen) == n:
                    break
            if len(chosen) == n:
                d = float(np.prod([dec(r["price"]) for r in chosen])); hit = all(r["y"] == 1 for r in chosen)
                results[("multi_game", n)].append((day, hit, d - 1 if hit else -1.0, float(np.prod([r["our"] for r in chosen])), float(np.prod([r["pm"] for r in chosen]))))
            # same-game: ONE ticket per game with the top n distinct players in that game
            byg = defaultdict(list)
            for r in rs:
                byg[r["event"]].append(r)
            for ev, gl in byg.items():
                seen, ch = set(), []
                for r in gl:
                    if r["who"] in seen:
                        continue
                    seen.add(r["who"]); ch.append(r)
                    if len(ch) == n:
                        break
                if len(ch) == n:
                    d = float(np.prod([dec(r["price"]) for r in ch])); hit = all(r["y"] == 1 for r in ch)
                    results[("same_game", n)].append((day, hit, d - 1 if hit else -1.0, float(np.prod([r["our"] for r in ch])), float(np.prod([r["pm"] for r in ch]))))
    out = {"model_train_before": m["train_before"], "days": len(days), "tickets": {}}
    rng = random.Random(7)
    for (kind, n), v in sorted(results.items()):
        by = defaultdict(list)
        for t in v:
            by[t[0]].append(t)
        ks = list(by); means = []
        for _ in range(3000):
            tot = cnt = 0
            for k in rng.choices(ks, k=len(ks)):
                tot += sum(t[2] for t in by[k]); cnt += len(by[k])
            means.append(tot / cnt)
        means.sort()
        res = {"tickets": len(v), "days": len(ks), "hit_rate": round(float(np.mean([t[1] for t in v])), 4), "our_claimed_chance": round(float(np.mean([t[3] for t in v])), 4),
               "books_claimed_chance": round(float(np.mean([t[4] for t in v])), 4), "return_per_dollar": round(float(np.mean([t[2] for t in v])), 4),
               "return_ci95": [round(means[75], 4), round(means[2925], 4)]}
        out["tickets"][f"{kind}|{n}_legs"] = res
        print(kind, n, res)
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
