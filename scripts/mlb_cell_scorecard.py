"""Per-cell MLB scorecard: does the sim add information beyond the de-vigged book?

Lane `mlb-owner`. Read-only; no runtime code, nothing to load. It consumes the rows
`scripts/backtest_mlb_lines_props.py --dump-rows` writes (pregame frozen sims joined to the
book quote retrieved before first pitch, with outcomes), and for every CELL reports:

  n rows / games, Brier model vs book (same rows), dBrier with a game-clustered bootstrap CI,
  and w* = the blend weight on the model that minimises Brier of  p = book + w*(model - book).
  w* ~ 0 means the model adds nothing over the price; w* = 1 means the model alone is right.
  w*'s CI and a one-sided bootstrap p (H0: w* <= 0) come from the same game clusters.

MULTIPLICITY. K cells are tested at once, so a cell is called INFORMATIVE only when its
Holm-adjusted p (over all K cells that reach --min-n) is < alpha AND its w* CI lower bound is
> 0. The report states K, the raw count of cells with raw p < alpha, and the count that
survive Holm, so a couple of lucky cells are not read as edge. Cells under --min-n are listed
as THIN and are not counted in K.

A cell is a market (e.g. `full:total`, `first5:moneyline`, `batter_hits`) split by the
`--split` option: none | line (line bucket) | side (model leans over/under the book).

Usage:
  python scripts/mlb_cell_scorecard.py --rows rows.jsonl --out report_dir [--split line]
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path


def _clip(p: float) -> float:
    return min(max(p, 1e-6), 1 - 1e-6)


def brier(p: float, y: int) -> float:
    return (p - y) ** 2


def w_star(rows: list[dict]) -> float | None:
    """argmin_w sum (y - (pb + w*(pm - pb)))^2, clipped to [-1, 2] for stability."""
    num = sum((r["y"] - r["p_book"]) * (r["p_model"] - r["p_book"]) for r in rows)
    den = sum((r["p_model"] - r["p_book"]) ** 2 for r in rows)
    if den <= 0:
        return None
    return max(-1.0, min(2.0, num / den))


def _by_game(rows: list[dict]) -> dict:
    g = defaultdict(list)
    for r in rows:
        g[r["game_pk"]].append(r)
    return g


def cluster_boot(rows: list[dict], draws: int, seed: int) -> dict:
    """Game-clustered bootstrap of dBrier(model - book) and w*."""
    games = _by_game(rows)
    keys = list(games)
    rng = random.Random(seed)
    d_list, w_list = [], []
    for _ in range(draws):
        samp: list[dict] = []
        for _k in keys:
            samp.extend(games[keys[rng.randrange(len(keys))]])
        d_list.append(sum(brier(r["p_model"], r["y"]) - brier(r["p_book"], r["y"]) for r in samp) / len(samp))
        w = w_star(samp)
        if w is not None:
            w_list.append(w)
    d_list.sort()
    w_list.sort()

    def q(xs, a):
        return xs[min(len(xs) - 1, max(0, int(a * len(xs))))] if xs else None

    p_one = (1 + sum(1 for w in w_list if w <= 0)) / (1 + len(w_list)) if w_list else None
    return {"dbrier_ci": [q(d_list, 0.025), q(d_list, 0.975)], "w_ci": [q(w_list, 0.025), q(w_list, 0.975)],
            "p_w_le_0": p_one}


def holm(pvals: dict[str, float]) -> dict[str, float]:
    """Holm step-down adjusted p-values."""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    k = len(items)
    adj, running = {}, 0.0
    for i, (name, p) in enumerate(items):
        running = max(running, min(1.0, (k - i) * p))
        adj[name] = running
    return adj


def cell_key(r: dict, split: str) -> str:
    base = r["market"]
    if split == "line" and r.get("line") is not None:
        return f"{base} | line {r['line']}"
    if split == "side":
        return f"{base} | model {'over' if r['p_model'] >= r['p_book'] else 'under'}"
    return base


def score(rows: list[dict], split: str = "none", min_n: int = 200, draws: int = 1000,
          alpha: float = 0.05, seed: int = 7) -> dict:
    usable = [r for r in rows if r.get("p_model") is not None and r.get("p_book") is not None
              and r.get("y") in (0, 1)]
    cells: dict[str, list[dict]] = defaultdict(list)
    for r in usable:
        cells[cell_key(r, split)].append(r)
    out, thin = {}, []
    for name, rs in cells.items():
        if len(rs) < min_n:
            thin.append({"cell": name, "n": len(rs)})
            continue
        d = sum(brier(r["p_model"], r["y"]) - brier(r["p_book"], r["y"]) for r in rs) / len(rs)
        boot = cluster_boot(rs, draws, seed)
        out[name] = {"n": len(rs), "games": len({r["game_pk"] for r in rs}),
                     "brier_model": sum(brier(r["p_model"], r["y"]) for r in rs) / len(rs),
                     "brier_book": sum(brier(r["p_book"], r["y"]) for r in rs) / len(rs),
                     "dbrier": d, "w_star": w_star(rs), **boot}
    adj = holm({k: v["p_w_le_0"] for k, v in out.items() if v["p_w_le_0"] is not None})
    raw_hits = 0
    for k, v in out.items():
        v["p_holm"] = adj.get(k)
        raw = v["p_w_le_0"] is not None and v["p_w_le_0"] < alpha
        raw_hits += raw
        wlo = v["w_ci"][0]
        v["verdict"] = ("INFORMATIVE" if v["p_holm"] is not None and v["p_holm"] < alpha
                        and wlo is not None and wlo > 0 else
                        "MODEL_ALONE_BEATS_BOOK" if v["dbrier_ci"][1] is not None and v["dbrier_ci"][1] < 0 else
                        "NO_INFORMATION" if v["w_star"] is not None and v["w_star"] <= 0.05 else "UNPROVEN")
    return {"split": split, "min_n": min_n, "alpha": alpha, "cells_tested_K": len(out),
            "raw_p_below_alpha": int(raw_hits),
            "holm_survivors": sum(1 for v in out.values() if v["verdict"] == "INFORMATIVE"),
            "expected_false_positives_at_alpha": round(alpha * len(out), 2),
            "thin_cells_not_counted": thin, "cells": out}


def render_md(rep: dict) -> str:
    lines = [f"# MLB per-cell scorecard (split={rep['split']})", "",
             f"K = {rep['cells_tested_K']} cells tested (n >= {rep['min_n']}). Raw p<{rep['alpha']}: "
             f"{rep['raw_p_below_alpha']}; Holm survivors: {rep['holm_survivors']}; chance alone would give "
             f"~{rep['expected_false_positives_at_alpha']} raw hits. {len(rep['thin_cells_not_counted'])} thin cells excluded.",
             "", "| cell | n | games | dBrier vs book [CI] | w* [CI] | p_holm | verdict |", "|---|---|---|---|---|---|---|"]
    for name, v in sorted(rep["cells"].items(), key=lambda kv: (kv[1]["p_holm"] is None, kv[1]["p_holm"] or 1)):
        f = lambda x: "n/a" if x is None else f"{x:+.4f}"
        lines.append(f"| {name} | {v['n']} | {v['games']} | {f(v['dbrier'])} [{f(v['dbrier_ci'][0])}, {f(v['dbrier_ci'][1])}] "
                     f"| {f(v['w_star'])} [{f(v['w_ci'][0])}, {f(v['w_ci'][1])}] | "
                     f"{'n/a' if v['p_holm'] is None else format(v['p_holm'], '.3f')} | {v['verdict']} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True, help="JSONL from backtest_mlb_lines_props.py --dump-rows")
    ap.add_argument("--out", required=True)
    ap.add_argument("--split", choices=("none", "line", "side"), default="none")
    ap.add_argument("--min-n", type=int, default=200)
    ap.add_argument("--draws", type=int, default=1000)
    ap.add_argument("--alpha", type=float, default=0.05)
    args = ap.parse_args(argv)
    rows = [json.loads(x) for x in Path(args.rows).read_text(encoding="utf-8").splitlines() if x.strip()]
    rep = score(rows, args.split, args.min_n, args.draws, args.alpha)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "scorecard.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = render_md(rep)
    (out / "scorecard.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
