"""Nightly per-cell grade of the display-only UEFA projections (lane uefa-display-sims). Read-only on its inputs.

Every projected UEFA match is graded against its final score and, where the board saw the market, against the
de-vigged consensus close (the last pregame `fp` the opportunity population recorded before kickoff). Cells:

    1x2          three-way log loss and Brier, model vs close
    over_<L>     binary log loss and Brier for each total line (1.5, 2.5, 3.5), close where the board carried it
    btts_yes     both teams to score, the same way

It writes `<source-root>/uefa_model/grades/grades_<date>.json` (one file per slate date, rewritten while finals
arrive) and `grades_summary.json` (every graded match to date, per competition and cell, with a game-level paired
bootstrap CI of model minus close). Nothing prices or bets from either file.

OFF unless `SYNDICATE_SOCCER_UEFA_PROJECTIONS` is on (one line, exit 0); `--force` runs it regardless.

    python scripts/grade_uefa_projections.py [--through 2026-12-10] [--days 14] [--source-root DIR]
        [--population-root DIR] [--out-root DIR] [--force]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from syndicate.features.soccer import sources  # noqa: E402
from syndicate.features.soccer import uefa_projections as up  # noqa: E402

GRADES_DIRNAME = "grades"
TOTAL_CELLS = (1.5, 2.5, 3.5)
EPS = 1e-6


def _clip(p: float) -> float:
    return min(max(float(p), EPS), 1.0 - EPS)


def _int(v: Any) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- inputs


def finals_by_event(league: str) -> dict[str, tuple[int, int]]:
    payload = sources.schedule_payload(league, sources.default_season(league)) or {}
    out = {}
    for row in payload.get("matches") or []:
        if not isinstance(row, dict) or str(row.get("status_state") or "") != "post":
            continue
        h, a = _int(row.get("home_score")), _int(row.get("away_score"))
        if h is not None and a is not None:
            out[str(row.get("event_id") or "")] = (h, a)
    return out


def market_closes(population_root: Path, days: Iterable[str]) -> dict[tuple[str, str, str], dict[str, float]]:
    """(norm home, norm away, kickoff day) -> {"home","draw","away","over_<L>"} de-vigged consensus close.

    The close is the latest pregame row (t < ct) for each population key; the 1X2 trio is re-normalised to sum 1,
    and an over is taken with its under (fp_over / (fp_over + fp_under))."""
    latest: dict[str, dict] = {}
    for day in days:
        for path in sorted(population_root.glob(f"{day}__soccer__part*.jsonl")):
            with path.open(encoding="utf-8") as fh:
                for line in fh:
                    if '"kind":"game"' not in line or '"gs":"pregame"' not in line:
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("fp") is None or not row.get("ct") or str(row.get("t")) >= str(row.get("ct")):
                        continue
                    key = str(row.get("k") or "")
                    parts = key.split("|")
                    if len(parts) < 5 or parts[1] not in ("h2h", "totals", "btts") or parts[3] not in ("full", ""):
                        continue
                    prev = latest.get(key)
                    if prev is None or str(row["t"]) > str(prev["t"]):
                        latest[key] = row
    grouped: dict[tuple[str, str, str], dict[str, float]] = defaultdict(dict)
    for key, row in latest.items():
        parts = key.split("|")
        ident = (up.normalise_name(row.get("ht")), up.normalise_name(row.get("at")), str(row["ct"])[:10])
        # Key shape: `<event>|<market>|<player>|full|<side>|<line>` (the line is the LAST field).
        market, side = parts[1], parts[4]
        line = parts[5] if len(parts) > 5 and parts[5] else parts[2]
        if market == "h2h" and side in ("home", "draw", "away"):
            grouped[ident][side] = float(row["fp"])
        elif market == "btts" and side in ("yes", "no"):
            grouped[ident][f"btts_{side}"] = float(row["fp"])
        elif market == "totals" and side in ("over", "under") and line:
            try:
                grouped[ident][f"{side}_{float(line):g}"] = float(row["fp"])
            except ValueError:
                continue
    out: dict[tuple[str, str, str], dict[str, float]] = {}
    for ident, vals in grouped.items():
        close: dict[str, float] = {}
        trio = [vals.get(s) for s in ("home", "draw", "away")]
        if all(v is not None and v > 0 for v in trio):
            s = sum(trio)  # type: ignore[arg-type]
            close.update({k: v / s for k, v in zip(("home", "draw", "away"), trio)})  # type: ignore[operator]
        for line in TOTAL_CELLS:
            o, u = vals.get(f"over_{line:g}"), vals.get(f"under_{line:g}")
            if o is not None and u is not None and o + u > 0:
                close[f"over_{line:g}"] = o / (o + u)
        yes, no = vals.get("btts_yes"), vals.get("btts_no")
        if yes is not None and no is not None and yes + no > 0:
            close["btts_yes"] = yes / (yes + no)
        if close:
            out[ident] = close
    return out


def _close_for(closes: Mapping[tuple[str, str, str], dict], match: Mapping[str, Any]) -> dict | None:
    h, a = up.normalise_name(match.get("home_team")), up.normalise_name(match.get("away_team"))
    day = str(match.get("kickoff") or "")[:10]
    hit = closes.get((h, a, day))
    if hit is not None:
        return hit
    # Book names differ from ESPN's ("Sporting CP" vs "Sporting Lisbon"): accept a unique 5-letter-prefix join.
    cands = [v for (ch, ca, cd), v in closes.items()
             if cd == day and (ch[:5] == h[:5] or ch in h or h in ch) and (ca[:5] == a[:5] or ca in a or a in ca)]
    return cands[0] if len(cands) == 1 else None


# --------------------------------------------------------------------------- scoring


def score_match(match: Mapping[str, Any], final: tuple[int, int], close: Mapping[str, float] | None) -> list[dict]:
    h, a = final
    outcome = "home" if h > a else ("draw" if h == a else "away")
    wp = match.get("win_probability") or {}
    rows = []
    model = {k: _clip(wp.get(k, 0.0)) for k in ("home", "draw", "away")}
    rec = {"cell": "1x2", "y": outcome,
           "model_log_loss": -math.log(model[outcome]),
           "model_brier": sum((model[k] - (1.0 if k == outcome else 0.0)) ** 2 for k in model)}
    if close and all(k in close for k in ("home", "draw", "away")):
        c = {k: _clip(close[k]) for k in ("home", "draw", "away")}
        rec.update({"close_log_loss": -math.log(c[outcome]),
                    "close_brier": sum((c[k] - (1.0 if k == outcome else 0.0)) ** 2 for k in c),
                    "close": {k: round(v, 4) for k, v in c.items()}})
    rows.append(rec)
    totals = match.get("totals") or {}
    for line in TOTAL_CELLS:
        key = f"over_{line:g}"
        if key not in totals:
            continue
        y = 1.0 if h + a > line else 0.0
        p = _clip(totals[key])
        rec = {"cell": key, "y": y, "model_log_loss": -(y * math.log(p) + (1 - y) * math.log(1 - p)),
               "model_brier": (p - y) ** 2}
        if close and key in close:
            c = _clip(close[key])
            rec.update({"close_log_loss": -(y * math.log(c) + (1 - y) * math.log(1 - c)), "close_brier": (c - y) ** 2,
                        "close": round(c, 4)})
        rows.append(rec)
    if match.get("btts_yes") is not None:
        y = 1.0 if h > 0 and a > 0 else 0.0
        p = _clip(match["btts_yes"])
        rec = {"cell": "btts_yes", "y": y, "model_log_loss": -(y * math.log(p) + (1 - y) * math.log(1 - p)),
               "model_brier": (p - y) ** 2}
        if close and "btts_yes" in close:
            c = _clip(close["btts_yes"])
            rec.update({"close_log_loss": -(y * math.log(c) + (1 - y) * math.log(1 - c)), "close_brier": (c - y) ** 2,
                        "close": round(c, 4)})
        rows.append(rec)
    return rows


def paired_ci(diffs: list[float], *, n_boot: int = 2000, seed: int = 7) -> list[float] | None:
    if len(diffs) < 2:
        return None
    rnd = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(diffs[rnd.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return [round(means[int(0.025 * n_boot)], 5), round(means[int(0.975 * n_boot) - 1], 5)]


def summarise(graded: Iterable[Mapping[str, Any]]) -> dict:
    cells: dict[tuple[str, str], list[Mapping]] = defaultdict(list)
    for match in graded:
        for row in match.get("cells") or []:
            for comp in (match["league"], "all"):
                cells[(comp, row["cell"])].append(row)
    out: dict[str, dict] = defaultdict(dict)
    for (comp, cell), rows in sorted(cells.items()):
        both = [r for r in rows if "close_log_loss" in r]
        entry = {"n": len(rows), "model_log_loss": round(sum(r["model_log_loss"] for r in rows) / len(rows), 5),
                 "model_brier": round(sum(r["model_brier"] for r in rows) / len(rows), 5), "n_with_close": len(both)}
        if both:
            d_ll = [r["model_log_loss"] - r["close_log_loss"] for r in both]
            d_b = [r["model_brier"] - r["close_brier"] for r in both]
            entry.update({"close_log_loss": round(sum(r["close_log_loss"] for r in both) / len(both), 5),
                          "model_minus_close_log_loss": round(sum(d_ll) / len(d_ll), 5),
                          "model_minus_close_log_loss_ci95": paired_ci(d_ll),
                          "model_minus_close_brier": round(sum(d_b) / len(d_b), 5),
                          "model_minus_close_brier_ci95": paired_ci(d_b)})
        out[comp][cell] = entry
    return dict(out)


# --------------------------------------------------------------------------- run


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def run(through: str, *, days: int, source_root: Path, population_root: Path, out_root: Path) -> dict:
    end = date.fromisoformat(through)
    slate_days = [(end - timedelta(days=i)).isoformat() for i in range(days)][::-1]
    pop_days = sorted({(date.fromisoformat(d) + timedelta(days=k)).isoformat() for d in slate_days for k in (-2, -1, 0, 1)})
    closes = market_closes(population_root, pop_days)
    grades_dir = up.model_dir(out_root) / GRADES_DIRNAME
    stamp = datetime.now(timezone.utc).isoformat()
    n_written = 0
    for league in sources.UEFA_COMPETITIONS:
        finals = finals_by_event(league)
        for day in slate_days:
            payload = up.read_projection(source_root, league, day)
            if not payload:
                continue
            graded, pending = [], 0
            for match in payload.get("matches") or []:
                final = finals.get(str(match.get("event_id") or ""))
                if final is None:
                    pending += 1
                    continue
                close = _close_for(closes, match)
                graded.append({"league": league, "event_id": match.get("event_id"), "kickoff": match.get("kickoff"),
                               "home_team": match.get("home_team"), "away_team": match.get("away_team"),
                               "final": f"{final[0]}-{final[1]}", "has_close": close is not None,
                               "cells": score_match(match, final, close)})
            if not graded:
                continue
            _write_json(grades_dir / f"grades_{league}_{day}.json",
                        {"league": league, "date": day, "generated_at": stamp, "display_only": True,
                         "ratings_as_of": payload.get("ratings_as_of"), "pending": pending, "matches": graded})
            n_written += 1
            print(f"[uefa_grades] UEFA_GRADED league={league} date={day} graded={len(graded)} pending={pending} "
                  f"with_close={sum(1 for g in graded if g['has_close'])}", flush=True)
    every = []
    for path in sorted(grades_dir.glob("grades_*_*.json")):
        try:
            every.extend(json.loads(path.read_text(encoding="utf-8")).get("matches") or [])
        except (OSError, ValueError):
            continue
    summary = {"generated_at": stamp, "display_only": True, "n_matches": len(every), "cells": summarise(every)}
    _write_json(grades_dir / "grades_summary.json", summary)
    allx = summary["cells"].get("all", {}).get("1x2", {})
    print(f"[uefa_grades] UEFA_GRADES_SUMMARY matches={len(every)} files_written={n_written} "
          f"1x2_model_ll={allx.get('model_log_loss')} close_ll={allx.get('close_log_loss')} "
          f"d={allx.get('model_minus_close_log_loss')} ci={allx.get('model_minus_close_log_loss_ci95')}", flush=True)
    return summary


def _default_population_root() -> Path:
    data_root = os.environ.get("SYNDICATE_DATA_ROOT") or str(ROOT / "data")
    return Path(data_root) / "reports" / "intelligence" / "opportunity_population"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--through", default=(date.today() - timedelta(days=1)).isoformat())
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--source-root", default=None)
    ap.add_argument("--population-root", default=None)
    ap.add_argument("--out-root", default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    if not (up.uefa_projections_enabled() or args.force):
        print(f"[uefa_grades] UEFA_GRADES_OFF ({up.UEFA_PROJECTIONS_ENV} not on); nothing written", flush=True)
        return 0
    source_root = Path(args.source_root).expanduser() if args.source_root else sources._source_roots()[0]
    out_root = Path(args.out_root).expanduser() if args.out_root else source_root
    pop = Path(args.population_root).expanduser() if args.population_root else _default_population_root()
    run(args.through, days=args.days, source_root=source_root, population_root=pop, out_root=out_root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
