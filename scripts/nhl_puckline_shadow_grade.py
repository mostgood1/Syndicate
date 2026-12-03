"""Shadow-grade the NHL live puck-line number: what WOULD it have bet, and how did those bets do.

READ-ONLY. Places nothing, writes nothing on the fleet, changes no switch. Betting change: no.

WHY A SHADOW AND NOT A SWITCH. The NHL live re-sim's margin histogram already reaches every live puck-line
row as a DISPLAY-ONLY P(home covers) (`#773`; `nhl/live_resim.py`, "THE MARGIN HISTOGRAM RIDES AS
displayMarginDist"). The join refuses to price it (`live_margin_published_for_display_only`) until it is
graded. The ledger (`live_gameline_ledger.py`, `_display_fields`) already stores, on every such row, the
displayed number (`display_prob`), the market's de-vigged P(home covers) (`market_fair_prob_over`), the sim
count and the quote age. So the would-be bets can be reconstructed exactly from what production already
writes; a live logger in the join would record the same numbers a second time. This script is that shadow.

THE BAR IS THE PRICER'S OWN. `live_gameline_join.price_distribution_market` releases an edge only at
`|edge| >= max(PRICEABLE_SIGMA * se * 100, min_edge_pp())`, `se = prob_std_err(p, sims)`. Both are imported,
never copied, so a change to the bar changes this grade too. `display_prob` is already Agresti-Coull smoothed
and prob-scaled the way the priced path is (`live_display_block`).

THE UNIT. A would-be bet is the FIRST row on which a (game, line, side) clears the bar with a quote no older
than `--max-quote-age` (as `scripts/live_edge_accuracy.py` counts flags). A game can carry several lines and
both sides, so the headline is also given per game (its first would-be bet), and every CI is a game bootstrap.
The ledger line is the home-cover threshold (home - away > line), the same frame as `live_edge_accuracy.outcome`.

    py -3 scripts/nhl_puckline_shadow_grade.py --ledger-root C:\\tmp\\nhl_edge_1203\\ledgers \\
        --start 2026-11-17 --end 2026-12-02 --cache-dir C:\\tmp\\nhl_edge_1203\\espn_cache --json-out out.json

`--ledger-root` holds `nhl/live_gameline_ledger_<date>.jsonl` or is the fleet data root itself.
First run and its reading: `.syndicate/findings_2026-12-03_nhl_live_edge_first_grade.md`.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from syndicate.features.shared.live_gameline_join import PRICEABLE_SIGMA, min_edge_pp, prob_std_err  # noqa: E402

SPORT = "nhl"
MARKETS = ("spreads",)


def _f(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def _ts(text: str) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return float("-inf")


def shadow_bet(row: Mapping[str, Any], *, max_quote_age: float, sigma: float = PRICEABLE_SIGMA,
               floor_pp: float | None = None) -> tuple[dict[str, Any] | None, str | None]:
    """The would-be bet on one ledger row, or (None, why not)."""
    if str(row.get("market") or "") not in MARKETS or str(row.get("segment") or "full") not in ("full", "full_game"):
        return None, "not_a_full_game_puck_line"
    if row.get("game_state") != "live":
        return None, "not_live"
    p, q, line = _f(row.get("display_prob")), _f(row.get("market_fair_prob_over")), _f(row.get("line"))
    if p is None:
        return None, "no_display_prob"
    if q is None or not 0.0 < q < 1.0:
        return None, "no_market_fair"
    if line is None:
        return None, "no_line"
    age = _f(row.get("quote_age_seconds"))
    if age is None or age > max_quote_age:
        return None, "quote_older_than_max"
    se = prob_std_err(p, row.get("sims_run"))
    if se is None:
        return None, "no_std_err"
    bar = max(float(sigma) * se * 100.0, float(min_edge_pp() if floor_pp is None else floor_pp))
    edge = (p - q) * 100.0
    if abs(edge) < bar:
        return None, "under_bar"
    side = "home" if edge > 0 else "away"
    return {
        "sport": SPORT, "date": row.get("date"), "event_id": row.get("event_id"), "game_pk": row.get("game_pk"),
        "home_team": row.get("home_team"), "away_team": row.get("away_team"), "segment": "full",
        "family": "spread", "market": "spreads", "line": line, "side": side,
        "p_model_side": p if side == "home" else 1.0 - p, "p_fair_side": q if side == "home" else 1.0 - q,
        "edge_pp": round(abs(edge), 3), "bar_pp": round(bar, 3), "sims_run": row.get("sims_run"),
        "quote_age_seconds": age, "recorded_at": row.get("recorded_at"),
        "state_period": row.get("state_period"), "state_home_score": row.get("state_home_score"),
        "state_away_score": row.get("state_away_score"),
    }, None


def _state_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    return (row.get("date"), row.get("event_id"), row.get("state_period"),
            row.get("state_home_score"), row.get("state_away_score"))


def first_bets(rows: Iterable[Mapping[str, Any]], *, max_quote_age: float,
               refusals: dict[str, int] | None = None, quote_after_state: bool = True) -> list[dict[str, Any]]:
    """First would-be bet per (game, line, side), rows in ledger (time) order.

    `quote_after_state` (default on): a row counts only if its market quote was updated AT OR AFTER the moment
    the ledger first saw the current game state (period and score). Measured 2026-12-03: right after a goal the
    model has the new score and the quote often does not (a <= 120 s quote can predate the goal), and the
    all-rows puck-line Brier "advantage" halved and lost significance once the first sighting of each state was
    dropped. A bet against a quote that has not seen the goal is the market's lag, not the model's skill.
    """
    seen: set[tuple[Any, ...]] = set()
    state_first: dict[tuple[Any, ...], str] = {}
    out = []
    for row in rows:
        sk = _state_key(row)
        at = str(row.get("recorded_at") or "")
        if at and (sk not in state_first or at < state_first[sk]):
            state_first[sk] = at
        bet, why = shadow_bet(row, max_quote_age=max_quote_age)
        if bet is not None and quote_after_state:
            q_at = str(row.get("quote_updated_at") or "")
            first = state_first.get(sk, "")
            # Compare as instants: ledger stamps mix "+00:00" and "Z".
            if not q_at or _ts(q_at) < _ts(first):
                bet, why = None, "quote_predates_state"
        if bet is None:
            if refusals is not None:
                refusals[why or "unknown"] = refusals.get(why or "unknown", 0) + 1
            continue
        key = (bet["date"], bet["event_id"], bet["line"], bet["side"])
        if key in seen:
            continue
        seen.add(key)
        out.append(bet)
    return out


def grade(bets: list[dict[str, Any]], finals: Any, refusals: dict[str, int]) -> list[dict[str, Any]]:
    from live_edge_accuracy import outcome

    graded = []
    for bet in bets:
        pair, why = finals.score(bet)
        if pair is None:
            refusals[f"ungraded:{why}"] = refusals.get(f"ungraded:{why}", 0) + 1
            continue
        hit = outcome(bet, pair[0], pair[1])
        if hit is None:
            refusals["push"] = refusals.get("push", 0) + 1
            continue
        graded.append({**bet, "final_home": pair[0], "final_away": pair[1], "hit": bool(hit)})
    return graded


def summarise(graded: list[Mapping[str, Any]], *, boot: int = 2000, seed: int = 7) -> dict[str, Any]:
    """hit - fair and hit - model with a game-bootstrap 95% CI, plus a flat-stake ROI at the fair price."""
    if not graded:
        return {"bets": 0, "games": 0}
    by_game: dict[tuple[Any, Any], list[Mapping[str, Any]]] = defaultdict(list)
    for g in graded:
        by_game[(g["date"], g["event_id"])].append(g)

    def stats(rs: list[Mapping[str, Any]]) -> tuple[float, float]:
        n = len(rs)
        hit = sum(1.0 for r in rs if r["hit"]) / n
        return hit - sum(r["p_fair_side"] for r in rs) / n, hit - sum(r["p_model_side"] for r in rs) / n

    rng = random.Random(seed)
    keys = list(by_game)
    fair_d, model_d = [], []
    for _ in range(boot):
        sample = [r for k in rng.choices(keys, k=len(keys)) for r in by_game[k]]
        a, b = stats(sample)
        fair_d.append(a)
        model_d.append(b)
    fair_d.sort()
    model_d.sort()
    lo, hi = int(0.025 * boot), int(0.975 * boot) - 1
    hf, hm = stats(list(graded))
    n = len(graded)
    roi = sum((1.0 / r["p_fair_side"] - 1.0) if r["hit"] else -1.0 for r in graded) / n
    return {
        "bets": n, "games": len(keys),
        "hit": round(sum(1.0 for r in graded if r["hit"]) / n, 4),
        "fair": round(sum(r["p_fair_side"] for r in graded) / n, 4),
        "model": round(sum(r["p_model_side"] for r in graded) / n, 4),
        "hit_minus_fair_pp": round(100 * hf, 2), "hit_minus_fair_ci_pp": [round(100 * fair_d[lo], 2), round(100 * fair_d[hi], 2)],
        "hit_minus_model_pp": round(100 * hm, 2), "hit_minus_model_ci_pp": [round(100 * model_d[lo], 2), round(100 * model_d[hi], 2)],
        "roi_at_fair_pct": round(100 * roi, 2),
    }


def report(graded: list[dict[str, Any]], *, boot: int, seed: int) -> dict[str, Any]:
    # THE PRE-REGISTERED UNIT (2026-12-03) is first_bet_per_line: the first would-be bet on each (game, line), on
    # whichever side, known at bet time. `all_bets` also counts the later OPPOSITE-side bet on a line, and a line
    # bet both ways scores ~0 by construction while a line that never flipped is one the game went along with, so
    # splitting by "flipped or not" is hindsight. Never read skill from all_bets or from a one-sided split.
    per_game: dict[tuple[Any, Any], dict[str, Any]] = {}
    per_line: dict[tuple[Any, Any, Any], dict[str, Any]] = {}
    for g in sorted(graded, key=lambda r: str(r.get("recorded_at") or "")):
        per_game.setdefault((g["date"], g["event_id"]), g)
        per_line.setdefault((g["date"], g["event_id"], g["line"]), g)
    cells: dict[str, Any] = {
        "first_bet_per_line": summarise(list(per_line.values()), boot=boot, seed=seed),
        "first_bet_per_game": summarise(list(per_game.values()), boot=boot, seed=seed),
        "all_bets": summarise(graded, boot=boot, seed=seed),
    }
    graded = list(per_line.values())
    for name, pred in (("lines_pm1.5", lambda r: abs(r["line"]) == 1.5),
                       ("lines_other", lambda r: abs(r["line"]) != 1.5),
                       ("side_home", lambda r: r["side"] == "home"),
                       ("side_away", lambda r: r["side"] == "away")):
        cells[name] = summarise([r for r in graded if pred(r)], boot=boot, seed=seed)
    for period in (1, 2, 3):
        cells[f"period_{period}"] = summarise([r for r in graded if r.get("state_period") == period], boot=boot, seed=seed)
    return cells


def main(argv: list[str] | None = None) -> int:
    from live_edge_accuracy import EspnFinals, ledger_files, read_jsonl

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ledger-root", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--max-quote-age", type=float, default=120.0)
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--allow-prestate-quotes", action="store_true",
                    help="count a row whose quote predates the current game state (off: see first_bets)")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--bets-out", default=None, help="one JSON line per graded would-be bet")
    args = ap.parse_args(argv)

    files = ledger_files(Path(args.ledger_root), SPORT, date.fromisoformat(args.start), date.fromisoformat(args.end))
    refusals: dict[str, int] = {}
    rows = (row for path in files for row in read_jsonl(path))
    bets = first_bets(rows, max_quote_age=args.max_quote_age, refusals=refusals,
                      quote_after_state=not args.allow_prestate_quotes)
    sides: dict[tuple[Any, ...], set[str]] = defaultdict(set)
    for b in bets:
        sides[(b["date"], b["event_id"], b["line"])].add(b["side"])
    two_sided = sum(1 for v in sides.values() if len(v) > 1)
    graded = grade(bets, EspnFinals(cache_dir=args.cache_dir), refusals)
    cells = report(graded, boot=args.boot, seed=args.seed)
    out = {"window": [args.start, args.end], "files": len(files), "sigma": PRICEABLE_SIGMA,
           "min_edge_pp": min_edge_pp(), "max_quote_age": args.max_quote_age,
           "quote_after_state": not args.allow_prestate_quotes,
           "would_be_bets": len(bets), "graded": len(graded), "lines": len(sides), "two_sided_lines": two_sided, "refusals": dict(sorted(refusals.items())), "cells": cells}
    print(f"NHL puck-line shadow {args.start}..{args.end}: files {len(files)}, would-be bets {len(bets)}, graded {len(graded)}")
    print(f"bar: max({PRICEABLE_SIGMA} x se x 100, {min_edge_pp()}) pp; quote <= {args.max_quote_age:.0f} s; "
          f"quote after the current state: {'on' if not args.allow_prestate_quotes else 'OFF'}")
    print(f"lines bet {len(sides)}, of them BOTH sides {two_sided}: their pooled hit - fair is near-certain by "
          f"construction (the two hits sum to 1), so read first_bet_per_line (pre-registered) for skill; the slices below are per line too")
    for name, c in cells.items():
        if not c.get("bets"):
            print(f"  {name:20s} none")
            continue
        verdict = ("EDGE SHOWN" if c["hit_minus_fair_ci_pp"][0] > 0 else
                   "MARKET BETTER" if c["hit_minus_fair_ci_pp"][1] < 0 else "no edge shown")
        print(f"  {name:20s} bets {c['bets']:4d} games {c['games']:3d} hit {c['hit']:.3f} fair {c['fair']:.3f} "
              f"model {c['model']:.3f} hit-fair {c['hit_minus_fair_pp']:+.1f} {c['hit_minus_fair_ci_pp']} "
              f"hit-model {c['hit_minus_model_pp']:+.1f} {c['hit_minus_model_ci_pp']} roi@fair {c['roi_at_fair_pct']:+.1f}% "
              f"{verdict}{' (thin)' if c['games'] < 20 else ''}")
    print("  not bet / not graded: " + ", ".join(f"{k} {v:,}" for k, v in sorted(refusals.items())))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(out, indent=2), encoding="utf-8")
    if args.bets_out:
        with open(args.bets_out, "w", encoding="utf-8") as fh:
            for g in graded:
                fh.write(json.dumps(g) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
