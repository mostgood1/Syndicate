"""Compact per-game scoreboard chips for the betting-board mini game cards.

Layer 1 (per-sport market board) and Layer 2 (curated betting board) both
render a strip of mini game cards, but until now those cards only showed
matchup text and an opportunity count. This module hydrates them with real
game state -- team abbreviations, live scores, an inning/quarter/clock (or
scheduled-start) status token, and which side currently leads -- sourced
from the same per-sport provider game payloads the home page rails already
read. Serving happens through one shared endpoint so both layers poll a
single, artifact-backed source instead of each re-deriving game state.
"""

from __future__ import annotations

import inspect
import os
import re
import threading
import time

from syndicate.features.shared.single_flight import SingleFlight
from contextlib import nullcontext
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from syndicate.features.shared.live_gameline_score import LEVEL_FINAL_IS_A_BAD_ROW
from syndicate.features.shared.timezone import CENTRAL_TIMEZONE, central_today_iso

_BASKETBALL_SPORTS = {"nba", "wnba", "ncaab", "wncaab"}
_FOOTBALL_SPORTS = {"nfl", "ncaaf"}

_CACHE_TTL_SECONDS = 30.0
# `#632`: ONE fan-out at a time per (date, sports). The read above and the write
# below had NOTHING between them, so N concurrent misses each ran the whole
# per-sport (and per-league, two matchdays, for soccer) fan-out. MEASURED on
# production 2026-09-08: `/api/board/game-chips` served
# `source=inline_artifact_stale` on 5 of 5 probes with the worker artifact
# 245-304 s old against its 120 s threshold -- so the artifact path is
# effectively dead and EVERY request runs this build. Latency ranged 305 ms
# (cache hit) to 5,113 ms (real build), and 20% of organic requests to that
# route exceeded the 5 s health-check budget.
#
# The lease was 120 s, "longer than any observed build". It is not any more:
# MEASURED on the local fleet 2026-10-06 18:53-19:00Z (host CPU at 100%), cold
# `/api/board/game-chips` requests took 234-404 s EACH, ~7 concurrent -- every
# one of web's 8 slots running its own copy of the same fan-out for ~6 minutes,
# and `/healthz` queued behind them (lane `web-restart-healthz`). Two exits let a
# second build start while the first was alive: the lease expiring under a slow
# builder, and a cold waiter falling through after its 120 s wait. Each extra
# build competes for the same CPU, so every build got slower -- a herd that feeds
# itself. Builds release in `finally`, and the cache dies with the process, so the
# lease only has to outlive a SLOW builder; a hung one delays the key, nothing more.
_CHIP_BUILD_LEASE_SECONDS = 900.0
_CHIP_BUILD_FLIGHT = SingleFlight(lease_seconds=_CHIP_BUILD_LEASE_SECONDS)
# How often a waiter re-checks that the builder is still alive.
_CHIP_WAITER_POLL_SECONDS = 30.0
# How stale a chip list may be while a rebuild is IN FLIGHT. 10x the TTL = 300 s.
# Generous on purpose: the path this replaces was serving a worker artifact
# measured at 245-304 s old, so a 300 s bound is strictly fresher than the
# behaviour it stands in for, and the alternative is holding a gunicorn slot.
_CHIP_STALE_TTL_MULTIPLE = 10.0
_cache_lock = threading.Lock()
# Key: (date, sports) for full chips, (date, sports, "lean") for lean ones -- never one for the other.
_cache: dict[tuple, tuple[float, list[dict[str, Any]]]] = {}

# LEAN CHIPS (todo #790 lever (ii), lane `nba-grid-lean-chips`, user 2026-11-18 "Yes, build it"). The book grid's
# game-state join (`board_enrichment.attach_game_state`) reads a chip's identity (teams, game_key, matchup), state,
# start, status_token, scores and line score -- nothing else. A FULL chip also fetches, per live NBA/WNBA game, an
# ESPN summary for the bonus text; builds the football situation, the NHL/soccer trend, the board's plays line and
# the interval projections; and NBA's cards context is deep-copied twice (2.41 MB each, 0.08-0.28 s a copy measured
# on the fleet 11-17). All of that lands in `situation` / `plays` / `intervals`, which the grid never reads.
# MEASURED 11-17 (5 NBA games): the grid's NBA chip stage was 2.6 s median in the worker, 3.2 s with 3 live, ~1.4 s
# of it ESPN requests. Lean chips skip exactly those, keep every field the grid reads, and sit under their own cache
# key so no full-chip caller (board, rail, layer 2) is ever served a lean list. Off switch for the GRID's use:
# SYNDICATE_BOOK_GRID_LEAN_CHIPS=off (absent = ON).
BOOK_GRID_LEAN_CHIPS_ENV = "SYNDICATE_BOOK_GRID_LEAN_CHIPS"


def book_grid_lean_chips_enabled() -> bool:
    return str(os.environ.get(BOOK_GRID_LEAN_CHIPS_ENV) or "").strip().lower() not in ("0", "off", "false", "no")


def _read_only_cards_scope(slug: str):
    """NBA's cards context without its deepcopies, for a caller that only READS the games (lean chips). Any other
    sport, or an NBA module without the scope (deploy skew), gets the ordinary copying call."""
    if slug != "nba":
        return nullcontext()
    try:
        from syndicate.features.nba.cards import cards_context_read_only
    except Exception:  # noqa: BLE001 -- deploy skew: copy as before
        return nullcontext()
    return cards_context_read_only()


def _text(value: Any) -> str:
    return str(value or "").strip()


def _score_value(value: Any) -> str | None:
    # A NUMERIC ZERO IS A REAL SCORE. `_text` is `str(value or "")`, so an int
    # 0 collapses to "" and every scoreless team lost its score on the chip --
    # in every sport, not just the one this was found in. Found 2026-08-13
    # while wiring NFL game state: GB @ PIT read `away 3, home None` in Q1
    # rather than 3-0, and a 0-0 first quarter showed no score at all.
    # Handled here rather than in `_text`, whose other callers are labels and
    # names where the falsy-collapse is harmless and widening it is risk with
    # no benefit.
    # A FRACTIONAL VALUE IS NOT A SCORE IN ANY SPORT THIS PLATFORM CARRIES.
    # Runs, points and goals are whole numbers, so a `85.43` arriving here is
    # necessarily an ESTIMATE that leaked into an observation's slot -- and this
    # function is the one choke point every sport's chip passes through.
    #
    # MEASURED 2026-08-26, user-reported: the Layer 2 strip showed
    # `GSV 85.43 / CON 68.94` under a LIVE badge. `cards.py`'s WNBA live-state
    # row falls back to the SmartSim PROJECTED point total until a real ESPN
    # boxscore row matches, and `#160`'s guard in `_apply_wnba_live_scores` gates
    # on whether the GAME is underway rather than on whether the NUMBER is an
    # observation -- so a tipped-off game with no matched boxscore sails through.
    #
    # FIXING ONLY THAT GUARD IS INERT, which a test caught before this shipped:
    # `_side_score` falls through to `live_state.<side>_pts`, so refusing to SET
    # `away["score"]` upstream just means the projection is picked up one
    # candidate later. Both halves are needed; this is the half that holds for a
    # source nobody has written yet.
    #
    # REFUSED, NOT ROUNDED. Rounding 85.43 to 85 produces a plausible score and
    # destroys the only evidence that it was never real. None renders as "-",
    # which is honestly "unknown".
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return str(int(number)) if number.is_integer() else None
    text = _text(value)
    if not text or text in {"-", "None"}:
        return None
    try:
        number = float(text)
    except Exception:
        return None
    if number.is_integer():
        return str(int(number))
    return None


def _side_label(game: dict[str, Any], side: str) -> str:
    container = game.get(side) if isinstance(game.get(side), dict) else {}
    fallback = "Away" if side == "away" else "Home"
    return (
        _text(container.get("abbr"))
        or _text(game.get(f"{side}_tri"))
        or _text(game.get(f"{side}_abbr"))
        or _text(game.get(f"{side}_label"))
        or _text(container.get("name"))
        or _text(game.get(f"{side}_name"))
        or _text(game.get(side) if isinstance(game.get(side), str) else "")
        or fallback
    )


def _side_name(game: dict[str, Any], side: str) -> str:
    """The FULL club name, where the provider's game carries one.

    The chip's `abbr` is a display label and is not always a usable join key:
    soccer tri-codes collide across leagues (`STL` is both Standard Liege and
    St. Louis CITY SC), so `team_aliases` correctly refuses to resolve them and
    a board row joined on abbr alone cannot be matched. Every sport's card
    builder already has the full name in the same dict -- carrying it on the
    chip costs nothing and gives the join an unambiguous key. Empty when the
    provider has only a label, in which case the join falls back to `abbr`
    exactly as before.
    """
    container = game.get(side) if isinstance(game.get(side), dict) else {}
    return _text(container.get("name")) or _text(game.get(f"{side}_name"))


def _side_key(sport: str, game: dict[str, Any], side: str) -> str | None:
    """The club's CANONICAL name, for joining a chip to a board row.

    THE BROWSER WAS APPROXIMATING A MAP THE SERVER ALREADY HAS. `#365` added a
    normalised chip index because chip names come from the league's card
    builder and a Layer 2 row's matchup comes from the odds feed, which spells
    the same clubs differently. String normalisation closes most of that gap
    (accents, punctuation, club-type affixes) and CANNOT close the rest,
    because the remainder is not a spelling difference at all -- it is two
    different names for one club:

        odds feed "Athletic Bilbao"                vs chip "Athletic Club"
        odds feed "Real Racing Club de Santander"  vs chip "Racing Santander"

    Measured 2026-08-24 over the real chips for the La Liga week: 9 of 13
    fixtures joined, 4 did not, and all 4 were those two clubs. The cards for
    them printed the odds-feed spelling verbatim beside cards showing
    tri-codes -- the reported "mismatched team names".

    NO AMOUNT OF NORMALISATION FIXES THOSE and trying is actively dangerous:
    matching "athletic bilbao" to "athletic club" means dropping a city
    qualifier, which is exactly what collapses Manchester United into
    Manchester City. `normalizeClubName`'s own comment pins those two clubs
    for that reason.

    `team_aliases.canonical_team` already resolves BOTH spellings of both
    clubs to one name -- it is the map `_SOCCER_VENDOR_NAME_ALIASES` maintains,
    every entry of it quoted from a production reading. Stamping its answer on
    the chip lets the board row and the chip join on a value neither of them
    had to spell the same way, and leaves the JS normalisation as the fallback
    for clubs the map does not know rather than as the mechanism.

    None when the sport has no alias map or the club is unresolvable; the
    existing indexes still apply, so this only ever ADDS a join.

    `chip_join_key`, NOT `canonical_team`. They are the same answer for every
    sport with an alias map; they differ for NCAAF, whose map is empty ON
    PURPOSE and must stay that way (`chip_join_key`'s docstring carries the
    measurement and the reverted attempt it comes from). Asking for the display
    join's key by name is also what keeps the two halves of this join --
    `layer2_board._canonical_team_key` stamps the other one -- reading the same
    function rather than two that can drift.
    """
    name = _side_name(game, side) or _side_label(game, side)
    if not name:
        return None
    try:
        from syndicate.features.shared.team_aliases import chip_join_key

        return chip_join_key(sport, name)
    except Exception:
        # A chip that cannot resolve an alias is still a usable chip. This is a
        # display join, not a correctness gate -- raising here would take out
        # the whole scoreboard strip for every sport.
        return None


def _side_score(game: dict[str, Any], side: str) -> str | None:
    container = game.get(side) if isinstance(game.get(side), dict) else {}
    status = game.get("status") if isinstance(game.get("status"), dict) else {}
    live_state = game.get("live_state") if isinstance(game.get("live_state"), dict) else {}
    status_score = status.get("score") if isinstance(status.get("score"), dict) else {}
    plain_score = game.get("score") if isinstance(game.get("score"), dict) else {}
    for candidate in (
        container.get("score"),
        status.get(f"{side}_score"),
        status_score.get(side),
        plain_score.get(side),
        game.get(f"{side}_score"),
        live_state.get(f"{side}_pts"),
        live_state.get(f"{side}_score"),
    ):
        value = _score_value(candidate)
        if value is not None:
            return value
    return None


# Games that WILL NOT BE PLAYED as scheduled. MLB's `abstractGameState` maps
# every one of these onto **"Final"**, so reading that field alone presents a
# postponed game as finished.
#
# Measured on production 2026-09-23: TOR @ BAL, gamePk 824785, StatsAPI
# `detailedState: "Postponed"`, `codedGameState: "D"`, `abstractGameState:
# "Final"`. The chip served `state: "final"`, `status_token: "FINAL"` -- and
# `start_time_utc: 2026-09-23T17:35:00Z`, a game that had "finished" but starts
# tomorrow. It had been rescheduled into the next day's split doubleheader.
#
# The 0-0 guard below ALREADY caught that something was wrong -- it stamped
# `level_final_impossible_for_sport` and suppressed the score -- but it named
# the wrong cause and let the FINAL token through. `codedGameState` is the
# field that discriminates and nothing read it.
_NOT_PLAYED_CODED = {"D": "POSTPONED", "C": "CANCELLED", "U": "SUSPENDED"}
# Text is the FALLBACK, because not every provider passes the coded state.
# Ordered longest-first is unnecessary here; the tokens do not overlap.
_NOT_PLAYED_TEXTS = (
    ("postponed", "POSTPONED"),
    ("cancelled", "CANCELLED"),
    ("canceled", "CANCELLED"),
    ("suspended", "SUSPENDED"),
)


def _not_played_token(game: dict[str, Any], status_texts: str) -> str | None:
    """`POSTPONED` / `CANCELLED` / `SUSPENDED`, or None for an ordinary game."""
    status = game.get("status") if isinstance(game.get("status"), dict) else {}
    live_state = game.get("live_state") if isinstance(game.get("live_state"), dict) else {}
    for source in (status, live_state, game):
        if not isinstance(source, dict):
            continue
        coded = _text(source.get("codedGameState") or source.get("coded_game_state")).strip().upper()
        if coded in _NOT_PLAYED_CODED:
            return _NOT_PLAYED_CODED[coded]
    for needle, token in _NOT_PLAYED_TEXTS:
        if needle in status_texts:
            return token
    return None


def _status_texts(game: dict[str, Any]) -> str:
    """Every status string this game carries, lowercased into one haystack.

    Shared so `_game_flags` and `build_game_chip` cannot drift about what they
    are reading -- two readers of the same question disagreeing is a cost this
    file has already paid once, in the 0-0 final guard below.
    """
    status = game.get("status") if isinstance(game.get("status"), dict) else {}
    live_state = game.get("live_state") if isinstance(game.get("live_state"), dict) else {}
    return " ".join(
        _text(value).lower()
        for value in (status.get("abstract"), status.get("detailed"), status.get("status"),
                      live_state.get("status"), game.get("status_badge"))
    )


def _game_flags(game: dict[str, Any]) -> tuple[bool, bool]:
    status = game.get("status") if isinstance(game.get("status"), dict) else {}
    live_state = game.get("live_state") if isinstance(game.get("live_state"), dict) else {}
    state_text = _text(game.get("gameState")).upper()
    status_texts = _status_texts(game)
    # BEFORE the live/final reads, because "Final" is exactly what MLB reports
    # for these and the text check below would otherwise win.
    if _not_played_token(game, status_texts) is not None:
        return False, False
    is_live = bool(
        game.get("shared_is_live")
        or status.get("is_live")
        or status.get("in_progress")
        or live_state.get("in_progress")
        or state_text in {"LIVE", "CRIT"}
        or "in progress" in status_texts
        or status_texts.startswith("live")
        or " live" in status_texts
    )
    is_final = bool(
        status.get("is_final")
        or status.get("final")
        or live_state.get("final")
        or state_text in {"OFF", "FINAL"}
        or "final" in status_texts
    )
    if is_final:
        is_live = False
    return is_live, is_final


_INNING_TEXT_RE = re.compile(r"\b(top|bottom|bot|middle|mid|end)\b[^0-9]{0,12}(\d{1,2})", re.IGNORECASE)
_PERIOD_CLOCK_RE = re.compile(r"\b(?:Q|P)(\d)\b[\s|·-]*(\d{1,2}:\d{2})?", re.IGNORECASE)
_ORDINAL_INNING_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\b")

_HALF_TOKENS = {"top": "TOP", "bottom": "BOT", "bot": "BOT", "middle": "MID", "mid": "MID", "end": "END"}


def _live_status_token(sport: str, game: dict[str, Any]) -> str | None:
    live_state = game.get("live_state") if isinstance(game.get("live_state"), dict) else {}
    status = game.get("status") if isinstance(game.get("status"), dict) else {}

    if sport == "mlb":
        half = _text(live_state.get("half") or live_state.get("inning_state") or live_state.get("inning_half")).lower()
        inning = _text(live_state.get("inning") or live_state.get("current_inning"))
        if half in _HALF_TOKENS and inning.isdigit():
            return f"{_HALF_TOKENS[half]} {inning}"
        for source in (live_state.get("status"), status.get("detailed"), game.get("detail"), game.get("summary")):
            text = _text(source)
            if not text:
                continue
            match = _INNING_TEXT_RE.search(text)
            if match:
                return f"{_HALF_TOKENS[match.group(1).lower()]} {match.group(2)}"
            ordinal = _ORDINAL_INNING_RE.search(text)
            if ordinal and ("inning" in text.lower() or "top" in text.lower() or "bot" in text.lower()):
                return f"INN {ordinal.group(1)}"
        return None

    if sport == "soccer":
        # Soccer's clock is a MINUTE COUNTING UP, not a period plus a countdown,
        # and its own scoreboards render it that way -- "83'", "90'+7'". The
        # generic branch below would emit "P2 " (period prefix, no clock),
        # which is both wrong for the sport and empty of the one number a
        # viewer wants. Same shape as the `mlb` branch above: a sport whose
        # clock does not fit the shared model gets its own branch rather than
        # bending the shared one.
        #
        # `clock` is ESPN's display string, put there by soccer's
        # `_live_state_block`. Falls through to None when absent, which is the
        # pre-existing behaviour -- soccer has never had a live token.
        clock = _text(live_state.get("clock"))
        if clock:
            return clock
        return None

    prefix = "Q" if sport in _BASKETBALL_SPORTS or sport in _FOOTBALL_SPORTS else "P"
    period = _text(live_state.get("period") or game.get("period") or live_state.get("quarter"))
    clock = _text(live_state.get("clock") or game.get("clock") or live_state.get("game_clock"))
    if sport in {"ncaab", "wncaab"} and period.isdigit():
        # Men's college basketball plays two HALVES, women's four QUARTERS; ESPN's period after
        # regulation is overtime. "Q2 12:34" for a men's second half was the NBA token on a sport
        # without quarters, and "Q5" would be a women's overtime.
        from syndicate.features.college_basketball.league import league_for

        return f"{league_for(sport).period_label(int(period))} {clock}".strip()
    if period.isdigit():
        return f"{prefix}{period} {clock}".strip()
    for source in (live_state.get("status"), status.get("detailed"), game.get("detail")):
        text = _text(source)
        if not text:
            continue
        match = _PERIOD_CLOCK_RE.search(text)
        if match:
            token = f"{prefix}{match.group(1)}"
            if match.group(2):
                token = f"{token} {match.group(2)}"
            return token
    return None


_CLOCK_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})\s*([AP])\.?M?\.?$", re.IGNORECASE)


def _scheduled_status_token(game: dict[str, Any]) -> str | None:
    candidates = [
        game.get("scheduled_start_utc"),
        game.get("start_time_utc"),
        # WNBA's own game-list builder (wnba/cards.py) stamps the real ISO
        # commence timestamp onto "startTime" (camelCase) -- confirmed via
        # its own test suite (test_source_cards_payload_uses_live_supplement
        # _for_today asserts first_game["startTime"] == an ISO string).
        # Missing this key meant every WNBA chip's status_token/start_time_utc
        # came back None, which then also broke Games-strip start-time
        # sorting for WNBA specifically (#160 follow-up).
        game.get("startTime"),
        game.get("gameDate"),
        game.get("game_date"),
        game.get("scheduled"),
        game.get("scheduled_start"),
        game.get("commence_time"),
        (game.get("odds") or {}).get("commence_time") if isinstance(game.get("odds"), dict) else None,
    ]
    for value in candidates:
        text = _text(value)
        if not text or "T" not in text:
            continue
        normalized = text.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except Exception:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        local_dt = parsed.astimezone(CENTRAL_TIMEZONE)
        hour_minute = local_dt.strftime("%I:%M").lstrip("0")
        meridiem = "P" if local_dt.strftime("%p") == "PM" else "A"
        time_token = f"{hour_minute}{meridiem} CT"
        # Mirrors home.py's _scheduled_status_line: a chip strip can span
        # several days at once (soccer's week-keyed schedule is the clearest
        # case, but a "today" filter that slips can mix days for any sport),
        # so a time-only token is ambiguous about which day it's for. Only
        # tag the date on when it isn't today, to keep the common case terse.
        if local_dt.date().isoformat() != central_today_iso():
            return f"{local_dt.strftime('%a')} {local_dt.strftime('%b')} {local_dt.strftime('%d').lstrip('0')} · {time_token}"
        return time_token
    # Some cards payloads (e.g. MLB's) carry only a pre-formatted local
    # display time like "3:10 PM" with no ISO timestamp, so the loop above
    # never runs and this game's date silently disappears -- a "Tomorrow"
    # tab game read identically to a same-day one. The calendar date is
    # usually still available as a plain "YYYY-MM-DD" string (game_date/
    # gameDate) even without a full ISO timestamp; resolve the day-prefix
    # from that instead of skipping it.
    game_date = _text(game.get("game_date") or game.get("gameDate"))
    day_prefix = None
    if game_date:
        try:
            parsed_date = datetime.strptime(game_date[:10], "%Y-%m-%d").date()
        except Exception:
            parsed_date = None
        if parsed_date is not None and parsed_date.isoformat() != central_today_iso():
            day_prefix = f"{parsed_date.strftime('%a')} {parsed_date.strftime('%b')} {parsed_date.strftime('%d').lstrip('0')}"
    for value in (game.get("startTime"), game.get("start_time"), game.get("start_time_local")):
        text = _text(value)
        match = _CLOCK_TIME_RE.match(text)
        if match:
            time_token = f"{int(match.group(1))}:{match.group(2)}{match.group(3).upper()} CT"
            return f"{day_prefix} · {time_token}" if day_prefix else time_token
    # A KICKOFF THE SCHEDULE HAS NOT SET YET (`start_time_tbd`, from CFBD's
    # `startTimeTBD`) reads TBD on its own day, never an invented clock. Until
    # 2026-09-11 the NCAAF chip carried CFBD's 00:00-Eastern placeholder as its
    # start, so four Saturday games read "11:00P CT" on Friday's strip.
    if game.get("start_time_tbd"):
        return f"{day_prefix} · TBD" if day_prefix else "TBD"
    return None


_START_TIME_ISO_FIELDS = (
    "scheduled_start_utc",
    "start_time_utc",
    # WNBA's own game-list builder stamps the real ISO commence timestamp
    # onto "startTime" (camelCase) -- without this key, every WNBA chip's
    # start_time_utc came back None, so it sorted last on the Games strip
    # and showed no date/time at all, making a real game indistinguishable
    # from a phantom one (#160 follow-up).
    "startTime",
    "gameDate",
    "game_date",
    "scheduled",
    "scheduled_start",
    "commence_time",
)


def _resolve_scheduled_start_utc(game: dict[str, Any]) -> datetime | None:
    # A game's ORIGINAL scheduled start, independent of its current
    # live/final/pregame state -- used to order the Games mini-card strip
    # by kickoff time (requested: live games front of the rail sorted by
    # when they started, pregame games in start-time order) rather than by
    # opportunity count, which had no relationship to chronology at all.
    for key in _START_TIME_ISO_FIELDS:
        text = _text(game.get(key))
        if not text or "T" not in text:
            continue
        normalized = text.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except Exception:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    nested_commence = (game.get("odds") or {}).get("commence_time") if isinstance(game.get("odds"), dict) else None
    nested_text = _text(nested_commence)
    if nested_text and "T" in nested_text:
        try:
            parsed = datetime.fromisoformat(nested_text.replace("Z", "+00:00"))
        except Exception:
            parsed = None
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
    # No ISO timestamp -- same plain-date-plus-formatted-clock fallback as
    # _scheduled_status_token's own fallback (MLB's cards payload shape).
    date_text = _text(game.get("game_date") or game.get("gameDate"))
    if not date_text:
        return None
    try:
        date_value = datetime.strptime(date_text[:10], "%Y-%m-%d").date()
    except Exception:
        return None
    clock_text = _text(game.get("startTime") or game.get("start_time") or game.get("start_time_local"))
    match = _CLOCK_TIME_RE.match(clock_text)
    hour, minute = 12, 0
    if match:
        hour = int(match.group(1)) % 12
        minute = int(match.group(2))
        if match.group(3).upper() == "P":
            hour += 12
    local_dt = datetime(date_value.year, date_value.month, date_value.day, hour, minute, tzinfo=CENTRAL_TIMEZONE)
    return local_dt.astimezone(timezone.utc)


def _game_key(game: dict[str, Any]) -> str:
    for key in ("gamePk", "game_id", "event_id", "game_pk", "id"):
        value = _text(game.get(key))
        if value:
            return value
    return ""


def _matchup_text(game: dict[str, Any]) -> str:
    matchup = game.get("matchup")
    if isinstance(matchup, str) and matchup.strip():
        return matchup.strip()
    away = _side_label(game, "away")
    home = _side_label(game, "home")
    return f"{away} @ {home}"


# THE LIVE SITUATION, beyond the clock `[2026-10-08, lane layer2-board-ui-redesign,
# LOAN from web-restart-healthz: build_game_chip output fields ONLY]`. User: the
# games rail must show "all relevant game info" once live. Built ONLY from text the
# provider already fetched (no new network or file IO per chip -- the loan's
# condition): MLB's `live_state.status` already reads "In Progress | Top 7 | 1 out",
# and football/hockey detail strings carry down-and-distance or power-play text
# when the source sends them. Parts the status token already shows, and bare state
# words, are dropped; capped so a chip stays small.
_SITUATION_NOISE = {"in progress", "live", "final", "scheduled", "pre-game", "pregame", "warmup", "delayed start"}
_SITUATION_MAX_CHARS = 40
_CLOCK_PERIOD_TEXT_RE = re.compile(r"\d{1,2}:\d{2}\s*-\s*(?:\d(?:st|nd|rd|th)|OT\d?)", re.IGNORECASE)
_SITUATION_SEPARATOR = " · "


def _fit_situation(text: str | None) -> str | None:
    """The live line within `_SITUATION_MAX_CHARS`, cut only between whole parts.

    A plain slice cut mid-word (lane chip-situation-cut, user 2026-11-18 "Fix the chip cut"): the 41-character
    "BAL ball · 1st & Goal at LAC 2 · red zone" was served ending "red zon". A line over the cap keeps its
    leading " · " parts that fit and drops the rest whole -- leading, because every line puts the main fact
    first (who has the ball, the outs, the run). A first part too long on its own ends at its last full
    word with an ellipsis. A line within the cap is returned as it is."""
    if not text:
        return None
    text = str(text)
    if len(text) <= _SITUATION_MAX_CHARS:
        return text
    kept: list[str] = []
    for part in text.split(_SITUATION_SEPARATOR):
        if len(_SITUATION_SEPARATOR.join([*kept, part])) > _SITUATION_MAX_CHARS:
            break
        kept.append(part)
    if kept:
        return _SITUATION_SEPARATOR.join(kept)
    head = text[: _SITUATION_MAX_CHARS - 1]
    space = head.rfind(" ")
    return (head[:space] if space > 0 else head).rstrip(" ·") + "…"


def _side_logo(sport: str, game: dict[str, Any], side: str) -> str | None:
    """Team logo from the cached branding index (`team_logos`) -- read once per
    process, so no IO per chip (the loan's condition). None when unknown."""
    try:
        from syndicate.features.shared.team_logos import logo_url

        found = logo_url(sport, _side_name(game, side), _side_key(sport, game, side), _side_label(game, side))
    except Exception:  # noqa: BLE001 -- a logo must never break a chip
        found = None
    if found:
        return found
    # The game's OWN logo when the branding index has none -- women's college basketball has no branding
    # snapshot, but its D1 slate carries ESPN's logo URL per side (lane wncaab-module).
    container = game.get(side) if isinstance(game.get(side), dict) else {}
    return _text(container.get("logo")) or None


def _live_situation(game: dict[str, Any], status_token: str | None) -> str | None:
    live_state = game.get("live_state") if isinstance(game.get("live_state"), dict) else {}
    status = game.get("status") if isinstance(game.get("status"), dict) else {}
    token = _text(status_token).lower()
    for source in (live_state.get("situation"), live_state.get("status"), status.get("detailed"), game.get("detail")):
        text = _text(source)
        if not text:
            continue
        parts = [part.strip() for part in re.split(r"\s*[|·]\s*", text) if part.strip()]
        kept = []
        for part in parts:
            low = part.lower()
            if low in _SITUATION_NOISE or (token and (low == token or low in token or token in low)):
                continue
            if _INNING_TEXT_RE.fullmatch(part) or _PERIOD_CLOCK_RE.fullmatch(part):
                continue
            if _CLOCK_PERIOD_TEXT_RE.fullmatch(part):
                # ESPN's "8:34 - 1st" restates the status token's Q1 8:34.
                continue
            kept.append(part)
        if kept:
            return _fit_situation(_SITUATION_SEPARATOR.join(kept))
    return None


def build_game_chip(sport: str, game: dict[str, Any]) -> dict[str, Any]:
    sport_slug = _text(sport).lower()
    is_live, is_final = _game_flags(game)
    away_score = _side_score(game, "away")
    home_score = _side_score(game, "home")
    zero_zero = away_score == "0" and home_score == "0"
    score_suppressed: str | None = None
    not_played_token = _not_played_token(game, _status_texts(game))
    # A game that will not be played has no score to show, and its reason is
    # its own: `pregame_placeholder` would say the game is still coming, which
    # for a postponement is only true of a DIFFERENT game on another date.
    if not_played_token is not None and zero_zero:
        score_suppressed = f"game_{not_played_token.lower()}"
    # A 0-0 score on a game that is neither live nor final is a schedule
    # placeholder, not a real score.
    elif zero_zero and not is_live and not is_final:
        score_suppressed = "pregame_placeholder"
    # AND SO IS A 0-0 "FINAL" IN A SPORT THAT CANNOT END LEVEL. `is_final` and
    # the score come from unrelated fields -- `_game_flags` reads status text,
    # `_side_score` walks seven candidates -- so a game whose status has
    # advanced to FINAL while its score is still the schedule placeholder used
    # to pass 0-0 through as an observed result.
    #
    # Measured 2026-08-27 (MLB): `finals_seen=1462, finals_level=644` (44%),
    # `games_with_outcome` 4 instead of ~15, the rest reported as
    # `no_final_outcome_for_game`. Same instant, 08-26 read `finals_seen=3115,
    # finals_level=0`.
    #
    # THIS RECOVERS NO GAMES. The scores are absent from this payload and
    # `build_finals_index` already skipped these rows for MLB. What it fixes is
    # the LIE -- 644 placeholders counted as observed finals, which aimed the
    # diagnostics at the scorer instead of at the missing upstream data.
    #
    # ALLOWLIST, NOT A NEGATION. Nulling is the DESTRUCTIVE direction: a 0-0
    # final is REAL in soccer/nfl/ncaaf, and suppressing it would re-break
    # exactly what the draw fix (`a293bf14`) landed. So only sports KNOWN to be
    # unable to draw are touched, and an unknown sport keeps its score. And
    # `not is_live`, because a live 0-0 is a genuine scoreline.
    elif zero_zero and is_final and not is_live and sport_slug in LEVEL_FINAL_IS_A_BAD_ROW:
        score_suppressed = "level_final_impossible_for_sport"
    # A NAMED REASON, NOT A SILENT NONE (`learnings.md 2026-08-28`, "grading an
    # AMBIGUOUS zero as a definite outcome"): a value that two different states
    # both produce is not evidence for either, and refusing it without saying
    # why just moves the ambiguity somewhere nobody audits.
    if score_suppressed:
        away_score = None
        home_score = None

    if not_played_token is not None:
        # ITS OWN STATE, not one of the three. Every downstream gate tests for
        # `live`/`in_progress` or `final` explicitly, so a fourth value falls
        # through all of them -- which is the correct handling for a game that
        # is not being played: no live pricing, no settled outcome.
        state = not_played_token.lower()
        status_token = "PPD" if not_played_token == "POSTPONED" else not_played_token
    elif is_final:
        state = "final"
        status_token = "FINAL"
    elif is_live:
        state = "live"
        status_token = _live_status_token(sport_slug, game) or "LIVE"
    else:
        state = "pregame"
        status_token = _scheduled_status_token(game)

    leader: str | None = None
    if state in {"live", "final"} and away_score is not None and home_score is not None:
        try:
            away_n, home_n = float(away_score), float(home_score)
            if away_n > home_n:
                leader = "away"
            elif home_n > away_n:
                leader = "home"
        except Exception:
            leader = None

    start_time_utc = _resolve_scheduled_start_utc(game)
    return {
        "sport": sport_slug,
        # #162: only ever set by soccer's own game builders
        # (soccer/cards.py) -- "MLS"/"La Liga" etc., so a consumer can show
        # the specific league instead of the generic sport label. None for
        # every other sport.
        "league": _text(game.get("league")) or None,
        "league_display": _text(game.get("league_display")) or None,
        "game_key": _game_key(game),
        "matchup": _matchup_text(game),
        # `key` is the CANONICAL club name from the server's own alias map, and
        # it exists because the browser was approximating that map with string
        # normalisation and could not close the last gap. See `_side_key`.
        "away": {
            "abbr": _side_label(game, "away"),
            "name": _side_name(game, "away"),
            "key": _side_key(sport_slug, game, "away"),
            "score": away_score,
            "logo": _side_logo(sport_slug, game, "away"),
        },
        "home": {
            "abbr": _side_label(game, "home"),
            "name": _side_name(game, "home"),
            "key": _side_key(sport_slug, game, "home"),
            "score": home_score,
            "logo": _side_logo(sport_slug, game, "home"),
        },
        "state": state,
        "status_token": status_token,
        # Why the score is None, when it is. None means "the score stands as
        # given" -- absent is NOT a suppression. Additive: every consumer reads
        # this chip with `.get()`.
        "score_suppressed": score_suppressed,
        "leader": leader,
        "start_time_utc": start_time_utc.isoformat() if start_time_utc else None,
        # Live only; None otherwise. Additive: every consumer reads with .get().
        # The sport-specific line (runners / down & distance / red cards) when
        # the game carries it, else the cleaned status text as before.
        "situation": (_chip_live_detail(sport_slug, game, start_time_utc) or _live_situation(game, status_token)) if state == "live" else None,
        # Pregame only (mockup 4, lane games-rail-full-detail): probables /
        # goalies / slot, and the line. None when no source has any of it.
        "footer": _chip_footer(sport_slug, game, start_time_utc) if state == "pregame" else None,
    }


def _chip_live_detail(sport: str, game: dict[str, Any], start_utc: datetime | None = None) -> str | None:
    try:
        from syndicate.features.shared.game_chip_detail import live_detail

        text = live_detail(sport, game, start_utc, {"home": _side_label(game, "home"), "away": _side_label(game, "away")})
    except Exception:  # noqa: BLE001 -- a detail line must never break a chip
        return None
    return _fit_situation(text)


def _chip_footer(sport: str, game: dict[str, Any], start_utc: datetime | None) -> str | None:
    try:
        from syndicate.features.shared.game_chip_detail import pregame_footer

        return pregame_footer(
            sport,
            game,
            away=_side_label(game, "away"),
            home=_side_label(game, "home"),
            away_name=_side_name(game, "away"),
            home_name=_side_name(game, "home"),
            start_utc=start_utc,
        )
    except Exception:  # noqa: BLE001
        return None


def _attach_linescore(sport: str, game: dict[str, Any], chip: dict[str, Any], date_value: str, *, lean: bool = False) -> None:
    """Per-interval scores (R/H/E for MLB) on a live or final chip
    (`game_chip_linescore`, user 2026-10-13). The game's OWN Central date,
    not the requested one: the rail carries other days' games too.

    `lean` (the book grid's chips): the line score, the clock / inning token and the score sums as always, but not
    the football situation or the NBA/WNBA bonus text -- both only write `situation`, and the bonus costs an ESPN
    summary request per live game."""
    try:
        from syndicate.features.shared.game_chip_linescore import linescore

        start = chip.get("start_time_utc")
        day = date_value
        if start:
            day = datetime.fromisoformat(str(start).replace("Z", "+00:00")).astimezone(CENTRAL_TIMEZONE).date().isoformat()
        away_abbr, home_abbr = (chip.get("away") or {}).get("abbr") or "", (chip.get("home") or {}).get("abbr") or ""
        game = {**game, "_away_key": (chip.get("away") or {}).get("key"), "_home_key": (chip.get("home") or {}).get("key")}
        box = linescore(sport, game, day, away_abbr=away_abbr, home_abbr=home_abbr, live=chip.get("state") == "live")
        # NHL's live feed carries the period but no clock ("P3"); ESPN has it.
        if sport in ("nhl", "nba", "wnba", "nfl", "ncaaf", "ncaab", "wncaab") and chip.get("state") == "live" and ":" not in str(chip.get("status_token") or ""):
            from syndicate.features.shared.game_chip_linescore import live_clock_token

            token = live_clock_token(sport, game, day, away_abbr=away_abbr, home_abbr=home_abbr)
            if token:
                chip["status_token"] = token
        # MLB inning from StatsAPI's live linescore (the worker's token is as old
        # as its build: "TOP 7" served while the game was in the bottom 7th).
        if sport == "mlb" and chip.get("state") == "live":
            from syndicate.features.shared.game_chip_linescore import mlb_inning_token

            token = mlb_inning_token(game, day)
            if token:
                chip["status_token"] = token
        # Football: possession + down & distance from ESPN, replacing the
        # worker's copy (as old as its build) each pass (user 2026-10-14).
        if sport in ("nfl", "ncaaf") and chip.get("state") == "live" and not lean:
            from syndicate.features.shared.game_chip_linescore import football_situation

            fresh = football_situation(sport, game, day, away_abbr=away_abbr, home_abbr=home_abbr)
            if fresh is not None:
                # "" = ESPN has the game but nothing to say (halftime): the older copy is cleared, not kept.
                chip["situation"] = fresh or None
        # Basketball bonus on the live line, after the run (user 2026-10-14).
        # Rebuilt each pass: the serve-time re-read must replace, not stack.
        if sport in ("nba", "wnba") and chip.get("state") == "live" and not lean:
            from syndicate.features.shared.game_chip_linescore import live_bonus_text

            parts = [p for p in str(chip.get("situation") or "").split(" · ") if p and "bonus" not in p]
            bonus = live_bonus_text(sport, game, day, away_abbr=away_abbr, home_abbr=home_abbr)
            if bonus:
                parts.append(bonus)
            chip["situation"] = " · ".join(parts) or None
        if box:
            chip["linescore"] = box
            # A LIVE basketball / hockey chip shows the score of the SAME snapshot as its periods (user 2026-10-20: "the
            # NBA compact game cards arent adding up"). Measured that day, BOS @ DET Q2: the card read 35-36 beside
            # quarters 28+9 / 27+12 -- the score was the worker artifact's (up to 180 s old), the quarters ESPN's at
            # serve time (45 s cache). ESPN's score is the sum of the same payload's periods, so the sum IS the score
            # of what the card shows. Never NHL in a shootout: the winner gets one goal, not its shootout tally.
            if (chip.get("state") == "live" and sport in ("nba", "wnba", "nhl", "ncaab", "wncaab") and box.get("kind") == "periods"
                    and "SO" not in (box.get("labels") or [])):
                a_vals, h_vals = box.get("away") or [], box.get("home") or []
                away, home = chip.get("away") or {}, chip.get("home") or {}
                # Only a score the card already shows is replaced: an empty or suppressed live score stays as the
                # worker left it (`test_live_game_scores_are_never_filled`).
                shown = (away.get("score") not in (None, "") and home.get("score") not in (None, "")
                         and not chip.get("score_suppressed"))
                if shown and a_vals and h_vals and None not in a_vals and None not in h_vals:
                    a_sum, h_sum = sum(a_vals), sum(h_vals)
                    away["score"], home["score"] = str(a_sum), str(h_sum)
                    chip["leader"] = "away" if a_sum > h_sum else "home" if h_sum > a_sum else None
            # A FINAL with no score but a complete period line takes the sum:
            # past-date NBA chips served FINAL with both scores null (measured
            # 2026-10-13 on all four 10-12 games) while their pbp quarters were
            # all there. Never on a live game -- its periods are still moving.
            if chip.get("state") == "final" and box.get("kind") == "periods":
                away, home = chip.get("away") or {}, chip.get("home") or {}
                a_vals, h_vals = box.get("away") or [], box.get("home") or []
                if (away.get("score") in (None, "") and home.get("score") in (None, "")
                        and a_vals and h_vals and None not in a_vals and None not in h_vals):
                    a_sum, h_sum = sum(a_vals), sum(h_vals)
                    away["score"], home["score"] = str(a_sum), str(h_sum)
                    if a_sum != h_sum:
                        chip["leader"] = "away" if a_sum > h_sum else "home"
    except Exception:  # noqa: BLE001 -- a line score must never break a chip
        return


_SERVE_TIME_LINESCORE_SPORTS = {"nba", "wnba", "nhl", "mlb", "nfl", "ncaaf", "ncaab", "wncaab"}
_COLLEGE_BASKETBALL = ("ncaab", "wncaab")


def _chip_day(chip: dict[str, Any], date_value: str) -> str:
    start = chip.get("start_time_utc")
    if start:
        try:
            return datetime.fromisoformat(str(start).replace("Z", "+00:00")).astimezone(CENTRAL_TIMEZONE).date().isoformat()
        except ValueError:
            pass
    return date_value


def _refresh_soccer_live(chip: dict[str, Any]) -> None:
    """Minute, score and halves on a live soccer chip at serve time; a match
    ESPN calls completed becomes FINAL. Display only."""
    try:
        from syndicate.features.shared.game_chip_trend import soccer_live_state

        state = soccer_live_state(chip.get("league"), chip.get("game_key"))
        if not state:
            return
        away, home = chip.get("away") or {}, chip.get("home") or {}
        if state.get("away_score") not in (None, "") and state.get("home_score") not in (None, ""):
            away["score"], home["score"] = str(state["away_score"]), str(state["home_score"])
            a, h = _score_value(away["score"]), _score_value(home["score"])
            try:
                chip["leader"] = None if a == h else ("away" if float(a) > float(h) else "home")
            except (TypeError, ValueError):
                pass
        ah, hh = state.get("away_halves") or [], state.get("home_halves") or []
        if ah and hh and None not in ah and None not in hh:
            labels = ["1H", "2H", "ET1", "ET2", "PK"][: max(len(ah), len(hh))]
            chip["linescore"] = {"kind": "periods", "labels": labels, "away": ah, "home": hh}
        if state.get("completed"):
            chip["state"], chip["status_token"] = "final", "FINAL"
            chip["situation"] = None
        elif state.get("token"):
            chip["status_token"] = state["token"]
    except Exception:  # noqa: BLE001 -- never cost the scoreboard
        return


def _attach_trend(sport: str, game: dict[str, Any], chip: dict[str, Any], date_value: str) -> None:
    """NHL / soccer pressure on the live line -- their "on a 9-2 run" (user
    2026-10-14; `game_chip_trend`). Rebuilt each pass, never stacked."""
    if sport not in ("nhl", "soccer") or chip.get("state") != "live":
        return
    try:
        from syndicate.features.shared.game_chip_trend import live_trend

        away_abbr, home_abbr = (chip.get("away") or {}).get("abbr") or "", (chip.get("home") or {}).get("abbr") or ""
        if sport == "nhl":
            from syndicate.features.shared.game_chip_linescore import espn_event_id

            event_id = espn_event_id(sport, game, _chip_day(chip, date_value), away_abbr=away_abbr, home_abbr=home_abbr)
        else:
            event_id = game.get("event_id") or chip.get("game_key")
        trend = live_trend(sport, event_id=event_id, league=game.get("league") or chip.get("league"), away_abbr=away_abbr, home_abbr=home_abbr)
        # NHL's raw game state ("CRIT", "LIVE") leaked onto the live line; it is
        # not a situation. Old trend text is dropped so a re-read replaces it.
        parts = [p for p in str(chip.get("situation") or "").split(" · ")
                 if p and "pressing" not in p and not (sport == "nhl" and p.isupper() and p.isalpha())]
        parts = [p for p in parts if not re.match(r"^\d+–\d+ (shots|corners)", p) and not p.startswith("last ")]
        if trend:
            parts.append(trend)
        chip["situation"] = " · ".join(parts) or None
    except Exception:  # noqa: BLE001 -- a trend line must never break a chip
        return


def _attach_college_line(chip: dict[str, Any], date_value: str) -> None:
    """Run + bonus on a live college chip, re-read from the momentum file at serve time (it moves every
    150 s; the worker's chip build every 3-4 min). Replaces, never stacks."""
    if chip.get("state") != "live":
        return
    try:
        from syndicate.features.shared.game_chip_detail import college_live_line

        scores = {str(side.get("abbr")): side.get("score") for side in (chip.get("away") or {}, chip.get("home") or {})
                  if side.get("abbr") and side.get("score") not in (None, "")}
        line = college_live_line(chip["sport"], {"event_id": chip.get("game_key")}, _chip_day(chip, date_value), scores)
        # A run that has ended or a bonus that has reset must not outlive the file that stated it.
        kept = [p for p in str(chip.get("situation") or "").split(" · ") if p and " run" not in p and "bonus" not in p]
        chip["situation"] = line or (" · ".join(kept) or None)
    except Exception:  # noqa: BLE001 -- a live line must never break a chip
        return


def attach_served_linescores(chips: list[dict[str, Any]], date_value: str) -> None:
    """Line scores on WORKER-BUILT chips at serve time (NBA / WNBA / NHL only).

    Measured 2026-10-14 01:5xZ: tonight's live NBA / NHL chips came from the
    refresh-worker's artifact, built by code from before the live line score,
    and the worker rebuilt the board every 3-4 min during the games -- no idle
    window to restart it in. These three sports need only the chip's own key
    and tri-codes (ESPN id / team pair), so the web can add the line score
    itself; the 45 s-cached ESPN read is one request per league. Sports whose
    line score needs the provider's game dict (MLB feed, soccer box, football
    live_state) wait for the worker's own build.
    """
    for chip in chips or []:
        if not isinstance(chip, dict):
            continue
        if chip.get("sport") == "soccer" and chip.get("state") == "live":
            key = chip.get("game_key")
            _refresh_soccer_live(chip)
            _attach_trend("soccer", {"event_id": key, "league": chip.get("league")}, chip, date_value)
            continue
        if chip.get("sport") not in _SERVE_TIME_LINESCORE_SPORTS or chip.get("state") not in ("live", "final"):
            continue
        # A live chip is re-read every serve even when it already has a line
        # score: the worker's copy is as old as its last board build (3-4 min
        # during games), and the clock / periods move faster than that.
        if chip.get("linescore") and chip.get("state") != "live":
            continue
        if chip.get("state") == "live":
            chip["status_token"] = re.sub(r"\s*\d{1,2}:\d{2}$", "", str(chip.get("status_token") or "")).replace("END ", "") or None
        key = chip.get("game_key")
        built = chip.pop("linescore", None) if chip.get("state") == "live" else None
        _attach_linescore(chip["sport"], {"game_id": key, "event_id": key}, chip, date_value)
        if chip["sport"] in _COLLEGE_BASKETBALL:
            # The serve path has only the chip's key, not the slate's per-period scores: when ESPN's
            # board cannot be read, keep the worker's halves / quarters rather than erase them.
            if built and not chip.get("linescore"):
                chip["linescore"] = built
            _attach_college_line(chip, date_value)
        _attach_trend(chip["sport"], {"game_id": key, "event_id": key}, chip, date_value)
    # A live chip's interval projection, re-read at serve time like its line score: the worker's copy is as old as
    # its last board build, and the live re-sim publishes every tick. Pregame blocks stay as the worker built them.
    _attach_intervals(chips, date_value, live_only=True)


def _attach_intervals(chips: list[dict[str, Any]], date_value: str, *, live_only: bool) -> None:
    """Interval projections on the chips (`game_chip_intervals`; lanes basketball-interval-projections and
    all-sport-interval-projections).

    Reads published sim artifacts only. Never costs the scoreboard: any failure leaves the chips as they were.
    """
    started = time.monotonic()
    try:
        from syndicate.features.shared.game_chip_intervals import attach_interval_projections

        counts = attach_interval_projections(chips, date_value, live_only=live_only)
    except Exception as exc:  # noqa: BLE001
        print(f"[game_chip_intervals] ATTACH_FAILED date={date_value} live_only={live_only} "
              f"error={type(exc).__name__}: {str(exc)[:160]}", flush=True)
        return
    if not live_only and counts:
        print(f"[game_chip_intervals] ATTACHED date={date_value} seconds={time.monotonic() - started:.2f} "
              + " ".join(f"{k}={v}" for k, v in sorted(counts.items())), flush=True)


def _attach_board_plays(chips: list[dict[str, Any]], date_value: str, sports: tuple[str, ...]) -> None:
    """Our board plays per game, and on finals how they did (mockup 4, lane
    games-rail-full-detail; `game_chip_plays`).

    The play RECORD is refreshed only by the full-slate build -- the one the
    worker publishes (`layer2_shortlist`, every default sport) -- because it
    reads the saved shortlist (~1.4 s). The per-sport builds elsewhere on the
    worker, and every web build, only read the small record file.
    """
    try:
        from syndicate.features.shared.game_chip_plays import attach_plays, _is_worker

        cards = None
        if _is_worker() and set(GAME_CHIP_DEFAULT_SPORTS) <= set(sports):
            from pipeline.intelligence_state import read_layer2_shortlist

            payload = read_layer2_shortlist(date_value) or {}
            cards = payload.get("cards") if isinstance(payload.get("cards"), list) else None
        attach_plays(chips, date_value, cards=cards)
    except Exception:  # noqa: BLE001 -- the plays line must never cost the scoreboard
        return


def _ensure_sport_data_providers() -> None:
    """Populate the provider registry if nothing has populated it yet.

    DEFENSIVE ONLY. This fixes no known live defect, and an earlier version of
    this docstring claimed it did -- that claim was WRONG and the correction is
    the useful part of this comment.

    The registry is a side effect of importing a Flask blueprint: every
    provider is defined in `syndicate/blueprints/home.py` and registers itself
    at module scope (home.py:5882). Nothing on the worker imports that module
    *deliberately* -- but `scripts/run_refresh_worker.py` imports
    `pipeline.intelligence_state`, which reaches `blueprints.home`
    transitively, so in practice all 8 providers ARE registered there.
    Verified 2026-08-08 by replaying the worker entrypoint's exact import list:
    registry size 8, and `attach_game_state` matched 300/300 soccer rows.

    The false alarm came from testing `import pipeline.layer2_shortlist`
    ALONE, which is not how the worker starts. That graph does show registry 0
    -- an artificial condition no process actually runs in.

    What remains true, and why this stays: the dependency is an accident of
    import order in an unrelated module. Anyone pruning
    `intelligence_state`'s imports, or calling `build_game_chips` from a
    genuinely narrower entrypoint, silently gets 0 chips for every sport -- and
    zero chips is indistinguishable from a slate with no games. This makes the
    requirement explicit and costs nothing when it is already satisfied.

    Lazy and inside the function on purpose: at module scope it would be a
    circular import, since home.py imports this module's callers.
    """
    from syndicate.features.shared.sport_data_provider import SPORT_DATA_PROVIDERS

    if SPORT_DATA_PROVIDERS:
        return
    try:
        import syndicate.blueprints.home  # noqa: F401  -- registers providers on import
    except Exception as exc:
        print(f"[game_chips] SPORT_PROVIDER_REGISTRATION_FAILED error={exc}", flush=True)


# `#545`. ONE LIST, because the WORKER now builds the chips and the WEB reads
# them, and the two must agree on which sports exist. If the worker publishes
# seven sports and the endpoint defaults to eight, the eighth silently loses its
# scoreboard -- a chip-less strip that looks exactly like a sport with no games.
GAME_CHIP_DEFAULT_SPORTS: tuple[str, ...] = (
    "mlb",
    "nba",
    "wnba",
    "nhl",
    "nfl",
    "ncaaf",
    "ncaab",
    "wncaab",
    "soccer",
)


@lru_cache(maxsize=32)
def _games_accepts_include_upcoming_by_type(provider_type: type) -> bool:
    try:
        return "include_upcoming" in inspect.signature(provider_type.games).parameters
    except (TypeError, ValueError):
        # Unintrospectable: assume the OLD signature. False costs the wider
        # horizon; True would raise and blank every sport's strip.
        return False


def _games_accepts_include_upcoming(provider: Any) -> bool:
    """Cached per provider TYPE, not per call -- this runs once per sport per
    build and `signature()` is not free."""
    return _games_accepts_include_upcoming_by_type(type(provider))


def build_game_chips(selected_date: str, sports: list[str], *, lean: bool = False) -> list[dict[str, Any]]:
    """`lean=True`: the book grid's chips -- see `BOOK_GRID_LEAN_CHIPS_ENV`. Same games, identity, state, start,
    status token, scores and line score; no bonus/situation/trend/plays/intervals; own cache key."""
    from syndicate.features.shared.sport_data_provider import get_sport_data_provider

    _ensure_sport_data_providers()
    date_value = _text(selected_date) or central_today_iso()
    normalized_sports = tuple(sorted({_text(slug).lower() for slug in sports if _text(slug)}))
    cache_key = (date_value, normalized_sports, "lean") if lean else (date_value, normalized_sports)
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached is not None and now - cached[0] < _CACHE_TTL_SECONDS:
            return list(cached[1])

    # `#632`. See `_CHIP_BUILD_FLIGHT` above. One caller rebuilds; the others
    # get the previous list IMMEDIATELY when there is one, and only block when
    # there is genuinely nothing to serve. Waiting is the worse option where a
    # value exists -- it still holds the thread for the length of the fan-out,
    # and a health check does not care whether a thread is computing or blocked.
    owns_build, build_done = _CHIP_BUILD_FLIGHT.begin(cache_key)
    if not owns_build:
        if cached is not None and (now - cached[0]) <= _CACHE_TTL_SECONDS * _CHIP_STALE_TTL_MULTIPLE:
            return list(cached[1])
        # Wait for as long as the builder is ALIVE (its lease), not a fixed 120 s:
        # a waiter that gives up and builds while the first build still runs is the
        # herd (see `_CHIP_BUILD_LEASE_SECONDS`). A waiting thread costs no CPU; a
        # duplicate build costs a full fan-out and slows the original.
        while not build_done.wait(timeout=_CHIP_WAITER_POLL_SECONDS):
            if not _CHIP_BUILD_FLIGHT.in_flight(cache_key):
                break
        with _cache_lock:
            cached = _cache.get(cache_key)
        if cached is not None:
            return list(cached[1])
        # The in-flight build FAILED (it released without caching). Fall through
        # and build -- returning an empty scoreboard to a caller that asked for
        # one is worse than doing the work twice. `begin` again so a concurrent
        # waiter in the same position waits on THIS build instead of racing it.
        owns_build, build_done = _CHIP_BUILD_FLIGHT.begin(cache_key)
        if not owns_build:
            build_done.wait(timeout=_CHIP_BUILD_LEASE_SECONDS)
            with _cache_lock:
                cached = _cache.get(cache_key)
            if cached is not None:
                return list(cached[1])

    try:
        return _build_game_chips_uncached(date_value, normalized_sports, cache_key, now, lean=lean)
    finally:
        # Released here rather than left to the lease: this body is short and
        # has one exit, so try/finally is honest. The lease is the backstop for
        # a process that dies mid-build, not the primary mechanism.
        _CHIP_BUILD_FLIGHT.finish(cache_key)


def _provider_games(provider: Any, date_value: str, today_value: str) -> list[dict[str, Any]]:
    context = provider.resolve_context(requested_date=date_value)
    is_active_today = provider.is_active(today_value=today_value, context_label=context.context_label)
    # `#575`. ASK FOR THE BOARD'S HORIZON, not just today.
    #
    # PROBED, NOT ASSUMED. `home.py` and this file are separate blobs
    # and either can be a deploy behind the other -- the exact hazard
    # `layer2_board._blended_score_accepts` exists for. An unguarded
    # kwarg would raise TypeError against an older provider and take out
    # the WHOLE scoreboard strip for every sport, which is strictly
    # worse than the narrow chips it replaces.
    if _games_accepts_include_upcoming(provider):
        return provider.games(context, is_active_today=is_active_today, include_upcoming=True)
    return provider.games(context, is_active_today=is_active_today)


def _in_request_context() -> bool:
    try:
        from flask import has_request_context
    except Exception:  # noqa: BLE001 -- no Flask, no request
        return False
    return bool(has_request_context())


def _print_inline_build_timing(date_value: str, normalized_sports, stages: dict, started: float, cpu_started: float,
                               chip_count: int) -> None:
    """`GAME_CHIPS_INLINE_BUILD`: one line per chip build that runs INSIDE a web request (lane
    past-date-chips-latency, 2026-11-29). Never raises.

    WHY: on Saturday 11-28 three browser loads of a past date's full board took 68-80 s, while the same
    build for the same date took 2-10 s for the 8 AM grader. The log could not say which sport held the time:
    only some providers print a line, none prints a pid, and two web workers interleave. Each stage here is
    `[wall_ms, thread_cpu_ms, chips]`. Thread CPU is this request thread's own CPU, so WALL MINUS CPU is time
    spent waiting (the interpreter lock held by another thread in the same worker, a GC pause, I/O). A
    stage whose cpu ~= wall is intrinsically slow; a stage whose wall >> cpu was slowed by what ran beside it.
    Builds outside a request (the worker's publisher, web's background restate) do not print.
    """
    try:
        import json as _json

        wall_ms = round((time.monotonic() - started) * 1000.0)
        cpu_ms = round((time.thread_time() - cpu_started) * 1000.0)
        print(
            "GAME_CHIPS_INLINE_BUILD "
            + _json.dumps(
                {
                    "pid": os.getpid(),
                    "thread": threading.current_thread().name,
                    "threads": threading.active_count(),
                    "date": date_value,
                    "today": central_today_iso(),
                    "sports": len(normalized_sports),
                    "chips": chip_count,
                    "wall_ms": wall_ms,
                    "cpu_ms": cpu_ms,
                    "wait_ms": max(0, wall_ms - cpu_ms),
                    "stages": stages,
                },
                separators=(",", ":"),
            ),
            flush=True,
        )
    except Exception:  # noqa: BLE001 -- timing must never cost the scoreboard
        return


def _build_game_chips_uncached(date_value, normalized_sports, cache_key, now, *, lean: bool = False):
    from syndicate.features.shared.sport_data_provider import get_sport_data_provider

    today_value = central_today_iso()
    chips: list[dict[str, Any]] = []
    # Per-stage timing for the request-path build only (see `_print_inline_build_timing`).
    timed = (not lean) and _in_request_context()
    stages: dict[str, list[int]] = {}
    build_started, build_cpu_started = time.monotonic(), time.thread_time()
    for slug in normalized_sports:
        stage_started, stage_cpu_started, chips_before = time.monotonic(), time.thread_time(), len(chips)
        provider = get_sport_data_provider(slug)
        if provider is None:
            continue
        try:
            # Lean: NBA's cards context is READ, not deep-copied -- nothing below writes into a game (`build_game_chip`
            # makes new dicts; `_attach_linescore` copies the game first), pinned by tests/test_game_chip_lean.py.
            with (_read_only_cards_scope(slug) if lean else nullcontext()):
                games = _provider_games(provider, date_value, today_value)
        except Exception:
            if timed:
                stages[slug] = [round((time.monotonic() - stage_started) * 1000.0),
                                round((time.thread_time() - stage_cpu_started) * 1000.0), -1]
            continue
        if slug == "wnba":
            # A past date's WNBA games never flip to final on their own
            # (`game_chip_finals` docstring, 2026-10-13).
            from syndicate.features.shared.game_chip_finals import apply_wnba_recorded_finals

            games = apply_wnba_recorded_finals(list(games or []), date_value)
        elif slug == "nba":
            # A past date's NBA game is final by the clock with no score (`game_chip_finals` NBA section, 12-02).
            from syndicate.features.shared.game_chip_finals import apply_nba_recorded_finals

            games = apply_nba_recorded_finals(list(games or []), date_value)
        for game in games or []:
            if isinstance(game, dict):
                chip = build_game_chip(slug, game)
                if chip.get("state") in ("live", "final"):
                    _attach_linescore(slug, game, chip, date_value, lean=lean)
                    if not lean:
                        _attach_trend(slug, game, chip, date_value)
                chips.append(chip)
        if timed:
            stages[slug] = [round((time.monotonic() - stage_started) * 1000.0),
                            round((time.thread_time() - stage_cpu_started) * 1000.0), len(chips) - chips_before]

    if not lean:
        # The board's plays line and the interval projections: `plays` / `intervals`, which the grid never reads.
        attach_started, attach_cpu_started = time.monotonic(), time.thread_time()
        _attach_board_plays(chips, date_value, normalized_sports)
        _attach_intervals(chips, date_value, live_only=False)
        if timed:
            stages["attach"] = [round((time.monotonic() - attach_started) * 1000.0),
                                round((time.thread_time() - attach_cpu_started) * 1000.0), len(chips)]
            _print_inline_build_timing(date_value, normalized_sports, stages, build_started, build_cpu_started,
                                       len(chips))

    with _cache_lock:
        _cache[cache_key] = (now, chips)
        if len(_cache) > 32:
            oldest_key = min(_cache, key=lambda key: _cache[key][0])
            _cache.pop(oldest_key, None)
    return list(chips)
