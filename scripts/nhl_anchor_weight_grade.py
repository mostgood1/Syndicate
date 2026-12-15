#!/usr/bin/env python3
"""NHL pregame moneyline: is the 0.35 market anchor too strong? Read-only grader on the pregame FREEZE.

Lane `nhl-period-lines` (NHL owner thread), accuracy program. WHY: the daily optimizer (fleet, 12-04 11:30Z) has
every NHL pregame game-line cell AHEAD of the market but under-confident (h2h w 2.20, -0.0037 Brier; spreads w 1.51;
totals w 1.38; none proven). w > 1 on an anchored number points at the anchor (`SYNDICATE_NHL_MARKET_ANCHOR_WEIGHT`,
0.35) pulling the sim too far toward the market. It cannot be tested on `predictions_<date>.csv`: that file is
rewritten after the games, and its stored odds see the result (measured 12-04: the market in those files scores
Brier 0.166 on 208 games, which no pregame NHL moneyline does). The period-line freeze
(`predictions_<date>.period_freeze.csv`, SYNDICATE_NHL_PERIOD_PMFS) keeps each game's FIRST write of the day,
every column included: the served `p_home_ml`, the unanchored `p_home_ml_raw`, `anchor_weight`, and the odds the
anchor used at that moment.

WHAT: per game, p(a) = raw + (a / a0) x (served - raw) for a in GRID. Only a=0 (raw) and a=a0 (served) are exact;
the anchor acts on the goal rates, so the other points are a linear APPROXIMATION and are labelled as such.
Market = the freeze row's own home/away moneyline, de-vigged proportionally (the same instant as the model).
Refused: no freeze row, `frozen_at` not before puck drop, not anchored, no final, a tie.
Score: Brier(p(a)) - Brier(market), game bootstrap (2000, seed 7). Held-out discipline: `--fit-end` picks a on the
dates up to it; the report scores that a on the dates after it.

Usage: py -3 scripts/nhl_anchor_weight_grade.py --data-root <READ-ONLY copy> --start D --end D [--fit-end D]
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from datetime import date as Date, timedelta
from pathlib import Path
from typing import Any, Mapping

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scripts.nhl_period_grade import _f, _implied, _norm, _read_jsonl, _ts  # noqa: E402

GRID = (0.0, 0.1, 0.2, 0.35, 0.5, 0.7)


def commence_times(quotes) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    for q in quotes:
        h, a, c = _norm(q.get("home_team")), _norm(q.get("away_team")), q.get("commence_time")
        if h and a and c:
            out.setdefault((h, a), str(c))
    return out


def load_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def pregame_rows(processed: Path, d: str, starts: Mapping[tuple[str, str], str]) -> list[dict[str, Any]]:
    """Each game's pregame row for date d. Prefers `predictions_<d>.history.csv` (SYNDICATE_NHL_PREDICTIONS_HISTORY):
    the LAST row written before that game's commence time, i.e. the anchored number the board served. Falls back to
    the period freeze (the FIRST write, which since 12-09 is made ~2 days early with no odds: anchor_state=no_market)."""
    hist = processed / f"predictions_{d}.history.csv"
    if hist.exists():
        best: dict[tuple[str, str], dict[str, Any]] = {}
        for r in load_rows(hist):
            key = (_norm(r.get("home")), _norm(r.get("away")))
            w, c = _ts(r.get("written_at")), _ts(starts.get(key))
            if w is None or c is None or w >= c:
                continue
            if key not in best or w > _ts(best[key]["frozen_at"]):
                best[key] = {**r, "frozen_at": r.get("written_at")}
        return list(best.values())
    return load_rows(processed / f"predictions_{d}.period_freeze.csv")


def observation(row: Mapping[str, Any], commence: str | None, final: tuple[float, float] | None,
                refusals: dict[str, int]) -> dict[str, Any] | None:
    def refuse(reason: str) -> None:
        refusals[reason] = refusals.get(reason, 0) + 1

    if str(row.get("anchor_state") or "") != "anchored":
        return refuse("not_anchored")
    served, raw, a0 = _f(row.get("p_home_ml")), _f(row.get("p_home_ml_raw")), _f(row.get("anchor_weight"))
    ih, ia = _implied(row.get("home_ml_odds")), _implied(row.get("away_ml_odds"))
    if None in (served, raw, a0, ih, ia) or not a0:
        return refuse("missing_field")
    frozen, start = _ts(row.get("frozen_at")), _ts(commence)
    if frozen is None or start is None or frozen >= start:
        return refuse("frozen_after_puck_drop")
    if final is None:
        return refuse("no_final")
    if final[0] == final[1]:
        return refuse("tie")
    return {"served": served, "raw": raw, "a0": a0, "market": ih / (ih + ia), "y": int(final[0] > final[1])}


def p_at(o: Mapping[str, Any], a: float) -> float:
    p = o["raw"] + (a / o["a0"]) * (o["served"] - o["raw"])
    return min(max(p, 1e-4), 1 - 1e-4)


def gap(obs: list[Mapping[str, Any]], a: float, *, boot: int = 2000, seed: int = 7) -> dict[str, Any]:
    if not obs:
        return {"games": 0}
    f = lambda s: sum((p_at(o, a) - o["y"]) ** 2 - (o["market"] - o["y"]) ** 2 for o in s) / len(s)
    rng = random.Random(seed)
    vals = sorted(f([rng.choice(obs) for _ in obs]) for _ in range(boot))
    return {"games": len(obs), "a": a, "exact": a in (0.0, obs[0]["a0"]), "model_minus_market": round(f(obs), 5),
            "ci95": [round(vals[int(0.025 * boot)], 5), round(vals[int(0.975 * boot) - 1], 5)]}


def report(obs: list[Mapping[str, Any]], fit_end: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {"all": [gap(obs, a) for a in GRID]}
    if fit_end:
        fit = [o for o in obs if o["date"] <= fit_end]
        test = [o for o in obs if o["date"] > fit_end]
        if fit and test:
            best = min(GRID, key=lambda a: gap(fit, a, boot=1)["model_minus_market"])
            out["held_out"] = {"fit_end": fit_end, "chosen_a": best, "chosen": gap(test, best),
                               "served": gap(test, test[0]["a0"])}
    return out


class EspnFullFinals:
    def __init__(self, cache_dir: str | None = None) -> None:
        from syndicate.features.shared import population_outcomes_espn as poe
        from syndicate.features.shared.population_outcomes_espn import EspnPopulationSettler

        poe._SPORT_PATHS.setdefault("nhl", "hockey/nhl")
        self._s = EspnPopulationSettler(cache_dir=cache_dir)

    def final(self, home: str, away: str, commence: str) -> tuple[float, float] | None:
        event, _why = self._s._locate("nhl", {"home_team": home, "away_team": away, "commence_time": commence})
        if not event or not event.get("completed"):
            return None
        h, a = event["home"].get("score"), event["away"].get("score")
        return (float(h), float(a)) if h is not None and a is not None else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True, help="a READ-ONLY copy of the fleet's data root")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--fit-end")
    ap.add_argument("--cache-dir")
    args = ap.parse_args(argv)
    root = Path(args.data_root)
    finals = EspnFullFinals(args.cache_dir)
    obs: list[dict[str, Any]] = []
    refusals: dict[str, int] = {}
    day, end = Date.fromisoformat(args.start), Date.fromisoformat(args.end)
    while day <= end:
        d = day.isoformat()
        starts = commence_times(_read_jsonl(root / "nhl_source" / "tracking" / "book_quotes" / f"{d}.jsonl") or [])
        for row in pregame_rows(root / "nhl_source" / "data" / "processed", d, starts):
            commence = starts.get((_norm(row.get("home")), _norm(row.get("away"))))
            final = finals.final(row.get("home"), row.get("away"), commence) if commence else None
            o = observation(row, commence, final, refusals)
            if o:
                obs.append({**o, "date": d})
        day += timedelta(days=1)
    print(json.dumps({"window": [args.start, args.end], "refusals": refusals, "report": report(obs, args.fit_end)},
                     indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
