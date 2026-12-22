#!/usr/bin/env python3
"""NHL props season blend (item Z): forward grade of the SERVED model against the market (read-only). Lane `nhl-period-lines`.

Served = what production priced with `SYNDICATE_NHL_PROP_SEASON_BLEND=1` (loaded 2026-12-08 08:41Z). Source: the
opportunity-population recorder (`reports/intelligence/opportunity_population/<date>__nhl__part*.jsonl`), the FIRST
pregame `over` row per (event, market, player, line) that carries both `mp` (model P(over)) and `fp` (market fair
P(over)). Never `predictions_<date>.csv` / `props_recommendations_<date>.csv`, which are rewritten.
Outcome: SOG / assists / points from the FINAL boxscore (> line). Unit = Brier gap, model minus market fair, per row;
negative = model better. Bootstrap clustered by game (2000, seed 7).

PRE-REGISTERED RULE (written 2026-12-22 ~10:50 AM CST, before this script was first run). Per market, with the
12-04 backtest's OFF (unblended) gap to the market as the bar: SOG +0.0087, assists +0.0057, points +0.0038.
  KEEP the blend for a market if the forward gap point estimate is below that bar (the blend still helps).
  REVERT it for a market if the forward gap is at or above the bar (no help left), or its CI lower bound is > the bar.
  Needs >= 150 rows and >= 30 games per market, else INSUFFICIENT.
The backtest blend-ON gaps were SOG +0.0038, assists +0.0030, points +0.0012 (for reference).

    nice -n 19 python scripts/nhl_prop_blend_forward_grade.py --data-root ~/syndicate-prod/data --start 2026-12-08 --end 2026-12-21
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import unicodedata
from collections import defaultdict
from pathlib import Path

BAR = {"sog": 0.0087, "assists": 0.0057, "points": 0.0038}
MIN_ROWS, MIN_GAMES = 150, 30
MARKETS = {"sog": "sog", "assists": "assists", "points": "points"}


def norm(s: str) -> str:
    t = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(t.lower().replace(".", "").replace("'", "").replace("-", " ").split())


def load_boxes(cache: Path) -> dict[tuple[str, str], dict]:
    """(date, home club full name) -> {'players': {(initial,last): stats}, ...} for FINAL regular games."""
    out = {}
    for p in glob.glob(str(cache / "boxscore_*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("gameState") not in ("OFF", "FINAL") or int(d.get("gameType") or 2) != 2:
            continue
        h = d.get("homeTeam") or {}
        home = f"{(h.get('placeName') or {}).get('default', '')} {(h.get('commonName') or {}).get('default', '')}".strip()
        players: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for side in ("homeTeam", "awayTeam"):
            grp = (d.get("playerByGameStats") or {}).get(side) or {}
            for pos in ("forwards", "defense"):
                for s in grp.get(pos) or []:
                    nm = norm((s.get("name") or {}).get("default", "")).split()
                    if len(nm) >= 2:
                        players[(nm[0][0], " ".join(nm[1:]))].append(s)
        out[(str(d.get("gameDate")), home)] = {"players": players, "id": str(d.get("id"))}
    return out


def grade(root: Path, start: str, end: str, boot: int = 2000, seed: int = 7) -> dict:
    boxes = load_boxes(root / "nhl_source" / "data" / "ingestion_cache")
    rows: dict[str, list[tuple[str, float]]] = defaultdict(list)  # market -> [(game, brier gap)]
    refused: dict[str, int] = defaultdict(int)
    first: dict[str, tuple[str, dict]] = {}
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
                if len(k) != 6 or k[1] not in MARKETS or k[3] != "full" or k[4] != "over" or r.get("gs") != "pregame":
                    continue
                if r.get("mp") is None or r.get("fp") is None:
                    continue
                key = f"{d}|{r.get('ht')}|" + "|".join(k)
                t = str(r.get("t") or "")
                if key not in first or t < first[key][0]:
                    first[key] = (t, r)
    for key, (_t, r) in first.items():
        d, home = key.split("|")[0], str(r.get("ht"))
        k = r["k"].split("|")
        box = boxes.get((d, home))
        if box is None:
            refused["no_final_boxscore"] += 1
            continue
        nm = norm(k[2]).split()
        cands = box["players"].get((nm[0][0], " ".join(nm[1:]))) if len(nm) >= 2 else None
        if not cands or len(cands) != 1:
            refused["player_not_matched_or_ambiguous"] += 1
            continue
        s = cands[0]
        stat = {"sog": s.get("sog"), "assists": s.get("assists"), "points": (s.get("goals") or 0) + (s.get("assists") or 0)}[k[1]]
        if stat is None:
            refused["no_stat"] += 1
            continue
        y = 1.0 if float(stat) > float(k[5]) else 0.0
        mp, fp = float(r["mp"]), float(r["fp"])
        rows[k[1]].append((box["id"], (mp - y) ** 2 - (fp - y) ** 2))
    rng = random.Random(seed)
    out = {"window": [start, end], "refused": dict(refused), "rule_bar_off_gap": BAR, "markets": {}}
    for m, rs in rows.items():
        by: dict[str, list[float]] = defaultdict(list)
        for g, v in rs:
            by[g].append(v)
        games = list(by.values())
        n = len(rs)
        gap = sum(v for _, v in rs) / n

        def stat_() -> float:
            pick = [rng.choice(games) for _ in games]
            return sum(sum(g) for g in pick) / sum(len(g) for g in pick)

        vals = sorted(stat_() for _ in range(boot))
        lo, hi = vals[int(0.025 * boot)], vals[int(0.975 * boot) - 1]
        if n < MIN_ROWS or len(games) < MIN_GAMES:
            verdict = "INSUFFICIENT"
        elif gap >= BAR[m] or lo > BAR[m]:
            verdict = "REVERT"
        else:
            verdict = "KEEP"
        out["markets"][m] = {"rows": n, "games": len(games), "gap_model_minus_market_brier": round(gap, 5),
                             "ci95": [round(lo, 5), round(hi, 5)], "verdict": verdict}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--start", default="2026-12-08")
    ap.add_argument("--end", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(grade(Path(os.path.expanduser(a.data_root)), a.start, a.end), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
