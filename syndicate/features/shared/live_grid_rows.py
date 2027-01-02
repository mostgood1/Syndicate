"""The live grid for ONE game, server side, for the single game page (display only). Its own module so the rail's `live_rail_rows.py` is not touched and is not imported here."""
from __future__ import annotations

from typing import Any, Mapping



def _is_live_game_row(card: Mapping[str, Any]) -> bool:
    """The rail's own row filter, restated here so no worker-reachable file imports the rail module (a rail load changes that module's names)."""
    if str(card.get("kind") or card.get("candidate_type") or "").strip().lower() != "game":
        return False
    return str(card.get("market_state") or "").strip().lower() == "live" or card.get("is_live") is True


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
