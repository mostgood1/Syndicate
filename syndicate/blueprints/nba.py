from __future__ import annotations

import os

from datetime import date, timedelta
from urllib.parse import parse_qsl
from urllib.parse import urlencode

from syndicate.blueprints.layer1_page import render_layer1_board
from flask import Blueprint, Response, jsonify, render_template, request

from syndicate.features.nba.betting_recap import build_betting_recap_payload
from syndicate.features.nba.betting_card import build_season_betting_card_day_payload
from syndicate.features.nba.betting_card import build_season_betting_card_manifest_payload
from syndicate.features.nba.betting_card import source_betting_card_asset_version
from syndicate.features.nba.betting_card import source_betting_card_css
from syndicate.features.nba.betting_card import source_betting_card_js
from syndicate.features.nba.archive import build_archive_api_payload
from syndicate.features.nba.archive import build_archive_page_context
from syndicate.features.nba.cards import build_cards_page_context
from syndicate.features.nba.cards import cards_context_read_only
from syndicate.features.nba.cards import build_cards_api_payload
from syndicate.features.nba.cards import build_nba_market_board
from syndicate.features.nba.cards import build_cards_sim_detail_payload
from syndicate.features.nba.cards import build_live_lens_tuning_payload
from syndicate.features.nba.cards import build_live_player_boxscore_payload
from syndicate.features.nba.cards import build_live_state_payload
from syndicate.features.nba.features import build_features_payload
from syndicate.features.nba.game_detail import build_game_detail_page_context
from syndicate.features.nba.live_game_accuracy import build_live_game_accuracy_payload
from syndicate.features.nba.live_lens import read_latest_live_lens_api_payload
from syndicate.features.nba.live_lens import read_latest_live_lens_page_context
from syndicate.features.nba.live_lens import read_latest_live_lines_payload
from syndicate.features.nba.live_lens import read_latest_live_pbp_stats_payload
from syndicate.features.nba.live_lens import read_latest_live_player_lens_payload
from syndicate.features.nba.live_lens_daily_accuracy import build_live_lens_daily_accuracy_payload
from syndicate.features.nba.live_prop_accuracy import build_live_prop_accuracy_payload
from syndicate.features.nba.live_prop_audit import build_live_prop_audit_payload
from syndicate.features.nba.market_accuracy import build_market_accuracy_payload
from syndicate.features.nba.picks import build_picks_page_context
from syndicate.features.shared import board_game_picks
from syndicate.features.nba.props import build_props_page_context
from syndicate.features.nba.sources import available_dates
from syndicate.features.nba.sources import default_date
from syndicate.features.nba.sources import default_date_for_season
from syndicate.features.shared.asset_version import cards_source_asset_version
from syndicate.features.shared.hub_summary import build_hub_bettor_summary
from syndicate.features.shared.rank_board import build_rank_api_payload
from syndicate.features.shared.timezone import central_now
from syndicate.features.shared.timezone import central_today
from syndicate.features.shared.timezone import central_today_iso
from syndicate.features.shared.timezone import central_year


nba_bp = Blueprint("syndicate_nba", __name__, url_prefix="/nba")


def _cards_source_asset_version() -> str:
    return cards_source_asset_version(
        "shared/standalone_shell.css",
        "nba/cards_source.css",
        "nba/cards_source.js",
    )


def _selected_date(season: int | None = None) -> str:
    fallback = default_date_for_season(int(season)) if season is not None else default_date()
    return (request.args.get("date") or fallback).strip()


def _allow_stored_date_fallback() -> bool:
    return False


def _live_lens_query_string(season: int | None = None) -> str:
    query_items = list(parse_qsl(request.query_string.decode("utf-8") if request.query_string else "", keep_blank_values=True))
    if season is None:
        return urlencode(query_items)
    keys = {key for key, _ in query_items}
    if {"date", "start", "end", "since", "until", "days"}.isdisjoint(keys):
        query_items.append(("date", default_date_for_season(int(season))))
    return urlencode(query_items)


def _season_window_query_string(season: int | None = None, *, default_days: int = 14) -> str:
    query_items = list(parse_qsl(request.query_string.decode("utf-8") if request.query_string else "", keep_blank_values=True))
    if season is None:
        return urlencode(query_items)
    keys = {key for key, _ in query_items}
    if {"since", "until", "days"}.isdisjoint(keys):
        query_map = dict(query_items)
        target_date = str(query_map.get("date") or default_date_for_season(int(season))).strip()
        try:
            until_date = date.fromisoformat(target_date)
        except ValueError:
            until_date = date.fromisoformat(default_date_for_season(int(season)))
        since_date = until_date - timedelta(days=max(1, default_days) - 1)
        query_items.extend(
            [
                ("since", since_date.isoformat()),
                ("until", until_date.isoformat()),
                ("days", str(default_days)),
            ]
        )
    return urlencode(query_items)


@nba_bp.get("/hub")
def hub():
    dates = available_dates()
    latest_date = dates[-1] if dates else default_date()
    today_date = central_today_iso()
    recent_slates = list(reversed(dates[-4:])) if dates else [latest_date]
    summary_stats = [
        {"label": "Stored dates", "value": str(len(dates))},
        {"label": "Latest date", "value": latest_date},
        {"label": "Launch surface", "value": "Cards"},
    ]
    return render_template(
        "nba/hub.html",
        latest_date=latest_date,
        today_date=today_date,
        recent_slates=recent_slates,
        summary_stats=summary_stats,
        hub_summary=build_hub_bettor_summary("nba", today_value=today_date),
    )


@nba_bp.get("")
def root_cards():
    return cards()


@nba_bp.get("/archive")
def archive():
    selected_date = _selected_date()
    context = build_archive_page_context(selected_date)
    return render_template("nba/archive.html", show_app_header=False, **context)


def _cards_shell_read_only() -> bool:
    """SYNDICATE_NBA_CARDS_SHELL_READ_ONLY (absent = OFF; lane surface-consistency-oversight 2026-12-10).

    `/nba` renders a 7.8 KB shell (`nba/cards_source.html`; the cards come from `/nba/api/cards`), yet every hit
    deep-copied the whole cached cards context first: measured on the fleet 12-10, 0.41 s of a warm 0.41 s request,
    965,775 deepcopy calls. The shell template only reads the context, so with the switch on the source client
    renders from the cached object itself. `?client=board` writes picks into the context and keeps its copy."""
    return str(os.environ.get("SYNDICATE_NBA_CARDS_SHELL_READ_ONLY") or "").strip().lower() in {"1", "true", "yes", "on"}


NBA_GAME_LINE_UNPROVEN_ENV = "SYNDICATE_NBA_GAME_LINE_UNPROVEN_LABEL"


def nba_game_line_unproven_enabled() -> bool:
    """Display-only "Not proven yet" note on the cards' ML / ATS / total signals. The served pregame win probability is worse than the
    de-vigged market (Brier .231 vs .217, 508 games; findings_2026-12-24_nba_win_prob_vs_market.md). Absent = ON; `off` turns it off. Changes no number."""
    return str(os.environ.get(NBA_GAME_LINE_UNPROVEN_ENV, "")).strip().lower() not in {"off", "0", "false", "no"}


@nba_bp.context_processor
def _nba_label_flags():
    return {"nba_game_line_unproven": nba_game_line_unproven_enabled()}


NBA_CARDS_RESIM_NUMBERS_ENV = "SYNDICATE_NBA_CARDS_RESIM_NUMBERS"


def nba_cards_resim_numbers_enabled() -> bool:
    """Default OFF. On: the cards / live-lens page's full-game ML, ATS and total signals use the native re-sim lane's win probability,
    margin and total (no number when the lane is missing, refused or older than 180 s) instead of the page formula, which scored about 0.03
    Brier worse than the live market from the 3rd quarter on (findings_2026-12-24_nba_live_prior_ledger_and_served_margin.md).
    Client-side display signals; no server reader of them traced."""
    return str(os.environ.get(NBA_CARDS_RESIM_NUMBERS_ENV, "")).strip().lower() in {"1", "true", "yes", "on"}


@nba_bp.context_processor
def _nba_resim_flags():
    return {"nba_cards_resim_numbers": nba_cards_resim_numbers_enabled()}


@nba_bp.get("/cards")
def cards():
    selected_date = _selected_date()
    client = (request.args.get("client") or "").strip().lower()
    if client != "board" and _cards_shell_read_only():
        with cards_context_read_only():
            context = build_cards_page_context(selected_date, allow_stored_date_fallback=_allow_stored_date_fallback())
            return render_template("nba/cards_source.html", asset_version=_cards_source_asset_version(), **context)
    context = build_cards_page_context(selected_date, allow_stored_date_fallback=_allow_stored_date_fallback())
    if client == "board":
        board_game_picks.attach_board_picks(context, "nba")
        return render_template("shared/game_cards_board.html", **context)
    # The source client draws its cards from /nba/api/cards, which carries the board's tile (#861 step 1g).
    return render_template("nba/cards_source.html", asset_version=_cards_source_asset_version(), **context)


@nba_bp.get("/market-board")
def market_board():
    """`#329`: the shared Layer 1 board.

    Swapped only AFTER the bet slip reached parity. The first attempt at this
    swap was reverted because tests/test_market_board_ui.py caught that it
    would have removed a working bet slip from six sports to gain sim
    enrichment -- a downgrade wearing an upgrade's name. The board now carries
    the slip, and stages a leg PER SIDE, which the merged over/under row makes
    possible and the old one-row-per-side board could not do.

    The old builder stays on /api/market-board: home.py and the live-refresh
    resim gates still import it.
    """
    return render_layer1_board("nba")

@nba_bp.get("/api/market-board")
def api_market_board():
    selected_date = _selected_date()
    return jsonify(build_nba_market_board(selected_date))


def _live_lens_cards_shell_context(selected_date: str, *, season: int | None = None, profile: str | None = None) -> dict[str, object]:
    context = build_cards_page_context(selected_date, allow_stored_date_fallback=_allow_stored_date_fallback())
    normalized_profile = str(profile or "").strip().lower() or ("retuned" if season is not None else "")
    embed_mode = str(request.args.get("embed") or "").strip().lower()
    cards_base_path = f"/nba/season/{int(season)}/live-lens" if season is not None else "/nba/live-lens"
    cards_query_suffix = f"&profile={normalized_profile}" if normalized_profile else ""
    context.update(
        {
            "asset_version": _cards_source_asset_version(),
            "page_title": "NBA Live Lens",
            "page_heading": "NBA Live Lens",
            "cards_base_path": cards_base_path,
            "cards_api_base_path": "/nba/api",
            "cards_payload_path": f"/nba/api/season/{int(season)}/live-lens" if season is not None else "/nba/api/live-lens",
            "cards_query_suffix": cards_query_suffix,
            "season_betting_profile": normalized_profile or "retuned",
            "cards_live_audit_href": f"{cards_base_path}?date={selected_date}&profile=retuned" if season is not None else f"/nba/live-lens?date={selected_date}",
            "cards_live_audit_label": "Live Lens",
            "query_hidden_fields": ([{"name": "profile", "value": normalized_profile}] if normalized_profile else []),
            "embed_mode": embed_mode,
        }
    )
    return context


@nba_bp.get("/season/<int:season>/betting-card")
def season_betting_card(season: int):
    selected_date = _selected_date(season)
    profile = str(request.args.get("profile") or "retuned").strip().lower() or "retuned"
    return render_template(
        "nba/betting_card.html",
        season=season,
        date=selected_date,
        profile=profile,
        asset_version=source_betting_card_asset_version(),
    )


def _features_template_context(selected_date: str, *, season: int | None = None, profile: str | None = None) -> dict[str, object]:
    resolved_season = int(season) if season is not None else (date.fromisoformat(selected_date).year if len(selected_date) == 10 else central_year())
    normalized_profile = str(profile or "").strip().lower() or ("retuned" if season is not None else None)
    if season is not None:
        betting_card_query = f"?profile={normalized_profile}&date={selected_date}" if normalized_profile else f"?date={selected_date}"
        route_query = f"?date={selected_date}&profile={normalized_profile}" if normalized_profile else f"?date={selected_date}"
        return {
            "date": selected_date,
            "season": resolved_season,
            "api_path": "/nba/api/features",
            "api_label": "/api/features",
            "back_href": f"/nba/season/{resolved_season}/betting-card{betting_card_query}",
            "back_label": "Betting Card",
            "recap_href": f"/nba/season/{resolved_season}/reconciliation{route_query}",
            "self_href": f"/nba/features{route_query}",
        }
    return {
        "date": selected_date,
        "season": resolved_season,
        "api_path": "/nba/api/features",
        "api_label": "/api/features",
        "back_href": f"/nba/cards?date={selected_date}",
        "back_label": "Cards",
        "recap_href": None,
        "self_href": f"/nba/features?date={selected_date}",
    }


def _betting_recap_template_context(selected_date: str, *, season: int | None = None, profile: str | None = None) -> dict[str, object]:
    resolved_season = int(season) if season is not None else (date.fromisoformat(selected_date).year if len(selected_date) == 10 else central_year())
    normalized_profile = str(profile or "").strip().lower() or ("retuned" if season is not None else None)
    try:
        until_date = date.fromisoformat(selected_date)
    except ValueError:
        until_date = central_today()
    since_date = (until_date - timedelta(days=13)).isoformat()
    until_value = until_date.isoformat()
    if season is not None:
        betting_card_query = f"?profile={normalized_profile}&date={selected_date}" if normalized_profile else f"?date={selected_date}"
        route_query = f"?date={selected_date}&profile={normalized_profile}" if normalized_profile else f"?date={selected_date}"
        return {
            "date": selected_date,
            "season": resolved_season,
            "default_since": since_date,
            "default_until": until_value,
            "default_days": 14,
            "api_path": f"/nba/api/season/{resolved_season}/betting-recap",
            "api_label": f"/api/season/{resolved_season}/betting-recap",
            "back_href": f"/nba/season/{resolved_season}/betting-card{betting_card_query}",
            "back_label": "Betting Card",
            "market_accuracy_href": f"/nba/season/{resolved_season}/market-accuracy{route_query}",
            "live_lens_href": f"/nba/season/{resolved_season}/live-lens{route_query}",
            "self_href": f"/nba/season/{resolved_season}/reconciliation{route_query}",
        }
    return {
        "date": selected_date,
        "season": resolved_season,
        "default_since": since_date,
        "default_until": until_value,
        "default_days": 14,
        "api_path": "/nba/api/betting-recap",
        "api_label": "/api/betting-recap",
        "back_href": f"/nba/cards?date={selected_date}",
        "back_label": "Cards",
        "market_accuracy_href": None,
        "live_lens_href": None,
        "self_href": f"/nba/reconciliation?date={selected_date}",
    }


def _live_lens_template_context(selected_date: str, *, season: int | None = None, profile: str | None = None) -> dict[str, object]:
    resolved_season = int(season) if season is not None else (date.fromisoformat(selected_date).year if len(selected_date) == 10 else central_year())
    normalized_profile = str(profile or "").strip().lower() or ("retuned" if season is not None else None)
    if season is not None:
        betting_card_query = f"?profile={normalized_profile}&date={selected_date}" if normalized_profile else f"?date={selected_date}"
        self_query = f"?date={selected_date}&profile={normalized_profile}" if normalized_profile else f"?date={selected_date}"
        return {
            "date": selected_date,
            "season": resolved_season,
            "api_path": f"/nba/api/season/{resolved_season}/live-lens",
            "api_label": f"/api/season/{resolved_season}/live-lens",
            "back_href": f"/nba/season/{resolved_season}/betting-card{betting_card_query}",
            "back_label": "Betting Card",
            "market_accuracy_href": f"/nba/season/{resolved_season}/market-accuracy{self_query}",
            "self_href": f"/nba/season/{resolved_season}/live-lens{self_query}",
            "accuracy_href": f"/nba/season/{resolved_season}/live-lens-accuracy{self_query}",
        }
    return {
        "date": selected_date,
        "season": resolved_season,
        "api_path": "/nba/api/live-player-props-audit",
        "api_label": "/api/live-player-props-audit",
        "back_href": f"/nba/cards?date={selected_date}",
        "back_label": "Cards",
        "market_accuracy_href": None,
        "self_href": f"/nba/live-player-props-audit?date={selected_date}",
        "accuracy_href": None,
    }


def _live_lens_accuracy_template_context(selected_date: str, *, season: int | None = None, profile: str | None = None) -> dict[str, object]:
    resolved_season = int(season) if season is not None else (date.fromisoformat(selected_date).year if len(selected_date) == 10 else central_year())
    normalized_profile = str(profile or "").strip().lower() or ("retuned" if season is not None else None)
    if season is not None:
        betting_card_query = f"?profile={normalized_profile}&date={selected_date}" if normalized_profile else f"?date={selected_date}"
        route_query = f"?date={selected_date}&profile={normalized_profile}" if normalized_profile else f"?date={selected_date}"
        return {
            "date": selected_date,
            "season": resolved_season,
            "api_path": f"/nba/api/season/{resolved_season}/live-lens-accuracy",
            "api_label": f"/api/season/{resolved_season}/live-lens-accuracy",
            "back_href": f"/nba/season/{resolved_season}/betting-card{betting_card_query}",
            "back_label": "Betting Card",
            "market_accuracy_href": f"/nba/season/{resolved_season}/market-accuracy{route_query}",
            "daily_accuracy_href": f"/nba/season/{resolved_season}/live-lens-daily-accuracy{route_query}",
            "game_accuracy_href": f"/nba/season/{resolved_season}/live-game-lens-accuracy{route_query}",
            "audit_href": f"/nba/season/{resolved_season}/live-lens{route_query}",
            "self_href": f"/nba/season/{resolved_season}/live-lens-accuracy{route_query}",
        }
    return {
        "date": selected_date,
        "season": resolved_season,
        "api_path": "/nba/api/live-player-props-lens-accuracy",
        "api_label": "/api/live-player-props-lens-accuracy",
        "back_href": f"/nba/cards?date={selected_date}",
        "back_label": "Cards",
        "market_accuracy_href": None,
        "daily_accuracy_href": None,
        "game_accuracy_href": None,
        "audit_href": f"/nba/live-player-props-audit?date={selected_date}",
        "self_href": f"/nba/live-player-props-lens-accuracy?date={selected_date}",
    }


def _live_game_accuracy_template_context(selected_date: str, *, season: int | None = None, profile: str | None = None) -> dict[str, object]:
    resolved_season = int(season) if season is not None else (date.fromisoformat(selected_date).year if len(selected_date) == 10 else central_year())
    normalized_profile = str(profile or "").strip().lower() or ("retuned" if season is not None else None)
    if season is not None:
        betting_card_query = f"?profile={normalized_profile}&date={selected_date}" if normalized_profile else f"?date={selected_date}"
        route_query = f"?date={selected_date}&profile={normalized_profile}" if normalized_profile else f"?date={selected_date}"
        return {
            "date": selected_date,
            "season": resolved_season,
            "api_path": f"/nba/api/season/{resolved_season}/live-game-lens-accuracy",
            "api_label": f"/api/season/{resolved_season}/live-game-lens-accuracy",
            "back_href": f"/nba/season/{resolved_season}/betting-card{betting_card_query}",
            "back_label": "Betting Card",
            "market_accuracy_href": f"/nba/season/{resolved_season}/market-accuracy{route_query}",
            "daily_accuracy_href": f"/nba/season/{resolved_season}/live-lens-daily-accuracy{route_query}",
            "props_accuracy_href": f"/nba/season/{resolved_season}/live-lens-accuracy{route_query}",
            "self_href": f"/nba/season/{resolved_season}/live-game-lens-accuracy{route_query}",
        }
    return {
        "date": selected_date,
        "season": resolved_season,
        "api_path": "/nba/api/live-game-lens-accuracy",
        "api_label": "/api/live-game-lens-accuracy",
        "back_href": f"/nba/cards?date={selected_date}",
        "back_label": "Cards",
        "market_accuracy_href": None,
        "daily_accuracy_href": None,
        "props_accuracy_href": None,
        "self_href": f"/nba/live-game-lens-accuracy?date={selected_date}",
    }


def _live_lens_daily_accuracy_template_context(selected_date: str, *, season: int | None = None, profile: str | None = None) -> dict[str, object]:
    resolved_season = int(season) if season is not None else (date.fromisoformat(selected_date).year if len(selected_date) == 10 else central_year())
    normalized_profile = str(profile or "").strip().lower() or ("retuned" if season is not None else None)
    if season is not None:
        betting_card_query = f"?profile={normalized_profile}&date={selected_date}" if normalized_profile else f"?date={selected_date}"
        route_query = f"?date={selected_date}&profile={normalized_profile}" if normalized_profile else f"?date={selected_date}"
        return {
            "date": selected_date,
            "season": resolved_season,
            "api_path": f"/nba/api/season/{resolved_season}/live-lens-daily-accuracy",
            "api_label": f"/api/season/{resolved_season}/live-lens-daily-accuracy",
            "back_href": f"/nba/season/{resolved_season}/betting-card{betting_card_query}",
            "back_label": "Betting Card",
            "market_accuracy_href": f"/nba/season/{resolved_season}/market-accuracy{route_query}",
            "game_accuracy_href": f"/nba/season/{resolved_season}/live-game-lens-accuracy{route_query}",
            "props_accuracy_href": f"/nba/season/{resolved_season}/live-lens-accuracy{route_query}",
            "self_href": f"/nba/season/{resolved_season}/live-lens-daily-accuracy{route_query}",
        }
    return {
        "date": selected_date,
        "season": resolved_season,
        "api_path": "/nba/api/live-lens-accuracy",
        "api_label": "/api/live-lens-accuracy",
        "back_href": f"/nba/cards?date={selected_date}",
        "back_label": "Cards",
        "market_accuracy_href": None,
        "game_accuracy_href": None,
        "props_accuracy_href": None,
        "self_href": f"/nba/live-lens-accuracy?date={selected_date}",
    }


def _market_accuracy_template_context(selected_date: str, *, season: int | None = None, profile: str | None = None) -> dict[str, object]:
    resolved_season = int(season) if season is not None else (date.fromisoformat(selected_date).year if len(selected_date) == 10 else central_year())
    normalized_profile = str(profile or "").strip().lower() or ("retuned" if season is not None else None)
    if season is not None:
        betting_card_query = f"?profile={normalized_profile}&date={selected_date}" if normalized_profile else f"?date={selected_date}"
        route_query = f"?date={selected_date}&profile={normalized_profile}" if normalized_profile else f"?date={selected_date}"
        return {
            "date": selected_date,
            "season": resolved_season,
            "api_path": f"/nba/api/season/{resolved_season}/market-accuracy",
            "api_label": f"/api/season/{resolved_season}/market-accuracy",
            "back_href": f"/nba/season/{resolved_season}/betting-card{betting_card_query}",
            "back_label": "Betting Card",
            "daily_accuracy_href": f"/nba/season/{resolved_season}/live-lens-daily-accuracy{route_query}",
            "game_accuracy_href": f"/nba/season/{resolved_season}/live-game-lens-accuracy{route_query}",
            "props_accuracy_href": f"/nba/season/{resolved_season}/live-lens-accuracy{route_query}",
            "self_href": f"/nba/season/{resolved_season}/market-accuracy{route_query}",
        }
    return {
        "date": selected_date,
        "season": resolved_season,
        "api_path": "/nba/api/market-accuracy",
        "api_label": "/api/market-accuracy",
        "back_href": f"/nba/cards?date={selected_date}",
        "back_label": "Cards",
        "daily_accuracy_href": None,
        "game_accuracy_href": None,
        "props_accuracy_href": None,
        "self_href": f"/nba/market-accuracy?date={selected_date}",
    }


@nba_bp.get("/live-lens")
def live_lens():
    selected_date = _selected_date()
    embed_mode = str(request.args.get("embed") or "").strip().lower() or None
    return render_template("nba/cards_source.html", **read_latest_live_lens_page_context(selected_date, embed_mode=embed_mode))


@nba_bp.get("/live-player-props-audit")
def live_player_props_audit():
    selected_date = _selected_date()
    return render_template("nba/live_prop_audit.html", **_live_lens_template_context(selected_date))


@nba_bp.get("/live-player-props-lens-accuracy")
def live_player_props_lens_accuracy():
    selected_date = _selected_date()
    return render_template("nba/live_prop_accuracy.html", **_live_lens_accuracy_template_context(selected_date))


@nba_bp.get("/live-lens-accuracy")
def live_lens_accuracy():
    selected_date = _selected_date()
    return render_template("nba/live_lens_daily_accuracy.html", **_live_lens_daily_accuracy_template_context(selected_date))


@nba_bp.get("/live-game-lens-accuracy")
def live_game_lens_accuracy():
    selected_date = _selected_date()
    return render_template("nba/live_game_accuracy.html", **_live_game_accuracy_template_context(selected_date))


@nba_bp.get("/market-accuracy")
def market_accuracy():
    selected_date = _selected_date()
    return render_template("nba/market_accuracy.html", **_market_accuracy_template_context(selected_date))


@nba_bp.get("/betting-recap")
@nba_bp.get("/reconciliation")
def reconciliation_alias():
    selected_date = _selected_date()
    return render_template("nba/reconciliation.html", **_betting_recap_template_context(selected_date))


@nba_bp.get("/season/<int:season>/live-lens")
def season_live_lens(season: int):
    selected_date = _selected_date(season)
    profile = str(request.args.get("profile") or "").strip().lower() or None
    embed_mode = str(request.args.get("embed") or "").strip().lower() or None
    return render_template("nba/cards_source.html", **read_latest_live_lens_page_context(selected_date, season=season, profile=profile, embed_mode=embed_mode))


@nba_bp.get("/season/<int:season>/live-lens-accuracy")
def season_live_lens_accuracy(season: int):
    selected_date = _selected_date(season)
    profile = str(request.args.get("profile") or "").strip().lower() or None
    return render_template("nba/live_prop_accuracy.html", **_live_lens_accuracy_template_context(selected_date, season=season, profile=profile))


@nba_bp.get("/season/<int:season>/live-game-lens-accuracy")
def season_live_game_lens_accuracy(season: int):
    selected_date = _selected_date(season)
    profile = str(request.args.get("profile") or "").strip().lower() or None
    return render_template("nba/live_game_accuracy.html", **_live_game_accuracy_template_context(selected_date, season=season, profile=profile))


@nba_bp.get("/season/<int:season>/live-lens-daily-accuracy")
def season_live_lens_daily_accuracy(season: int):
    selected_date = _selected_date(season)
    profile = str(request.args.get("profile") or "").strip().lower() or None
    return render_template("nba/live_lens_daily_accuracy.html", **_live_lens_daily_accuracy_template_context(selected_date, season=season, profile=profile))


@nba_bp.get("/season/<int:season>/market-accuracy")
def season_market_accuracy(season: int):
    selected_date = _selected_date(season)
    profile = str(request.args.get("profile") or "").strip().lower() or None
    return render_template("nba/market_accuracy.html", **_market_accuracy_template_context(selected_date, season=season, profile=profile))


@nba_bp.get("/season/<int:season>/reconciliation")
def season_reconciliation(season: int):
    selected_date = _selected_date(season)
    profile = str(request.args.get("profile") or "").strip().lower() or None
    return render_template("nba/reconciliation.html", **_betting_recap_template_context(selected_date, season=season, profile=profile))


@nba_bp.get("/features")
def features():
    selected_date = _selected_date()
    season = date.fromisoformat(selected_date).year if len(selected_date) == 10 else central_year()
    profile = str(request.args.get("profile") or "retuned").strip().lower() or "retuned"
    return render_template("nba/features.html", **_features_template_context(selected_date, season=season, profile=profile))


@nba_bp.get("/game/<game_pk>")
def game_detail(game_pk: str):
    selected_date = _selected_date()
    context = build_game_detail_page_context(selected_date, game_pk)
    return render_template("shared/game_cards_board.html", **context)


@nba_bp.get("/api/cards")
def api_cards():
    selected_date = _selected_date()
    if _cards_shell_read_only():
        # Same switch, second reader (12-10): the 6.2 MB payload paid the same whole-context deepcopy (2/3 of a warm
        # 0.5 s request). attach_board_picks writes only top-level keys of each game and of the payload, so each game
        # is copied one level deep -- the cached context underneath is never written.
        with cards_context_read_only():
            payload = build_cards_api_payload(selected_date, allow_stored_date_fallback=_allow_stored_date_fallback())
        payload["games"] = [dict(g) if isinstance(g, dict) else g for g in (payload.get("games") or [])]
        return jsonify(board_game_picks.attach_board_picks(payload, "nba"))
    payload = build_cards_api_payload(selected_date, allow_stored_date_fallback=_allow_stored_date_fallback())
    return jsonify(board_game_picks.attach_board_picks(payload, "nba"))


@nba_bp.get("/api/archive")
@nba_bp.get("/archive/api") 
def api_archive():
    selected_date = _selected_date()
    return jsonify(build_archive_api_payload(selected_date))


def _live_prop_audit_payload_response(season: int | None = None):
    query_string = _live_lens_query_string(season)
    payload = build_live_prop_audit_payload(query_string)
    if not isinstance(payload, dict):
        # The builder defaults a missing window (trailing 14 days), so None now
        # means only an unparsable since/until/start/end -- the caller's input,
        # not an upstream failure. It answered 502 for every bare request
        # until 2026-10-01.
        return jsonify({"ok": False, "error": "invalid date window", "hint": "use date=YYYY-MM-DD, since/until, start/end or days"}), 400
    return jsonify(payload)


@nba_bp.get("/api/live-lens")
def api_live_lens():
    selected_date = _selected_date()
    return jsonify(read_latest_live_lens_api_payload(selected_date))


@nba_bp.get("/api/live-player-props-audit")
def api_live_player_props_audit():
    return _live_prop_audit_payload_response()


@nba_bp.get("/api/live-player-props-lens-accuracy")
def api_live_player_props_lens_accuracy():
    query_string = _live_lens_query_string()
    payload = build_live_prop_accuracy_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load live player props lens accuracy"}), 502
    return jsonify(payload)


@nba_bp.get("/api/live-lens-accuracy")
def api_live_lens_accuracy():
    query_string = _live_lens_query_string()
    payload = build_live_lens_daily_accuracy_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load live lens accuracy"}), 502
    return jsonify(payload)


@nba_bp.get("/api/live-game-lens-accuracy")
def api_live_game_lens_accuracy():
    query_string = _live_lens_query_string()
    payload = build_live_game_accuracy_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load live game lens accuracy"}), 502
    return jsonify(payload)


@nba_bp.get("/api/market-accuracy")
def api_market_accuracy():
    query_string = _live_lens_query_string()
    payload = build_market_accuracy_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load market accuracy"}), 502
    return jsonify(payload)


@nba_bp.get("/api/betting-recap")
def api_betting_recap():
    query_string = _season_window_query_string()
    payload = build_betting_recap_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load betting recap"}), 502
    return jsonify(payload)


@nba_bp.get("/api/season/<int:season>/live-lens")
def api_season_live_lens(season: int):
    selected_date = _selected_date(season)
    profile = str(request.args.get("profile") or "").strip().lower() or None
    return jsonify(read_latest_live_lens_api_payload(selected_date, season=season, profile=profile) | {"route_path": f"/nba/season/{season}/live-lens", "hidden_fields": ([{"name": "profile", "value": profile}] if profile else [])})


@nba_bp.get("/api/season/<int:season>/live-lens-accuracy")
def api_season_live_lens_accuracy(season: int):
    query_string = _live_lens_query_string(season)
    payload = build_live_prop_accuracy_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load live player props lens accuracy"}), 502
    return jsonify(payload)


@nba_bp.get("/api/season/<int:season>/live-game-lens-accuracy")
def api_season_live_game_lens_accuracy(season: int):
    query_string = _live_lens_query_string(season)
    payload = build_live_game_accuracy_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load live game lens accuracy"}), 502
    return jsonify(payload)


@nba_bp.get("/api/season/<int:season>/live-lens-daily-accuracy")
def api_season_live_lens_daily_accuracy(season: int):
    query_string = _live_lens_query_string(season)
    payload = build_live_lens_daily_accuracy_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load live lens daily accuracy"}), 502
    return jsonify(payload)


@nba_bp.get("/api/season/<int:season>/market-accuracy")
def api_season_market_accuracy(season: int):
    query_string = _live_lens_query_string(season)
    payload = build_market_accuracy_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load market accuracy"}), 502
    return jsonify(payload)


@nba_bp.get("/api/season/<int:season>/betting-recap")
def api_season_betting_recap(season: int):
    query_string = _season_window_query_string(season)
    payload = build_betting_recap_payload(query_string)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load betting recap"}), 502
    return jsonify(payload)


@nba_bp.get("/api/features")
def api_features():
    payload = build_features_payload()
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "failed to load features"}), 502
    return jsonify(payload)


@nba_bp.get("/api/season/<int:season>/betting-card")
def api_season_betting_card(season: int):
    selected_date = _selected_date(season)
    profile = str(request.args.get("profile") or "retuned").strip().lower() or "retuned"
    payload = build_season_betting_card_manifest_payload(season, profile, selected_date)
    if not isinstance(payload, dict):
        return jsonify({"error": "failed to load betting-card manifest", "season": season, "profile": profile}), 502
    return jsonify(payload)


@nba_bp.get("/api/season/<int:season>/betting-card/day/<date_str>")
def api_season_betting_card_day(season: int, date_str: str):
    profile = str(request.args.get("profile") or "retuned").strip().lower() or "retuned"
    include_prop_insights = str(request.args.get("include_prop_insights") or "").strip().lower() in {"1", "true", "yes", "on"}
    payload = build_season_betting_card_day_payload(
        season,
        date_str,
        profile,
        include_prop_insights=include_prop_insights,
    )
    if not isinstance(payload, dict):
        return jsonify({"error": "failed to load betting-card day", "season": season, "date": date_str, "profile": profile}), 502
    return jsonify(payload)


@nba_bp.get("/assets/betting-card-v2.css")
def betting_card_css():
    content = source_betting_card_css()
    if not content:
        return Response("/* missing betting-card css */", mimetype="text/css", status=404)
    return Response(content, mimetype="text/css")


@nba_bp.get("/assets/betting-card-v2.js")
def betting_card_js():
    content = source_betting_card_js()
    if not content:
        return Response("", mimetype="application/javascript", status=404)
    return Response(content, mimetype="application/javascript")


@nba_bp.get("/api/cards/sim-detail")
def api_cards_sim_detail():
    selected_date = _selected_date()
    away_tri = str(request.args.get("away") or "").strip().upper()
    home_tri = str(request.args.get("home") or "").strip().upper()
    if not away_tri or not home_tri:
        return jsonify({"error": "missing home/away"}), 400
    return jsonify(build_cards_sim_detail_payload(selected_date, away_tri, home_tri))


@nba_bp.get("/api/live_state")
def api_live_state():
    selected_date = _selected_date()
    try:
        ttl = int((request.args.get("ttl") or "12").strip())
    except Exception:
        ttl = 12
    ttl = max(1, min(300, ttl))
    return jsonify(build_live_state_payload(selected_date, ttl=ttl, allow_stored_date_fallback=_allow_stored_date_fallback()))


@nba_bp.get("/api/live_player_boxscore")
def api_live_player_boxscore():
    selected_date = _selected_date()
    event_ids_raw = str(request.args.get("event_ids") or "").strip()
    event_ids = [item.strip() for item in event_ids_raw.split(",") if item.strip()] if event_ids_raw else []
    try:
        ttl = int((request.args.get("ttl") or "20").strip())
    except Exception:
        ttl = 20
    ttl = max(1, min(300, ttl))
    return jsonify(
        build_live_player_boxscore_payload(
            selected_date,
            event_ids,
            ttl=ttl,
            allow_stored_date_fallback=_allow_stored_date_fallback(),
        )
    )

@nba_bp.get("/api/live_player_lens")
def api_live_player_lens():
    selected_date = _selected_date()
    event_ids_raw = str(request.args.get("event_ids") or "").strip()
    event_ids = [item.strip() for item in event_ids_raw.split(",") if item.strip()] if event_ids_raw else []
    try:
        ttl = int((request.args.get("ttl") or "20").strip())
    except Exception:
        ttl = 20
    ttl = max(1, min(300, ttl))
    return jsonify(
        read_latest_live_player_lens_payload(
            selected_date,
            event_ids,
            ttl=ttl,
            allow_stored_date_fallback=_allow_stored_date_fallback(),
        )
    )

@nba_bp.get("/api/live_lines")
def api_live_lines():
    selected_date = _selected_date()
    event_ids_raw = str(request.args.get("event_ids") or "").strip()
    event_ids = [item.strip() for item in event_ids_raw.split(",") if item.strip()] if event_ids_raw else []
    try:
        ttl = int((request.args.get("ttl") or "20").strip())
    except Exception:
        ttl = 20
    ttl = max(1, min(300, ttl))
    include_period_totals = str(request.args.get("include_period_totals") or "").strip().lower() in {"1", "true", "yes", "on"}
    return jsonify(
        read_latest_live_lines_payload(
            selected_date,
            event_ids,
            ttl=ttl,
            include_period_totals=include_period_totals,
            allow_stored_date_fallback=_allow_stored_date_fallback(),
        )
    )

@nba_bp.get("/api/live_pbp_stats")
def api_live_pbp_stats():
    selected_date = _selected_date()
    event_ids_raw = str(request.args.get("event_ids") or "").strip()
    event_ids = [item.strip() for item in event_ids_raw.split(",") if item.strip()] if event_ids_raw else []
    try:
        ttl = int((request.args.get("ttl") or "20").strip())
    except Exception:
        ttl = 20
    ttl = max(1, min(300, ttl))
    return jsonify(
        read_latest_live_pbp_stats_payload(
            selected_date,
            event_ids,
            ttl=ttl,
            allow_stored_date_fallback=_allow_stored_date_fallback(),
        )
    )

@nba_bp.get("/api/live_lens_tuning")
def api_live_lens_tuning():
    try:
        ttl = int((request.args.get("ttl") or "300").strip())
    except Exception:
        ttl = 300
    ttl = max(1, min(3600, ttl))
    return jsonify(build_live_lens_tuning_payload(ttl=ttl))


def _picks_context(selected_date: str) -> dict:
    """#861 step 1f: the board's NBA picks for the day lead; the saved sim slate follows, labelled (web routes only)."""
    context = build_picks_page_context(selected_date)
    return board_game_picks.lead_with_board_picks(
        context,
        board_game_picks.sport_view("nba", selected_date),
        sport_label="NBA",
        other_title="Sim slate view: not the board's picks",
        other_note="The NBA sim's saved recommendation slate, each at the sim's own price and EV.",
    )


@nba_bp.get("/picks")
def picks():
    selected_date = _selected_date()
    context = _picks_context(selected_date)
    return render_template("nba/picks.html", show_app_header=False, **context)


@nba_bp.get("/api/picks")
def api_picks():
    selected_date = _selected_date()
    context = _picks_context(selected_date)
    return jsonify(build_rank_api_payload(context))


def _props_response():
    selected_date = _selected_date()
    filters = {
        "market": request.args.get("market"),
        "team": request.args.get("team"),
        "player": request.args.get("player"),
        "sort": request.args.get("sort"),
    }
    context = build_props_page_context(selected_date, filters=filters)
    if any(str(filters.get(key) or "").strip() for key in ("market", "team", "player")):
        return context  # a player / team / market focus is the page's own ladder view
    # #861 step 1g: the board's NBA prop picks for the day lead; the saved top-props cards follow, labelled. Measured
    # 2026-11-27, the page was empty all season: the fleet holds no NBA top-props artifact (the newest are WNBA's).
    return board_game_picks.lead_with_board_picks(
        context,
        board_game_picks.sport_view("nba", selected_date).only_kind("prop"),
        sport_label="NBA prop",
        other_title="Sim view: not the board's picks",
        other_note=(
            "The sim's top prop per game from the saved NBA top-props file, ranked by its own EV at one book's price. "
            "The board's picks above are the props it suggests, at their price."
        ),
    )


@nba_bp.get("/props")
@nba_bp.get("/prop-ladders")
def props():
    context = _props_response()
    return render_template("nba/prop_ladders.html", **context)


@nba_bp.get("/api/props")
@nba_bp.get("/api/prop-ladders")
def api_props():
    context = _props_response()
    return jsonify(build_rank_api_payload(context))


