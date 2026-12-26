"""Pre-registered read for the NBA 'sim below the price' note (prereg_2026-12-25_nba_sim_below_price.md). Read-only.

    python scripts/nba_sim_below_price/read.py --sheets ~/syndicate-prod/data/cheatsheets --from 2026-12-11 --to 2027-01-04
Uses each sheet's <sport>/<date>.postmortem.jsonl: picks-section props with a pick_id and a graded result, ONE per
player-game, hit minus p_market (points), 95% interval resampled by game.
"""
import argparse, collections, glob, json, random


def load(sheets, sport, lo, hi):
    out = {}
    for f in sorted(glob.glob(f"{sheets}/{sport}/*.postmortem.jsonl")):
        for line in open(f, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not (lo <= r.get("date", "") <= hi and r.get("kind") == "prop" and r.get("pick_id")
                    and "picks" in (r.get("sections") or []) and (r.get("result") or {}).get("y") in (0.0, 1.0)
                    and r.get("p_market") is not None):
                continue
            out.setdefault((r["date"], r["event_id"], r.get("player")), r)   # first card per player-game
    return list(out.values())


def stat(rows, seed=5, boot=2000):
    games = collections.defaultdict(list)
    for r in rows:
        games[r["event_id"]].append(r["result"]["y"] - r["p_market"])
    g = list(games.values())
    if len(g) < 2:
        return {"n": len(rows), "games": len(g)}
    rng = random.Random(seed)
    mean = lambda gg: sum(sum(q) for q in gg) / sum(len(q) for q in gg)
    b = sorted(mean([g[rng.randrange(len(g))] for _ in g]) for _ in range(boot))
    return {"n": len(rows), "games": len(g), "pts": round(100 * mean(g), 1),
            "ci": [round(100 * b[int(.025 * boot)], 1), round(100 * b[int(.975 * boot) - 1], 1)]}


def diff_ci(a, b, seed=5, boot=2000):
    """below minus at/above, resampling GAMES from the pooled set."""
    games = collections.defaultdict(list)
    for tag, rows in (("a", a), ("b", b)):
        for r in rows:
            games[r["event_id"]].append((tag, r["result"]["y"] - r["p_market"]))
    g = list(games.values())
    rng = random.Random(seed)
    def d(gg):
        x = [v for q in gg for t, v in q if t == "a"]; y = [v for q in gg for t, v in q if t == "b"]
        return (sum(x) / len(x) - sum(y) / len(y)) if x and y else None
    vals = sorted(v for v in (d([g[rng.randrange(len(g))] for _ in g]) for _ in range(boot)) if v is not None)
    return round(100 * vals[int(.025 * len(vals))], 1), round(100 * vals[int(.975 * len(vals)) - 1], 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheets", required=True); ap.add_argument("--from", dest="lo", default="2026-12-11")
    ap.add_argument("--to", dest="hi", required=True); ap.add_argument("--sport", default="nba")
    a = ap.parse_args()
    rows = load(a.sheets, a.sport, a.lo, a.hi)
    below = [r for r in rows if r.get("p_model") is not None and r["p_model"] < r["p_market"]]
    rest = [r for r in rows if r.get("p_model") is not None and r["p_model"] >= r["p_market"]]
    print(a.sport, a.lo, a.hi, "all", stat(rows))
    print("sim BELOW the price (p_model < p_market)", stat(below))
    print("sim AT or ABOVE the price         ", stat(rest))
    if below and rest:
        print("below minus rest 95%:", diff_ci(below, rest))


if __name__ == "__main__":
    main()
