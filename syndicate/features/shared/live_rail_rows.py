"""The games rail's live lines, between whole-board polls (todo #803, lane live-rail-fast-poll).

WHY. The rail reads its live game-line rows off the board, and the page re-fetches the whole board every 60 s
(~5-6 MB compressed). A live price reaches the board every ~90 s now (the live-first book-grid round,
`8553a38cc`), so the 60 s poll added ~30 s on average, up to 60 s, before the rail showed it -- and the user's
complaint was "by the time I see the edge its already gone".

WHAT. Today's live GAME-LINE rows from the book-grid in-play overlay, built exactly as the board builds them
(`pipeline.intelligence_state._merge_inplay_overlay` + `_layer2_fallback_recommendations` + the board contract),
trimmed to the fields the rail reads. Small enough to poll every ~15 s. The page swaps these rows in by the
server merge's own identity (game, market, segment, player -- `inplay_overlay_identity`), and only for identities
the board already shows; anything new waits for the next whole-board poll.

WEB-SAFE: reads the worker's overlay artifacts and the scoreboard the board path already reads. No simulation,
no grid build. Never raises: a failure returns no rows and the reason, and the rail keeps the board's rows.

Off switch: SYNDICATE_LIVE_RAIL_FAST_POLL=off -> `enabled: false`, and the page stops polling.
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Any, Mapping

FLAG = "SYNDICATE_LIVE_RAIL_FAST_POLL"

# What the rail reads off a row (`intelligence.html`, LIVE RAIL LINES + gameKey / displayMatchup), and nothing else.
ROW_FIELDS = (
    "kind", "candidate_type", "market_state", "is_live", "lane", "market", "market_type", "segment",
    "segment_label", "line", "side", "odds", "live_model_probability", "live_total", "live_total_basis",
    "live_total_sim", "model_edge_pct", "live_aware",
    "book_age_seconds", "price_grid_generated_at", "team", "display_name", "home_key", "away_key", "home_team",
    "away_team", "matchup", "sport", "sport_slug", "event_id", "game_id", "gamePk", "player_name",
    "game_date", "commence_time", "source", "source_board_date",
    # todo #847 (lane cell-calibration-847): the per-cell calibrated live probability the flag test reads when
    # `SYNDICATE_CELL_CALIBRATION_RAIL` is on; absent on the row otherwise.
    "live_model_probability_cal", "live_cal_k", "live_cal_cell",
    # Lane product-optimization-program (Amyn 12-08 "yes to both"): seconds the sim's game state leads this row's
    # quote, stamped by the join with SYNDICATE_LIVE_GREEN_FRESH_QUOTE on; the rail's green needs <= 0.
    "quote_state_lead_s",
)
QUOTE_FIELDS = ("fair_probability", "fair_consensus_prob", "books_quoting", "book_age_seconds", "bookmaker",
                "quote_seen_age_seconds")


def live_rail_fast_poll_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(FLAG) or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _is_live_game_row(card: Mapping[str, Any]) -> bool:
    if str(card.get("kind") or card.get("candidate_type") or "").strip().lower() != "game":
        return False
    return str(card.get("market_state") or "").strip().lower() == "live" or card.get("is_live") is True


def trim_row(card: Mapping[str, Any]) -> dict[str, Any]:
    row = {key: card[key] for key in ROW_FIELDS if key in card}
    quote = card.get("quote")
    if isinstance(quote, Mapping):
        row["quote"] = {key: quote[key] for key in QUOTE_FIELDS if key in quote}
        # DISPLAY ONLY (Amyn 2026-12-29, "Fanatics is my PRIMARY book"): Fanatics's price at THIS row's line, lifted out of `book_prices`
        # before the wire drops it. `None` = book_prices present and Fanatics not in it ("no Fanatics line at this number"); the key is
        # absent when the card carries no `book_prices` at all, so the page says nothing rather than something false.
        prices = quote.get("book_prices")
        if isinstance(prices, Mapping):
            row["quote"]["fanatics_price"] = prices.get("fanatics")
            # Same rule for DraftKings, second after Fanatics (display only): None = no DraftKings line at this number.
            row["quote"]["draftkings_price"] = prices.get("draftkings")
    # DISPLAY ONLY (Amyn 2026-12-30, Creighton-Seton Hall: "ours 69%" came from a sim run on 28-25 when the game was 28-33): the score,
    # period, clock and time of the RE-SIM RUN this row's number came from, so the page can say "the score has moved since" instead of
    # showing an old run as current. Absent when the row carries no run state (every non-college-basketball row today).
    lg = card.get("live_gameline")
    if isinstance(lg, Mapping):
        run = {"as_of": lg.get("as_of"), "home": lg.get("state_home_score"), "away": lg.get("state_away_score"),
               "period": lg.get("state_period"), "clock_s": lg.get("state_clock_seconds")}
        if any(v is not None for v in run.values()):
            row["live_run"] = run
    return row


def board_cards_from_overlay(date_str: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """This date's in-play overlay GAME cards, through the same per-card steps the board path runs
    (`_merge_inplay_overlay`) and the same board contract.

    NOT the board path's scoreboard restate + decided-market prune (`_refresh_layer2_live_state`,
    `_prune_decided_layer2_cards`), deliberately. Measured on the fleet 2026-11-14: the restate is 4.5 s when its
    30 s scoreboard cache is cold (a gunicorn worker blocked that long, every other 15 s poll), against 30-50 ms
    for the whole endpoint warm. It is not needed here: every overlay game card already carries
    `market_state: live` (163 of 163, 22:5xZ), the rail decides a game's liveness and a settled interval from the
    scoreboard chip, and the page only swaps in rows for identities the board already shows.
    """
    from pipeline.intelligence_state import (
        _backfill_layer2_board_columns,
        _normalize_card_edge_units,
        _promote_board_contract_cards,
    )
    from syndicate.features.intelligence_board import build_intelligence_board_contract
    from syndicate.features.shared.book_grid_artifact import inplay_overlay_cards
    from syndicate.features.shared.intelligence_contracts import resolve_candidate_game_date

    overlay, report = inplay_overlay_cards(date_str)
    cards: list[dict[str, Any]] = []
    for card in overlay:
        if str(card.get("kind") or card.get("candidate_type") or "").strip().lower() != "game":
            continue
        tagged = dict(card)
        tagged["game_date"] = resolve_candidate_game_date(tagged, fallback=date_str)
        tagged["source_board_date"] = date_str
        tagged.setdefault("sport", tagged.get("sport_slug"))
        _normalize_card_edge_units(tagged)
        _backfill_layer2_board_columns(tagged)
        cards.append(tagged)
    if not cards:
        return [], report
    contract = build_intelligence_board_contract({"recommendations": cards})
    promoted = _promote_board_contract_cards({"board_contract": contract})
    return [dict(item) for item in promoted.get("top_opportunities") or [] if isinstance(item, Mapping)], report


# BOOK LINES (display only, Amyn 2026-12-30: "Fanatics now shows 157.5 -135"). The rail row carries one price per book at the row's OWN number,
# so it cannot say which number a book is showing now or how recently we saw it. The grid has that per book (`cells[book][side]`: line, price,
# `seen_age_seconds`, `stale`). WEB-SIDE and bounded: only sports that have a live overlay card, only live full-game totals and spreads, only
# Fanatics and DraftKings, only cells that are not stale and were seen within 10 minutes of the grid's build; one small index per sport, rebuilt
# only when the grid file changes AND the last build is older than BOOK_LINES_MIN_REBUILD_SECONDS. Off: SYNDICATE_LIVE_RAIL_BOOK_LINES=off.
BOOK_LINES_BOOKS = ("fanatics", "draftkings")
BOOK_LINES_MIN_REBUILD_SECONDS = 20.0
BOOK_LINES_MAX_SEEN_SECONDS = 600.0
_BOOK_LINES_CACHE: dict[str, tuple[Any, float, dict[str, Any], str | None]] = {}


def book_lines_enabled(env: Mapping[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    return str(source.get("SYNDICATE_LIVE_RAIL_BOOK_LINES") or "").strip().lower() not in {"off", "0", "false", "no", "disabled"}


def compact_book_lines(grid: Mapping[str, Any]) -> dict[str, Any]:
    """{event_id: {market: {book: [{"line": grid row line, "sides": {side: {"p": price, "l": that side's line, "s": seen seconds at build}}}]}}}"""
    out: dict[str, Any] = {}
    for row in grid.get("rows") or []:
        if not isinstance(row, Mapping) or row.get("segment") != "full" or row.get("market") not in ("totals", "spreads"):
            continue
        if str(((row.get("game") or {}).get("state")) or "").strip().lower() != "live":
            continue
        event_id = str(row.get("event_id") or "")
        cells = row.get("cells") or {}
        if not event_id or not isinstance(cells, Mapping):
            continue
        for book in BOOK_LINES_BOOKS:
            sides: dict[str, Any] = {}
            for side, cell in (cells.get(book) or {}).items():
                if not isinstance(cell, Mapping) or cell.get("stale") or cell.get("price") is None:
                    continue
                try:
                    seen = float(cell.get("seen_age_seconds"))
                    price = int(round(float(cell["price"])))
                except (TypeError, ValueError):
                    continue
                if seen > BOOK_LINES_MAX_SEEN_SECONDS:
                    continue
                sides[str(side)] = {"p": price, "l": cell.get("line"), "s": round(seen, 1)}
            if sides:
                out.setdefault(event_id, {}).setdefault(str(row["market"]), {}).setdefault(book, []).append({"line": row.get("line"), "sides": sides})
    return out


def _book_lines_for_sport(sport: str, date_str: str) -> tuple[dict[str, Any], str | None]:
    from syndicate.features.shared.book_grid_artifact import book_grid_artifact_path, read_book_grid_artifact

    path = book_grid_artifact_path(sport, date_str)
    try:
        stat = path.stat()
    except OSError:
        return {}, None
    key = f"{sport}|{date_str}"
    stamp = (stat.st_mtime_ns, stat.st_size)
    cached = _BOOK_LINES_CACHE.get(key)
    now = time.monotonic()
    if cached and (cached[0] == stamp or now - cached[1] < BOOK_LINES_MIN_REBUILD_SECONDS):
        return cached[2], cached[3]
    grid = read_book_grid_artifact(sport, date_str)
    if not grid:
        return (cached[2], cached[3]) if cached else ({}, None)
    index = compact_book_lines(grid)
    generated = grid.get("generated_at")
    _BOOK_LINES_CACHE[key] = (stamp, now, index, str(generated) if generated else None)
    return index, (str(generated) if generated else None)


def book_lines_for_rows(rows: list[Mapping[str, Any]], date_str: str, *, now: datetime | None = None) -> dict[str, Any]:
    """`{"book_lines": {event_id: ...}, "book_lines_read_at": ...}` for the sports these rows are in; seen seconds are moved to `now`."""
    now = now or datetime.now(timezone.utc)
    sports = sorted({str(r.get("sport_slug") or r.get("sport") or "").strip().lower() for r in rows} - {""})
    wanted = {str(r.get("event_id") or "") for r in rows} - {""}
    merged: dict[str, Any] = {}
    for sport in sports:
        index, generated = _book_lines_for_sport(sport, date_str)
        try:
            lag = max(0.0, (now - datetime.fromisoformat(str(generated).replace("Z", "+00:00"))).total_seconds()) if generated else 0.0
        except ValueError:
            lag = 0.0
        for event_id, markets in index.items():
            if event_id not in wanted:
                continue
            moved: dict[str, Any] = {}
            for market, books in markets.items():
                moved[market] = {
                    book: [{"line": e["line"], "sides": {sd: {**c, "s": round(c["s"] + lag, 1)} for sd, c in e["sides"].items()}} for e in entries]
                    for book, entries in books.items()
                }
            merged[event_id] = moved
    return merged


LEDGER_TAIL_BYTES = 1_500_000
_LEDGER_CACHE: dict[str, tuple[tuple[int, int], dict[str, dict[str, Any]]]] = {}


def _latest_runs_for_sport(sport: str, date_str: str) -> dict[str, dict[str, Any]]:
    """`{event_id: run}` from the tail of today's live-gameline ledger: the newest re-sim run of each game, with the score, period,
    clock and time of the state it was simulated from. Cached per file by (mtime, size). Never raises."""
    import json

    from syndicate.features.shared.live_gameline_ledger import ledger_path

    try:
        path = ledger_path(sport, date_str)
        stat = path.stat()
    except Exception:  # noqa: BLE001 -- no ledger for this sport/date: no runs
        return {}
    signature = (int(stat.st_mtime_ns), int(stat.st_size))
    cached = _LEDGER_CACHE.get(str(path))
    if cached is not None and cached[0] == signature:
        return cached[1]
    runs: dict[str, dict[str, Any]] = {}
    try:
        with path.open("rb") as handle:
            start = max(0, stat.st_size - LEDGER_TAIL_BYTES)
            handle.seek(start)
            raw = handle.read()
        lines = raw.split(b"\n")
        if start:
            lines = lines[1:]  # the first line of a tail read is cut
        for line in lines:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict) or rec.get("state_home_score") is None or rec.get("state_away_score") is None:
                continue
            key = str(rec.get("event_id") or rec.get("game_pk") or "").strip()
            if not key:
                continue
            runs[key] = {
                "as_of": rec.get("live_state_as_of") or rec.get("recorded_at"),
                "home": rec.get("state_home_score"), "away": rec.get("state_away_score"),
                "period": rec.get("state_period"), "clock_s": rec.get("state_clock_seconds"),
                "total_mean": rec.get("model_total_mean"), "home_win_prob": rec.get("model_home_win_prob"),
                "from": "ledger",
            }
    except Exception:  # noqa: BLE001
        return {}
    _LEDGER_CACHE[str(path)] = (signature, runs)
    return runs


def fill_live_runs(rows: list[dict[str, Any]], date_str: str) -> int:
    """DISPLAY ONLY (Amyn 2026-12-30). The in-play overlay cards carry no `live_gameline`, so the 15-second rows had no `live_run` and the
    page could never say "the score has moved since the run" after its first poll (measured 2026-12-30 23:17Z: 0 of 295 rows). Give each
    row lacking one the newest run of its own game from the ledger. Returns how many rows got one. Never raises."""
    filled = 0
    try:
        by_sport: dict[str, dict[str, dict[str, Any]]] = {}
        for row in rows:
            if row.get("live_run"):
                continue
            sport = str(row.get("sport_slug") or row.get("sport") or "").strip().lower()
            key = str(row.get("event_id") or row.get("game_id") or row.get("gamePk") or "").strip()
            if not sport or not key:
                continue
            if sport not in by_sport:
                by_sport[sport] = _latest_runs_for_sport(sport, date_str)
            run = by_sport[sport].get(key)
            if run:
                row["live_run"] = dict(run)
                filled += 1
    except Exception:  # noqa: BLE001
        return filled
    return filled


def live_rail_payload(date_str: str, *, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The endpoint's body. Never raises."""
    started = time.perf_counter()
    body: dict[str, Any] = {
        "ok": True,
        "enabled": live_rail_fast_poll_enabled(env),
        "date": date_str,
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rows": [],
    }
    if not body["enabled"]:
        return body
    try:
        cards, report = board_cards_from_overlay(date_str)
        body["rows"] = [trim_row(card) for card in cards if _is_live_game_row(card)]
        fill_live_runs(body["rows"], date_str)
        # Lane live-state-freshness-guard (LOAN from ncaab-total-overprojection): stamp `live_stale_hold` on every row
        # of a game whose re-sim state is stale against the line now (display only; `live_stale_hold.py`). The page
        # draws no green box on a held row. Off: SYNDICATE_LIVE_RAIL_STALE_HOLD=off.
        from syndicate.features.shared.live_stale_hold import apply_holds

        body["stale_hold"] = apply_holds(body["rows"])
        if book_lines_enabled(env):
            try:
                body["book_lines"] = book_lines_for_rows(body["rows"], date_str)
            except Exception:  # noqa: BLE001 -- display only: the card falls back to the consensus main
                body["book_lines"] = None
        body["newest_written_at"] = report.get("newest_written_at")
        body["sports"] = report.get("sports")
    except Exception as exc:  # noqa: BLE001 -- the rail keeps the board's rows
        body["ok"] = False
        body["error"] = type(exc).__name__
    body["elapsed_ms"] = round((time.perf_counter() - started) * 1000)
    return body


def live_grid_rows(rows: list[Mapping[str, Any]], chip: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The live grid for ONE game, server side (display only): per live game-line row, OURS, the BOOK's number with its NAME and the AGE of that quote, Fanatics first.

    `rows` are `trim_row` rows (the `/api/board/live-rail` body); `chip` names the game (`event_id` / `game_id`, or `home_key` + `away_key`). Only the four facts the game page shows
    are returned. The rail's flags, tiers and greens stay with the rail: nothing here marks a row as an edge or a pick."""
    ids = {str(chip.get(k)) for k in ("event_id", "game_id") if chip.get(k)}
    keys = {str(chip.get("home_key") or ""), str(chip.get("away_key") or "")} - {""}
    out: list[dict[str, Any]] = []
    for r in rows:
        if not _is_live_game_row(r):
            continue
        mine = (str(r.get("event_id")) in ids or str(r.get("game_id")) in ids) if ids else ({str(r.get("home_key") or ""), str(r.get("away_key") or "")} >= keys and bool(keys))
        if not mine:
            continue
        q = r.get("quote") or {}
        fan = q.get("fanatics_price")
        book, price = ("Fanatics", fan) if fan is not None else (str(q.get("bookmaker") or "").replace("_", " ").title() or None, r.get("odds"))
        market = str(r.get("market") or r.get("market_type") or "")
        ours = r.get("live_total") if market.startswith("total") else r.get("live_model_probability")
        age = r.get("book_age_seconds", q.get("book_age_seconds"))
        out.append({"market": market, "segment": r.get("segment"), "side": r.get("side"), "line": r.get("line"), "ours": ours,
                    "ours_kind": "total" if market.startswith("total") else "win chance", "book": book, "price": price, "changed_age_s": age})
    out.sort(key=lambda x: (0 if x["segment"] in (None, "full") else 1, x["market"], 0 if x["book"] == "Fanatics" else 1))
    return out
