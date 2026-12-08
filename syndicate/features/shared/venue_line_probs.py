"""Kalshi and Polymarket probability per joined board line, in ONE artifact any surface can read.

Lane `portfolio-monitor` `[2026-12-08]`, unify item 3: the Bet slip and the cheat sheets should show what the
venues price each line at. Today that number exists only inside the two board joins in
`pipeline/portfolio_commit.py` (and in log lines). The grid's `kalshi` / `polymarket` cells carry only what
OddsAPI or the prop capture put there -- direct-feed GAME lines are deliberately kept out of `book_quotes`
(`odds_book_quotes.quote_rows_from_polymarket_matches`), so on 12-08 the NBA grid had kalshi cells on 140 rows
while the Kalshi join matched ~1,200.

`record_venue_line_probs(venue, report, selected_date)` is called after each join and replaces that venue's
section for the date. `venue_line_probs_for(row, selected_date)` is the reader: it keys a board / slip / sheet
row the same way and returns `{"kalshi": {...}, "polymarket": {...}}` with only the venues that priced it.

DEFAULT OFF (`SYNDICATE_VENUE_LINE_PROBS`): absent, record writes nothing and the reader returns `{}`.
Display only -- nothing that sizes, ranks or places a bet reads this artifact, so it is not a betting change.
Keyvalue-backed through `refresh_state_store` (the roles share it), like `kalshi_markets.json`.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

ENV = "SYNDICATE_VENUE_LINE_PROBS"
VENUES = ("kalshi", "polymarket")


def venue_line_probs_on() -> bool:
    return str(os.environ.get(ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def artifact_path(selected_date: str) -> Path:
    from syndicate.features.shared.refresh_state_store import reports_root

    return reports_root() / "intelligence" / "venue_line_probs" / f"{selected_date}.json"


def _norm(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _line(value: Any) -> str:
    try:
        line = float(value)
    except (TypeError, ValueError):
        return ""
    return "" if line != line else f"{line:g}"  # NaN (a moneyline row read from a frame) is "no line"


def _segment(row: Mapping[str, Any]) -> str:
    from syndicate.features.shared.kalshi_catalogue import segment_for_board_row

    return segment_for_board_row(row)


_PLAYER_MARKET_ALIASES = {"sog": "shots_on_goal"}


def _side(value: Any) -> str:
    side = _norm(value)
    return {"o": "over", "u": "under", "x": "draw", "tie": "draw"}.get(side, side)


def line_key(*, event_id: Any, market: Any, segment: str, line: Any, side: Any, player: Any = None,
             team: Any = None) -> str:
    """One string per bet: event | market | segment | line | side | player | team. Pure.

    `_alt` is dropped from the market (both joins key an alternate rung with its main line's market) and the
    full-game spellings collapse to `full` (MLB rows say `full_game`, the Kalshi series table says `full`)."""
    m = _norm(market).replace(" ", "_")
    if m.endswith("_alt"):
        m = m[: -len("_alt")]
    if _norm(player):
        # Player props are spelled per producer: the NHL board says `ASSISTS` / `SOG`, the joins say
        # `player_assists`; the NFL board says `Receiving Yards`. One stat, one key (replay 12-08: 362 Kalshi
        # NHL prop prices had no board row to land on before this).
        m = m[len("player_"):] if m.startswith("player_") else m
        m = _PLAYER_MARKET_ALIASES.get(m, m)
    seg = _norm(segment)
    seg = "full" if seg in {"", "full", "full_game", "game"} else seg
    return "|".join((_norm(event_id), m, seg, _line(line), _side(side), _norm(player), _norm(team)))


def row_key(row: Mapping[str, Any]) -> str:
    """The key of a board / slip / sheet row. `team` only for team-scoped markets (team totals)."""
    market = _norm(row.get("market"))
    team = row.get("team") if "team" in market else None
    return line_key(event_id=row.get("event_id"), market=market, segment=_segment(row), line=row.get("line"),
                    side=row.get("side"), player=row.get("player_name"), team=team)


def _american_to_probability(price: Any) -> float | None:
    try:
        p = float(price)
    except (TypeError, ValueError):
        return None
    if p == 0:
        return None
    return 100.0 / (p + 100.0) if p > 0 else -p / (-p + 100.0)


def _kalshi_entries(matches: list[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    from syndicate.features.shared.kalshi_catalogue import segment_for_series

    out: dict[str, dict[str, Any]] = {}
    for m in matches:
        market = _norm(m.get("market"))
        prob = m.get("kalshi_probability")
        prob = float(prob) if isinstance(prob, (int, float)) else _american_to_probability(m.get("kalshi_american"))
        if not market or prob is None:
            continue
        segment = segment_for_series(m.get("series"))
        if segment is None:
            # A segment-looking series we cannot place: labelling it `full` would show a half's price on the
            # full-game line, so it is left out.
            continue
        team = (m.get("board_team") or m.get("team")) if "team" in market else None
        key = line_key(event_id=m.get("board_event_id"), market=market, segment=segment, line=m.get("line"),
                       side=m.get("board_side"), player=m.get("player_name"), team=team)
        out[key] = {"prob": round(prob, 4), "american": m.get("kalshi_american"), "contract": m.get("ticker"),
                    "venue_side": m.get("kalshi_side")}
    return out


def _polymarket_entries(matches: list[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for m in matches:
        market = _norm(m.get("board_market") or m.get("market"))
        prob = m.get("polymarket_probability")
        prob = float(prob) if isinstance(prob, (int, float)) else _american_to_probability(m.get("polymarket_american"))
        if not market or prob is None:
            continue
        team = m.get("team") if "team" in market else None
        key = line_key(event_id=m.get("event_id"), market=market, segment=_segment(m), line=m.get("line"),
                       side=m.get("side"), player=m.get("player_name"), team=team)
        out[key] = {"prob": round(prob, 4), "american": m.get("polymarket_american"),
                    "contract": m.get("polymarket_slug")}
    return out


def record_venue_line_probs(venue: str, report: Mapping[str, Any] | None, selected_date: Any) -> int | None:
    """Replace `venue`'s section of the date's artifact with this join's matches. Returns entries written,
    None when off or nothing to do. Never raises: this is display data, committing is the product."""
    if not venue_line_probs_on() or venue not in VENUES or not selected_date:
        return None
    try:
        matches = [m for m in ((report or {}).get("matches") or []) if isinstance(m, Mapping)]
        entries = _kalshi_entries(matches) if venue == "kalshi" else _polymarket_entries(matches)
        from syndicate.features.shared.refresh_state_store import read_json_file, write_json_file

        path = artifact_path(str(selected_date))
        doc = read_json_file(path) or {}
        if not isinstance(doc, dict):
            doc = {}
        doc[venue] = entries
        stamps = dict(doc.get("venue_updated_at") or {})
        stamps[venue] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        doc["venue_updated_at"] = stamps
        doc["date"] = str(selected_date)
        started = time.monotonic()
        write_json_file(path, doc)
        print(f"[venue_line_probs] RECORDED venue={venue} date={selected_date} entries={len(entries)} "
              f"matches={len(matches)} write_s={round(time.monotonic() - started, 2)}", flush=True)
        return len(entries)
    except Exception as exc:  # noqa: BLE001
        print(f"[venue_line_probs] RECORD_FAILED venue={venue} {type(exc).__name__}: {exc}", flush=True)
        return None


def read_venue_line_probs(selected_date: Any) -> dict[str, Any]:
    if not venue_line_probs_on() or not selected_date:
        return {}
    try:
        from syndicate.features.shared.refresh_state_store import read_json_file

        doc = read_json_file(artifact_path(str(selected_date)))
        return doc if isinstance(doc, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def venue_line_probs_for(row: Mapping[str, Any], selected_date: Any = None, *,
                         doc: Mapping[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """`{"kalshi": {prob, american, contract, at}, "polymarket": {...}}` for this row, only venues that priced
    it. Pass `doc` (from `read_venue_line_probs`) when looking up many rows."""
    if doc is None:
        doc = read_venue_line_probs(selected_date)
    if not doc:
        return {}
    key = row_key(row)
    stamps = doc.get("venue_updated_at") or {}
    out: dict[str, dict[str, Any]] = {}
    for venue in VENUES:
        hit = (doc.get(venue) or {}).get(key)
        if isinstance(hit, Mapping):
            out[venue] = {**hit, "at": stamps.get(venue)}
    return out
