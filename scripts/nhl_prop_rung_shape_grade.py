#!/usr/bin/env python3
"""NHL skater prop rungs: does the main-line-anchored Poisson shape price the HIGHER rungs right? (read-only)

Lane `nhl-period-lines`, 2026-12-22. `prop_rungs.py` prices every half-point rung for goals / points / assists by re-solving a
Poisson mean so P(over) at the book's MAIN line equals the market's no-vig fair, then reading the other rungs off that
Poisson. Rung rows carry no edge; this grade asks whether the SHAPE is right at lines no book quotes. Outcome is the
realised stat from the FINAL boxscore (not a venue price: the rung rows are the thing a venue price would be compared to).

Source: the opportunity-population recorder. Per (date, event, market, player): the FIRST pregame `over` row per line with
a market fair `fp`; the main line = the line with most books (`bq`; ties -> the lower line); anchor mean = Poisson mean with
P(X > main) = fp. Rungs scored: every half point ABOVE the main line (1.5, 2.5, 3.5) with P in the rung band (0.02, 0.98).
Per market and rung: n, mean predicted P(over), realised rate, residual mean(y - p) with a game-clustered 95% bootstrap CI
(2000, seed 7), and the Brier of the anchored Poisson against the constant-rate Brier.

PRE-REGISTERED RULE (2026-12-22 ~1:00 PM CST, before the first run): a market's rungs are SHAPE-OK if, over rungs
with >= 150 rows pooled and >= 30 games, the pooled residual mean(y - p) has CI95 containing 0 AND |mean residual| < 0.01.
Over-pricing (residual CI upper < 0 -> the Poisson is too fat-tailed: P(over) at high rungs too high) or under-pricing
(CI lower > 0) is SHAPE-FAIL; the rows stay display-only. This is calibration only: it does NOT show the rung beats a
venue price. A venue-price grade needs the venue's own rung price at the pregame time.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nhl_prop_blend_forward_grade import load_boxes, norm  # noqa: E402
from nhl_prop_blend_paired_replay import poisson_mean_for  # noqa: E402
from syndicate.features.nhl.prop_projections import poisson_p_over  # noqa: E402

MARKETS = ("goals", "assists", "points")
BAND = (0.02, 0.98)


def grade(root: Path, start: str, end: str, boot: int = 2000, seed: int = 7) -> dict:
    boxes = load_boxes(root / "nhl_source" / "data" / "ingestion_cache")
    first: dict[tuple, tuple[str, dict]] = {}
    for path in sorted(glob.glob(str(root / "reports" / "intelligence" / "opportunity_population" / "*__nhl__part*.jsonl"))):
        d = os.path.basename(path).split("__")[0]
        if not (start <= d <= end):
            continue
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if "|over|" not in line:
                    continue
                r = json.loads(line)
                k = str(r.get("k", "")).split("|")
                if len(k) != 6 or k[1] not in MARKETS or k[3] != "full" or k[4] != "over" or r.get("gs") != "pregame" or r.get("fp") is None:
                    continue
                key = (d, str(r.get("ht")), k[0], k[1], k[2], float(k[5]))
                t = str(r.get("t") or "")
                if key not in first or t < first[key][0]:
                    first[key] = (t, r)
    groups: dict[tuple, list[tuple[float, float, int]]] = defaultdict(list)
    for (d, ht, ev, mk, pl, ln), (_t, r) in first.items():
        groups[(d, ht, ev, mk, pl)].append((ln, float(r["fp"]), int(r.get("bq") or 0)))
    refused: dict[str, int] = defaultdict(int)
    obs: dict[tuple[str, float], list[tuple[str, float, float]]] = defaultdict(list)  # (market, rung) -> (game, p, y)
    for (d, ht, ev, mk, pl), qs in groups.items():
        box = boxes.get((d, ht))
        if box is None:
            refused["no_final_boxscore"] += 1
            continue
        nm = norm(pl).split()
        c = box["players"].get((nm[0][0], " ".join(nm[1:]))) if len(nm) >= 2 else None
        if not c or len(c) != 1:
            refused["player_not_matched_or_ambiguous"] += 1
            continue
        s = c[0]
        stat = {"goals": s.get("goals"), "assists": s.get("assists"), "points": (s.get("goals") or 0) + (s.get("assists") or 0)}[mk]
        if stat is None:
            continue
        main_ln, main_fp, _bq = sorted(qs, key=lambda q: (-q[2], q[0]))[0]
        lam = poisson_mean_for(main_ln, main_fp)
        if lam is None:
            refused["anchor_not_solvable"] += 1
            continue
        rung = main_ln + 1.0
        while rung <= 6.5:
            p = poisson_p_over(rung, lam)
            if BAND[0] <= p <= BAND[1]:
                obs[(mk, rung)].append((box["id"], p, 1.0 if float(stat) > rung else 0.0))
            rung += 1.0
    rng = random.Random(seed)

    def summ(rows):
        by: dict[str, list[float]] = defaultdict(list)
        for g, p, y in rows:
            by[g].append(y - p)
        games = list(by.values())
        n = len(rows)
        mean = sum(x for g in games for x in g) / n

        def one() -> float:
            pick = [rng.choice(games) for _ in games]
            return sum(sum(g) for g in pick) / sum(len(g) for g in pick)

        v = sorted(one() for _ in range(boot))
        rate = sum(y for _, _, y in rows) / n
        brier = sum((p - y) ** 2 for _, p, y in rows) / n
        const = sum((rate - y) ** 2 for _, _, y in rows) / n
        return {"rows": n, "games": len(games), "mean_pred": round(sum(p for _, p, _ in rows) / n, 4), "realised": round(rate, 4),
                "resid_y_minus_p": round(mean, 4), "ci95": [round(v[int(0.025 * boot)], 4), round(v[int(0.975 * boot) - 1], 4)],
                "brier_poisson": round(brier, 4), "brier_constant_rate": round(const, 4)}

    out: dict = {"window": [start, end], "refused": dict(refused), "markets": {}}
    for mk in MARKETS:
        per = {f"{rg:g}": summ(rows) for (m, rg), rows in sorted(obs.items()) if m == mk and len(rows) >= 30}
        pooled_rows = [x for (m, _), rows in obs.items() if m == mk for x in rows]
        if len(pooled_rows) < 150:
            out["markets"][mk] = {"verdict": "INSUFFICIENT", "pooled_rows": len(pooled_rows), "per_rung": per}
            continue
        pooled = summ(pooled_rows)
        lo, hi = pooled["ci95"]
        verdict = ("SHAPE-FAIL (over-priced: Poisson too fat-tailed)" if hi < 0 else
                   "SHAPE-FAIL (under-priced)" if lo > 0 else
                   "SHAPE-OK" if abs(pooled["resid_y_minus_p"]) < 0.01 else "SHAPE-FAIL (bias >= 0.01)")
        out["markets"][mk] = {"verdict": verdict, "pooled": pooled, "per_rung": per}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--start", default="2026-11-01")
    ap.add_argument("--end", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(grade(Path(os.path.expanduser(a.data_root)), a.start, a.end), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
