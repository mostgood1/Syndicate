#!/usr/bin/env python3
"""NHL club saves: held-out fit of a mean correction, against the sim mean AND the book-anchored mean (read-only).

Lane `nhl-period-lines`, 2026-12-22. Coordinator: "Check it against the prices production serves where a book line anchors
the mean, not only the sim mean." Reuses nhl_club_saves_relief_grade's box score / roster / NB helpers.

Per club-game 12-07..end: x = the club's realised saves. Two starter means per row:
  sim      the model's mean, inverted from the recorder's served `mp` through NB(k=16.367) (as in the relief grade).
  anchored the BOOK-ANCHORED mean, inverted from the recorder's market fair P(over) `fp` at the same line (what
           `prop_rungs.solve_nb_mean` produces for the starter where a book line exists).
Arms scored by NB log pmf of x (k as listed), relative to the starter-only price at the same mean (k 16.367, no shift):
  relief      mean + 0.57, k 23.6 (the shipped term)
  fit_shift   mean + delta, k 23.6 where delta = mean(x - mean) fitted on the FIRST HALF of dates only, scored on the
              SECOND HALF (and the reverse: two folds by date halves). A fit scored on its own rows is in-sample and is not used.
Game-clustered bootstrap CI on the scored half's mean difference. PRE-REGISTERED RULE (12-22 ~12:10 PM CST): a mean fix is
better than shipped relief only if fit_shift - relief on the held-out half has CI95 lower > 0 in BOTH folds, for the sim
mean and for the anchored mean separately.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nhl_club_saves_relief_grade as G  # noqa: E402


def means(root: Path, d: str) -> dict[str, tuple[float, float | None]]:
    """club -> (sim mean from mp, anchored mean from fp) for the first pregame full-game over row per goalie."""
    goalie_club = {}
    import csv
    sg = root / "nhl_source" / "data" / "processed" / f"starting_goalies_{d}.csv"
    if sg.exists():
        with sg.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                goalie_club[G._norm_name(r.get("goalie", ""))] = r.get("team", "")
    first = {}
    for path in sorted(glob.glob(str(root / "reports" / "intelligence" / "opportunity_population" / f"{d}__nhl__part*.jsonl"))):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if "|saves|" not in line or "|over|" not in line:
                    continue
                r = json.loads(line)
                k = str(r.get("k", "")).split("|")
                if len(k) != 6 or k[1] != "saves" or k[3] != "full" or k[4] != "over" or r.get("gs") != "pregame" or r.get("mp") is None:
                    continue
                key = (k[0], k[2])
                t = str(r.get("t") or "")
                if key not in first or t < first[key][0]:
                    first[key] = (t, float(k[5]), float(r["mp"]), r.get("fp"))
    out = {}
    for (_e, goalie), (_t, ln, mp, fp) in first.items():
        club = goalie_club.get(G._norm_name(goalie))
        sim = G.solve_nb_mean_from_p_over(ln, mp)
        anc = G.solve_nb_mean_from_p_over(ln, float(fp)) if fp is not None else None
        if club and sim:
            out.setdefault(club, (sim, anc))
    return out


def ci(vals_by_game, rng, boot=2000):
    games = list(vals_by_game.values())

    def one():
        pick = [rng.choice(games) for _ in games]
        return sum(sum(g) for g in pick) / sum(len(g) for g in pick)

    v = sorted(one() for _ in range(boot))
    allv = [x for g in games for x in g]
    return sum(allv) / len(allv), v[int(0.025 * boot)], v[int(0.975 * boot) - 1], len(allv), len(games)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--start", default="2026-12-07")
    ap.add_argument("--end", required=True)
    a = ap.parse_args(argv)
    root = Path(os.path.expanduser(a.data_root))
    cache = root / "nhl_source" / "data" / "ingestion_cache"
    fin, names = G.finals(cache), G.team_names(cache)
    rows = []
    days = sorted({os.path.basename(p).split("__")[0] for p in glob.glob(str(root / "reports" / "intelligence" / "opportunity_population" / "*__nhl__part*.jsonl"))})
    for d in days:
        if not (a.start <= d <= a.end):
            continue
        for club, (sim, anc) in means(root, d).items():
            abbr = names.get(club)
            hit = fin.get((d, abbr)) if abbr else None
            if hit:
                rows.append({"d": d, "g": hit[1], "x": hit[0], "sim": sim, "anc": anc})
    dates = sorted({r["d"] for r in rows})
    cut = dates[len(dates) // 2]
    rng = random.Random(7)
    out = {"club_games": len(rows), "dates": [dates[0], dates[-1]], "split_at": cut}
    for src in ("sim", "anc"):
        sub = [r for r in rows if r[src] is not None]
        res = {"rows": len(sub), "mean_x_minus_mean": round(sum(r["x"] - r[src] for r in sub) / len(sub), 3)}
        for fold, (fit, test) in {"fit_first_test_second": ([r for r in sub if r["d"] < cut], [r for r in sub if r["d"] >= cut]),
                                  "fit_second_test_first": ([r for r in sub if r["d"] >= cut], [r for r in sub if r["d"] < cut])}.items():
            delta = sum(r["x"] - r[src] for r in fit) / len(fit)
            base = lambda r: G.nb_logpmf(r["x"], r[src], G.K_OFF)
            relief = lambda r: G.nb_logpmf(r["x"], r[src] + G.RELIEF, G.K_ON) - base(r)
            fitted = lambda r: G.nb_logpmf(r["x"], r[src] + delta, G.K_ON) - base(r)
            by_rel, by_fit, by_diff = defaultdict(list), defaultdict(list), defaultdict(list)
            for r in test:
                by_rel[r["g"]].append(relief(r)); by_fit[r["g"]].append(fitted(r)); by_diff[r["g"]].append(fitted(r) - relief(r))
            m1 = ci(by_rel, rng); m2 = ci(by_fit, rng); m3 = ci(by_diff, rng)
            res[fold] = {"delta_fitted": round(delta, 3), "test_rows": m1[3], "test_games": m1[4],
                         "relief_vs_off": [round(m1[0], 4), round(m1[1], 4), round(m1[2], 4)],
                         "fit_shift_vs_off": [round(m2[0], 4), round(m2[1], 4), round(m2[2], 4)],
                         "fit_shift_minus_relief": [round(m3[0], 4), round(m3[1], 4), round(m3[2], 4)],
                         "fit_beats_relief": m3[1] > 0}
        res["mean_fix_better_than_relief_both_folds"] = all(res[f]["fit_beats_relief"] for f in ("fit_first_test_second", "fit_second_test_first"))
        out[src] = res
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
