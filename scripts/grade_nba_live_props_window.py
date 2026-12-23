"""NBA live prop re-sim vs the books' de-vigged live price, by market, quote age and clock, FIRST SIGHTING only. Read-only.

Lane nba-props. A fresh window over the registered grader's machinery (`scripts/nba_live_prop_grade.py`, lane
nba-live-prop-grade, whose own pre-registered run on 11-11..11-16 found the engine worse than fresh books in all twelve
cells, findings_2026-11-14_nba_live_prop_grade.md). This script changes only WHAT IS COUNTED:

  * `--first-sighting`: one row per (game, market, player, line), the earliest tick the re-sim published it. Every later
    tick re-prices the same unsettled question with the same outcome, so the all-ticks mean weights a line by how long it
    stayed on the board; the first sighting is the question as it was first asked.
  * cells by market group x quote age (<=30 s, 30-120 s, 120-900 s) and by group x clock bucket (<=120 s quotes), each
    d = Brier(re-sim) - Brier(books' de-vigged median), 95% bootstrap CI CLUSTERED BY GAME. Positive = re-sim worse.
  * rows where re-sim and books differ by >= 5 pp: the edge the re-sim claimed against the one realised, betting the
    re-sim's side at the books' fair price.

Usage (Windows python; data root may be a \\\\wsl$ path):
  py -3 scripts/grade_nba_live_props_window.py --data-root <root> --from 2026-11-18 --to 2026-12-20 --json out.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import nba_live_prop_grade as g  # noqa: E402

AGE_CELLS = (("<=30s", 0.0, 30.0), ("30-120s", 30.0, 120.0), ("120-900s", 120.0, 900.0))


def dates_between(a: str, b: str) -> list[str]:
    d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
    return [(d0 + timedelta(days=k)).isoformat() for k in range((d1 - d0).days + 1)]


def first_sightings(rows: list[Any]) -> list[Any]:
    first: dict[tuple, Any] = {}
    for r in rows:
        key = (r.event_id, r.market, r.player, r.line)
        if key not in first or r.t < first[key].t:
            first[key] = r
    return list(first.values())


def cell(rows: list[Any], seed: tuple, draws: int) -> dict[str, Any]:
    res = g.cluster_bootstrap(rows, lambda r: r.d, levels=(0.95,), draws=draws, seed=seed)
    ci = res["ci"].get("0.95000")
    out = {"games": res["games"], "rows": res["rows"],
           "d": None if res["mean"] is None else round(res["mean"], 5),
           "ci95": None if ci is None else [round(ci[0], 5), round(ci[1], 5)]}
    if rows:
        out["brier_model"] = round(sum((r.p_model - r.y) ** 2 for r in rows) / len(rows), 5)
        out["brier_books"] = round(sum((r.p_books - r.y) ** 2 for r in rows) / len(rows), 5)
    out["verdict"] = ("TOO_FEW_GAMES" if res["games"] < 20 else "LOSES" if ci and ci[0] > 0
                      else "BEATS" if ci and ci[1] < 0 else "TIES")
    return out


def grade_window(rows: list[Any], draws: int = 5000, seed: int = 1223) -> dict[str, Any]:
    groups = [name for name, _m in g.PREREG["groups"]]
    out: dict[str, Any] = {"by_age": [], "by_clock": [], "edges": []}
    for gi, grp in enumerate(["all"] + groups):
        sub = rows if grp == "all" else [r for r in rows if r.group == grp]
        for ai, (label, lo, hi) in enumerate(AGE_CELLS):
            cl = [r for r in sub if (lo <= r.age_s <= hi if lo == 0 else lo < r.age_s <= hi)]
            out["by_age"].append({"group": grp, "age": label, **cell(cl, (seed, gi, ai), draws)})
        fresh = [r for r in sub if r.age_s <= 120.0]
        for ki, bucket in enumerate(sorted({str(r.clock_bucket) for r in fresh})):
            cl = [r for r in fresh if str(r.clock_bucket) == bucket]
            out["by_clock"].append({"group": grp, "clock": bucket, "age": "<=120s", **cell(cl, (seed, gi, 50 + ki), draws)})
        for wi, (label, ceiling) in enumerate((("<=120s", 120.0), ("<=900s", 900.0))):
            cl = [r for r in sub if r.age_s <= ceiling and abs(r.p_model - r.p_books) >= 0.05]
            claimed = g.cluster_bootstrap(cl, g._claimed, levels=(0.95,), draws=draws, seed=(seed, gi, 200 + wi))
            real = g.cluster_bootstrap(cl, g._realised, levels=(0.95,), draws=draws, seed=(seed, gi, 300 + wi))
            ci = real["ci"].get("0.95000")
            out["edges"].append({"group": grp, "ages": label, "games": real["games"], "rows": real["rows"],
                                 "claimed_pp": g._pp(claimed["mean"]), "realised_pp": g._pp(real["mean"]),
                                 "realised_ci95_pp": [g._pp(x) for x in ci] if ci else None})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--from", dest="d0", required=True)
    ap.add_argument("--to", dest="d1", required=True)
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--draws", type=int, default=5000)
    ap.add_argument("--dump-rows", type=Path, default=None, help="CSV of every first-sighting row graded")
    args = ap.parse_args()
    root = Path(args.data_root)
    dates = dates_between(args.d0, args.d1)
    opinions, games, stats = g.collect(dates, root=root)
    box = g.load_box(g.read_box_file(root / g.PREREG["outcome_file"]), dates)
    rows, counts = g.build_rows(opinions, games, box, read_scores=True)
    first = first_sightings(rows)
    if args.dump_rows:
        import csv
        with args.dump_rows.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["event_id", "group", "market", "player", "line", "t", "p_model", "p_books", "age_s", "clock", "y"])
            for r in first:
                w.writerow([r.event_id, r.group, r.market, r.player, r.line, r.t, r.p_model, r.p_books, r.age_s,
                            r.clock_bucket, r.y])
    report = {"dates": [args.d0, args.d1], "row_counts": counts, "games": len({r.event_id for r in rows}),
              "rows_all_ticks": len(rows), "rows_first_sighting": len(first), "expert_stats": stats,
              "first_sighting": grade_window(first, args.draws), "all_ticks": grade_window(rows, args.draws)}
    print(json.dumps({k: report[k] for k in ("dates", "row_counts", "games", "rows_all_ticks", "rows_first_sighting")}))
    for basis in ("first_sighting", "all_ticks"):
        for sec in ("by_age", "by_clock", "edges"):
            for item in report[basis][sec]:
                print(basis.upper(), sec.upper(), json.dumps(item, sort_keys=True))
    if args.json:
        args.json.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
