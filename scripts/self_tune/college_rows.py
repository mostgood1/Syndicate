#!/usr/bin/env python3
"""College basketball rows for the self-tune loop (self-contained plan row 20): the pregame margin model weight.

Tunable `college_basketball.margin_model_weight` -> `SYNDICATE_COLLEGE_MARGIN_MODEL_WEIGHT`, read per row by
`syndicate/features/shared/college_game_projections.py margin_model_weight()` inside `_served`, which serves every
college spread and moneyline as `nba_prop_calibration.blend_with_book(p_model_raw, p_book, w)`. Absent = 0.0 = the
de-vigged book itself (no model edge on margin lines), which is what the fleet serves today. It is an ENGINE
parameter, not a per-cell shrink.

EXPORT (read-only on the data root; writes ONE file under it unless --out is given):
    py -3 scripts/self_tune/college_rows.py export --root R --end D [--start 2026-11-03] [--leagues ncaab,wncaab]
  -> <R>/reports/self_tune/rows/college_margin_weight.jsonl, one row per graded game:
     {game, date, league, y (home won), raw (sim P(home wins)), book (de-vigged closing P(home wins)), books}
  raw    `<league>_source/data/pregame_sim/pregame_sim_<date>.json` games[*].home_win_prob, the sim's own number
         for the full-game moneyline (written before tip; the pregame sim is not rewritten after the game).
  book   `<league>_source/tracking/book_quotes/<date>.jsonl[.gz]`: per bookmaker, the LAST full-game h2h home and
         away price captured before the quote's commence_time, de-vigged per book; the implied probabilities are
         AVERAGED across books (never a median of American odds). A game with no two-sided pregame quote is skipped.
  y      `<league>_source/data/scoreboard/scoreboard_<date>.json`, finals only (live_state.final).
  join   sim and scoreboard share the ESPN event id; book quotes carry the odds feed's team names, joined through
         `team_aliases.chip_join_key` (the board's own join). A reversed pair flips the book probability.

PREDICT HOOK `scripts.self_tune.college_rows:predict_weight`: blend_with_book(raw, book, w). EXACT: it is the
served formula. The loss is Brier against y. One approximation, stated: the board blends the raw probability of the
row it prices, here the moneyline; spreads use the same weight on their own raw probability. A promotion is a
betting kit line (Amyn's LOAD YES in a window), never applied by the loop. Betting change: no (this file loads
nothing).
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from datetime import date as Date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

ROWS_REL = Path("reports/self_tune/rows/college_margin_weight.jsonl")
LEAGUES = ("ncaab", "wncaab")


def predict_weight(rows: Sequence[Mapping[str, Any]], value: float) -> list[float]:
    from syndicate.features.shared.nba_prop_calibration import blend_with_book

    return [blend_with_book(float(r["raw"]), float(r["book"]), float(value)) for r in rows]


def _implied(price: Any) -> float | None:
    try:
        p = float(price)
    except (TypeError, ValueError):
        return None
    if p >= 100:
        return 100.0 / (p + 100.0)
    if p <= -100:
        return -p / (-p + 100.0)
    return None


def _ts(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace(" ", "T").replace("Z", "+00:00"))
    except ValueError:
        return None


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _quote_lines(base: Path, day: str) -> Iterable[str]:
    for path in (base / f"{day}.jsonl", base / f"{day}.jsonl.gz"):
        if path.exists():
            opener = gzip.open if path.suffix == ".gz" else open
            with opener(path, "rt", encoding="utf-8") as fh:  # type: ignore[operator]
                yield from fh


def closing_book_probs(lines: Iterable[str]) -> dict[tuple[str, str], tuple[float, int]]:
    """{(home_team, away_team): (mean de-vigged P(home), books)} from the last pregame full-game h2h quote per book."""
    last: dict[tuple[str, str, str, str], tuple[datetime, float]] = {}
    for line in lines:
        try:
            q = json.loads(line)
        except ValueError:
            continue
        if q.get("market") != "h2h" or (q.get("segment") or "full") != "full" or q.get("selection") not in ("home", "away"):
            continue
        cap, start = _ts(q.get("captured_at")), _ts(q.get("commence_time"))
        imp = _implied(q.get("price"))
        if cap is None or start is None or imp is None or cap >= start:
            continue
        key = (str(q.get("home_team") or ""), str(q.get("away_team") or ""), str(q.get("bookmaker") or ""), q["selection"])
        if key not in last or cap > last[key][0]:
            last[key] = (cap, imp)
    per_game: dict[tuple[str, str], list[float]] = {}
    for (home, away, book, sel), (_cap, imp) in last.items():
        if sel != "home":
            continue
        other = last.get((home, away, book, "away"))
        if other is None:
            continue
        total = imp + other[1]
        if total > 0:
            per_game.setdefault((home, away), []).append(imp / total)
    return {k: (sum(v) / len(v), len(v)) for k, v in per_game.items() if v}


def _finals(payload: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for g in (payload or {}).get("games") or []:
        if not ((g.get("live_state") or {}).get("final")):
            continue
        try:
            hs, as_ = float(g["home"]["score"]), float(g["away"]["score"])
        except (KeyError, TypeError, ValueError):
            continue
        if hs != as_:
            out[str(g.get("event_id") or "")] = int(hs > as_)
    return out


def rows_for_day(root: Path, league: str, day: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    from syndicate.features.shared.team_aliases import chip_join_key

    src = root / f"{league}_source"
    sims = (_read_json(src / "data" / "pregame_sim" / f"pregame_sim_{day}.json") or {}).get("games") or {}
    finals = _finals(_read_json(src / "data" / "scoreboard" / f"scoreboard_{day}.json"))
    books = closing_book_probs(_quote_lines(src / "tracking" / "book_quotes", day))
    by_keys: dict[tuple[str, str], tuple[float, int]] = {}
    for (home, away), val in books.items():
        h = chip_join_key(league, home) or home.strip().lower()
        a = chip_join_key(league, away) or away.strip().lower()
        by_keys[(h, a)] = val
    skip = {"no_final": 0, "no_raw": 0, "no_book": 0}
    rows: list[dict[str, Any]] = []
    for eid, game in sims.items():
        if str(eid) not in finals:
            skip["no_final"] += 1
            continue
        try:
            raw = float(game.get("home_win_prob"))
        except (TypeError, ValueError):
            skip["no_raw"] += 1
            continue
        if not 0.0 < raw < 1.0:
            raw = min(max(raw, 0.005), 0.995)
        h, a = str((game.get("home") or {}).get("key") or ""), str((game.get("away") or {}).get("key") or "")
        hit = by_keys.get((h, a))
        book = hit[0] if hit else None
        if hit is None and (a, h) in by_keys:
            hit = by_keys[(a, h)]
            book = 1.0 - hit[0]
        if hit is None or book is None or not 0.0 < book < 1.0:
            skip["no_book"] += 1
            continue
        rows.append({"game": f"{league}:{eid}", "date": day, "league": league, "y": finals[str(eid)],
                     "raw": round(raw, 5), "book": round(book, 5), "books": hit[1]})
    return rows, skip


def export(root: Path, start: str, end: str, leagues: Sequence[str], out_dir: Path | None = None) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    skips = {"no_final": 0, "no_raw": 0, "no_book": 0}
    day = Date.fromisoformat(start)
    while day <= Date.fromisoformat(end):
        for league in leagues:
            got, skip = rows_for_day(root, league, day.isoformat())
            rows.extend(got)
            for k, v in skip.items():
                skips[k] += v
        day += timedelta(days=1)
    path = (out_dir / ROWS_REL.name) if out_dir else root / ROWS_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)
    by_league = {lg: sum(1 for r in rows if r["league"] == lg) for lg in leagues}
    return {"path": str(path), "rows": len(rows), "by_league": by_league, "skipped": skips}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export")
    ex.add_argument("--root", required=True, help="data root (SYNDICATE_DATA_ROOT)")
    ex.add_argument("--start", default="2026-11-03", help="first slate date (season opener)")
    ex.add_argument("--end", required=True)
    ex.add_argument("--leagues", default=",".join(LEAGUES))
    ex.add_argument("--out", default=None, help="directory for the rows file (default: under the root)")
    args = ap.parse_args(argv)
    leagues = [x.strip() for x in args.leagues.split(",") if x.strip()]
    summary = export(Path(args.root), args.start, args.end, leagues, Path(args.out) if args.out else None)
    print(json.dumps(summary, indent=1), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
