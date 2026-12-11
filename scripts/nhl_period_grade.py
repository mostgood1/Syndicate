#!/usr/bin/env python3
"""Forward grade of hockeysim's NHL PERIOD lines (P1-P3) against the de-vigged book (lane `nhl-period-lines`).

Read-only. Places nothing. Betting change: no.

WHAT IS GRADED. For every game, period (p1-p3) and market (h2h 2-way, spreads, totals): the MAIN line (the line
the most books quoted in their last pregame quote; ties -> the line whose fair is nearest 0.5). One observation
per (game, period, market). Pushes and 3-way prices are excluded.

  model   hockeysim's period distribution from `predictions_<date>.period_freeze.csv` (the FIRST write of the
          day for that game, `artifacts.freeze_period_predictions`), refused when `frozen_at` is not before
          puck drop. NEVER `predictions_<date>.csv`: it is rewritten after the games.
  market  each book's LAST quote captured before puck drop (`<sport>_source/tracking/book_quotes/<date>.jsonl`),
          de-vigged per book over its two sides, then the median across books. First side: home / over.
  actual  that period's goals from ESPN linescores (OT is not a period: a period market settles on its own
          20 minutes). A 2-way period moneyline refunds a tied period, so a tie is a push.

THE SCORE. Brier(model) - Brier(market) per observation; game-clustered bootstrap (2000 draws, seed 7). Also
w* (calibration slope of the model vs market log-odds, same as the optimizer's shrink: w* = 1 model as served,
< 1 over-confident) per market.

Usage (fleet copy, read-only):
  py -3 scripts/nhl_period_grade.py --data-root <copy of ~/syndicate-prod/data> --start D --end D \\
      --cache-dir C:\\tmp\\nhl_period_grade\\espn_cache --json-out out.json
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import sys
from collections import defaultdict
from datetime import date as Date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PERIODS = ("p1", "p2", "p3")
MARKETS = ("h2h", "spreads", "totals")
FIRST_SIDE = {"h2h": "home", "spreads": "home", "totals": "over"}
SECOND_SIDE = {"h2h": "away", "spreads": "away", "totals": "under"}


def _ts(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _f(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(out) or math.isinf(out) else out


def _implied(price: Any) -> float | None:
    p = _f(price)
    if p is None or p == 0 or -100 < p < 100:
        return None
    return 100.0 / (p + 100.0) if p > 0 else -p / (-p + 100.0)


def _norm(name: Any) -> str:
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


# ---------------------------------------------------------------------------------------------- market side

def market_lines(quotes: Iterable[Mapping[str, Any]]) -> dict[tuple, dict[str, Any]]:
    """{(event_id, period, market): {"threshold", "fair", "books", "home_team", "away_team", "commence_time"}}.

    `threshold` is in the model's frame: totals -> P(total > t); spreads -> P(home margin > t), t = -home point.
    """
    last: dict[tuple, dict[str, Any]] = {}
    meta: dict[str, dict[str, Any]] = {}
    for q in quotes:
        if q.get("kind") != "game" or q.get("segment") not in PERIODS or q.get("market") not in MARKETS:
            continue
        commence, captured = _ts(q.get("commence_time")), _ts(q.get("captured_at"))
        if commence is None or captured is None or captured >= commence:
            continue
        sel = str(q.get("selection") or "").lower()
        if sel not in (FIRST_SIDE[q["market"]], SECOND_SIDE[q["market"]]):
            continue
        line = _f(q.get("line"))
        if q["market"] == "h2h":
            key_line = None
        elif line is None:
            continue
        elif q["market"] == "spreads":
            key_line = -line if sel == "home" else line  # home margin threshold, from either side's point
        else:
            key_line = line
        key = (q["event_id"], q["segment"], q["market"], q.get("bookmaker"), key_line, sel)
        prev = last.get(key)
        if prev is None or captured >= prev["captured"]:
            last[key] = {"captured": captured, "price": q.get("price")}
        meta[q["event_id"]] = {"home_team": q.get("home_team"), "away_team": q.get("away_team"),
                               "commence_time": q.get("commence_time")}
    # The book's LAST capture per (event, period, market): its lines at that capture only.
    latest_capture: dict[tuple, datetime] = {}
    for (ev, seg, mkt, book, _line, _sel), v in last.items():
        k = (ev, seg, mkt, book)
        if k not in latest_capture or v["captured"] > latest_capture[k]:
            latest_capture[k] = v["captured"]
    fairs: dict[tuple, dict[Any, list[float]]] = defaultdict(lambda: defaultdict(list))
    for (ev, seg, mkt, book, line, sel), v in last.items():
        if sel != FIRST_SIDE[mkt] or v["captured"] != latest_capture[(ev, seg, mkt, book)]:
            continue
        other = last.get((ev, seg, mkt, book, line, SECOND_SIDE[mkt]))
        if other is None or other["captured"] != v["captured"]:
            continue
        a, b = _implied(v["price"]), _implied(other["price"])
        if a is None or b is None or a + b <= 0:
            continue
        fairs[(ev, seg, mkt)][line].append(a / (a + b))
    out: dict[tuple, dict[str, Any]] = {}
    for key, by_line in fairs.items():
        line, books = max(by_line.items(), key=lambda kv: (len(kv[1]), -abs(statistics.median(kv[1]) - 0.5)))
        out[key] = {"threshold": line, "fair": statistics.median(books), "books": len(books), **meta[key[0]]}
    return out


# ----------------------------------------------------------------------------------------------- model side

def load_freeze(path: Path, period_scale: tuple[float, float, float] | None = None
                ) -> dict[tuple[str, str], dict[str, Any]]:
    """{(home_norm, away_norm): {"frozen_at": dt, "period_pmfs": parsed}} from a freeze file."""
    from syndicate.features.nhl.game_projections import _parse_period_pmfs

    out: dict[tuple[str, str], dict[str, Any]] = {}
    if not path.exists():
        return out
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            pmfs = _parse_period_pmfs(row.get("period_pmfs"))
            if pmfs is None:
                continue
            entry = {"frozen_at": _ts(row.get("frozen_at")), "period_pmfs": pmfs}
            if period_scale is not None:
                arm = resim_period_pmfs(row, period_scale)
                if arm is None:
                    continue
                entry["period_pmfs"] = arm
            out[(_norm(row.get("home")), _norm(row.get("away")))] = entry
    return out


def resim_period_pmfs(row: Mapping[str, Any], scale: tuple[float, float, float],
                      *, n_sims: int = 20000) -> dict[str, Any] | None:
    """SHADOW ARM (2026-12-11, pre-registered in findings_2026-12-04_nhl_period_lines.md): re-run the production
    period sim from the frozen row's own period lambdas, each period multiplied by `scale`. The row's lambdas are
    already post `regulation_scale`, so the re-run uses regulation_scale 1.0 and the production tie weight / empty-net
    / settlement. The seed is fixed per (date, home, away), so scale (1, 1, 1) is the paired baseline: the
    difference between two runs is the scale, not Monte Carlo noise. Read-only; the served file is untouched."""
    import zlib

    from syndicate.features.nhl.game_projections import _parse_period_pmfs
    from syndicate.features.nhl.sim_engine.hockeysim.adapters import game_market_calibration
    from syndicate.features.nhl.sim_engine.hockeysim.game_market_sim import (
        SimConfig as GameMarketSimConfig, simulate_from_period_lambdas)

    try:
        hp = [float(row[f"period{i}_home_proj"]) * scale[i - 1] for i in (1, 2, 3)]
        ap = [float(row[f"period{i}_away_proj"]) * scale[i - 1] for i in (1, 2, 3)]
    except (KeyError, TypeError, ValueError):
        return None
    cal = game_market_calibration()
    seed = zlib.crc32(f"{row.get('date')}|{_norm(row.get('home'))}|{_norm(row.get('away'))}".encode()) & 0x7FFFFFFF
    cfg = GameMarketSimConfig(
        n_sims=n_sims, random_state=seed, empty_net_p=cal.get("empty_net_p"),
        tie_weight=float(cal.get("tie_weight") or 0.0), full_game_settlement=bool(cal.get("full_game_settlement")),
        ot_home_win_prob=float(cal.get("ot_home_win_prob") or 0.5), emit_pmfs=True, emit_period_pmfs=True)
    out = simulate_from_period_lambdas(home_periods=hp, away_periods=ap, total_line=None, cfg=cfg)
    return _parse_period_pmfs(json.dumps(out.get("period_pmfs") or {}))


def model_prob(pmfs: Mapping[str, Any], period: str, market: str, threshold: float | None,
               *, flipped: bool) -> float | None:
    parts = pmfs.get(period)
    if not parts:
        return None
    margin = {(-k if flipped else k): p for k, p in parts["margin"].items()}
    if market == "h2h":
        win = sum(p for k, p in margin.items() if k > 0)
        lose = sum(p for k, p in margin.items() if k < 0)
        return win / (win + lose) if win + lose > 0 else None
    if threshold is None:
        return None
    pmf = parts["total"] if market == "totals" else margin
    return sum(p for k, p in pmf.items() if k > threshold)


def outcome(market: str, threshold: float | None, home: float, away: float) -> int | None:
    """1 if the first side (home / over) won, 0 if lost, None on a push (incl. a tied period on the 2-way ML)."""
    if market == "h2h":
        return None if home == away else int(home > away)
    value = (home + away) if market == "totals" else (home - away)
    return None if value == threshold else int(value > threshold)


# --------------------------------------------------------------------------------------------------- finals

class EspnPeriodFinals:
    """(home, away) goals in one period from ESPN linescores, or (None, reason)."""

    def __init__(self, *, cache_dir: str | None = None, fetch_json: Callable[[str], Any] | None = None) -> None:
        from syndicate.features.shared import population_outcomes_espn as poe
        from syndicate.features.shared.population_outcomes_espn import EspnPopulationSettler

        poe._SPORT_PATHS.setdefault("nhl", "hockey/nhl")  # this process only, as live_edge_accuracy does
        self._settler = EspnPopulationSettler(cache_dir=cache_dir, fetch_json=fetch_json)

    def period(self, home_team: str, away_team: str, commence_time: str, period: str):
        event, why = self._settler._locate("nhl", {"home_team": home_team, "away_team": away_team,
                                                   "commence_time": commence_time})
        if event is None:
            return None, why or "game_not_found"
        if not event.get("completed"):
            return None, "game_not_final"
        idx = PERIODS.index(period)
        home, away = event["home"].get("linescores") or [], event["away"].get("linescores") or []
        if len(home) <= idx or len(away) <= idx or home[idx] is None or away[idx] is None:
            return None, "linescore_missing"
        return (float(home[idx]), float(away[idx])), None


# ---------------------------------------------------------------------------------------------------- grade

def grade_date(quotes: Iterable[Mapping[str, Any]], freeze: Mapping[tuple[str, str], Mapping[str, Any]],
               finals: Any, refusals: dict[str, int]) -> list[dict[str, Any]]:
    def refuse(reason: str) -> None:
        refusals[reason] = refusals.get(reason, 0) + 1

    rows = []
    for (event_id, period, market), m in sorted(market_lines(quotes).items()):
        h, a = _norm(m["home_team"]), _norm(m["away_team"])
        entry, flipped = freeze.get((h, a)), False
        if entry is None and (a, h) in freeze:
            entry, flipped = freeze[(a, h)], True
        if entry is None:
            refuse("no_frozen_model")
            continue
        commence = _ts(m["commence_time"])
        if entry["frozen_at"] is None or commence is None or entry["frozen_at"] >= commence:
            refuse("frozen_after_puck_drop")
            continue
        p = model_prob(entry["period_pmfs"], period, market, m["threshold"], flipped=flipped)
        if p is None:
            refuse("no_model_prob")
            continue
        pair, why = finals.period(m["home_team"], m["away_team"], m["commence_time"], period)
        if pair is None:
            refuse(f"ungraded:{why}")
            continue
        y = outcome(market, m["threshold"], *pair)
        if y is None:
            refuse("push")
            continue
        rows.append({"event_id": event_id, "period": period, "market": market, "threshold": m["threshold"],
                     "books": m["books"], "p_model": p, "p_fair": m["fair"], "y": y})
    return rows


def _clip(p: float) -> float:
    return min(max(p, 1e-4), 1 - 1e-4)


def w_star(rows: list[Mapping[str, Any]]) -> float | None:
    """Least-squares slope of (y - fair) on (logit model - logit fair) scaled to probability: the optimizer's
    shrink in its simplest form. 1 = served as is; < 1 = over-confident."""
    num = den = 0.0
    for r in rows:
        q = _clip(r["p_fair"])
        d = math.log(_clip(r["p_model"]) / (1 - _clip(r["p_model"]))) - math.log(q / (1 - q))
        x = d * q * (1 - q)
        num += x * (r["y"] - q)
        den += x * x
    return num / den if den > 0 else None


def summarise(rows: list[Mapping[str, Any]], *, boot: int = 2000, seed: int = 7) -> dict[str, Any]:
    if not rows:
        return {"n": 0, "games": 0}
    by_game: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in rows:
        by_game[r["event_id"]].append(r)

    def diff(sample: list[Mapping[str, Any]]) -> float:
        return sum((r["p_model"] - r["y"]) ** 2 - (r["p_fair"] - r["y"]) ** 2 for r in sample) / len(sample)

    games = list(by_game)
    rng = random.Random(seed)
    draws = sorted(diff([r for g in rng.choices(games, k=len(games)) for r in by_game[g]]) for _ in range(boot))
    lo, hi = draws[int(0.025 * boot)], draws[int(0.975 * boot) - 1]
    point = diff(list(rows))
    return {
        "n": len(rows), "games": len(games),
        "brier_model": round(sum((r["p_model"] - r["y"]) ** 2 for r in rows) / len(rows), 5),
        "brier_market": round(sum((r["p_fair"] - r["y"]) ** 2 for r in rows) / len(rows), 5),
        "brier_diff": round(point, 5), "brier_diff_ci": [round(lo, 5), round(hi, 5)],
        "w_star": None if w_star(rows) is None else round(w_star(rows), 3),
        "verdict": prereg_verdict(point, lo, hi, len(games)),
    }


def prereg_verdict(point: float, lo: float, hi: float, games: int) -> str:
    """PRE-REGISTERED 2026-12-04 (findings_2026-12-04_nhl_period_lines.md). See that file before changing."""
    if games < 80:
        return "INSUFFICIENT"
    if lo > 0:
        return "LOSES_TO_MARKET"
    if point <= 0 and hi < 0.005:
        return "NOT_LOSING"
    return "NOT_PROVEN"


def report(rows: list[Mapping[str, Any]], **kw) -> dict[str, Any]:
    out = {"all": summarise(rows, **kw)}
    for market in MARKETS:
        out[market] = summarise([r for r in rows if r["market"] == market], **kw)
    for period in PERIODS:
        out[period] = summarise([r for r in rows if r["period"] == period], **kw)
    return out


def _read_jsonl(path: Path) -> list[dict[str, Any]] | None:
    """Rows of `<date>.jsonl`, or of `<date>.jsonl.gz` (the fleet gzips past days); None when neither exists.

    Before 2026-12-11 this read only the plain file, so every gzipped (older) day was silently empty.
    """
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
    gz = path.with_name(path.name + ".gz")
    if gz.exists():
        import gzip

        with gzip.open(gz, "rt", encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True, help="a READ-ONLY copy of the fleet's data root")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--cache-dir")
    ap.add_argument("--json-out")
    ap.add_argument("--period-scale", help="SHADOW ARM: 'p1,p2,p3' multipliers; re-simulates each frozen game "
                    "(1,1,1 = the paired re-sim baseline). Absent = grade the frozen served pmfs (the pre-registered read).")
    args = ap.parse_args(argv)
    scale = tuple(float(x) for x in args.period_scale.split(",")) if args.period_scale else None
    if scale is not None and len(scale) != 3:
        ap.error("--period-scale needs three numbers")
    root = Path(args.data_root)
    finals = EspnPeriodFinals(cache_dir=args.cache_dir)
    rows: list[dict[str, Any]] = []
    refusals: dict[str, int] = {}
    day, end = Date.fromisoformat(args.start), Date.fromisoformat(args.end)
    while day <= end:
        d = day.isoformat()
        quotes = _read_jsonl(root / "nhl_source" / "tracking" / "book_quotes" / f"{d}.jsonl")
        if quotes is None:
            refusals["no_book_quotes_file"] = refusals.get("no_book_quotes_file", 0) + 1
            quotes = []
        freeze = load_freeze(root / "nhl_source" / "data" / "processed" / f"predictions_{d}.period_freeze.csv",
                             period_scale=scale)
        rows.extend({**r, "date": d} for r in grade_date(quotes, freeze, finals, refusals))
        day += timedelta(days=1)
    result = {"window": [args.start, args.end], "period_scale": scale, "refusals": refusals, "report": report(rows)}
    print(json.dumps(result, indent=2))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps({**result, "rows": rows}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
