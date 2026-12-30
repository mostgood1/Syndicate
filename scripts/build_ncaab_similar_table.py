"""Build the first-half "games shaped like this" table for men's college basketball from the saved 2025-26 play-by-play corpus
(ncaab_source/data/pbp_corpus/pbp_corpus_2026.jsonl.gz: ESPN plays plus the ESPN BET pregame total) and write ONE file, <data root>/scenario/ncaab_similar_first_half.json.

Per game and per spot (every minute from 19:00 down to 3:00 left in the first half) it keeps the combined score at the first play at or after the spot (within 30 s),
the pregame total (total_close, falling back to total_open) and the first-half total (regulation, linescores[0]). The app turns that into: among past games with a similar score,
clock and pregame total, the average points the rest of the first half, the middle 80% and the number of games.

It also CHECKS ITSELF on games it was not built from: the games are split by date (first 70% build, last 30% test); for every test game at two spots it asks the table built
from the first 70% for the middle 80% of points to go and counts how often the real number fell inside, and the average miss. The result is written into the file
(`validation`), and the app shows the table's numbers only when that check passed. Method follows the NBA games thread's first_half_similar_games_*.py.

    python scripts/build_ncaab_similar_table.py --root <data root>
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

SPOTS = tuple(range(19 * 60, 2 * 60, -60))      # seconds left in the first half
GAP_S = 30.0
BAND_SCORE = 4          # points either side of the live combined score
BAND_TOTAL = 8          # points either side of the pregame total
MIN_N = 30
COVER_OK = (0.72, 0.88)  # the middle-80% band must hold between these shares of held-out games
MAX_MISS = 1.5           # and the average miss of the mean must be within this many points


def rows_from(path: Path) -> list[dict]:
    out = []
    op = gzip.open if str(path).endswith(".gz") else open
    with op(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            g = json.loads(line)
            if g.get("phase") != "regular":
                continue
            ls = (g.get("home") or {}).get("linescores") or []
            als = (g.get("away") or {}).get("linescores") or []
            if len(ls) < 2 or not als:
                continue
            lines = g.get("lines") or {}
            tot = lines.get("total_close") or lines.get("total_open")
            if not tot:
                continue
            h1 = ls[0] + als[0]
            spots = {}
            for s in SPOTS:
                sel = next((p for p in g.get("plays") or [] if p[1] == 1 and p[2] <= s), None)
                if sel is None or s - sel[2] > GAP_S + 0:
                    continue
                spots[s] = sel[3] + sel[4]
            out.append({"id": g["game_id"], "date": g["date"], "total": float(tot), "h1": h1, "spots": spots})
    return out


def _q(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def lookup(rows: list[dict], secs: int, score: float, total: float) -> dict | None:
    """Past games with a similar combined score at this spot and a similar pregame total: points to go (mean, 10th and 90th percentile) and how many."""
    to_go = [r["h1"] - r["spots"][secs] for r in rows if secs in r["spots"] and abs(r["spots"][secs] - score) <= BAND_SCORE and abs(r["total"] - total) <= BAND_TOTAL]
    if len(to_go) < MIN_N:
        return None
    return {"n": len(to_go), "mean": sum(to_go) / len(to_go), "p10": _q(to_go, 0.1), "p90": _q(to_go, 0.9)}


def validate(rows: list[dict]) -> dict:
    rows = sorted(rows, key=lambda r: r["date"])
    cut = int(len(rows) * 0.7)
    train, test = rows[:cut], rows[cut:]
    res = {"train_games": len(train), "test_games": len(test), "spots": {}}
    for secs in (600, 420):
        inside = miss = n = 0
        for r in test:
            if secs not in r["spots"]:
                continue
            est = lookup(train, secs, r["spots"][secs], r["total"])
            if not est:
                continue
            real = r["h1"] - r["spots"][secs]
            n += 1
            inside += int(est["p10"] <= real <= est["p90"])
            miss += real - est["mean"]
        if n:
            res["spots"][str(secs)] = {"n": n, "inside_80": round(inside / n, 3), "mean_miss": round(miss / n, 2)}
    ok = bool(res["spots"]) and all(COVER_OK[0] <= v["inside_80"] <= COVER_OK[1] and abs(v["mean_miss"]) <= MAX_MISS and v["n"] >= 300 for v in res["spots"].values())
    res["passed"] = ok
    return res


def build(src: Path) -> dict:
    rows = rows_from(src)
    return {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": f"{src.name} ({len(rows)} regular-season games, 2025-26; pregame total = ESPN BET close)",
            "spots": list(SPOTS), "band_score": BAND_SCORE, "band_total": BAND_TOTAL, "validation": validate(rows),
            "rows": [[r["total"], r["h1"]] + [r["spots"].get(s, -1) for s in SPOTS] for r in rows]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--src", default=None)
    a = ap.parse_args()
    root = Path(a.root) if a.root else Path(os.environ.get("SYNDICATE_DATA_ROOT") or ".")
    src = Path(a.src) if a.src else root / "ncaab_source" / "data" / "pbp_corpus" / "pbp_corpus_2026.jsonl.gz"
    doc = build(src)
    out = root / "scenario" / "ncaab_similar_first_half.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)
    print(f"SIMILAR_TABLE games={len(doc['rows'])} validation={json.dumps(doc['validation'])}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
