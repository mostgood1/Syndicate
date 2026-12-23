"""Grade NBA prop picks against the books' de-vigged price, per market and side. Read-only.

Lane nba-props. Reads the fleet's own files under `~/syndicate-prod/data`:

  * `cheatsheets/nba/<D>.json`                      the sheet's rows: `check.p_model`, `check.p_market` (the books'
                                                    consensus, de-vigged two-way, for the row's own side), market, side, line
  * `nba_source/data/processed/recon_props_<D>.csv` box-score actuals (pts reb ast threes stl blk pra pr pa ra min)

WHY THE SHEET AND NOT `props_edges`. `props_edges_<D>.csv` is mostly in-play snapshots (6,702 of 10,389 rows, measured
2026-12-23), and `oddsapi_player_props_<D>.csv` keeps only the late (post-tip) snapshots, so the pregame two-sided pair
for an edge row is not recoverable. The sheet carries the de-vigged consensus the page showed at build time.

WHAT IS SCORED. A sheet row whose file `generated_at` is strictly before its `commence_time` (pregame), with a model
number and a market number. One row per (player, market, side, line, game): the latest pregame sheet. Settled against the
box score by (kickoff date in US Central, player name); DNP rows (0 min) and pushes are dropped.

THE RULE (same as NHL / NFL / NCAAF labels): d = Brier(model) - Brier(de-vigged book) per row, so a POSITIVE mean is the
model WORSE. 95% bootstrap CI clustered by game date. Verdict: `NOT_A_BET` where the CI lower bound is > 0, `BETTER`
where the upper bound is < 0, else `NOT_PROVEN`; fewer than `--min-n` rows is `TOO_FEW`.

Selection caveat: sheet rows are the pool the sheet ranks (<= 150 a day), not every priced line.

Usage:
  py -3 scripts/grade_nba_props_vs_market.py --data-root ~/syndicate-prod/data [--since 2026-10-20] [--json out.json]
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import random
import re
import unicodedata
from collections import defaultdict
from typing import Any

MARKET_OF = {
    "pts": "player_points", "reb": "player_rebounds", "ast": "player_assists", "threes": "player_threes",
    "pra": "player_points_rebounds_assists", "pr": "player_points_rebounds", "pa": "player_points_assists",
    "ra": "player_rebounds_assists", "stl": "player_steals", "blk": "player_blocks",
    "dd": "player_double_double", "td": "player_triple_double",
}
POSITIVE = {"OVER", "YES"}


def name_key(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower().replace(".", "")
    s = re.sub(r"[^a-z ]", "", s)
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", s).strip()


def profit_per_unit(price: float) -> float:
    return price / 100.0 if price > 0 else 100.0 / -price


def load_actuals(pdir: str) -> dict[tuple[str, str], dict[str, float]]:
    out: dict[tuple[str, str], dict[str, float]] = {}
    for f in glob.glob(os.path.join(pdir, "recon_props_*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            try:
                out[(r["date"], name_key(r["player_name"]))] = {
                    k: float(r[k] or 0) for k in ("pts", "reb", "ast", "threes", "stl", "blk", "pra", "pr", "pa", "ra", "min")}
            except (KeyError, ValueError):
                continue
    return out


def stat_value(a: dict[str, float], stat: str) -> float | None:
    if stat in a:
        return a[stat]
    n10 = sum(a[k] >= 10 for k in ("pts", "reb", "ast", "stl", "blk"))
    return {"dd": float(n10 >= 2), "td": float(n10 >= 3)}.get(stat)


def settle(a: dict[str, float], stat: str, side: str, line: float) -> float | None:
    x = stat_value(a, stat)
    if x is None:
        return None
    if stat in ("dd", "td"):
        return 1.0 if (x == 1.0) == (side == "YES") else 0.0
    if x == line:
        return None
    return 1.0 if ((x > line) == (side == "OVER")) else 0.0


def boot_ci(by_cluster: dict[str, list[float]], draws: int = 4000, seed: int = 7) -> tuple[float, float]:
    keys = list(by_cluster)
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        s = n = 0
        for k in rng.choices(keys, k=len(keys)):
            s += sum(by_cluster[k])
            n += len(by_cluster[k])
        means.append(s / n)
    means.sort()
    return means[int(0.025 * draws)], means[min(draws - 1, int(0.975 * draws))]


SHEET_MARKET_STAT = {v: k for k, v in MARKET_OF.items()}


def collect(data_root: str, since: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    from datetime import datetime, timedelta, timezone
    actuals = load_actuals(os.path.join(data_root, "nba_source", "data", "processed"))
    kept: dict[tuple, dict] = {}
    counts: dict[str, int] = defaultdict(int)
    for f in sorted(glob.glob(os.path.join(data_root, "cheatsheets", "nba", "20??-??-??.json"))):
        if os.path.basename(f)[:10] < since or os.path.getsize(f) == 0:
            continue
        doc = json.load(open(f, encoding="utf-8"))
        gen = str(doc.get("generated_at") or "")
        for r in doc.get("rows") or []:
            counts["sheet_rows"] += 1
            commence = str(r.get("commence_time") or "")
            if not gen or not commence or gen >= commence:
                counts["not_pregame_dropped"] += 1
                continue
            chk = r.get("check") or {}
            stat = SHEET_MARKET_STAT.get(r.get("market"))
            side = str(r.get("side") or "").upper()
            p_model, p_mkt = chk.get("p_model"), chk.get("p_market")
            if not stat or p_model is None or p_mkt is None or side not in ("OVER", "UNDER", "YES", "NO"):
                counts["no_model_or_market_number"] += 1
                continue
            ct = datetime.fromisoformat(commence.replace("Z", "+00:00")).astimezone(timezone.utc) - timedelta(hours=6)
            date = ct.strftime("%Y-%m-%d")
            a = actuals.get((date, name_key(r.get("player") or "")))
            if not a or a["min"] <= 0:
                counts["no_actual_or_dnp"] += 1
                continue
            line = float(r.get("line") or 0.0)
            y = settle(a, stat, side, line)
            if y is None:
                counts["push_or_unsettled"] += 1
                continue
            price = chk.get("price")
            row = {"date": date, "stat": stat, "side": side, "y": y, "model_p": float(p_model), "fair": float(p_mkt),
                   "roi": (y * profit_per_unit(float(price)) - (1.0 - y)) if price is not None else 0.0, "gen": gen}
            k2 = (r.get("event_id"), name_key(r.get("player") or ""), stat, side, line)
            if k2 not in kept or gen > kept[k2]["gen"]:
                kept[k2] = row
    counts["graded_unique"] = len(kept)
    return list(kept.values()), dict(counts)


def summarise(rows: list[dict[str, Any]], min_n: int) -> dict[str, Any]:
    n = len(rows)
    scored = [r for r in rows if r["fair"] is not None]
    out: dict[str, Any] = {"n": n, "n_scored": len(scored),
                           "hit": round(sum(r["y"] for r in rows) / n, 4) if n else None,
                           "roi": round(sum(r["roi"] for r in rows) / n, 4) if n else None}
    if len(scored) < min_n:
        out["verdict"] = "TOO_FEW"
        return out
    by: dict[str, list[float]] = defaultdict(list)
    for r in scored:
        by[r["date"]].append((r["model_p"] - r["y"]) ** 2 - (r["fair"] - r["y"]) ** 2)
    d = sum(sum(v) for v in by.values()) / len(scored)
    lo, hi = boot_ci(by)
    out.update({"mean_model_p": round(sum(r["model_p"] for r in scored) / len(scored), 4),
                "mean_fair": round(sum(r["fair"] for r in scored) / len(scored), 4),
                "hit_scored": round(sum(r["y"] for r in scored) / len(scored), 4),
                "brier_model_minus_book": round(d, 5), "ci95": [round(lo, 5), round(hi, 5)],
                "verdict": "NOT_A_BET" if lo > 0 else "BETTER" if hi < 0 else "NOT_PROVEN"})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", default=os.path.expanduser("~/syndicate-prod/data"))
    ap.add_argument("--since", default="2026-10-20")
    ap.add_argument("--min-n", type=int, default=100)
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    rows, counts = collect(args.data_root, args.since)
    result: dict[str, Any] = {"counts": counts, "since": args.since, "markets": {}, "market_side": {}}
    for stat in sorted({r["stat"] for r in rows}):
        sub = [r for r in rows if r["stat"] == stat]
        result["markets"][stat] = summarise(sub, args.min_n)
        for pos in (True, False):
            s2 = [r for r in sub if (r["side"] in POSITIVE) == pos]
            if s2:
                result["market_side"][f"{stat}/{'over_yes' if pos else 'under_no'}"] = summarise(s2, args.min_n)
    print(json.dumps(result, indent=1))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1)


if __name__ == "__main__":
    main()
