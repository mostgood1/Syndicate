"""Most Likely: the props and game lines most likely to HIT, ranked by chance and not by EV (display only).

WHY. `[2026-12-25, user Amyn: "I need everything we have built to give me high probability wins ... surface the MOST likely
to occur props and game lines. Not based just on the betting price but our sims, trends, advanced analytics, weather"]`.

WHAT THE HEADLINE NUMBER IS, AND WHY. It is the books' consensus de-vigged probability, NOT the sim's. Held-out test
(`scripts/study_most_likely.py`, `most_likely_history.json` `blend`): across NBA, NHL, NFL, NCAAF, NCAAB and soccer pregame
cells, blending our sim into the market price never improved the Brier score beyond noise (every gain interval spans 0), and
the raw sim is often worse than the price by itself. So the sim is shown beside it ("sim agrees / sees it lower / higher") as a
cross-check, and a pick the sim contradicts is flagged, but the sim does not move the ranking. If a later test finds a cell
where it helps, change `BLEND_WEIGHT` below for that cell only. Weather and recent-form trends are not separate inputs on the
rows this reads (the NFL engine has no roof or weather term at all, `findings_2026-12-24_nfl_total_vs_close.md`); they reach the
sim's projection only through its rates, so they are covered by the sim cross-check and cannot be ranked on their own here.

PRICE IS SECONDARY (the reader judges legs on accuracy for parlays). A likely pick usually carries a short price. Each row shows the price at DraftKings / Fanatics, the hit rate that
price needs to break even, the consensus chance, the gap between them (usually negative: the books' margin), and how often past
Suggested picks in the same price band really hit and returned (`most_likely_history.json`; those rows were picked for price
edge, so they are not a random sample).

WEB-SAFE. Reads only the bounded book-grid artifacts the worker already writes (`read_book_grid_artifact`), one sport at a time,
keeps only the small candidate list, and caches it for CACHE_SECONDS. No simulation. Betting change: no. Pure display.
"""
from __future__ import annotations

import json
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any

from syndicate.features.shared.bet_slip import (
    BOOK_LABELS,
    BOOKS,
    PREGAME_BOOK_MAX_SEEN_AGE_SECONDS,
    american_to_decimal,
    best_book,
    book_quote,
)

SPORTS = ("nfl", "nba", "nhl", "ncaaf", "ncaab", "wncaab", "wnba", "mlb", "soccer")
CACHE_SECONDS = 120
HISTORY_PATH = Path(__file__).with_name("most_likely_history.json")

# Weight on the sim in the headline probability, per "sport|family". Absent = 0 = market only. Every cell tested out of sample
# gave a gain interval spanning 0, so none is set. Change one cell only with a new held-out result in `most_likely_history.json`.
BLEND_WEIGHT: dict[str, float] = {}

# Defaults the page lets the reader change. The reader builds parlays and same-game parlays and judges legs on ACCURACY, not value,
# so the range is the likely-leg range, 70% to 95%. Below 70% a leg is nearer a coin flip; above 95% almost nothing is left to choose
# between, and four 95% legs still only hit 81% of the time.
DEFAULT_MIN_PROB = 0.70
DEFAULT_MAX_PROB = 0.95
MIN_BOOKS_GAME = 4
MIN_BOOKS_PROP = 3
SIM_GAP = 0.05  # sim and market differ by at least this much -> flagged

_cache: dict[tuple[str, str], tuple[float, list[dict[str, Any]]]] = {}
_history: dict[str, Any] | None = None


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def history() -> dict[str, Any]:
    global _history
    if _history is None:
        try:
            _history = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        except Exception:
            _history = {}
    return _history


def family_of(row: Mapping[str, Any]) -> str:
    if str(row.get("kind") or "game").lower() == "prop":
        return "prop"
    market = str(row.get("market") or "").lower()
    if market.endswith("_alt") or row.get("synthetic"):
        return "game_alt"
    return "game_main"


def _in_band(band: Mapping[str, Any], p: float) -> bool:
    return band["lo"] <= p < band["hi"] or (band["hi"] >= 1.0 and p >= band["lo"])


def history_for(family: str, p: float, sport: str | None = None) -> dict[str, Any] | None:
    """How past picks in the same probability band hit and returned. Prefers ALL graded props of the sport (`pool_bands`) over the
    Suggested-only record, which was picked for price edge. `source` says which. `losing` flags a band with 100+ picks that returned < 0."""
    pool = (history().get("pool_bands") or {}).get(f"{sport}|{family}")
    pools = pool["bands"] if pool else []
    for band in pools:
        if _in_band(band, p):
            return {**band, "thin": band["n"] < 100, "source": pool["source"], "losing": band["n"] >= 100 and (band.get("roi_pct") or 0) < 0}
    for band in (history().get("bands") or {}).get(family, []):
        if _in_band(band, p):
            return {**band, "thin": band["n"] < 100, "source": "past Suggested picks (chosen for price edge)",
                    "losing": band["n"] >= 100 and (band.get("roi_pct") or 0) < 0}
    return None


def _two_way(dec_a: float, dec_b: float) -> float:
    ia, ib = 1.0 / dec_a, 1.0 / dec_b
    return ia / (ia + ib)


def consensus_fair(row: Mapping[str, Any], sides: list[str]) -> tuple[dict[str, float], int]:
    """Median across books of each book's own de-vigged probability, books quoting BOTH sides at this line, fresh only."""
    line = row.get("line")
    per_book: list[float] = []
    for book in row.get("books") or []:
        qa = book_quote(row, book, sides[0], line=line, max_seen_age=PREGAME_BOOK_MAX_SEEN_AGE_SECONDS)
        qb = book_quote(row, book, sides[1], line=line, max_seen_age=PREGAME_BOOK_MAX_SEEN_AGE_SECONDS)
        if qa and qb:
            per_book.append(_two_way(qa["decimal"], qb["decimal"]))
    if not per_book:
        return {}, 0
    p_a = median(per_book)
    return {sides[0]: p_a, sides[1]: 1.0 - p_a}, len(per_book)


def _sim_prob(row: Mapping[str, Any], side: str) -> float | None:
    proj = row.get("projection")
    if not isinstance(proj, Mapping):
        return None
    sides = [str(s).lower() for s in (row.get("sides") or [])]
    if "over" in sides and "under" in sides:
        p_over = _num(proj.get("model_prob_over"))
        if p_over is None:
            return None
        return p_over if side == "over" else 1.0 - p_over
    return None  # side-of-team rows: the grid's projection is not a per-side probability here, so no cross-check is claimed


def _sim_note(row: Mapping[str, Any]) -> str | None:
    proj = row.get("projection")
    if not isinstance(proj, Mapping):
        return None
    projected, line = _num(proj.get("projected")), _num(row.get("line"))
    if projected is None or line is None:
        return None
    note = f"sim projects {projected:g} vs line {line:g}"
    games = proj.get("sample_games")
    return note + (f" ({games} games)" if games else "")


def _pick_label(row: Mapping[str, Any], side: str) -> str:
    line = _num(row.get("line"))
    market = str(row.get("market") or "")
    low = market.lower()
    if row.get("player_name"):
        return f"{row['player_name']} {side} {line:g} {market}" if line is not None else f"{row['player_name']} {market}"
    if side in ("over", "under"):
        return f"{side.title()} {line:g} total" if line is not None else side.title()
    team = row.get("home_team") if side == "home" else row.get("away_team") if side == "away" else side
    if "spread" in low and line is not None:
        # the grid's line is the home side's number
        return f"{team} {line:+g}" if side == "home" else f"{team} {-line:+g}"
    return f"{team} to win"


def build_candidates(rows: list[Mapping[str, Any]], sport: str, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """Every pregame two-sided line with a fresh DraftKings or Fanatics price, as a small candidate record per side."""
    now = now or datetime.now(timezone.utc)
    out: list[dict[str, Any]] = []
    for row in rows:
        game = row.get("game") if isinstance(row.get("game"), Mapping) else {}
        if str(game.get("state") or "pregame").lower() not in ("pregame", "scheduled", "pre"):
            continue
        commence = row.get("commence_time")
        try:
            if commence and datetime.fromisoformat(str(commence).replace("Z", "+00:00")) <= now:
                continue
        except ValueError:
            continue
        sides = [str(s).lower() for s in (row.get("sides") or [])]
        if len(sides) != 2:
            continue  # three-way markets (a draw side) are not read here
        family = family_of(row)
        fair, n_books = consensus_fair(row, sides)
        if n_books < (MIN_BOOKS_PROP if family == "prop" else MIN_BOOKS_GAME):
            continue
        for side in sides:
            p_market = fair.get(side)
            if p_market is None:
                continue
            quote, _ = best_book(row, side, line=row.get("line"), max_seen_age=PREGAME_BOOK_MAX_SEEN_AGE_SECONDS)
            anywhere = (row.get("best") or {}).get(side) if isinstance(row.get("best"), Mapping) else None
            sim = _sim_prob(row, side)
            weight = BLEND_WEIGHT.get(f"{sport}|{family}", 0.0)
            p = (1 - weight) * p_market + weight * sim if sim is not None and weight else p_market
            out.append({
                "sport": sport, "family": family, "market": row.get("market"), "player": row.get("player_name"),
                "pick": _pick_label(row, side), "side": side, "line": row.get("line"),
                "event_id": row.get("event_id"), "matchup": game.get("matchup") or
                f"{row.get('away_team')} @ {row.get('home_team')}", "commence_time": commence,
                "p": round(p, 4), "p_market": round(p_market, 4), "books": n_books,
                "p_sim": round(sim, 4) if sim is not None else None,
                "sim_view": (None if sim is None else "lower" if sim <= p_market - SIM_GAP
                             else "higher" if sim >= p_market + SIM_GAP else "agrees"),
                "sim_note": _sim_note(row),
                "dk_fanatics": ({"book": quote["book"], "label": BOOK_LABELS.get(quote["book"], quote["book"]),
                                 "price": quote["price"], "break_even": round(1 / quote["decimal"], 4)} if quote else None),
                "best_any": ({"book": anywhere.get("bookmaker"), "price": anywhere.get("price")}
                             if isinstance(anywhere, Mapping) and anywhere.get("price") is not None else None),
            })
    return out


MOST_LIKELY_SUBDIR = "most_likely"
MAX_WEB_GRID_BYTES = 20 * 1024 * 1024  # a bigger grid is never parsed on web (NBA's reached 44 MB); the worker's small file is read instead


def candidates_path(sport: str, date_str: str) -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / MOST_LIKELY_SUBDIR / f"{sport}_{date_str}.json"


def record_candidates(grid: Any, *, sport: str, date_str: str) -> dict[str, Any]:
    """WORKER side, called from the book-grid build with the rows it already holds. Writes the small candidate file web reads.
    Default on (a few hundred KB, no effect on any bet); `SYNDICATE_MOST_LIKELY=off` stops it. Never raises."""
    import os

    if os.environ.get("SYNDICATE_MOST_LIKELY", "on").strip().lower() in ("off", "0", "false", "no"):
        return {"enabled": False}
    try:
        cands = build_candidates([r for r in grid if isinstance(r, Mapping)], sport)
        path = candidates_path(sport, date_str)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"sport": sport, "date": date_str, "built_at": datetime.now(timezone.utc).isoformat(),
                                   "candidates": cands}, separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
        return {"enabled": True, "sport": sport, "date": date_str, "candidates": len(cands)}
    except Exception as exc:  # a display feed must never break the grid build
        return {"enabled": True, "error": f"{type(exc).__name__}: {exc}"[:160]}


def _read_candidates(sport: str, date_str: str) -> list[dict[str, Any]] | None:
    try:
        doc = json.loads(candidates_path(sport, date_str).read_text(encoding="utf-8"))
    except Exception:
        return None
    return doc.get("candidates") if isinstance(doc, dict) else None


def _load_sport(sport: str, dates: list[str]) -> list[dict[str, Any]]:
    from syndicate.features.shared.book_grid_artifact import book_grid_artifact_path, read_book_grid_artifact

    now = time.time()
    out: list[dict[str, Any]] = []
    for date_str in dates:
        key = (sport, date_str)
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SECONDS:
            out.extend(hit[1])
            continue
        rows = _read_candidates(sport, date_str)
        if rows is None:
            try:
                too_big = book_grid_artifact_path(sport, date_str).stat().st_size > MAX_WEB_GRID_BYTES
            except OSError:
                too_big = False
            grid = None if too_big else read_book_grid_artifact(sport, date_str)
            rows = build_candidates(list(grid.get("rows") or []), sport) if grid else []
            del grid
        _cache[key] = (now, rows)
        out.extend(rows)
    return out


def most_likely(*, sports: list[str] | None = None, dates: list[str], min_prob: float = DEFAULT_MIN_PROB,
                max_prob: float = DEFAULT_MAX_PROB, kind: str = "all", books: str = "dk_fanatics",
                limit: int = 150) -> dict[str, Any]:
    """The ranked list. `books`: dk_fanatics (a price you can bet there) or any (no price filter)."""
    picked: list[dict[str, Any]] = []
    for sport in (sports or SPORTS):
        picked.extend(_load_sport(sport, dates))
    keep = []
    for c in picked:
        if not (min_prob <= c["p"] <= max_prob):
            continue
        if kind == "game" and c["family"] == "prop":
            continue
        if kind == "prop" and c["family"] != "prop":
            continue
        if books == "dk_fanatics" and not c["dk_fanatics"]:
            continue
        keep.append(c)
    # One rung per ladder: the most likely line of each (game, player, market, side), so one player's ladder cannot fill the list.
    best: dict[tuple, dict[str, Any]] = {}
    rungs: dict[tuple, int] = {}
    for c in keep:
        k = (c["sport"], c["event_id"], c["player"], str(c["market"]).replace("_alt", ""), c["side"])
        rungs[k] = rungs.get(k, 0) + 1
        if k not in best or c["p"] > best[k]["p"]:
            best[k] = c
    ranked = sorted(best.items(), key=lambda kv: (-kv[1]["p"], -kv[1]["books"]))
    items = []
    for k, c in ranked[: max(1, min(limit, 500))]:
        c = dict(c)
        c["rungs_in_ladder"] = rungs[k]
        c["history"] = history_for(c["family"], c["p"], c["sport"])
        price = c["dk_fanatics"]
        c["gap_pts"] = round(100 * (c["p"] - price["break_even"]), 1) if price else None
        items.append(c)
    return {"enabled": True, "dates": dates, "min_prob": min_prob, "max_prob": max_prob, "kind": kind, "books": books,
            "count": len(items), "candidates_before_filter": len(picked), "picks": items,
            "history_dates": history().get("dates"), "history_caveat": history().get("caveat"),
            "reliability": [b for b in history().get("legs", []) if b["n"] >= 100],
            "pair_notes": pair_notes()}


def pair_notes() -> list[dict[str, Any]]:
    """Measured same-game pair readings (NBA props, graded sheet pool, both legs >= 55%): joint hit rate vs the product of the chances."""
    out = []
    pairs = ((history().get("prop_inputs") or {}).get("nba|prop") or {}).get("pairs") or {}
    labels = {"same_player|same_direction": "Same player, both over (or both under)", "same_player|opposite_direction": "Same player, one over one under",
              "teammates|same_direction": "Teammates, same direction", "teammates|opposite_direction": "Teammates, opposite direction",
              "opponents|same_direction": "Opposing players, same direction", "opponents|opposite_direction": "Opposing players, opposite direction"}
    for key, label in labels.items():
        a, b = pairs.get(f"{key}|all"), pairs.get(f"{key}|later_30pct")
        if a:
            out.append({"label": label, "pairs": a["pairs"], "games": a["games"], "joint": a["joint"], "if_independent": a["if_independent"],
                        "diff": a["diff"], "ci95": a["ci95"], "later_diff": b["diff"] if b else None,
                        "later_ci95": b["ci95"] if b else None,
                        "reading": ("move together" if a["ci95"][0] > 0 else "fight each other" if a["ci95"][1] < 0
                                    else "cannot be told from independent")})
    return out
