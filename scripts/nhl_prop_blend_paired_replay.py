"""NHL props season blend (item Z): PAIRED off/on replay on the served slates (read-only). Lane `nhl-period-lines`.

Blend ON is what was served from 2026-12-08 08:41Z. The OFF arm is reconstructed exactly, with no re-sim:
  served_lam = (1 - w) * sim_lam + w * season_avg   (prop_season_blend.blend_lambda, w per market, >= 5 games)
  => sim_lam = (served_lam - w * season_avg) / (1 - w), season_avg as of the date from the boxscore cache
(`prop_season_blend.season_averages(cache, date)`, strictly before the date). Both arms are priced Poisson(lam, line),
as production prices non-saves props (`prop_projections.price_p_over`). The served lam is `proj_lambda` in
`props_recommendations_<date>.csv`; a CONSISTENCY CHECK compares Poisson(served lam) with the recorder's served model
P(over) `mp` on the same rows and is printed (a large gap means the csv lam is not what was served: do not trust the pairing).
Lines, market fair P(over) `fp`, outcomes: as in nhl_prop_blend_forward_grade.py (recorder first pregame over-row; FINAL boxscore).
Unit: d = Brier(on) - Brier(off) per row; negative = blend ON better. Game-clustered bootstrap (2000, seed 7).

PRE-REGISTERED RULE (written 2026-12-22 ~11:20 AM CST, before the first run; coordinator: "if blend-on isn't better than
off, SOG and points go to Amyn as a revert for 01-05, and assists stay"):
  per market, ON is BETTER than OFF only if the CI95 upper bound of mean d is < 0. Otherwise (point estimate >= 0 or the CI
  includes 0) ON is NOT better, and SOG / points are proposed as a revert. Assists stay either way.
  Needs >= 150 rows and >= 30 games per market, else INSUFFICIENT.

    nice -n 19 python scripts/nhl_prop_blend_paired_replay.py --data-root ~/syndicate-prod/data --start 2026-12-08 --end 2026-12-21
"""
from __future__ import annotations

import argparse
import glob
import csv
import json
import os
import random
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.nhl import prop_season_blend as PB  # noqa: E402
from syndicate.features.nhl.prop_projections import poisson_p_over  # noqa: E402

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


def box_ids(cache: Path) -> dict[tuple[str, str], set[int]]:
    ids: dict[tuple[str, str], set[int]] = defaultdict(set)
    for p in glob.glob(str(cache / "boxscore_*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for side in ("homeTeam", "awayTeam"):
            grp = (d.get("playerByGameStats") or {}).get(side) or {}
            for pos in ("forwards", "defense"):
                for s in grp.get(pos) or []:
                    nm = norm((s.get("name") or {}).get("default", "")).split()
                    if len(nm) >= 2 and s.get("playerId"):
                        ids[(nm[0][0], " ".join(nm[1:]))].add(int(s["playerId"]))
    return ids


def poisson_mean_for(line: float, p_over: float) -> float | None:
    """The Poisson mean whose P(X > line) is `p_over` (monotone in the mean, bisection)."""
    if not (0.0 < p_over < 1.0):
        return None
    lo, hi = 1e-4, 30.0
    if not (poisson_p_over(line, lo) <= p_over <= poisson_p_over(line, hi)):
        return None
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if poisson_p_over(line, mid) < p_over else (lo, mid)
    return (lo + hi) / 2


def served_lams(processed: Path, d: str) -> dict[tuple[str, str], float]:
    out: dict[tuple[str, str], float] = {}
    for name in (f"props_recommendations_all_markets_{d}.csv", f"props_recommendations_{d}.csv"):
        path = processed / name
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                m = str(r.get("market", "")).lower()
                if m in MARKETS:
                    try:
                        out.setdefault((norm(r["player"]), m), float(r["proj_lambda"]))
                    except (KeyError, ValueError):
                        pass
    return out


def grade(root: Path, start: str, end: str, boot: int = 2000, seed: int = 7) -> dict:
    nhl = root / "nhl_source" / "data"
    cache = nhl / "ingestion_cache"
    boxes = load_boxes(cache)
    pids = box_ids(cache)
    rng = random.Random(seed)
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
    counts: dict[str, int] = defaultdict(int)
    lam_cache: dict[str, dict] = {}
    avg_cache: dict[str, dict] = {}
    rows: dict[str, list[tuple[str, float, float, bool]]] = defaultdict(list)  # market -> (game, d, off-minus-market, blended)
    consist: list[float] = []
    for key, (_t, r) in first.items():
        d, home = key.split("|")[0], str(r.get("ht"))
        k = r["k"].split("|")
        mk = k[1]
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
        stat = {"sog": s.get("sog"), "assists": s.get("assists"), "points": (s.get("goals") or 0) + (s.get("assists") or 0)}[mk]
        if stat is None:
            refused["no_stat"] += 1
            continue
        # Served lambda: the csv `proj_lambda` where the day's csv carries the player (only ~35 players a day do); else the
        # lambda whose Poisson P(over) at the line equals the recorder's served `mp` (inverted; `inverted_rows` counts them).
        lam_cache.setdefault(d, served_lams(nhl / "processed", d))
        served = lam_cache[d].get((norm(k[2]), mk))
        if served is None:
            served = poisson_mean_for(float(k[5]), float(r["mp"]))
            if served is None:
                refused["mp_not_invertible"] += 1
                continue
            counts["inverted_rows"] += 1
        else:
            counts["csv_rows"] += 1
        avg_cache.setdefault(d, PB.season_averages(cache, d))
        hist = avg_cache[d].get(int(s["playerId"]))
        w = PB.BLEND_W.get(mk.upper())
        blended = bool(w and hist is not None and hist[0] >= PB.MIN_GAMES and hist[1].get(mk.upper()) is not None)
        sim = (served - w * hist[1][mk.upper()]) / (1.0 - w) if blended else served
        line = float(k[5])
        y = 1.0 if float(stat) > line else 0.0
        p_on, p_off = poisson_p_over(line, served), poisson_p_over(line, sim)
        consist.append(abs(p_on - float(r["mp"])))
        rows[mk].append((box["id"], (p_on - y) ** 2 - (p_off - y) ** 2, (p_off - y) ** 2 - (float(r["fp"]) - y) ** 2, blended))
    consist.sort()
    out = {"window": [start, end], "refused": dict(refused), "lambda_source": dict(counts),
           "consistency_abs_poisson_served_lam_vs_mp": {"n": len(consist), "median": round(consist[len(consist) // 2], 4) if consist else None,
                                                         "p90": round(consist[int(0.9 * len(consist))], 4) if consist else None},
           "markets": {}}
    for m, rs in rows.items():
        def summarize(sub):
            by: dict[str, list[float]] = defaultdict(list)
            for g, dv, _o, _b in sub:
                by[g].append(dv)
            games = list(by.values())
            n = len(sub)
            mean = sum(x[1] for x in sub) / n

            def one() -> float:
                pick = [rng.choice(games) for _ in games]
                return sum(sum(g) for g in pick) / sum(len(g) for g in pick)

            vals = sorted(one() for _ in range(boot))
            return n, len(games), mean, vals[int(0.025 * boot)], vals[int(0.975 * boot) - 1]

        n, g, mean, lo, hi = summarize(rs)
        nb, gb, meanb, lob, hib = summarize([x for x in rs if x[3]]) if any(x[3] for x in rs) else (0, 0, 0.0, 0.0, 0.0)
        if n < MIN_ROWS or g < MIN_GAMES:
            verdict = "INSUFFICIENT"
        else:
            verdict = "ON_BETTER" if hi < 0 else "ON_NOT_BETTER"
        out["markets"][m] = {
            "rows": n, "games": g, "on_minus_off_brier": round(mean, 5), "ci95": [round(lo, 5), round(hi, 5)], "verdict": verdict,
            "blended_rows_only": {"rows": nb, "games": gb, "on_minus_off_brier": round(meanb, 5), "ci95": [round(lob, 5), round(hib, 5)]},
            "off_minus_market_brier": round(sum(x[2] for x in rs) / n, 5),
        }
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
