#!/usr/bin/env python3
"""NHL club saves: grade the relief-goalie term OFF vs ON on outcomes (read-only). Lane `nhl-period-lines`.

The rule (findings_2026-12-06_nhl_venue_coverage.md, 12-06 ~23:20Z): grade `SYNDICATE_NHL_CLUB_SAVES_RELIEF` off
(NB mean = starter mean, k = SAVES_NB_K 16.367) against on (mean + 0.57, k = 23.6) by LOG LOSS of the club's
realised saves over the club-games from 2026-12-07, read once there are >= 150 club-games.

Inputs (a data root, e.g. ~/syndicate-prod/data):
  starter mean   the population recorder's FIRST pregame `over` full-game saves row per goalie
                 (`reports/intelligence/opportunity_population/<date>__nhl__part*.jsonl`): its `mp` is the model's P(over)
                 at the line, inverted through production's NB(k=16.367) to the sim mean. The club is the confirmed
                 starter's team (`starting_goalies_<date>.csv`). The mean is the SIM mean, not the book-anchored one.
  club saves     `nhl_source/data/ingestion_cache/boxscore_<id>.json` (regular season, FINAL): the sum over the club's
                 goalies of the saves in `saveShotsAgainst` ("saves/shots").
Per club-game d = logloss(off) - logloss(on); positive = relief ON is better. Game-clustered bootstrap (2000, seed 7).

    nice -n 19 python scripts/nhl_club_saves_relief_grade.py --data-root R --start 2026-12-07 --end 2026-12-21
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import math
import os
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

K_OFF, K_ON, RELIEF = 16.367, 23.6, 0.57
MIN_CLUB_GAMES = 150


def nb_logpmf(x: int, mean: float, k: float) -> float:
    mu = max(1e-9, float(mean))
    return (math.lgamma(x + k) - math.lgamma(k) - math.lgamma(x + 1)
            + k * math.log(k / (k + mu)) + x * math.log(mu / (k + mu)))


def club_saves(box: dict[str, Any], side: str) -> int | None:
    goalies = (((box.get("playerByGameStats") or {}).get(side) or {}).get("goalies")) or []
    total = 0
    seen = False
    for g in goalies:
        raw = str(g.get("saveShotsAgainst") or "")
        if "/" not in raw:
            continue
        try:
            total += int(raw.split("/")[0])
            seen = True
        except ValueError:
            continue
    return total if seen else None


def finals(cache: Path) -> dict[tuple[str, str], tuple[int, str]]:
    """(date, club abbrev) -> (saves, game id) for FINAL regular-season games."""
    out: dict[tuple[str, str], tuple[int, str]] = {}
    for p in glob.glob(str(cache / "boxscore_*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("gameState") not in ("OFF", "FINAL") or int(d.get("gameType") or 2) != 2:
            continue
        for side, team in (("homeTeam", d.get("homeTeam") or {}), ("awayTeam", d.get("awayTeam") or {})):
            saves = club_saves(d, side)
            if saves is not None and team.get("abbrev"):
                out[(str(d.get("gameDate")), str(team["abbrev"]))] = (saves, str(d.get("id")))
    return out


def team_names(cache: Path) -> dict[str, str]:
    """full club name ('Seattle Kraken') -> abbrev, from the same boxscores."""
    names: dict[str, str] = {}
    for p in glob.glob(str(cache / "boxscore_*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for t in (d.get("homeTeam") or {}, d.get("awayTeam") or {}):
            place, common = (t.get("placeName") or {}).get("default", ""), (t.get("commonName") or {}).get("default", "")
            if t.get("abbrev") and common:
                names[f"{place} {common}".strip()] = str(t["abbrev"])
    return names


def _norm_name(value: str) -> str:
    import unicodedata

    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(text.lower().replace(".", "").replace("'", "").replace("-", " ").split())


def solve_nb_mean_from_p_over(line: float, p_over: float, k: float = K_OFF) -> float | None:
    """The NB(mean, k) mean whose P(X > line) is p_over (monotone in the mean: bisection)."""
    def p(mu: float) -> float:
        cdf, term = 0.0, math.exp(k * math.log(k / (k + mu)))
        ratio = mu / (k + mu)
        for i in range(int(math.floor(line)) + 1):
            if i:
                term *= (i - 1 + k) / i * ratio
            cdf += term
        return 1.0 - cdf

    if not (0.0 < p_over < 1.0):
        return None
    lo, hi = 1.0, 60.0
    if not (p(lo) <= p_over <= p(hi)):
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if p(mid) < p_over else (lo, mid)
    return (lo + hi) / 2


def starter_means(root: Path, d: str) -> dict[str, float]:
    """club name -> the sim starter's mean, from the population recorder's FIRST pregame `over` saves row per goalie.
    The recorder's `mp` is the model's P(over) at the line; the mean is recovered by inverting production's NB(k=16.367).
    The goalie's club comes from `starting_goalies_<date>.csv` (confirmed starters)."""
    goalie_club: dict[str, str] = {}
    sg = root / "nhl_source" / "data" / "processed" / f"starting_goalies_{d}.csv"
    if sg.exists():
        with sg.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                goalie_club[_norm_name(r.get("goalie", ""))] = r.get("team", "")
    first: dict[tuple[str, str], tuple[str, float, float]] = {}
    for path in sorted(glob.glob(str(root / "reports" / "intelligence" / "opportunity_population" / f"{d}__nhl__part*.jsonl"))):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if "|saves|" not in line or "|over|" not in line:
                    continue
                r = json.loads(line)
                k = str(r.get("k", "")).split("|")
                if len(k) != 6 or k[1] != "saves" or k[3] != "full" or k[4] != "over" or r.get("gs") != "pregame":
                    continue
                key = (k[0], k[2])
                if r.get("mp") is None:
                    continue
                t = str(r.get("t") or "")
                if key not in first or t < first[key][0]:
                    first[key] = (t, float(k[5]), float(r["mp"]))
    out: dict[str, float] = {}
    for (_event, goalie), (_t, ln, mp) in first.items():
        club = goalie_club.get(_norm_name(goalie))
        mean = solve_nb_mean_from_p_over(ln, mp)
        if club and mean:
            out.setdefault(club, mean)
    return out


def grade(root: Path, start: str, end: str, boot: int = 2000, seed: int = 7) -> dict[str, Any]:
    nhl = root / "nhl_source" / "data"
    cache = nhl / "ingestion_cache"
    fin, names = finals(cache), team_names(cache)
    rows: list[dict[str, Any]] = []
    refused: dict[str, int] = defaultdict(int)
    days = sorted({os.path.basename(p).split("__")[0] for p in glob.glob(str(root / "reports" / "intelligence" / "opportunity_population" / "*__nhl__part*.jsonl"))})
    for d in days:
        if not (start <= d <= end):
            continue
        for club, lam in starter_means(root, d).items():
            abbr = names.get(club)
            hit = fin.get((d, abbr)) if abbr else None
            if hit is None:
                refused["no_final_boxscore"] += 1
                continue
            x, gid = hit
            off = nb_logpmf(x, lam, K_OFF)
            on = nb_logpmf(x, lam + RELIEF, K_ON)
            rows.append({"date": d, "game": gid, "club": abbr, "lam": lam, "x": x, "d": on - off,
                         "shift_only": nb_logpmf(x, lam + RELIEF, K_OFF) - off,
                         "spread_only": nb_logpmf(x, lam, K_ON) - off})
    n = len(rows)
    out: dict[str, Any] = {"window": [start, end], "club_games": n, "refused": dict(refused), "min_required": MIN_CLUB_GAMES}
    if not n:
        return out
    by_game: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        by_game[r["game"]].append(r["d"])
    games = list(by_game.values())
    rng = random.Random(seed)
    mean_d = sum(r["d"] for r in rows) / n
    def stat() -> float:
        pick = [rng.choice(games) for _ in games]
        return sum(sum(g) for g in pick) / sum(len(g) for g in pick)

    vals = sorted(stat() for _ in range(boot))
    # Decomposition: the +0.57 mean shift alone, the k 23.6 spread alone, and a mean-bias-corrected arm (shift by the
    # window's own mean residual x - lam, in-sample, an upper bound on what fixing the mean could give).
    bias = sum(r["x"] - r["lam"] for r in rows) / n
    out["decomposition_per_club_game"] = {
        "both": round(mean_d, 5),
        "shift_only_(+0.57, k 16.367)": round(sum(r["shift_only"] for r in rows) / n, 5),
        "spread_only_(k 23.6, no shift)": round(sum(r["spread_only"] for r in rows) / n, 5),
        "mean_residual_x_minus_lam": round(bias, 3),
        "bias_corrected_mean_in_sample_(k 16.367)": round(sum(nb_logpmf(r["x"], r["lam"] + bias, K_OFF) - nb_logpmf(r["x"], r["lam"], K_OFF) for r in rows) / n, 5),
        "bias_corrected_mean_and_k_23.6_in_sample": round(sum(nb_logpmf(r["x"], r["lam"] + bias, K_ON) - nb_logpmf(r["x"], r["lam"], K_OFF) for r in rows) / n, 5),
    }
    out.update({
        "games": len(games),
        "mean_x": round(sum(r["x"] for r in rows) / n, 3),
        "mean_starter_lam": round(sum(r["lam"] for r in rows) / n, 3),
        "on_minus_off_logpmf_per_club_game": round(mean_d, 5),
        "ci95": [round(vals[int(0.025 * boot)], 5), round(vals[int(0.975 * boot) - 1], 5)],
        "verdict": ("INSUFFICIENT (< %d club-games)" % MIN_CLUB_GAMES) if n < MIN_CLUB_GAMES else
                   ("ON better" if vals[int(0.025 * boot)] > 0 else "OFF better" if vals[int(0.975 * boot) - 1] < 0 else "NO DIFFERENCE"),
    })
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--start", default="2026-12-07")
    ap.add_argument("--end", required=True)
    args = ap.parse_args(argv)
    print(json.dumps(grade(Path(os.path.expanduser(args.data_root)), args.start, args.end), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
