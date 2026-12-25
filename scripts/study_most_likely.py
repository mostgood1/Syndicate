"""Most-likely picks: which probability is the most accurate, and how often do picks at each price band really hit?

Read-only study over `suggested_set_state.json` (fleet `reports/suggested_set/`, copied with `ssh syndicate-ro "cat ..."`).
Writes `syndicate/features/shared/most_likely_history.json`, which the Most Likely page reads for its "past picks like this" line.

Two readings, pregame rows only (the rows the board suggested, graded at the price shown):
1. Held-out blend test, per sport x family: weight w on the sim in (1-w)*market + w*sim, fitted on the earlier 70% of dates,
   scored on the later 30%, game-clustered bootstrap on the Brier gain (market minus blend; positive means the sim helps).
2. Reliability: stated market probability vs actual hit rate vs ROI at the price, by probability band and family.
CAVEAT: these rows were picked for price edge, so they are not a random sample of all lines. Say so wherever it is shown.
Usage: python scripts/study_most_likely.py path/to/suggested_set_state.json [--out path]
"""
from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path

BANDS = [(0.0, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01)]


def _dec(american: float) -> float:
    return 1 + american / 100 if american > 0 else 1 + 100 / -american


def _brier(ps, ys) -> float:
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ys)


def _fit_w(train) -> float:
    best = (9.0, 0.0)
    for i in range(21):
        w = i / 20
        b = _brier([(1 - w) * r["p_market"] + w * r["p_model"] for r in train], [r["y"] for r in train])
        if b < best[0]:
            best = (b, w)
    return best[1]


def _boot(test, w, draws=500):
    games = collections.defaultdict(list)
    for r in test:
        p = (1 - w) * r["p_market"] + w * r["p_model"]
        games[r["game"]].append((r["p_market"] - r["y"]) ** 2 - (p - r["y"]) ** 2)
    sums = [sum(v) for v in games.values()]
    cnt = [len(v) for v in games.values()]
    rng = random.Random(7)
    out = []
    for _ in range(draws):
        a = b = 0
        for _ in sums:
            i = rng.randrange(len(sums))
            a += sums[i]
            b += cnt[i]
        out.append(a / b)
    out.sort()
    return out[int(0.025 * draws)], out[int(0.975 * draws)]


def study(state: dict) -> dict:
    rows = [v["row"] for v in state["graded"].values()
            if v["row"]["phase"] == "pregame" and v["row"]["y"] in (0.0, 1.0) and v["row"].get("p_market") is not None]
    blend = {}
    cells = collections.defaultdict(list)
    for r in rows:
        if r.get("p_model") is not None:
            cells[(r["sport"], r["family"])].append(r)
    for (sport, fam), v in sorted(cells.items(), key=lambda kv: -len(kv[1])):
        if len(v) < 150:
            continue
        v.sort(key=lambda r: r["date"])
        cut = v[int(len(v) * 0.7)]["date"]
        train = [r for r in v if r["date"] < cut]
        test = [r for r in v if r["date"] >= cut]
        if len(train) < 80 or len(test) < 60:
            continue
        w = _fit_w(train)
        ys = [r["y"] for r in test]
        bm = _brier([r["p_market"] for r in test], ys)
        bo = _brier([r["p_model"] for r in test], ys)
        bb = _brier([(1 - w) * r["p_market"] + w * r["p_model"] for r in test], ys)
        lo, hi = _boot(test, w)
        blend[f"{sport}|{fam}"] = {"n": len(v), "test": len(test), "w": w, "brier_market": round(bm, 4),
                                   "brier_sim": round(bo, 4), "brier_blend": round(bb, 4),
                                   "gain": round(bm - bb, 4), "gain_ci95": [round(lo, 4), round(hi, 4)]}
    bands: dict[str, list] = {}
    for fam in ("game_main", "game_alt", "prop"):
        out = []
        for lo, hi in BANDS:
            v = [r for r in rows if r["family"] == fam and lo <= r["p_market"] < hi]
            if not v:
                continue
            n = len(v)
            out.append({"lo": lo, "hi": min(hi, 1.0), "n": n,
                        "stated": round(sum(r["p_market"] for r in v) / n, 4),
                        "hit": round(sum(r["y"] for r in v) / n, 4),
                        "roi_pct": round(100 * sum((_dec(r["px"]) - 1) if r["y"] == 1 else -1 for r in v) / n, 2)})
        bands[fam] = out
    # Accuracy table for choosing legs: hit rate minus stated chance, by sport x line type x band, game-clustered 95% interval.
    legs = []
    cells2 = collections.defaultdict(list)
    for r in rows:
        if r["p_market"] >= 0.5:
            cells2[(r["sport"], r["family"])].append(r)
    for (sport, fam), v in sorted(cells2.items()):
        for lo, hi in BANDS[1:]:
            b = [r for r in v if lo <= r["p_market"] < hi]
            if len(b) < 40:
                continue
            by = collections.defaultdict(list)
            for r in b:
                by[r["game"]].append(r["y"] - r["p_market"])
            ks = list(by)
            rng = random.Random(7)
            means = []
            for _ in range(1000):
                t = c = 0
                for k in rng.choices(ks, k=len(ks)):
                    t += sum(by[k]); c += len(by[k])
                means.append(t / c)
            means.sort()
            legs.append({"sport": sport, "family": fam, "lo": lo, "hi": min(hi, 1.0), "n": len(b), "games": len(ks),
                         "stated": round(sum(r["p_market"] for r in b) / len(b), 4),
                         "hit": round(sum(r["y"] for r in b) / len(b), 4),
                         "diff": round(sum(r["y"] - r["p_market"] for r in b) / len(b), 4),
                         "ci95": [round(means[25], 4), round(means[975], 4)]})
    dates = sorted({r["date"] for r in rows})
    return {"legs": legs, "built_from": "suggested_set_state.json pregame graded rows", "rows": len(rows),
            "dates": [dates[0], dates[-1]] if dates else [], "bands": bands, "blend": blend,
            "caveat": "These rows were picked for price edge; they are not a random sample of all lines."}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("state")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "syndicate/features/shared/most_likely_history.json"))
    a = ap.parse_args()
    result = study(json.load(open(a.state)))
    Path(a.out).write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print(json.dumps(result["blend"], indent=1))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
