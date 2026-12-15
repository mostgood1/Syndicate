#!/usr/bin/env python3
"""NCAAF rows for the self-tune loop: the pregame close anchors (tunables/football.json).

Tunables (both read per game by syndicate/features/ncaaf/total_anchor.py, refresh-worker, default 0 = off):
  football.ncaaf_total_close_anchor   SYNDICATE_NCAAF_TOTAL_CLOSE_ANCHOR   rows ncaaf_total_anchor.jsonl
  football.ncaaf_margin_close_anchor  SYNDICATE_NCAAF_MARGIN_CLOSE_ANCHOR  rows ncaaf_margin_anchor.jsonl

EXPORT (read-only on the data root, writes under it only when --out is not given):
    py -3 scripts/self_tune/ncaaf_rows.py export --root R --start 2026-08-29 --end 2026-12-13 [--out DIR]
  One row per graded game with a pregame close: {game, date, y, <mean>, <stdev>, <close>}.
  * sim      the last write STRICTLY BEFORE kickoff, over data/sim_history/ncaaf/smartsim2_projections_*.csv.gz and
             ncaaf_source/data/smartsim2_projections_2026_wk*.csv (by generated_at); none before kickoff -> refused.
  * final    ncaaf_source/historical_truth/games_2026{,_postseason}.json.gz (CFBD ids join the sim's game_id).
  * close    consensus line over the books' LATEST pre-kickoff quote (scripts.backtest_ncaaf_lines_props
             load_quotes / oddsapi_game_books) from ncaaf_source/tracking/book_quotes/<date>.jsonl[.gz].
  Pushes (final == close) are dropped. Refusals are counted by reason, never silently skipped.
  y: total  1 if final total > close total.   margin  1 if home covers, i.e. final margin > market margin (= -home line).

PREDICT HOOKS (an APPROXIMATION, not a re-sim: the engine solves a rating shift whose effect on the mean is
non-linear, and the real anchor leaves the stdev alone only roughly): anchored mean m_a = (1-a)*mean + a*close and
P(y=1) = 1 - Phi((close - m_a)/stdev). Exact at a = 0 (the served, un-anchored sim) and at a = 1 (p = 0.5). A
promotion is a betting kit line (Amyn's LOAD YES in a window), never applied by the loop. Betting change: no.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

TOTAL_ROWS_REL = Path("reports/self_tune/rows/ncaaf_total_anchor.jsonl")
MARGIN_ROWS_REL = Path("reports/self_tune/rows/ncaaf_margin_anchor.jsonl")


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _anchored_over(mean: float, stdev: float, close: float, a: float) -> float:
    m_a = (1.0 - a) * mean + a * close
    sd = max(float(stdev), 1e-6)
    return 1.0 - _phi((close - m_a) / sd)


def predict_anchor(rows: Sequence[Mapping[str, Any]], value: float) -> list[float]:
    """Total: P(final total > close) at anchor alpha = value."""
    return [_anchored_over(float(r["total_mean"]), float(r["total_stdev"]), float(r["close_total"]), float(value))
            for r in rows]


def predict_margin_anchor(rows: Sequence[Mapping[str, Any]], value: float) -> list[float]:
    """Margin: P(home covers) = P(final margin > close margin) at anchor alpha = value."""
    return [_anchored_over(float(r["margin_mean"]), float(r["margin_stdev"]), float(r["close_margin"]), float(value))
            for r in rows]


# -- readers --------------------------------------------------------------------------------------------------------
def _open_text(path: Path) -> io.TextIOBase:
    if path.name.endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, encoding="utf-8", newline="")


def _ts(value: Any) -> datetime | None:
    from scripts.backtest_ncaaf_lines_props import _ts as ts
    return ts(value)


def _f(value: Any) -> float | None:
    try:
        out = float(str(value).strip())
        return out if out == out else None
    except (TypeError, ValueError):
        return None


def _norm(name: Any) -> str:
    import re
    text = str(name or "").strip().lower().replace("state", "st").replace("&", "and")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", text)).strip()


def load_finals(root: Path) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    base = root / "ncaaf_source" / "historical_truth"
    for name in ("games_2026.json.gz", "games_2026_postseason.json.gz"):
        path = base / name
        if not path.exists():
            continue
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for g in json.load(fh):
                if g.get("homePoints") is not None and g.get("awayPoints") is not None and g.get("completed", True):
                    out[int(g["id"])] = g
    return out


def load_sims(root: Path) -> dict[int, list[dict[str, Any]]]:
    """game_id -> every sim write (sorted by generated_at), weekly csvs and the per-write archive."""
    paths = sorted((root / "ncaaf_source" / "data").glob("smartsim2_projections_2026_wk*.csv"))
    paths += sorted((root / "data" / "sim_history" / "ncaaf").glob("smartsim2_projections_2026_wk*.csv.gz"))
    paths += sorted((root / "sim_history" / "ncaaf").glob("smartsim2_projections_2026_wk*.csv.gz"))
    out: dict[int, list[dict[str, Any]]] = {}
    for path in paths:
        with _open_text(path) as fh:
            for r in csv.DictReader(fh):
                gen = _ts(r.get("generated_at"))
                try:
                    gid = int(r["game_id"])
                except (KeyError, TypeError, ValueError):
                    continue
                if gen is None:
                    continue
                out.setdefault(gid, []).append({"gen": gen, "row": r})
    for rows in out.values():
        rows.sort(key=lambda x: x["gen"])
    return out


def sim_before(sims: Mapping[int, list[dict[str, Any]]], gid: int, kickoff: datetime) -> dict[str, Any] | None:
    best = None
    for item in sims.get(gid, []):
        if item["gen"] < kickoff:
            best = item["row"]
    return best


def day_closes(root: Path, d: str, games_by_names: Mapping[tuple[str, str], list[dict[str, Any]]]) -> dict[int, dict[str, Any]]:
    """{game_id: {"total": line|None, "home_line": h|None, "kickoff": dt}} from one day's book quotes."""
    from scripts import backtest_ncaaf_lines_props as bt
    from syndicate.features.ncaaf.oddsapi_lines import resolve_team

    qdir = root / "ncaaf_source" / "tracking" / "book_quotes"
    paths = [p for p in (qdir / f"{d}.jsonl", qdir / f"{d}.jsonl.gz") if p.exists()]
    quotes: list[dict[str, Any]] = []
    for p in paths:
        if p.name.endswith(".gz"):
            tmp = []
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                for line in fh:
                    try:
                        tmp.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
            quotes += [r for r in tmp if r.get("kind") == "game" and (cap := bt._ts(r.get("captured_at")))
                       and (ko := bt._ts(r.get("commence_time"))) and cap < ko]
        else:
            quotes += bt.load_quotes([p], ("game",))
    books = bt.oddsapi_game_books(quotes)
    out: dict[int, dict[str, Any]] = {}
    for (event, market, segment), res in books.items():
        if segment != "full" or market not in ("totals", "spreads"):
            continue
        h, a = resolve_team(res.get("home_team")), resolve_team(res.get("away_team"))
        if not h or not a:
            continue
        ko = bt._ts(res.get("commence_time"))
        for g in games_by_names.get((_norm(h), _norm(a)), []):
            start = bt._ts(g.get("startDate"))
            if ko and start and abs((start - ko).total_seconds()) > 36 * 3600:
                continue
            slot = out.setdefault(int(g["id"]), {"total": None, "home_line": None, "kickoff": ko})
            if market == "totals":
                slot["total"] = res["line"]
            else:
                slot["home_line"] = res["line"]
    return out


def export(root: Path, start: str, end: str, out: Path | None = None) -> dict[str, Any]:
    """Write both rows files (under `out` if given, else under root) and return counts and refusals."""
    finals = load_finals(root)
    sims = load_sims(root)
    names: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for g in finals.values():
        names.setdefault((_norm(g["homeTeam"]), _norm(g["awayTeam"])), []).append(g)
    refusals: Counter[str] = Counter()
    total_rows: dict[int, dict[str, Any]] = {}
    margin_rows: dict[int, dict[str, Any]] = {}
    qdir = root / "ncaaf_source" / "tracking" / "book_quotes"
    days = sorted({p.name.split(".")[0] for p in qdir.glob("20*.jsonl*") if not p.name.endswith(".state.json")}) \
        if qdir.exists() else []
    for d in days:
        if not (start <= d <= end):
            continue
        for gid, c in day_closes(root, d, names).items():
            g = finals.get(gid)
            if g is None:
                refusals["no_final"] += 1
                continue
            kickoff = _ts(g.get("startDate")) or c["kickoff"]
            date = str(g.get("startDate") or d)[:10]
            sim = sim_before(sims, gid, kickoff) if kickoff else None
            if sim is None:
                refusals["no_sim_before_kickoff"] += 1
                continue
            hp, ap = float(g["homePoints"]), float(g["awayPoints"])
            base = {"game": str(gid), "date": date}
            if c["total"] is not None:
                tm, ts_ = _f(sim.get("total_mean")), _f(sim.get("total_stdev"))
                if tm is None or ts_ is None:
                    refusals["total_sim_missing"] += 1
                elif hp + ap == c["total"]:
                    refusals["total_push"] += 1
                else:
                    total_rows[gid] = dict(base, y=1 if hp + ap > c["total"] else 0, total_mean=tm, total_stdev=ts_,
                                           close_total=float(c["total"]))
            else:
                refusals["no_close_total"] += 1
            if c["home_line"] is not None:
                mm, ms = _f(sim.get("margin_mean")), _f(sim.get("margin_stdev"))
                cm = -float(c["home_line"])
                if mm is None or ms is None:
                    refusals["margin_sim_missing"] += 1
                elif hp - ap == cm:
                    refusals["margin_push"] += 1
                else:
                    margin_rows[gid] = dict(base, y=1 if hp - ap > cm else 0, margin_mean=mm, margin_stdev=ms,
                                            close_margin=cm)
            else:
                refusals["no_close_spread"] += 1
    result: dict[str, Any] = {"refusals": dict(refusals)}
    for key, rows, rel in (("total", total_rows, TOTAL_ROWS_REL), ("margin", margin_rows, MARGIN_ROWS_REL)):
        path = (out / rel.name) if out else (root / rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        ordered = [rows[k] for k in sorted(rows)]
        tmp = path.with_suffix(".jsonl.tmp")
        tmp.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in ordered), encoding="utf-8")
        tmp.replace(path)
        result[key] = {"path": str(path), "rows": len(ordered)}
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export")
    ex.add_argument("--root", required=True, help="data root (SYNDICATE_DATA_ROOT)")
    ex.add_argument("--start", default="2026-08-29")
    ex.add_argument("--end", required=True)
    ex.add_argument("--out", default=None, help="directory for the rows files (default: under the root)")
    args = ap.parse_args(argv)
    print(json.dumps(export(Path(args.root), args.start, args.end, Path(args.out) if args.out else None)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
