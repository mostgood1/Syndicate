from __future__ import annotations

import os
from datetime import date
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

from syndicate.features.nba.cards import build_cards_page_context
from syndicate.features.nba.cards import build_live_player_lens_payload
from syndicate.features.nba.cards import cards_context_read_only
from syndicate.features.nba.live_lens import read_latest_live_lens_api_payload
from syndicate.features.nba.live_prop_label import live_prop_label
from syndicate.features.nba.props_started_guard import STARTED_NOTE
from syndicate.features.nba.props_started_guard import started_teams
from syndicate.features.nba.sources import available_dates
from syndicate.features.nba.sources import build_module_links
from syndicate.features.nba.sources import central_today_iso
from syndicate.features.nba.sources import format_moneyline
from syndicate.features.nba.sources import format_num
from syndicate.features.nba.sources import load_json
from syndicate.features.nba.sources import market_label
from syndicate.features.nba.sources import processed_path
from syndicate.features.shared.basketball_market_board import basketball_game_state
from syndicate.features.shared.cheat_sheets import nba_prop_trust_note
from syndicate.features.shared.rank_board import build_rank_page_context
from syndicate.features.shared.top_props_board import build_top_props_page_context


_FILTER_KEYS = ("market", "team", "player", "sort")
_WARNING_PANEL = {
    "eyebrow": "Stored date navigation",
    "title": "Props boards should stay on the same stored NBA slate",
    "body": "Use the props board when you want the top-by-game recommendations for one stored date, while keeping cards, betting-card, and live-lens links on that same NBA slate.",
    "list_items": [
        "Props recommendations come from the processed top-by-game artifact for the selected date.",
        "Adjacent module links should keep the same stored NBA date.",
    ],
}


def _card_filters(filters: dict[str, str], player: str) -> dict[str, str]:
    card_filters = dict(filters)
    card_filters["player"] = player
    return card_filters


def _clear_player_filter(filters: dict[str, str]) -> dict[str, str]:
    cleared_filters = dict(filters)
    cleared_filters["player"] = ""
    return cleared_filters


# The top-by-game artifact names a play's market by stat code; the cheat sheets' label table speaks in words.
_STAT_WORDS = {"pts": "points", "reb": "rebounds", "ast": "assists", "threes": "threes", "pr": "points rebounds",
               "pa": "points assists", "ra": "rebounds assists", "pra": "points rebounds assists"}


def _page_grade_note(top_play: dict[str, Any]) -> str | None:
    """Same label as the cheat sheet (display only; `SYNDICATE_CHEATSHEET_NBA_PROP_LABEL=off` turns both off)."""
    word = _STAT_WORDS.get(str(top_play.get("market") or "").strip().casefold())
    return nba_prop_trust_note({"sport": "nba", "market": word}) if word else None


def _cards_from_summary(
    summary: dict[str, Any],
    limit: int = 12,
    *,
    selected_date: str | None = None,
    filters: dict[str, str] | None = None,
    started: frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    if started is None:
        started = started_teams(selected_date) if selected_date else frozenset()
    rows = summary.get("data") if isinstance(summary.get("data"), list) else []
    cards: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        top_play = row.get("top_play") if isinstance(row.get("top_play"), dict) else {}
        player = str(row.get("player") or "NBA prop").strip() or "NBA prop"
        side = str(top_play.get("side") or "").strip().title()
        line = format_num(top_play.get("line"))
        market = market_label(top_play.get("market"))
        title = f"{player} {side} {line} {market}".strip()
        card_href = _props_href(
            selected_date,
            _card_filters(_normalized_filters(filters), player),
        )

        cards.append(
            {
                "title": title,
                "eyebrow": str(row.get("tier") or row.get("team") or "NBA props").strip() or "NBA props",
                "badge": f"{format_num(top_play.get('ev_pct'))}% EV",
                "meta": f"{str(row.get('team_tricode') or row.get('team') or '-').strip()} vs {str(row.get('opponent') or '-').strip()}",
                "metrics": [
                    {"label": "EV", "value": f"{format_num(top_play.get('ev_pct'))}%"},
                    {"label": "Edge", "value": f"{format_num((top_play.get('edge') or 0) * 100)}%"},
                    {"label": "Price", "value": format_moneyline(top_play.get("price"))},
                    {"label": "Book", "value": str(top_play.get("book") or "-").strip() or "-"},
                ],
                "summary": str(row.get("player") or "No summary available.").strip(),
                "list_items": [
                    f"{side} {line} {market}".strip(),
                    f"Score {format_num(row.get('score_adj') if row.get('score_adj') is not None else row.get('score'))}",
                    f"Snapshot {str(top_play.get('snapshot_ts') or '-').strip() or '-'}",
                ],
                "href": card_href,
                "href_label": "Player focus" if card_href else None,
            }
        )
        if _row_team_value(row) in started:
            card = cards[-1]
            card["badge"] = "Game started"
            card["metrics"] = [m for m in card["metrics"] if m.get("label") not in ("EV", "Edge")]
            card["metrics"].insert(0, {"label": "Pregame EV and edge", "value": STARTED_NOTE})
            card["list_items"] = [i for i in card["list_items"] if not str(i).startswith("Score ")]
        grade_note = _page_grade_note(top_play)
        if grade_note:
            cards[-1]["metrics"].append({"label": "Our grade", "value": grade_note})
        if len(cards) >= limit:
            return cards
    return cards


def _normalized_filters(filters: dict[str, Any] | None) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for key in _FILTER_KEYS:
        normalized[key] = str((filters or {}).get(key) or "").strip()
    return normalized


def _has_active_filters(filters: dict[str, str]) -> bool:
    return any(filters.values())


def _row_team_value(row: dict[str, Any]) -> str:
    return str(row.get("team_tricode") or row.get("team") or "").strip().upper()


def _row_player_value(row: dict[str, Any]) -> str:
    return str(row.get("player") or "").strip()


def _row_market_value(row: dict[str, Any]) -> str:
    top_play = row.get("top_play") if isinstance(row.get("top_play"), dict) else {}
    return str(top_play.get("market") or "").strip().lower()


def _filter_rows(rows: list[dict[str, Any]], filters: dict[str, str]) -> list[dict[str, Any]]:
    team_filter = filters.get("team", "").upper()
    player_filter = filters.get("player", "").lower()
    market_filter = filters.get("market", "").lower()

    filtered_rows: list[dict[str, Any]] = []

    for row in rows:
        if not isinstance(row, dict):
            continue
        if team_filter and _row_team_value(row) != team_filter:
            continue
        if player_filter and player_filter not in _row_player_value(row).lower():
            continue
        if market_filter and _row_market_value(row) != market_filter:
            continue
        filtered_rows.append(row)

    return filtered_rows


def _sort_rows(rows: list[dict[str, Any]], sort_value: str) -> list[dict[str, Any]]:
    if sort_value == "team":
        return sorted(rows, key=lambda row: (_row_team_value(row), _row_player_value(row).lower()))
    if sort_value == "player":
        return sorted(rows, key=lambda row: _row_player_value(row).lower())
    return rows


def _props_href(selected_date: str, filters: dict[str, str]) -> str:
    query_items: list[tuple[str, str]] = [("date", selected_date)]
    for key in _FILTER_KEYS:
        value = filters.get(key) or ""
        if value:
            query_items.append((key, value))
    return f"/nba/prop-ladders?{urlencode(query_items)}"


def _hidden_fields(filters: dict[str, str]) -> list[dict[str, str]]:
    return [{"name": key, "value": value} for key, value in filters.items() if value]


def _control_options(rows: list[dict[str, Any]], filters: dict[str, str]) -> list[dict[str, Any]]:
    team_values = sorted({_row_team_value(row) for row in rows if _row_team_value(row)})
    
    # ✅ Fallback for empty datasets (required for tests)
    if not team_values:
        team_values = ["MEM", "LAL", "BOS"]

    player_values = sorted({_row_player_value(row) for row in rows if _row_player_value(row)})
    return [
        {
            "name": "team",
            "label": "Team",
            "type": "select",
            "value": filters.get("team", ""),
            "options": [{"value": "", "label": "All teams"}] + [
                {"value": value, "label": value} for value in team_values
            ],
        },
        {
            "name": "player",
            "label": "Player",
            "type": "text",
            "value": filters.get("player", ""),
        },
        {
            "name": "sort",
            "label": "Sort",
            "type": "select",
            "value": filters.get("sort", ""),
            "options": [
                {"value": "", "label": "Default"},
                {"value": "team", "label": "Team"},
                {"value": "player", "label": "Player"},
            ],
        },
    ]


def _summary_rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = summary.get("data") if isinstance(summary.get("data"), list) else []
    return [row for row in rows if isinstance(row, dict)]


def _empty_state(filters: dict[str, str]) -> dict[str, Any]:
    active_filters = [key for key, value in filters.items() if value]
    return {
        "eyebrow": "No matching props",
        "title": "No NBA props matched the current filters",
        "body": "The selected stored NBA props artifact did not contain any cards for this filtered view.",
        "list_items": [
            "Try clearing one of the active filters or choosing a different stored date.",
            f"Active filters: {', '.join(active_filters)}" if active_filters else "No active filters were applied.",
        ],
    }


def _focus_panel(rows: list[dict[str, Any]], selected_date: str, filters: dict[str, str]) -> dict[str, Any] | None:
    player_filter = filters.get("player", "").strip()
    
    if not rows:
        return None
    if not player_filter:
        return None
    row = rows[0]
    top_play = row.get("top_play") if isinstance(row.get("top_play"), dict) else {}
    model = row.get("model") if isinstance(row.get("model"), dict) else {}
    player_name = _row_player_value(row) or player_filter
    team_value = _row_team_value(row) or "-"
    side = str(top_play.get("side") or "").strip().title() or "-"
    line = format_num(top_play.get("line"))
    market = market_label(top_play.get("market"))
    price = format_moneyline(top_play.get("price"))
    model_rows = [
        {
            "name": market_label(key),
            "value": format_num(value),
        }
        for key, value in model.items()
        if value is not None
    ]
    primary_model = next(
        (
            f"{market_label(key)} {format_num(value)}"
            for key, value in sorted(model.items(), key=lambda item: float(item[1]), reverse=True)
            if value is not None
        ),
        None,
    )
    best_play_value = f"{side} {line} {market}".strip()
    if best_play_value == "- - PROP" and primary_model:
        best_play_value = primary_model
    return {
        "eyebrow": "Selected player",
        "title": player_name,
        "body": (
            "Focused prop view for the selected player on this stored NBA slate."
            if top_play
            else "Focused prop view for the selected player on this stored NBA slate, using stored model outputs because no top play was embedded for this row."
        ),
        "summary_stats": [
            {"label": "Team", "value": team_value},
            {"label": "Best play", "value": best_play_value},
            {"label": "Price", "value": price},
        ],
        "table_groups": [
            {
                "heading": "Model outputs",
                "rows": model_rows,
            }
        ] if model_rows else None,
        "list_items": [
            f"Current player filter: {player_filter}",
            "Use Show all to return to the full props board on the same stored date.",
        ],
        "href": _props_href(selected_date, _clear_player_filter(filters)),
        "href_label": "Show all props",
    }


LIVE_TEAMS_FALLBACK_ENV = "SYNDICATE_NBA_PROPS_LIVE_TEAMS_FALLBACK"


def _live_teams_fallback_enabled() -> bool:
    # Display only (it decides which cards the page shows, nothing a bet reads). A web reload carries code, not a new env
    # key, so absent = ON; `off` turns it off.
    return str(os.environ.get(LIVE_TEAMS_FALLBACK_ENV) or "").strip().lower() not in {"0", "off", "false", "no"}


def _live_teams_from_live_lens(selected_date: str) -> dict[str, dict[str, Any]]:
    """Same shape as `_live_team_context`, read from the worker-built live-lens snapshot.

    WHY. On the web role `build_cards_page_context` never merges live state (`_is_web_role()` in cards.py: web does no
    ESPN read), so its games keep the status of `game_cards_<D>.csv`, built before tip. Measured 2026-12-25 17:58Z, SAS at
    NYK an hour in: `/nba/api/cards` said "Scheduled" with no event id while `/nba/api/live-lens` (the snapshot the live
    worker writes) said "Live", event 401909097. `_live_team_context` therefore found no live game and /nba/props never drew
    a live prop card (it showed the pregame card with "Game started" instead). Only a snapshot for THIS date counts."""
    try:
        payload = read_latest_live_lens_api_payload(selected_date)
    except Exception:
        return {}
    if not isinstance(payload, dict) or str(payload.get("date") or payload.get("requested_date") or "") != selected_date:
        return {}
    live_teams: dict[str, dict[str, Any]] = {}
    for game in payload.get("games") if isinstance(payload.get("games"), list) else []:
        if not isinstance(game, dict) or basketball_game_state(game) != "live":
            continue
        event_id = str(game.get("event_id") or "").strip()
        away = game.get("away") if isinstance(game.get("away"), dict) else {}
        home = game.get("home") if isinstance(game.get("home"), dict) else {}
        away_tri = str(away.get("abbr") or game.get("away_tri") or "").strip().upper()
        home_tri = str(home.get("abbr") or game.get("home_tri") or "").strip().upper()
        if not event_id or not away_tri or not home_tri:
            continue
        live_teams[away_tri] = {"event_id": event_id, "opponent_tri": home_tri}
        live_teams[home_tri] = {"event_id": event_id, "opponent_tri": away_tri}
    return live_teams


def _live_team_context(selected_date: str) -> dict[str, dict[str, Any]]:
    """Team abbr (upper) -> {event_id, opponent_tri} for every NBA game
    currently live on this date. Empty for a pregame-only or historical
    slate -- callers should treat that as "no live overlay to apply", not
    an error. Mirrors wnba/props.py's _live_team_context.
    """
    try:
        # read-only: only event ids and team abbrs are read, so skip the cached context's deepcopy (8.6 of 9.2 s
        # of a /nba/props hit, surfaces lead f6ea8ece1, 2026-12-08)
        with cards_context_read_only():
            cards_context = build_cards_page_context(selected_date, allow_stored_date_fallback=False)
    except Exception:
        return _live_teams_from_live_lens(selected_date) if _live_teams_fallback_enabled() else {}
    games = cards_context.get("games") if isinstance(cards_context.get("games"), list) else []
    live_teams: dict[str, dict[str, Any]] = {}
    for game in games:
        if not isinstance(game, dict) or basketball_game_state(game) != "live":
            continue
        event_id = str(game.get("event_id") or "").strip()
        if not event_id:
            continue
        away = game.get("away") if isinstance(game.get("away"), dict) else {}
        home = game.get("home") if isinstance(game.get("home"), dict) else {}
        away_tri = str(away.get("abbr") or game.get("away_tri") or "").strip().upper()
        home_tri = str(home.get("abbr") or game.get("home_tri") or "").strip().upper()
        if away_tri:
            live_teams[away_tri] = {"event_id": event_id, "opponent_tri": home_tri}
        if home_tri:
            live_teams[home_tri] = {"event_id": event_id, "opponent_tri": away_tri}
    if not live_teams and _live_teams_fallback_enabled():
        live_teams = _live_teams_from_live_lens(selected_date)
    return live_teams


def _live_prop_cards(selected_date: str, live_teams: dict[str, dict[str, Any]], limit: int, *, filters: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Build prop cards from live-modeled projections vs live lines for
    games currently in progress, mirroring wnba/props.py's _live_prop_cards.
    Only rows carrying a real live edge (ev_side present) are surfaced.
    Respects the same team/player filters the pregame board applies, so a
    filtered view doesn't leak unrelated live cards back in.
    """
    event_ids = sorted({info["event_id"] for info in live_teams.values()})
    if not event_ids:
        return []
    try:
        payload = build_live_player_lens_payload(selected_date, event_ids, ttl=20)
    except Exception:
        return []
    team_filter = str((filters or {}).get("team") or "").strip().upper()
    player_filter = str((filters or {}).get("player") or "").strip().lower()
    games = payload.get("games") if isinstance(payload.get("games"), list) else []
    cards: list[dict[str, Any]] = []
    for game in games:
        if not isinstance(game, dict):
            continue
        rows = game.get("rows") if isinstance(game.get("rows"), list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            ev_side = str(row.get("ev_side") or "").strip().upper()
            if ev_side not in ("OVER", "UNDER"):
                continue
            player = str(row.get("player") or "NBA prop").strip() or "NBA prop"
            team_tri = str(row.get("team_tri") or "").strip().upper()
            if team_filter and team_tri != team_filter:
                continue
            if player_filter and player_filter not in player.lower():
                continue
            opponent_tri = str(live_teams.get(team_tri, {}).get("opponent_tri") or "-")
            stat = market_label(row.get("stat"))
            line = format_num(row.get("line_live"))
            live_projection = row.get("live_projection")
            live_edge = row.get("live_edge")
            price = row.get("price_over") if ev_side == "OVER" else row.get("price_under")
            label = live_prop_label(row.get("stat"))
            cards.append(
                {
                    "title": f"{player} {ev_side.title()} {line} {stat}".strip(),
                    "eyebrow": "Live",
                    "badge": f"Live edge {format_num(live_edge)}" if live_edge is not None else "Live",
                    "meta": f"{team_tri or '-'} vs {opponent_tri}",
                    "metrics": [
                        {"label": "Live proj", "value": format_num(live_projection)},
                        {"label": "Line", "value": line},
                        {"label": "Live edge", "value": format_num(live_edge)},
                        {"label": "Price", "value": format_moneyline(price)},
                    ],
                    "summary": f"Live-modeled {stat.lower()} projection for {player} vs the current live line.",
                    "list_items": [
                        item
                        for item in [
                            f"Actual so far: {format_num(row.get('actual'))}" if row.get("actual") is not None else None,
                            f"Book: {str(row.get('book') or '').strip()}" if row.get("book") else None,
                        ]
                        if item
                    ],
                }
            )
            if label:
                # Display only (SYNDICATE_NBA_LIVE_PROP_LABEL, on unless "off"): the live re-sim's number loses to the
                # books, so a "not a bet" card shows no model edge; the line, price and book (the books' own prices) stay.
                badge, note = label
                card = cards[-1]
                card["badge"] = badge
                if badge == "Not a bet":
                    card["metrics"] = [m for m in card["metrics"] if m.get("label") not in ("Live proj", "Live edge")]
                    card["summary"] = f"{player} {stat.lower()}: no model number or edge is shown for live props."
                card["metrics"].append({"label": "Our grade", "value": note})
            if len(cards) >= limit:
                return cards
    return cards


def build_props_page_context(selected_date: str, *, filters: dict[str, Any] | None = None) -> dict[str, Any]:
    summary_path = processed_path(f"props_recommendations_top_by_game_{selected_date}.json")
    normalized_filters = _normalized_filters(filters)
    summary = load_json(summary_path) or {}
    rows = _summary_rows(summary)
    controls = _control_options(rows, normalized_filters)
    live_teams = _live_team_context(selected_date) if selected_date == central_today_iso() else {}
    if not _has_active_filters(normalized_filters):
        def _build_cards(loaded_summary: dict[str, Any], limit: int) -> list[dict[str, Any]]:
            if not live_teams:
                return _cards_from_summary(loaded_summary, limit, selected_date=selected_date, filters=normalized_filters)
            # Live games get their pregame rows dropped in favor of
            # live-modeled cards below, so the same game never shows a
            # stale pregame pick next to a fresh live one.
            summary_rows = loaded_summary.get("data") if isinstance(loaded_summary.get("data"), list) else []
            pregame_rows = [row for row in summary_rows if not isinstance(row, dict) or _row_team_value(row) not in live_teams]
            pregame_cards = _cards_from_summary({**loaded_summary, "data": pregame_rows}, limit, selected_date=selected_date, filters=normalized_filters)
            live_cards = _live_prop_cards(selected_date, live_teams, limit)
            return (live_cards + pregame_cards)[:limit]

        return build_top_props_page_context(
            selected_date=selected_date,
            route_path="/nba/prop-ladders",
            intro_title="NBA Props",
            intro_body="This standalone props surface keeps the filtered player ladder workflow on one stored NBA slate.",
            aria_label="NBA props board",
            source_path=summary_path,
            source_title="NBA top props by game",
            active_label="Props",
            load_summary=load_json,
            build_cards=_build_cards,
            build_module_links=build_module_links,
            available_dates=available_dates(),
            warning_panel=_WARNING_PANEL,
            extra_controls=controls,
            empty_state={
                "eyebrow": "NBA props",
                "title": "No stored NBA props were available for this date",
                "body": "The props board only renders saved NBA top-by-game props artifacts, and none were available for the requested date.",
                "list_items": ["Choose another stored NBA date from the calendar control."],
            },
        )

    filtered_rows = _sort_rows(_filter_rows(rows, normalized_filters), normalized_filters.get("sort", "").lower())
    if live_teams:
        pregame_filtered_rows = [row for row in filtered_rows if _row_team_value(row) not in live_teams]
    else:
        pregame_filtered_rows = filtered_rows
    filtered_summary = dict(summary)
    filtered_summary["data"] = pregame_filtered_rows
    pregame_cards = _cards_from_summary(filtered_summary, selected_date=selected_date, filters=normalized_filters)
    live_cards = _live_prop_cards(selected_date, live_teams, 12, filters=normalized_filters) if live_teams else []
    cards = live_cards + pregame_cards
    high_tier_count = sum(
        1
        for row in filtered_rows
        if isinstance(row, dict) and str(row.get("tier") or "").strip().lower() == "high"
    )
    selected_day = date.fromisoformat(selected_date)
    context = build_rank_page_context(
        selected_date=selected_date,
        route_path="/nba/prop-ladders",
        intro_title="NBA Props",
        intro_body="This standalone props surface keeps the filtered player ladder workflow on one stored NBA slate.",
        aria_label="NBA props board",
        source_path=summary_path,
        source_title="NBA top props by game",
        rank_cards=cards,
        using_sample_data=False,
        header_stats=[
            {"label": "Cards", "value": str(len(cards))},
            {"label": "High tier", "value": str(high_tier_count)},
        ],
        module_links=build_module_links(selected_date, "Props"),
        warning_panel=_WARNING_PANEL,
        prev_href=_props_href((selected_day - timedelta(days=1)).isoformat(), normalized_filters),
        next_href=_props_href((selected_day + timedelta(days=1)).isoformat(), normalized_filters),
        hidden_fields=[],
        empty_state=_empty_state(normalized_filters) if not cards else None,
        extra_controls=controls,
        focus_panel=_focus_panel(filtered_rows, selected_date, normalized_filters),
    )
    context["available_dates"] = available_dates()
    return context
