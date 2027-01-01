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

import math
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
SCOREBOARD_PATH = Path(__file__).with_name("most_likely_scoreboard.json")

# Weight on the sim in the headline probability, per "sport|family". Absent = 0 = market only. Every cell tested out of sample
# gave a gain interval spanning 0, so none is set. Change one cell only with a new held-out result in `most_likely_history.json`.
BLEND_WEIGHT: dict[str, float] = {}

# Defaults the page lets the reader change. The reader builds parlays and same-game parlays and judges legs on ACCURACY, not value,
# so the range is the likely-leg range, 70% to 95%. Below 70% a leg is nearer a coin flip; above 95% almost nothing is left to choose
# between, and four 95% legs still only hit 81% of the time.
DEFAULT_MIN_PROB = 0.50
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


_scoreboard: dict[str, Any] | None = None


def scoreboard() -> dict[str, Any]:
    """Built offline by `scripts/most_likely_scoreboard.py`: hit rate and flat-bet return by chance band and market. Read only here."""
    global _scoreboard
    if _scoreboard is None:
        try:
            _scoreboard = json.loads(SCOREBOARD_PATH.read_text(encoding="utf-8"))
        except Exception:
            _scoreboard = {}
    return _scoreboard


OUR_CHANCE_PATH = Path(__file__).with_name("our_chance_model.json")
_our: dict[str, Any] | None = None


def our_model() -> dict[str, Any]:
    global _our
    if _our is None:
        try:
            _our = json.loads(OUR_CHANCE_PATH.read_text(encoding="utf-8"))
        except Exception:
            _our = {}
    return _our


def our_chance_nba_prop(row: Mapping[str, Any], side: str, line: float) -> float | None:
    """OUR-DATA chance, no price in it: last-10 hit rate against this line, the sim's projection against it, and the record against this
    opponent (`scripts/fit_our_chance.py`, fitted on older games, read on newer ones). None when the inputs are too thin."""
    import math

    m = our_model()
    chk = row.get("check") or {}
    vals = (chk.get("form10") or {}).get("values") or []
    if not m or len(vals) < 5 or row.get("projected") is None:
        return None
    sgn = 1.0 if side == "over" else -1.0
    feats = {"form10": sgn * (sum(1 for v in vals if v > line) / len(vals) - 0.5),
             "projection": sgn * (float(row["projected"]) - line) / max(1.0, math.sqrt(abs(line)))}
    vo = row.get("vs_opponent") or {}
    if (vo.get("games") or 0) >= 2 and vo.get("same_line"):
        feats["vs_opponent"] = (vo["hits"] - 0.5 * vo["games"]) / vo["games"]
    z = m["coef"][0]
    for i, name in enumerate(m["features"]):
        if name in feats:
            z += m["coef"][1 + i] * (feats[name] - m["mu"][i]) / m["sd"][i]
    return round(1 / (1 + math.exp(-z)), 4)


SUPPORT_GAP = 0.05


# Held-out results (plan file 2026-12-25, NBA prop legs, price vs price + factor, Brier gain, seasons helped of 3+current): none beat the
# no-vig price, so tag_for(<=0, ...) says "no effect beyond the line" for each. Injury inputs help OUR model (.2593 -> .2561) but not the price.
REASON_FACTORS = (
    ("form", "Recent form (last 5 / 10 games)", "player"), ("minutes", "Minutes and role", "player"),
    ("projection", "Our projection vs the line", "player"), ("opponent", "Opponent defence against this stat", "matchup"),
    ("pace", "Game pace", "matchup"), ("rest", "Rest days / back to back", "situation"), ("officials", "Officiating crew", "situation"),
    ("sim", "Our game sim (totals, spread)", "matchup"), ("injuries", "Injury report", "situation"),
)
REASON_TITLES = {"player": "The player", "matchup": "The matchup", "situation": "The situation"}


def reasons_of(c: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Why lines for one leg, on the shared factor_lines shape. Display only; tags come from our held-out tests, not from this leg."""
    from syndicate.features.shared.factor_lines import factor_line, group_lines, tag_for
    games_on = 1313 if c.get("sport") == "nba" else 688
    lines = []
    for key, label, group in REASON_FACTORS:
        on = bool(c.get("injury")) if key == "injuries" else (c.get("data_p") is not None if key in ("projection", "form", "minutes") else True)
        lines.append(factor_line(key, label, group, on=on, tag=tag_for(0.0, 0, 4, games_on), games_on=games_on))
    return group_lines(lines, REASON_TITLES, ["player", "matchup", "situation"])


def support_of(c: Mapping[str, Any]) -> tuple[str, str]:
    """Does our own data back the leg the price likes? `data_p` is our price-free chance where one is proven (NBA props today)."""
    d = c.get("data_p")
    if d is None:
        return "none", "Our data has no proven read on this kind of leg yet; the chance is the books' price."
    gap = d - c["p"]
    if gap <= -SUPPORT_GAP:
        return "against", f"Our data is less sure ({round(d * 100)}% vs the books' {round(c['p'] * 100)}%). Worth a second look; on all priced NBA lines this has not been shown to change how often a leg hits."
    if gap >= SUPPORT_GAP:
        return "supports", f"Our data agrees and is a bit more sure ({round(d * 100)}% vs {round(c['p'] * 100)}%). Not shown to beat the price."
    return "neutral", f"Our data agrees with the books ({round(d * 100)}% vs {round(c['p'] * 100)}%)."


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


def _side_line(row: Mapping[str, Any], side: str) -> float | None:
    """The line THIS side carries. The grid's row `line` is the AWAY side's number (the home side carries the opposite sign), measured on
    NFL, NCAAF, NBA and NHL grids; the quotes' own cell line is used when one exists so a label can never rest on that convention alone."""
    for book in row.get("books") or []:
        cell = ((row.get("cells") or {}).get(book) or {}).get(side)
        if isinstance(cell, Mapping) and _num(cell.get("line")) is not None and not cell.get("stale"):
            return _num(cell["line"])
    line = _num(row.get("line"))
    if line is None:
        return None
    return -line if side == "home" else line


def _pick_label(row: Mapping[str, Any], side: str) -> str:
    line = _num(row.get("line"))
    market = str(row.get("market") or "")
    low = market.lower()
    if row.get("player_name"):
        return f"{row['player_name']} {side} {line:g} {market}" if line is not None else f"{row['player_name']} {market}"
    if side in ("over", "under"):
        return f"{side.title()} {line:g} total" if line is not None else side.title()
    team = row.get("home_team") if side == "home" else row.get("away_team") if side == "away" else side
    own = _side_line(row, side) if "spread" in low else None
    if own is not None:
        return f"{team} {own:+g}"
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
            quote, both_quotes = best_book(row, side, line=row.get("line"), max_seen_age=PREGAME_BOOK_MAX_SEEN_AGE_SECONDS)
            anywhere = (row.get("best") or {}).get(side) if isinstance(row.get("best"), Mapping) else None
            sim = _sim_prob(row, side)
            weight = BLEND_WEIGHT.get(f"{sport}|{family}", 0.0)
            p = (1 - weight) * p_market + weight * sim if sim is not None and weight else p_market
            out.append({
                "our_p": None, "our_status": "not enough proof yet",
                "sport": sport, "family": family, "market": row.get("market"), "player": row.get("player_name"),
                "team": row.get("team") or row.get("team_abbr"),
                "pick": _pick_label(row, side), "side": side,
                "line": _side_line(row, side) if "spread" in str(row.get("market") or "").lower() and not row.get("player_name") else row.get("line"),
                "event_id": row.get("event_id"), "matchup": game.get("matchup") or
                f"{row.get('away_team')} @ {row.get('home_team')}", "commence_time": commence,
                "p": round(p, 4), "p_market": round(p_market, 4), "books": n_books,
                "p_sim": round(sim, 4) if sim is not None else None,
                "sim_view": (None if sim is None else "lower" if sim <= p_market - SIM_GAP
                             else "higher" if sim >= p_market + SIM_GAP else "agrees"),
                "sim_note": _sim_note(row),
                "dk_fanatics": ({"book": quote["book"], "label": BOOK_LABELS.get(quote["book"], quote["book"]),
                                 "price": quote["price"], "break_even": round(1 / quote["decimal"], 4),
                                 "age_seconds": quote.get("seen_age_seconds")} if quote else None),
                "best_any": ({"book": anywhere.get("bookmaker"), "price": anywhere.get("price")}
                             if isinstance(anywhere, Mapping) and anywhere.get("price") is not None else None),
                # DISPLAY AND ASK ONLY (2026-12-30): BOTH books' own price at this exact line, because `dk_fanatics` keeps only the better of the two
                # (DraftKings on 86 of 108 NFL candidates for BAL @ CIN), so a ticket priced "at Fanatics" had no Fanatics price to show.
                # `fanatics_other_line` (added by `_attach_fanatics_current_line`) is Fanatics's own current number when its cell at this line is stale (marked, never priced as this bet).
                "book_quotes": _book_quotes(row, side, both_quotes),
            })
    _attach_fanatics_current_line(out)
    if sport == "nfl":
        _apply_rest_gate(out)
    return out


def _apply_rest_gate(cands: list[dict[str, Any]]) -> None:
    """DISPLAY ONLY, DEFAULT OFF (`SYNDICATE_NFL_REST_GATE`): label a game whose usual starters are resting or out, and withhold the model cross-check for it.
    Never raises and never touches a chance, price, rank or whether a candidate exists. Off or missing data: no change."""
    try:
        from syndicate.features.nfl import rest_gate as rg

        if not rg.enabled():
            return
        from syndicate.features.scenario import game_status as gs

        def away_home(c: Mapping[str, Any]):
            parts = str(c.get("matchup") or "").split(" @ ")
            return (parts[0].strip(), parts[1].strip()) if len(parts) == 2 and all(p.strip().isalpha() and len(p.strip()) <= 3 for p in parts) else None

        rg.apply_to_candidates(cands, status_doc=gs.load(), ctx=rg.load_context(), away_home_of=away_home)
    except Exception:  # noqa: BLE001  a display label must never stop the candidate file being written
        return


def _attach_fanatics_current_line(cands: list[dict[str, Any]]) -> None:
    """DISPLAY ONLY: a pick Fanatics no longer quotes at its line (its cell is stale: the grid's own note says "no longer quoted") carries Fanatics's CURRENT number for the
    same market and side, taken from the sibling candidate that has a fresh Fanatics price (BAL @ CIN total: DraftKings 51.5, Fanatics 52.0). Marked as another line; never priced as this bet."""
    live: dict[tuple, list[tuple[float, dict]]] = {}
    for c in cands:
        f = (c.get("book_quotes") or {}).get("fanatics")
        if f and f.get("line") is not None:
            live.setdefault((c.get("event_id"), str(c.get("market") or "").lower(), c.get("player"), c.get("side")), []).append((float(f["line"]), f))
    for c in cands:
        bq = c.get("book_quotes")
        if not isinstance(bq, dict) or "fanatics" in bq or c.get("line") is None:
            continue
        sib = live.get((c.get("event_id"), str(c.get("market") or "").lower(), c.get("player"), c.get("side")))
        if not sib:
            continue
        line, f = min(sib, key=lambda x: abs(x[0] - float(c["line"])))
        if abs(line - float(c["line"])) > 1e-6:
            bq["fanatics_other_line"] = {"book": "fanatics", "label": "Fanatics", "price": f["price"], "line": line, "age_seconds": f.get("age_seconds")}


def _book_quotes(row: Mapping[str, Any], side: str, quotes: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for q in quotes or []:
        out[q["book"]] = {"book": q["book"], "label": BOOK_LABELS.get(q["book"], q["book"]), "price": q["price"], "line": q.get("line"),
                          "break_even": round(1 / q["decimal"], 4), "age_seconds": q.get("seen_age_seconds")}
    return out


MOST_LIKELY_SUBDIR = "most_likely"
STALE_SECONDS = 3 * 3600  # data older than this is called stale on the page
MAX_WEB_GRID_BYTES = 20 * 1024 * 1024  # a bigger grid is never parsed on web (NBA's reached 44 MB); the worker's small file is read instead


def candidates_path(sport: str, date_str: str) -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / MOST_LIKELY_SUBDIR / f"{sport}_{date_str}.json"


def write_candidates(cands: list[dict[str, Any]], sport: str, date_str: str) -> Path:
    """The ONLY writer of a candidate file: a temp file in the same folder, then a rename (a reader never sees half a file)."""
    path = candidates_path(sport, date_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"sport": sport, "date": date_str, "built_at": datetime.now(timezone.utc).isoformat(),
                               "candidates": cands}, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return path


def record_candidates(grid: Any, *, sport: str, date_str: str) -> dict[str, Any]:
    """WORKER side, called from the book-grid build with the rows it already holds. Writes the small candidate file web reads.
    DEFAULT OFF until its build cost is read (`SYNDICATE_MOST_LIKELY_WORKER=on` turns it on). Never raises."""
    import os

    if os.environ.get("SYNDICATE_MOST_LIKELY_WORKER", "off").strip().lower() not in ("on", "1", "true", "yes"):
        return {"enabled": False}
    try:
        cands = build_candidates([r for r in grid if isinstance(r, Mapping)], sport)
        write_candidates(cands, sport, date_str)
        return {"enabled": True, "sport": sport, "date": date_str, "candidates": len(cands)}
    except Exception as exc:  # a display feed must never break the grid build
        return {"enabled": True, "error": f"{type(exc).__name__}: {exc}"[:160]}


SHEET_SPORTS = ("nba", "nhl", "nfl", "ncaaf", "ncaab", "wnba", "mlb")


def sheet_candidates(doc: Mapping[str, Any], sport: str, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """WEB-ONLY SOURCE: the cheat sheet's own small file (`cheatsheets/<sport>/<date>.json`, about 1 MB), used when no worker candidate
    file exists and the grid is too big for web. Two kinds of leg: (1) the sheet's main-line prop rows, whose `check.p_market` is the
    books' de-vigged consensus for the side taken; (2) its alternate-rung ladders, whose chance is an ESTIMATE (one-sided alternate
    prices divided by the sheet's typical margin), flagged `estimated`. Prices at DraftKings / Fanatics come from the sheet's own
    book prices; a quote older than the sheet build is not re-checked here (the sheet's `generated_at` is returned as `as_of`)."""
    now = now or datetime.now(timezone.utc)
    as_of = doc.get("generated_at")
    try:
        sheet_age = max(0.0, (now - datetime.fromisoformat(str(as_of).replace("Z", "+00:00"))).total_seconds())
    except ValueError:
        sheet_age = None
    commence_of: dict[str, str] = {}
    matchup_of: dict[str, str] = {}
    out: list[dict[str, Any]] = []

    def _future(ct: Any) -> bool:
        try:
            return bool(ct) and datetime.fromisoformat(str(ct).replace("Z", "+00:00")) > now
        except ValueError:
            return False

    def _dkf(prices: Any, line_note: float | None = None) -> dict[str, Any] | None:
        best = None
        if isinstance(prices, Mapping):
            for book in BOOKS:
                px = _num(prices.get(book))
                if px is not None and (best is None or (american_to_decimal(px) or 0) > best[1]):
                    best = (book, american_to_decimal(px) or 0, int(px))
        if not best or not best[1]:
            return None
        return {"book": best[0], "label": BOOK_LABELS.get(best[0], best[0]), "price": best[2], "break_even": round(1 / best[1], 4),
                "age_seconds": sheet_age, "age_basis": "cheat sheet build"}

    for g in doc.get("games") or []:
        matchup_of[str(g.get("event_id"))] = g.get("matchup") or ""
        commence_of.setdefault(str(g.get("event_id")), g.get("commence_time"))
    for gl in doc.get("game_lines") or []:
        chk = gl.get("check") or {}
        p_market = _num(chk.get("p_market"))
        ct = gl.get("commence_time") or commence_of.get(str(gl.get("event_id")))
        if p_market is None or not _future(ct):
            continue
        market = str(gl.get("market") or "")
        name = gl.get("side_name") or gl.get("side")
        line = _num(gl.get("line"))
        label = (f"{str(name).title()} {line:g} total" if market == "totals" and line is not None
                 else f"{name} {line:+g}" if market == "spreads" and line is not None else f"{name} to win")
        price = _num(chk.get("price"))
        book = chk.get("book")
        dkf = None
        if book in BOOKS and price is not None and american_to_decimal(price):
            dkf = {"book": book, "label": BOOK_LABELS.get(book, book), "price": int(price), "break_even": round(1 / american_to_decimal(price), 4),
                   "age_seconds": sheet_age, "age_basis": "cheat sheet build"}
        out.append({"our_p": None, "our_status": "not enough proof yet", "sport": sport, "family": "game_main", "market": market, "player": None, "pick": label,
                    "side": str(gl.get("side")), "line": line, "event_id": gl.get("event_id"),
                    "matchup": matchup_of.get(str(gl.get("event_id")), ""), "commence_time": ct, "p": round(p_market, 4),
                    "p_market": round(p_market, 4), "books": int(gl.get("books_quoting") or 0), "p_sim": None, "sim_view": None,
                    "sim_note": None, "dk_fanatics": dkf, "best_any": None, "estimated": False, "source": "cheat sheet", "as_of": as_of})
    for row in doc.get("rows") or []:
        ct = row.get("commence_time")
        commence_of[str(row.get("event_id"))] = ct
        matchup_of[str(row.get("event_id"))] = f"{row.get('opponent') or ''} vs {row.get('team') or ''}".strip()
        chk = row.get("check") or {}
        side = str(row.get("side") or "").lower()
        p_market = _num(chk.get("p_market"))
        if side not in ("over", "under") or p_market is None or not _future(ct) or row.get("line") is None:
            continue
        sim = _num(chk.get("p_model"))
        our_p = our_chance_nba_prop(row, side, float(row["line"])) if sport == "nba" else None
        out.append({
            "our_p": our_p, "our_status": "calibrated, flat (rarely above 60%)" if our_p is not None else "not enough proof yet",
            "sport": sport, "family": "prop", "market": row.get("market"), "player": row.get("player"),
            "team": row.get("team"),
            "pick": f"{row.get('player')} {side} {float(row['line']):g} {str(row.get('market') or '').replace('player_', '').replace('_', ' ')}",
            "side": side, "line": row.get("line"), "event_id": row.get("event_id"),
            "matchup": matchup_of.get(str(row.get("event_id"))) or f"{row.get('team')} vs {row.get('opponent')}", "commence_time": ct, "p": round(p_market, 4),
            "p_market": round(p_market, 4), "books": int(row.get("books_quoting") or 0), "p_sim": round(sim, 4) if sim is not None else None,
            "sim_view": (None if sim is None else "lower" if sim <= p_market - SIM_GAP else "higher" if sim >= p_market + SIM_GAP else "agrees"),
            "sim_note": (f"sim projects {row['projected']:g} vs line {float(row['line']):g}" if row.get("projected") is not None else None),
            "dk_fanatics": _dkf(row.get("book_prices")), "best_any": None, "estimated": False, "source": "cheat sheet", "as_of": as_of})
    for lad in doc.get("ladders") or []:
        ev = str(lad.get("event_id"))
        ct = commence_of.get(ev)
        if not _future(ct):
            continue
        for rung in lad.get("rungs") or []:
            p_market = _num(rung.get("p_market"))
            if p_market is None or rung.get("main") or int(rung.get("books") or 0) < 2:
                continue
            out.append({
                "our_p": None, "our_status": "not enough proof yet",
                "sport": sport, "family": "prop", "market": lad.get("market"), "player": lad.get("player"), "team": lad.get("team"),
                "pick": f"{lad.get('player')} {rung.get('label')} {str(lad.get('market') or '').replace('player_', '').replace('_', ' ')}",
                "side": "over", "line": rung.get("rung"), "event_id": lad.get("event_id"),
                "matchup": matchup_of.get(ev) or f"{lad.get('team')} vs {lad.get('opponent')}", "commence_time": ct, "p": round(p_market, 4),
                "p_market": round(p_market, 4), "books": int(rung.get("books") or 0), "p_sim": None, "sim_view": None,
                "sim_note": (f"hit {rung['hits']} of last {rung['games']}" if rung.get("games") else None),
                "dk_fanatics": _dkf(rung.get("prices")), "best_any": ({"book": rung.get("best_book"), "price": rung.get("best_price")}
                                                                       if rung.get("best_price") is not None else None),
                "estimated": True, "source": "cheat sheet alternate rung", "as_of": as_of})
    return out


_sources: dict[tuple[str, str], dict[str, Any]] = {}


def _read_candidates(sport: str, date_str: str) -> list[dict[str, Any]] | None:
    try:
        doc = json.loads(candidates_path(sport, date_str).read_text(encoding="utf-8"))
    except Exception:
        return None
    if isinstance(doc, dict):
        _sources[(sport, date_str)] = {"source": "candidate file", "as_of": doc.get("built_at")}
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
        _sources.pop(key, None)
        rows = _read_candidates(sport, date_str)
        if rows is None:
            rows = []
            # Web never parses a book grid inside a request (the web/worker rule). The default web source is the cheat sheet's own small file;
            # the grid is read only with SYNDICATE_MOST_LIKELY_WEB_GRID=on, and never above MAX_WEB_GRID_BYTES.
            try:
                import os

                grid_ok = os.environ.get("SYNDICATE_MOST_LIKELY_WEB_GRID", "off").strip().lower() in ("on", "1", "true", "yes")
                too_big = book_grid_artifact_path(sport, date_str).stat().st_size > MAX_WEB_GRID_BYTES
            except OSError:
                too_big, grid_ok = False, False  # no grid file: show EMPTY (or the sheet below), never a read attempt
            grid = None if (too_big or not grid_ok) else read_book_grid_artifact(sport, date_str)
            rows = build_candidates(list(grid.get("rows") or []), sport) if grid else []
            del grid
            if not rows and sport in SHEET_SPORTS:
                try:
                    from syndicate.features.shared.refresh_state_store import data_root

                    doc = json.loads((data_root() / "cheatsheets" / sport / f"{date_str}.json").read_text(encoding="utf-8"))
                    rows = sheet_candidates(doc, sport)
                    _sources[key] = {"source": "cheat sheet", "as_of": doc.get("generated_at")}
                except Exception:
                    rows = []
        _cache[key] = (now, rows)
        out.extend(rows)
    return out


def data_sources(sports: list[str] | None, dates: list[str]) -> list[dict[str, Any]]:
    """Where each sport's legs came from and how old that is, so the page can say so plainly (stale or missing)."""
    now = datetime.now(timezone.utc)
    out = []
    for sp in (sports or list(SHEET_SPORTS)):
        best = None
        for d in dates:
            info = _sources.get((sp, d))
            if info:
                best = info
                break
        age = None
        if best and best.get("as_of"):
            try:
                age = max(0, int((now - datetime.fromisoformat(str(best["as_of"]).replace("Z", "+00:00"))).total_seconds()))
            except ValueError:
                age = None
        out.append({"sport": sp, "source": best["source"] if best else "none", "as_of": best.get("as_of") if best else None, "age_seconds": age,
                    "stale": best is None or age is None or age > STALE_SECONDS})
    return out


def most_likely(*, sports: list[str] | None = None, dates: list[str], min_prob: float = DEFAULT_MIN_PROB,
                max_prob: float = DEFAULT_MAX_PROB, kind: str = "all", books: str = "any",
                limit: int = 150, games: list[str] | None = None, legs: int | None = None, phase: str = "pregame",
                alt: bool = False) -> dict[str, Any]:
    """The ranked list. `books`: any (default: every leg shows, and one with no fresh DraftKings/Fanatics price says so) or dk_fanatics (only legs
    with a fresh price there)."""
    if phase != "pregame":
        return {"enabled": True, "phase": phase, "available": False, "picks": [], "games": [], "recommendations": [],
                "note": "Live legs need their own accuracy record and fresh-quote rules and are not built yet."}
    picked: list[dict[str, Any]] = []
    for sport in (sports or SPORTS):
        picked.extend(_load_sport(sport, dates))
    attach_injuries(picked)
    # SELECTION AND RANKING USE OUR-DATA CHANCE (`our_p`, no price in it). The market's chance `p` is a cross-check only. A leg whose sport and
    # market have no proven our-data chance is listed separately as "not enough proof yet"; a missing or old price never removes a leg.
    # DESIGN 2026-12-25 (coordinator, after the NBA tests): no tested model beats the no-vig price, so the CHANCE a leg is ranked and combined on
    # is the books' no-vig consensus (`p`, shown to be calibrated). Our data is shown as SUPPORT or a WARNING (`support`), and legs our data leans
    # against are only flagged: the first signal (legs hit 12 points under their price) came from the cheat sheet's own picks and vanished on all
    # priced lines (-1.4 pts, CI -6.3..+3.3), so nothing is held out on it.
    for c in picked:
        c["data_p"] = c.get("our_p")
        c["our_p"] = c["p"]
        c["support"], c["support_note"] = support_of(c)
        c["reasons"] = reasons_of(c)
    keep, unproven = [], []
    for c in picked:
        # MAIN LINES ONLY unless `alt` is on (Amyn 2026-12-25: "we may want to avoid alt lines"): no alternate rungs, no synthetic alt game lines.
        if not alt and (c.get("estimated") or c["family"] == "game_alt"):
            continue
        if kind == "game" and c["family"] == "prop":
            continue
        if kind == "prop" and c["family"] != "prop":
            continue
        if books == "dk_fanatics" and not c["dk_fanatics"]:
            continue
        if c.get("our_p") is None:
            unproven.append(c)
        elif min_prob <= c["our_p"] <= max_prob:
            keep.append(c)
    best: dict[tuple, dict[str, Any]] = {}
    rungs: dict[tuple, int] = {}
    for c in keep:
        k = (c["sport"], c["event_id"], c["player"], str(c["market"]).replace("_alt", ""), c["side"])
        rungs[k] = rungs.get(k, 0) + 1
        if k not in best or c["our_p"] > best[k]["our_p"]:
            best[k] = c
    all_games = games_of(picked)
    if games:
        wanted = set(games)
        best = {k: c for k, c in best.items() if c["event_id"] in wanted}
        unproven = [c for c in unproven if c["event_id"] in wanted]
    ranked = sorted(best.items(), key=lambda kv: (-kv[1]["our_p"], str(kv[1]["commence_time"])))
    items = []
    for k, c in ranked[: max(1, min(limit, 500))]:
        c = dict(c)
        c["rungs_in_ladder"] = rungs[k]
        c["history"] = history_for(c["family"], c["p"], c["sport"])
        c["gap_vs_books_pts"] = round(100 * (c["our_p"] - c["p"]), 1)
        c["disagree"] = None
        items.append(c)
    pool = [dict(c, history=history_for(c["family"], c["p"], c["sport"])) for c in best.values()]
    n_games = len({(c["sport"], c["event_id"]) for c in pool})
    seen_u, unproven_items = set(), []
    for c in sorted(unproven, key=lambda c: (str(c["commence_time"]), c["matchup"], -c["p"])):
        k = leg_key(c)
        if k in seen_u:
            continue
        seen_u.add(k)
        unproven_items.append(dict(c, history=history_for(c["family"], c["p"], c["sport"])))
    om = our_model()
    recs_out = recommend(pool, n_games=n_games, legs_wanted=legs)
    log_tickets(recs_out)
    return {"enabled": True, "phase": "pregame", "available": True, "games": all_games,
            "recommendations": recs_out,
            "dates": dates, "min_prob": min_prob, "max_prob": max_prob, "kind": kind, "books": books, "alt": alt,
            "count": len(items), "candidates_before_filter": len(picked), "picks": items,
            "unproven": unproven_items[:120], "unproven_count": len(unproven_items),
            "our_chance_record": {k: om.get(k) for k in ("sport_market", "features", "train_rows", "test_rows", "train_before", "dates",
                                                         "test_brier_ours", "test_brier_market", "test_brier_coin", "ours_minus_market_brier",
                                                         "ours_minus_market_ci95", "bands_ours", "bands_market", "same_rows_when_ours_is_high",
                                                         "spread_of_ours", "backtest")} if om else None,
            "data_sources": data_sources(sports, dates),
            "history_dates": history().get("dates"), "history_caveat": history().get("caveat"),
            "reliability": [b for b in history().get("legs", []) if b["n"] >= 100],
            "pair_notes": pair_notes(), "scoreboard": scoreboard() or None}


def leg_key(c: Mapping[str, Any]) -> str:
    return "|".join(str(c.get(k)) for k in ("sport", "event_id", "player", "market", "side", "line"))


def _conflicts(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Two legs that repeat or fight each other. One leg per player; one game-line leg per game (a spread, a moneyline and an alternate
    on the same game largely repeat each other); opposite sides of the same market never."""
    if a["event_id"] != b["event_id"] or a["sport"] != b["sport"]:
        return False
    if a.get("player") or b.get("player"):
        return a.get("player") == b.get("player")
    return True  # two game-line legs in one game


# NFL stacks measured on games the file was not fitted on (findings_2026-12-25_sgp_file_on_unseen_games.md): a quarterback's passing
# yards with a teammate's receiving yards (rho +0.33) and passing attempts with receptions (+0.31). Everything else reads independent.
QB_STACKS = {("pass_yds", "reception_yds"): 0.33, ("pass_attempts", "receptions"): 0.31}
_MARKET_NAMES = {"passing yards": "pass_yds", "player_pass_yds": "pass_yds", "receiving yards": "reception_yds", "player_reception_yds": "reception_yds",
                 "player_rec_yds": "reception_yds", "passing attempts": "pass_attempts", "player_pass_attempts": "pass_attempts",
                 "receptions": "receptions", "player_receptions": "receptions"}


def _stack_market(c: Mapping[str, Any]) -> str:
    return _MARKET_NAMES.get(str(c.get("market") or "").strip().lower(), "")


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    lo, hi = -8.0, 8.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _phi(mid) < p else (lo, mid)
    return (lo + hi) / 2


def joint_two(pa: float, pb: float, rho: float) -> float:
    """P(both) for two yes/no legs whose underlying amounts move together with correlation rho (normal link, Owen-style numeric sum)."""
    a, b = _norm_ppf(1 - pa), _norm_ppf(1 - pb)
    n, lo, hi = 800, a, 8.0
    h = (hi - lo) / n
    sd = math.sqrt(1 - rho * rho)
    tot = 0.0
    for i in range(n + 1):
        x = lo + i * h
        w = 0.5 if i in (0, n) else 1.0
        tot += w * math.exp(-x * x / 2) / math.sqrt(2 * math.pi) * (1 - _phi((b - rho * x) / sd))
    return tot * h


def qb_stacks(legs: list[Mapping[str, Any]]) -> list[tuple[Mapping[str, Any], Mapping[str, Any], float]]:
    """NFL pairs in one game that the unseen-games check showed really move together: both over, the quarterback's passing leg with a
    teammate's receiving leg. Needs both teams known; if not, the pair is left independent."""
    out = []
    for i, a in enumerate(legs):
        for b in legs[i + 1:]:
            if a.get("sport") != "nfl" or a["sport"] != b.get("sport") or a["event_id"] != b["event_id"]:
                continue
            if a.get("side") not in ("over", "under") or a.get("side") != b.get("side") or not a.get("team") or a.get("team") != b.get("team"):  # both over was tested on unseen games; both under uses the same correlation by symmetry (NOT separately tested)
                continue
            for x, y in ((a, b), (b, a)):
                rho = QB_STACKS.get((_stack_market(x), _stack_market(y)))
                if rho:
                    out.append((x, y, rho))
    return out


def combined(legs: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Combined chance of a parlay. Legs in different games multiply. Legs in one game are multiplied too and labelled an ESTIMATE:
    the only pair measured to move together is the same player, same direction (not built here: one leg per player)."""
    p = 1.0
    pm = 1.0
    for leg in legs:
        p *= float(leg["our_p"])
        pm *= float(leg["p"])
    games: dict[tuple, int] = {}
    for leg in legs:
        games[(leg["sport"], leg["event_id"])] = games.get((leg["sport"], leg["event_id"]), 0) + 1
    same_game = sum(1 for n in games.values() if n > 1)
    stacks = []
    used: set[str] = set()
    for qb, rx, rho in qb_stacks(legs):
        if leg_key(qb) in used or leg_key(rx) in used:
            continue
        used |= {leg_key(qb), leg_key(rx)}
        pa, pb = float(qb["our_p"]), float(rx["our_p"])
        j = joint_two(pa, pb, rho)
        p *= j / (pa * pb)
        pma, pmb = float(qb["p"]), float(rx["p"])
        pm *= joint_two(pma, pmb, rho) / (pma * pmb)
        stacks.append({"legs": [qb.get("pick"), rx.get("pick")], "rho": rho, "joint": round(j, 4), "if_independent": round(pa * pb, 4),
                       "note": "Quarterback and his receiver: measured to help each other on games the file was not fitted on. "
                               "The book usually shaves its same-game price for this, so compare its price with the fair price shown."})
    books = {(leg.get("dk_fanatics") or {}).get("book") for leg in legs}
    price = None
    if legs and len(books) == 1 and None not in books:
        dec = 1.0
        for leg in legs:
            dec *= 1.0 / leg["dk_fanatics"]["break_even"]
        price = {"book": books.pop(), "decimal": round(dec, 3), "american": decimal_to_american_str(dec), "break_even": round(1 / dec, 4),
                 "note": "Legs multiplied at one book. A sportsbook's own same-game parlay price will differ." if same_game else
                         "Legs multiplied at one book; the book's own parlay price may differ."}
    return {"n_legs": len(legs), "chance": round(p, 4), "market_chance": round(pm, 4), "same_game_groups": same_game, "estimate": bool(same_game), "price": price, "stacks": stacks,
            "fair_price": (decimal_to_american_str(1 / p) if 0 < p < 1 else None)}


def decimal_to_american_str(dec: float) -> str:
    if dec >= 2:
        return f"+{round((dec - 1) * 100)}"
    return f"{round(-100 / (dec - 1))}"


# Sources that say "inactive/out" in a pre-game feed. ESPN's core roster `didNotPlay` flag is NOT one of them: on 2026-12-25 it marked Loveland, Gordon, Phillips
# and Banks inactive for Packers-Bears when the injury feed and the broadcast did not. Use team or league reports and ESPN's injury feed.
OUT_SOURCES_NOT_ALLOWED = frozenset({"espn_core_roster_didNotPlay"})


def resolve_out(reports: dict[str, set[str]]) -> dict[str, str]:
    """A player counts as OUT only when two allowed sources both list him; one source gives "unconfirmed". `reports` maps source name -> player keys."""
    seen: dict[str, set[str]] = {}
    for source, names in reports.items():
        if source in OUT_SOURCES_NOT_ALLOWED:
            continue
        for n in names:
            seen.setdefault(_player_key(n), set()).add(source)
    return {n: ("out" if len(src) >= 2 else "unconfirmed") for n, src in seen.items()}


def boosted_decimal(dec: float, boost: float) -> float:
    """A profit boost multiplies the PROFIT: (dec - 1) * (1 + boost) + 1."""
    return 1 + (dec - 1) * (1 + boost)


def boost_break_even_decimal(chance: float, boost: float) -> float:
    """Lowest decimal price BEFORE the boost at which the boosted ticket breaks even at this chance: 1 + (1/chance - 1) / (1 + boost).
    Compare it with the price shown before the boost; the price shown after the boost breaks even at 1/chance."""
    return 1 + (1 / chance - 1) / (1 + boost)


def recommend(picks: list[dict[str, Any]], *, n_games: int, legs_wanted: int | None = None) -> list[dict[str, Any]]:
    """A few ready-made parlays from the most likely legs: a safer 3-leg one, a longer 5-leg one and one at the reader's leg count.
    No two legs repeat or fight each other. With more than one game chosen, a game supplies at most one leg."""
    def build(n: int) -> list[dict[str, Any]]:
        chosen: list[dict[str, Any]] = []
        for c in sorted(picks, key=lambda x: (-x["our_p"], str(x["commence_time"]))):
            if any(_conflicts(c, x) for x in chosen):
                continue
            if n_games > 1 and any(c["event_id"] == x["event_id"] and c["sport"] == x["sport"] for x in chosen):
                continue
            chosen.append(c)
            if len(chosen) == n:
                break
        return chosen
    out = []
    seen = set()
    for label, n in (("Safer", 3), ("Longer", 5), ("Your length", legs_wanted)):
        if not n or n in seen:
            continue
        seen.add(n)
        legs = build(int(n))
        if len(legs) >= 2:
            out.append({"label": f"{label} ({len(legs)} legs)", "legs": legs, **combined(legs), **ticket_help(legs, picks, n_games)})
    return out


def ticket_help(legs: list[Mapping[str, Any]], picks: list[Mapping[str, Any]], n_games: int) -> dict[str, Any]:
    """What each extra leg costs, the weakest leg, and a swap for it (a higher-chance leg that fits with the rest)."""
    ordered = sorted(legs, key=lambda x: -x["p"])
    run, steps = 1.0, []
    for i, leg in enumerate(ordered, 1):
        run *= float(leg["p"])
        steps.append({"legs": i, "chance": round(run, 4), "added": leg.get("pick")})
    weakest = min(legs, key=lambda x: x["p"])
    rest = [x for x in legs if x is not weakest]
    swap = None
    keys = {leg_key(x) for x in legs}
    for c in sorted(picks, key=lambda x: -x["p"]):
        if leg_key(c) in keys or c["p"] <= weakest["p"]:
            continue
        if any(_conflicts(c, x) for x in rest):
            continue
        if n_games > 1 and any(c["event_id"] == x["event_id"] and c["sport"] == x["sport"] for x in rest):
            continue
        swap = c
        break
    return {"cost_per_leg": steps, "weakest": weakest.get("pick"), "weakest_chance": round(weakest["p"], 4),
            "swap": ({"pick": swap.get("pick"), "chance": round(swap["p"], 4), "matchup": swap.get("matchup"),
                      "new_ticket_chance": round(float(np_prod([x["p"] for x in rest])) * swap["p"], 4)} if swap else None)}


def np_prod(xs) -> float:
    r = 1.0
    for x in xs:
        r *= float(x)
    return r


def games_of(picks: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    by: dict[tuple, dict[str, Any]] = {}
    for c in picks:
        k = (c["sport"], c["event_id"])
        g = by.setdefault(k, {"sport": c["sport"], "event_id": c["event_id"], "matchup": c["matchup"],
                              "commence_time": c["commence_time"], "legs": 0})
        g["legs"] += 1
    return sorted(by.values(), key=lambda g: (str(g["commence_time"]), g["matchup"]))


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


# ------------------------------------------------------------------------------------------------------------- ticket log
TICKET_LOG_ENV = "SYNDICATE_MOST_LIKELY_TICKET_LOG"


def ticket_log_enabled() -> bool:
    import os

    return os.environ.get(TICKET_LOG_ENV, "on").strip().lower() not in ("off", "0", "false", "no")


def ticket_log_path(day: str) -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / MOST_LIKELY_SUBDIR / f"tickets_{day}.jsonl"


def log_tickets(recs: list[Mapping[str, Any]], *, now: datetime | None = None) -> int:
    """Append each recommended ticket ONCE (first sighting wins, so the price and chance are those when it was first shown) to a small JSONL the
    nightly grader (`scripts/grade_tickets.py`) reads. Best-effort: never raises. Returns tickets newly written."""
    if not ticket_log_enabled() or not recs:
        return 0
    import hashlib

    now = now or datetime.now(timezone.utc)
    day = now.strftime("%Y-%m-%d")
    try:
        path = ticket_log_path(day)
        path.parent.mkdir(parents=True, exist_ok=True)
        seen = set()
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    seen.add(json.loads(line)["id"])
                except Exception:
                    continue
        new = []
        for rec in recs:
            legs = [{k: leg.get(k) for k in ("sport", "event_id", "player", "market", "side", "line", "pick", "our_p", "p", "commence_time", "matchup")}
                    | {"price": (leg.get("dk_fanatics") or {}).get("price"), "book": (leg.get("dk_fanatics") or {}).get("book")} for leg in rec["legs"]]
            tid = hashlib.sha1("|".join(sorted(leg_key(leg) for leg in rec["legs"])).encode()).hexdigest()[:16]
            if tid in seen:
                continue
            seen.add(tid)
            new.append({"id": tid, "logged_at": now.isoformat(), "label": rec.get("label"), "n_legs": rec.get("n_legs"), "our_chance": rec.get("chance"),
                        "market_chance": rec.get("market_chance"), "same_game": bool(rec.get("same_game_groups")), "price": rec.get("price"), "legs": legs})
        # Hard cap: a day's file stops at 500 tickets or ~1 MB, whatever the page views do. It lives in its own `most_likely/` folder only.
        room = max(0, 500 - len(seen) + len(new))
        if path.exists() and path.stat().st_size > 1_000_000:
            room = 0
        new = new[:room]
        if new:
            with path.open("a", encoding="utf-8") as fh:
                for t in new:
                    fh.write(json.dumps(t, separators=(",", ":")) + "\n")
        return len(new)
    except Exception:
        return 0


# ---- injury warnings (NBA today) and tickets the reader placed -------------------------------------------------------------------------------
_INJ_CACHE: dict[str, Any] = {"t": 0.0, "map": {}}
INJ_FLAG = {"OUT": "Out", "DOUBTFUL": "Doubtful", "QUESTIONABLE": "Questionable", "DAY-TO-DAY": "Day-to-day", "PROBABLE": "Probable"}


def _player_key(name: str) -> str:
    import re
    import unicodedata

    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()


def nba_injury_map(now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """player key -> {status, injury, date, newly} from the latest daily snapshot in `nba_source/data/raw/injuries.csv`. `newly` = the status differs
    from the snapshot before it. Cached 10 minutes; a missing file means no flags (never an error)."""
    import csv
    import time

    if time.time() - _INJ_CACHE["t"] < 600 and _INJ_CACHE["map"]:
        return _INJ_CACHE["map"]
    out: dict[str, dict[str, Any]] = {}
    try:
        from syndicate.features.shared.refresh_state_store import data_root

        path = data_root() / "nba_source" / "data" / "raw" / "injuries.csv"
        if path.exists():
            by: dict[str, dict[str, dict[str, str]]] = {}
            with path.open(encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    by.setdefault(_player_key(r.get("player")), {})[r.get("date") or ""] = r
            newest = max((d for v in by.values() for d in v), default="")
            for k, snaps in by.items():
                days = sorted(snaps)
                last = snaps[days[-1]]
                if days[-1] < newest or str(last.get("status", "")).upper() not in INJ_FLAG:
                    continue
                prev = snaps[days[-2]] if len(days) > 1 else None
                out[k] = {"status": INJ_FLAG[str(last["status"]).upper()], "injury": last.get("injury"), "date": days[-1],
                          "newly": prev is None or str(prev.get("status", "")).upper() != str(last["status"]).upper(), "team": last.get("team")}
    except Exception:
        out = {}
    _INJ_CACHE.update({"t": time.time(), "map": out})
    return out


def attach_injuries(cands: list[dict[str, Any]]) -> None:
    inj = nba_injury_map()
    if not inj:
        return
    for c in cands:
        if c.get("sport") == "nba" and c.get("player"):
            f = inj.get(_player_key(c["player"]))
            if f:
                c["injury"] = f


PLACED_MAX_PER_DAY = 200


def log_placed(ticket: Mapping[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """The reader says "I placed this": the legs (as shown), stake and price they got. Appended to `<data_root>/most_likely/placed_<day>.jsonl` (capped at
    200 a day and 20 KB a ticket) so the result is graded into the record. Never touches anything but that folder."""
    now = now or datetime.now(timezone.utc)
    legs = [{k: l.get(k) for k in ("sport", "event_id", "player", "market", "side", "line", "pick", "p", "commence_time", "matchup")} for l in (ticket.get("legs") or [])[:12]]
    if len(legs) < 1:
        return {"ok": False, "error": "no legs"}
    rec = {"placed_at": now.isoformat(), "legs": legs, "stake": _num(ticket.get("stake")), "american_price": _num(ticket.get("american_price")),
           "book": str(ticket.get("book") or "")[:40], "note": str(ticket.get("note") or "")[:200]}
    line = json.dumps(rec, separators=(",", ":"))
    if len(line) > 20000:
        return {"ok": False, "error": "too large"}
    try:
        from syndicate.features.shared.refresh_state_store import data_root

        path = data_root() / MOST_LIKELY_SUBDIR / f"placed_{now.strftime('%Y-%m-%d')}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        n = len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0
        if n >= PLACED_MAX_PER_DAY:
            return {"ok": False, "error": "daily limit reached"}
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        return {"ok": True, "count_today": n + 1}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__}


