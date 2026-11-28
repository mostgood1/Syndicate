from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.shared.refresh_state_store import build_input_hash
from syndicate.features.shared.refresh_state_store import record_refresh_state
from syndicate.features.shared.refresh_state_store import should_recompute
from syndicate.features.shared.oddsapi_quota import record_oddsapi_quota


ENV_API_KEY_NAMES = (
    "NCAAB_THEODDS_API_KEY",
    "THEODDSAPI_KEY",
    "THEODDS_API_KEY",
    # LAST, so an NCAAB-specific key still wins. The shared name every other
    # sport's fetcher reads, and the ONLY one the local fleet sets: the three
    # above were injected by the retired `unified_daily_update.ps1`. Without it
    # every fleet NCAAB fetch died in `__init__` before any call -- 65 of 65
    # odds runs for the 2026-11-01..11-03 slates, zero quotes captured.
    "ODDS_API_KEY",
)


class _OddsApiRequestError(RuntimeError):
    def __init__(self, *, context: str, status_code: int, reason: str = "") -> None:
        self.context = context
        self.status_code = int(status_code)
        self.reason = reason
        suffix = f" {reason}" if reason else ""
        super().__init__(f"TheOddsAPI {context} failed (HTTP {status_code}{suffix})")


def _trim_api_key(value: str | None) -> str:
    raw = str(value or "").strip()
    if "|" in raw:
        raw = raw.split("|", 1)[0].strip()
    return raw


def _load_api_key(explicit_key: str | None = None) -> str:
    api_key = _trim_api_key(explicit_key)
    if api_key:
        return api_key
    for env_name in ENV_API_KEY_NAMES:
        api_key = _trim_api_key(os.environ.get(env_name))
        if api_key:
            return api_key
    raise ValueError("TheOddsAPI key not set. Provide NCAAB_THEODDS_API_KEY or ODDS_API_KEY, or pass --api-key.")


def _coerce_datetime(value: object) -> dt.datetime | None:
    if isinstance(value, dt.datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=dt.timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=dt.timezone.utc)


def _row_to_dict(row: object) -> dict:
    if isinstance(row, dict):
        return dict(row)
    model_dump = getattr(row, "model_dump", None)
    if callable(model_dump):
        return dict(model_dump())
    raise TypeError(f"Unsupported odds row type: {type(row)!r}")


class TheOddsApiClient:
    def __init__(self, *, region: str = "us", api_key: str | None = None, sport_key: str = "basketball_ncaab", league: str = "ncaab") -> None:
        self.api_key = _load_api_key(api_key)
        self.region = str(region or "us")
        self.sport_key = sport_key
        self.league = league

    def _request_json(
        self,
        path: str,
        *,
        params: dict[str, object],
        context: str,
        timeout: int,
        ignore_statuses: tuple[int, ...] = (),
    ) -> object | None:
        query = urllib.parse.urlencode({**params, "apiKey": self.api_key}, doseq=True)
        url = f"https://api.the-odds-api.com/v4/sports/{self.sport_key}{path}?{query}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read().decode("utf-8")
                # Full url: the recorder redacts apiKey before persisting, and
                # attribution needs the markets= in the query.
                record_oddsapi_quota(response.headers, sport=getattr(self, "league", "ncaab"), endpoint=url)
        except urllib.error.HTTPError as exc:
            status_code = int(getattr(exc, "code", 0) or 0)
            if status_code in ignore_statuses:
                return None
            raise _OddsApiRequestError(
                context=context,
                status_code=status_code,
                reason=str(getattr(exc, "reason", "") or ""),
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"TheOddsAPI {context} failed ({exc.reason})") from exc
        try:
            return json.loads(payload)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"TheOddsAPI {context} returned invalid JSON") from exc

    @staticmethod
    def _infer_period_from_key(market_key: str) -> str:
        key = str(market_key or "").lower().strip()
        # OddsAPI spells halves as a `_h1` / `_h2` SUFFIX (`spreads_h1`). This
        # function only knew `1h` / `1st_half`, so every half line fell through to
        # "full_game" -- measured 2026-11-02, 519 of 2,741 spread/total snapshot
        # groups in the NCAAB quote log held a half line BESIDE the full-game one
        # under the same label (BetMGM total 75.5 next to 153.5).
        if key.endswith("_h1"):
            return "1h"
        if key.endswith("_h2"):
            return "2h"
        # Women's college basketball plays QUARTERS (lane wncaab-module): `spreads_q3` -> "q3".
        for quarter in ("q1", "q2", "q3", "q4"):
            if key.endswith(f"_{quarter}"):
                return quarter
        if any(tok in key for tok in ("_1st_half", "1st_half", "first_half", "_1h", "1h_")):
            return "1h"
        if any(tok in key for tok in ("_2nd_half", "2nd_half", "second_half", "_2h", "2h_")):
            return "2h"
        if key in {"h2h", "spreads", "totals"}:
            return "full_game"
        if "first_half" in key or "1st_half" in key or "1h" in key:
            return "1h"
        if "second_half" in key or "2nd_half" in key or "2h" in key:
            return "2h"
        return "full_game"

    def _normalize_market_rows(
        self,
        event: dict,
        book: dict,
        market: dict,
        fetched_at: dt.datetime,
    ) -> list[dict]:
        event_id = str(event.get("id") or "")
        commence = _coerce_datetime(event.get("commence_time"))
        home_team = event.get("home_team") or None
        away_team = event.get("away_team") or None
        book_title = book.get("title") or "unknown"
        market_key = str(market.get("key") or "").lower()
        period = self._infer_period_from_key(market_key)
        last_update = _coerce_datetime(market.get("last_update") or book.get("last_update"))
        outcomes = market.get("outcomes") or []
        base_row = {
            "event_id": event_id,
            "book": book_title,
            "fetched_at": fetched_at,
            "last_update": last_update,
            "commence_time": commence,
            "home_team_name": home_team,
            "away_team_name": away_team,
            "market": "",
            "period": period,
        }
        if "h2h" in market_key:
            moneyline_home = None
            moneyline_away = None
            for outcome in outcomes:
                name = outcome.get("name") or outcome.get("team")
                price = outcome.get("price") or outcome.get("odds")
                try:
                    if name == home_team and price is not None:
                        moneyline_home = float(price)
                    elif name == away_team and price is not None:
                        moneyline_away = float(price)
                except Exception:
                    continue
            return [{**base_row, "market": "h2h", "moneyline_home": moneyline_home, "moneyline_away": moneyline_away}]
        if "spreads" in market_key:
            home_spread = None
            home_spread_price = None
            away_spread = None
            away_spread_price = None
            for outcome in outcomes:
                name = outcome.get("name") or outcome.get("team")
                point = outcome.get("point")
                price = outcome.get("price") or outcome.get("odds")
                try:
                    if name == home_team:
                        if point is not None:
                            home_spread = float(point)
                        if price is not None:
                            home_spread_price = float(price)
                    elif name == away_team:
                        if point is not None:
                            away_spread = float(point)
                        if price is not None:
                            away_spread_price = float(price)
                except Exception:
                    continue
            return [{
                **base_row,
                "market": "spreads",
                "home_spread": home_spread,
                "home_spread_price": home_spread_price,
                "away_spread": away_spread,
                "away_spread_price": away_spread_price,
            }]
        if "totals" in market_key:
            total = None
            over_price = None
            under_price = None
            for outcome in outcomes:
                point = outcome.get("point")
                name = str(outcome.get("name") or outcome.get("label") or "").lower()
                price = outcome.get("price") or outcome.get("odds")
                try:
                    if point is not None:
                        total = float(point)
                    if "over" in name and price is not None:
                        over_price = float(price)
                    if "under" in name and price is not None:
                        under_price = float(price)
                except Exception:
                    continue
            return [{
                **base_row,
                "market": "totals",
                "total": total,
                "over_price": over_price,
                "under_price": under_price,
            }]
        return []

    def list_events_by_date(self, date_iso: str) -> list[dict]:
        payload = self._request_json(
            "/events",
            params={
                "dateFormat": "iso",
                "commenceTimeFrom": f"{date_iso}T00:00:00Z",
                "commenceTimeTo": f"{date_iso}T23:59:59Z",
            },
            context="events",
            timeout=20,
        )
        return list(payload or []) if isinstance(payload, list) else []

    def iter_current_odds_expanded(self, *, markets: str, date_iso: str | None, bookmakers: str | None = None):
        params = {
            "regions": self.region,
            "markets": markets,
            "oddsFormat": "american",
            "dateFormat": "iso",
        }
        if bookmakers:
            params["bookmakers"] = bookmakers
        if date_iso:
            params["date"] = date_iso
        try:
            payload = self._request_json("/odds", params=params, context="odds", timeout=30)
        except _OddsApiRequestError as exc:
            if exc.status_code not in {400, 422}:
                raise
            retry_params = dict(params)
            retry_params.pop("date", None)
            try:
                payload = self._request_json("/odds", params=retry_params, context="odds", timeout=30)
            except _OddsApiRequestError as retry_exc:
                if retry_exc.status_code not in {400, 422}:
                    raise
                retry_params["markets"] = "h2h,spreads,totals"
                payload = self._request_json("/odds", params=retry_params, context="odds", timeout=30)
        fetched_at = dt.datetime.now(dt.timezone.utc)
        for event in payload or []:
            if not isinstance(event, dict):
                continue
            for book in event.get("bookmakers") or []:
                if not isinstance(book, dict):
                    continue
                for market in book.get("markets") or []:
                    if not isinstance(market, dict):
                        continue
                    for row in self._normalize_market_rows(event, book, market, fetched_at):
                        yield row

    def get_event_odds(self, event_id: str, *, markets: str, bookmakers: str | None = None, fallback_full_game: bool = True) -> dict:
        event_key = str(event_id or "").strip()
        if not event_key:
            return {}
        params = {
            "regions": self.region,
            "markets": markets,
            "oddsFormat": "american",
            "dateFormat": "iso",
        }
        if bookmakers:
            params["bookmakers"] = bookmakers
        try:
            payload = self._request_json(
                f"/events/{event_key}/odds",
                params=params,
                context="event_odds",
                timeout=30,
            )
        except _OddsApiRequestError as exc:
            # A half-only request must not silently become a paid full-game one.
            if exc.status_code not in {400, 422} or not fallback_full_game:
                raise
            params["markets"] = "h2h,spreads,totals"
            payload = self._request_json(
                f"/events/{event_key}/odds",
                params=params,
                context="event_odds",
                timeout=30,
            )
        if isinstance(payload, dict):
            return payload
        if isinstance(payload, list) and payload and isinstance(payload[0], dict):
            return payload[0]
        return {}

    def iter_event_odds(self, event_id: str, *, markets: str, bookmakers: str | None = None, fallback_full_game: bool = True):
        event = self.get_event_odds(event_id, markets=markets, bookmakers=bookmakers, fallback_full_game=fallback_full_game)
        if not isinstance(event, dict) or not event:
            return
        fetched_at = dt.datetime.now(dt.timezone.utc)
        for book in event.get("bookmakers") or []:
            if not isinstance(book, dict):
                continue
            for market in book.get("markets") or []:
                if not isinstance(market, dict):
                    continue
                for row in self._normalize_market_rows(event, book, market, fetched_at):
                    yield row

    def iter_odds_history_for_events(self, event_ids: list[str], *, markets: str, bookmakers: str | None = None):
        fetched_at = dt.datetime.now(dt.timezone.utc)
        for event_id in event_ids:
            event_key = str(event_id or "").strip()
            if not event_key:
                continue
            params = {
                "regions": self.region,
                "markets": markets,
                "oddsFormat": "american",
                "dateFormat": "iso",
            }
            if bookmakers:
                params["bookmakers"] = bookmakers
            payload = self._request_json(
                f"/events/{event_key}/odds-history",
                params=params,
                context="odds_history",
                timeout=45,
                ignore_statuses=(401, 403, 404, 422),
            )
            if payload is None:
                continue
            if isinstance(payload, list):
                payload = payload[0] if payload and isinstance(payload[0], dict) else {}
            if not isinstance(payload, dict) or not payload:
                continue
            for book in payload.get("bookmakers") or []:
                if not isinstance(book, dict):
                    continue
                for market in book.get("markets") or []:
                    if not isinstance(market, dict):
                        continue
                    for row in self._normalize_market_rows(payload, book, market, fetched_at):
                        yield row


def _load_source_adapter(source_root: Path | None = None):
    _ = source_root
    return TheOddsApiClient


def _target_timezone() -> ZoneInfo | dt.tzinfo:
    try:
        return ZoneInfo("America/Chicago")
    except Exception:
        return dt.timezone.utc


def _event_on_target_date(ct_raw: object, *, target_date: dt.date, tz: ZoneInfo) -> bool:
    if not ct_raw:
        return False
    try:
        if isinstance(ct_raw, str):
            dt_utc = dt.datetime.fromisoformat(ct_raw.replace("Z", "+00:00"))
        elif isinstance(ct_raw, dt.datetime):
            dt_utc = ct_raw
        else:
            return False
        if dt_utc.tzinfo is None:
            dt_utc = dt_utc.replace(tzinfo=dt.timezone.utc)
        return dt_utc.astimezone(tz).date() == target_date
    except Exception:
        return False


_FULL_GAME_MARKETS = ("h2h", "spreads", "totals")
_HALF_SUFFIXES = ("_h1", "_h2", "_q1", "_q2", "_q3", "_q4")  # every segment suffix, halves and quarters
# The live window for per-event half lines: from this long before tip until this
# long after it (a college game runs ~2 h; 3 h covers overtime and delays).
_HALF_WINDOW_BEFORE_TIP_SECONDS = 30 * 60
_HALF_WINDOW_AFTER_TIP_SECONDS = 3 * 3600
# After this long the first half is over and its lines are settled or pulled,
# so only second-half markets are worth a credit.
_FIRST_HALF_OVER_AFTER_SECONDS = 75 * 60


def _split_markets(markets: str) -> tuple[list[str], list[str]]:
    """(full-game markets, half markets) from a comma list."""
    keys = [m.strip().lower() for m in str(markets or "").split(",") if m.strip()]
    halves = [m for m in keys if m.endswith(_HALF_SUFFIXES)]
    full = [m for m in keys if m in _FULL_GAME_MARKETS]
    return full, halves


def _half_window_events(rows: list[dict], *, now: dt.datetime, before_tip_seconds: float = _HALF_WINDOW_BEFORE_TIP_SECONDS) -> dict[str, dt.datetime]:
    """{event_id: commence} for games in progress or tipping within `before_tip_seconds`."""
    out: dict[str, dt.datetime] = {}
    for row in rows:
        event_id = str(row.get("event_id") or "").strip()
        commence = _coerce_datetime(row.get("commence_time"))
        if not event_id or commence is None or event_id in out:
            continue
        seconds_to_tip = (commence - now).total_seconds()
        if -_HALF_WINDOW_AFTER_TIP_SECONDS <= seconds_to_tip <= before_tip_seconds:
            out[event_id] = commence
    return out


# WHICH SEGMENTS ARE WORTH A CREDIT, by minutes since tip (lane wncaab-module, 2026-11-02): a segment is
# asked for from `open` until `closed`. NCAAB's two rows ARE the rule this file had -- both halves from 30
# min before tip, the first half dropped after 75 min (`_FIRST_HALF_OVER_AFTER_SECONDS`). Women play four
# 10-minute quarters (~30 min of real time each); asking every quarter every pull would roughly double the
# per-game cost, so a quarter is asked only while it is current or next, and a half while it can still trade.
_SEGMENT_WINDOWS_MINUTES: dict[str, dict[str, tuple[float, float]]] = {
    "ncaab": {"h1": (-30, _FIRST_HALF_OVER_AFTER_SECONDS / 60), "h2": (-30, 180)},
    "wncaab": {"q1": (-30, 30), "q2": (0, 60), "q3": (30, 90), "q4": (60, 180), "h1": (-30, 60), "h2": (30, 180)},
}


def _segment_open(market: str, minutes_since_tip: float, league: str) -> bool:
    window = _SEGMENT_WINDOWS_MINUTES.get(league, _SEGMENT_WINDOWS_MINUTES["ncaab"]).get(market.rsplit("_", 1)[-1])
    return window is not None and window[0] <= minutes_since_tip < window[1]


def _append_half_lines(rows: list[dict], events: dict[str, dt.datetime], *, adapter, halves: list[str], bookmakers: str | None, now: dt.datetime, league: str = "ncaab") -> None:
    """Per-event SEGMENT markets for `events` -- only the segments still open (`_SEGMENT_WINDOWS_MINUTES`)."""
    for event_id, commence in sorted(events.items()):
        minutes = (now - commence).total_seconds() / 60.0
        wanted = [m for m in halves if _segment_open(m, minutes, league)]
        if not wanted:
            continue
        try:
            rows.extend(
                _row_to_dict(row)
                for row in adapter.iter_event_odds(event_id, markets=",".join(wanted), bookmakers=bookmakers, fallback_full_game=False)
                if str(row.get("period") or "") != "full_game"
            )
        except Exception as exc:  # noqa: BLE001 -- one event's halves must not cost the slate its full-game lines
            print(f"[ncaab_odds] HALF_LINES_FAILED event={event_id} error={type(exc).__name__}: {exc}", flush=True)


def _fetch_current_rows(*, adapter, date_iso: str, markets: str, bookmakers: str | None, now: dt.datetime | None = None, league: str = "ncaab") -> list[dict]:
    """Full-game lines for EVERY game in one bulk call; half lines per event, live window only.

    WHY (2026-11-02, user: bulk + live-window halves, "Live betting NCAAB is the
    most important part of its usage"). The old slate-date path fetched every
    market per event, for every event it found, and found too few:
    `list_events_by_date` asked for the UTC day, which ends at 6 PM Central, and
    the h2h backup read `getattr(row, "event_id")` off dict rows and so never
    added one -- 16 of ~130 priced games on the 11-02 opener, evening slate
    absent. Fixed naively that is ~7 credits x ~120 events per sweep (~800),
    and NCAAB rides every live-loop sweep.

    Now: one bulk `/odds` call (3 credits, every event, in play included) for
    h2h/spreads/totals, plus `/events/{id}/odds` for the HALF markets only for
    games in progress or tipping within 30 min -- the half lines a live bettor
    actually uses -- with first-half markets dropped once the first half is
    over. ~3 + 4 x (games in window) credits a sweep.
    """
    full, halves = _split_markets(markets)
    bulk_markets = ",".join(full or _FULL_GAME_MARKETS)
    rows = [_row_to_dict(row) for row in adapter.iter_current_odds_expanded(markets=bulk_markets, date_iso=date_iso, bookmakers=bookmakers)]
    if not halves:
        return rows

    moment = now or dt.datetime.now(dt.timezone.utc)
    _append_half_lines(rows, _half_window_events(rows, now=moment), adapter=adapter, halves=halves, bookmakers=bookmakers, now=moment, league=league)
    return rows


# THE SEGMENT CLOCK `[2026-11-15, #810, lane college-live-pull-60s; user "fix the stale quote problem so flags
# can fire"]`. The in-play lane now pulls every 60 s (`ncaab/inplay_lane.py`), because a live college game is
# looked at by nothing else once the pregame sweeps stop, and at 240 s most served live rows were priced on a
# quote past the rail's 120 s MODEL != LINE rule. Only the bulk full-game call needs that cadence: it is 3
# credits for EVERY event, and it is all the flag reads (college segment rows never flag, #763). The per-game
# half / quarter calls (~2-4 credits per started game) keep the old 240 s cadence on this clock, so the extra
# cost is ~3 credits a minute per league while a game is live, not ~3 x the per-game bill.
#
# `SYNDICATE_<LEAGUE>_IN_PLAY_SEGMENT_INTERVAL_SECONDS`: absent = 240; 0 = no clock (every pull asks segments,
# the behaviour before #810). The clock lives in the refresh-state store (keyvalue on the fleet), one key per
# league, and advances only after a segment pass that had a started game to ask about. The slack lets a pull
# that lands a few seconds early on a 60 s cadence still count (240 s, not 300 s, between segment passes).
_IN_PLAY_SEGMENT_INTERVAL_DEFAULT_SECONDS = 240.0
_IN_PLAY_SEGMENT_CLOCK_SLACK_SECONDS = 20.0


def _in_play_segment_interval_seconds(league: str) -> float:
    raw = str(os.environ.get(f"SYNDICATE_{league.upper()}_IN_PLAY_SEGMENT_INTERVAL_SECONDS") or "").strip()
    try:
        value = float(raw) if raw else _IN_PLAY_SEGMENT_INTERVAL_DEFAULT_SECONDS
    except ValueError:
        value = _IN_PLAY_SEGMENT_INTERVAL_DEFAULT_SECONDS
    return max(0.0, value)


def _segment_clock_path(league: str) -> Path:
    from syndicate.features.shared.refresh_state_store import reports_root

    return reports_root() / "refresh_status" / "latest" / f"{league}_inplay_segment_clock.json"


def _read_segment_clock(league: str) -> float | None:
    """Epoch of the league's last in-play segment pass, or None (never, or unreadable)."""
    try:
        from syndicate.features.shared.refresh_state_store import read_json_file

        payload = read_json_file(_segment_clock_path(league))
        value = payload.get("last_segment_pull_epoch") if isinstance(payload, dict) else None
        return float(value) if value is not None else None
    except Exception:  # noqa: BLE001 -- an unreadable clock asks segments, the pre-#810 behaviour
        return None


def _write_segment_clock(league: str, moment: dt.datetime) -> None:
    try:
        from syndicate.features.shared.refresh_state_store import write_json_file

        write_json_file(_segment_clock_path(league), {
            "league": league,
            "last_segment_pull_epoch": moment.timestamp(),
            "last_segment_pull_at": moment.astimezone(dt.timezone.utc).isoformat(),
        })
    except Exception as exc:  # noqa: BLE001 -- a lost write only means the next pull asks segments again
        print(f"[ncaab_odds] SEGMENT_CLOCK_WRITE_FAILED league={league} {type(exc).__name__}: {exc}", flush=True)


def _in_play_segments_due(league: str, now: dt.datetime) -> tuple[bool, float | None]:
    """(due, seconds since the last segment pass). Unknown, or a clock in the future, is due: asking costs
    credits at the old rate, while skipping on a broken clock would freeze every half line."""
    interval = _in_play_segment_interval_seconds(league)
    if interval <= 0:
        return True, None
    last = _read_segment_clock(league)
    if last is None:
        return True, None
    elapsed = now.timestamp() - last
    if elapsed < 0:
        return True, elapsed
    return elapsed + _IN_PLAY_SEGMENT_CLOCK_SLACK_SECONDS >= interval, elapsed


def _fetch_in_play_rows(*, adapter, markets: str, bookmakers: str | None, now: dt.datetime | None = None, league: str = "ncaab",
                        segment_clock: bool = False) -> list[dict]:
    """The NCAAB IN-PLAY lane's pull: games that have TIPPED and are not long over.

    User 2026-11-02: "Live betting NCAAB is the most important part of its
    usage", then "Build it now" for an NBA-style in-play lane. NBA's lane pulls
    in-play games every 240 s; this is NCAAB's equivalent, and cheaper by shape:
    the same one bulk `/odds` call (3 credits) carries live full-game prices for
    every event, so only the HALF markets cost per game (~2-4 credits each).
    Rows are kept for started games only -- the shared sweep already records the
    pregame slate, and re-appending every pregame quote every four minutes would
    only grow the quote log.

    `segment_clock` (the lane's run passes True; #810): ask the half / quarter
    markets only when the league's segment clock is due, so a 60 s lane pays the
    per-game bill every 240 s. False asks them on every call, as before.
    """
    full, halves = _split_markets(markets)
    moment = now or dt.datetime.now(dt.timezone.utc)
    bulk = [_row_to_dict(row) for row in adapter.iter_current_odds_expanded(markets=",".join(full or _FULL_GAME_MARKETS), date_iso=None, bookmakers=bookmakers)]
    started = _half_window_events(bulk, now=moment, before_tip_seconds=0)
    rows = [row for row in bulk if str(row.get("event_id") or "").strip() in started]
    if halves:
        due, since = (True, None) if not segment_clock else _in_play_segments_due(league, moment)
        if segment_clock:
            print(f"[ncaab_odds] IN_PLAY_SEGMENTS league={league} started={len(started)} "
                  f"{'asked' if due else 'skipped'} since_last_s={'na' if since is None else round(since, 1)} "
                  f"interval_s={_in_play_segment_interval_seconds(league):g}", flush=True)
        if due:
            _append_half_lines(rows, started, adapter=adapter, halves=halves, bookmakers=bookmakers, now=moment, league=league)
            if segment_clock and started:
                _write_segment_clock(league, moment)
    return rows


def _discover_event_ids(*, adapter, date_iso: str) -> list[str]:
    tz = _target_timezone()
    target_date = dt.date.fromisoformat(date_iso)
    event_ids: set[str] = set()

    try:
        for event in adapter.list_events_by_date(date_iso) or []:
            event_id = str((event or {}).get("id") or "").strip()
            commence_time = (event or {}).get("commence_time")
            if event_id and _event_on_target_date(commence_time, target_date=target_date, tz=tz):
                event_ids.add(event_id)
    except Exception:
        pass

    try:
        for row in adapter.iter_current_odds_expanded(markets="h2h", date_iso=date_iso, bookmakers=None):
            event_id = str(getattr(row, "event_id", "") or "").strip()
            commence_time = getattr(row, "commence_time", None)
            if event_id and _event_on_target_date(commence_time, target_date=target_date, tz=tz):
                event_ids.add(event_id)
    except Exception:
        pass

    return sorted(event_ids)


def _fetch_history_rows(*, adapter, date_iso: str, markets: str, bookmakers: str | None) -> list[dict]:
    event_ids = _discover_event_ids(adapter=adapter, date_iso=date_iso)
    return [_row_to_dict(row) for row in adapter.iter_odds_history_for_events(event_ids, markets=markets, bookmakers=bookmakers)]


def _write_rows(out_path: Path, rows: list[dict]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise RuntimeError(f"No odds rows returned for {out_path.stem}.")
    fieldnames: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row.keys():
            if key not in seen:
                seen.add(key)
                fieldnames.append(str(key))
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


_QUOTE_SEGMENT = {"full_game": "full", "1h": "h1", "2h": "h2", "q1": "q1", "q2": "q2", "q3": "q3", "q4": "q4"}


def _append_ncaab_book_quotes(rows: list[dict], *, date_iso: str, league: str = "ncaab") -> None:
    """Route NCAAB's already-multi-book rows into the shared quote log.

    NCAAB loops every bookmaker (`iter_current_odds_expanded`) and was never a
    Class A capture defect. The work here is a SHAPE change and it is not
    cosmetic: `_normalize_market_rows` emits WIDE rows -- one row per
    (event, book, market) carrying `moneyline_home`/`moneyline_away`, or
    `home_spread`/`away_spread` with their prices, or `total`/`over_price`/
    `under_price`. A cross-sport best-price join needs one row per SELECTION, so
    this explodes them.

    `last_update` is already captured per market here, so NCAAB gets a real book
    clock rather than loop time.

    Never raises: a logging side-effect must not fail an odds refresh.
    """
    try:
        from syndicate.features.shared.odds_book_quotes import append_book_quotes

        quotes: list[dict] = []
        for row in rows or []:
            base = {
                "kind": "game",
                "event_id": row.get("event_id"),
                "commence_time": str(row.get("commence_time") or "") or None,
                "home_team": row.get("home_team_name"),
                "away_team": row.get("away_team_name"),
                "bookmaker": row.get("book"),
                # The SHARED segment vocabulary (`market_segments`): `full`, `h1`,
                # `h2`. This wrote the fetcher's own `full_game` / `1h`, which no
                # other sport writes -- every consumer that keeps `segment ==
                # "full"` (the chip footer's grid lines among them) skipped NCAAB.
                "segment": _QUOTE_SEGMENT.get(str(row.get("period") or ""), "full"),
                "player_name": None,
                "book_updated_at": str(row.get("last_update") or "") or None,
            }
            market = str(row.get("market") or "").strip().lower()
            if market == "h2h":
                pairs = (("home", row.get("moneyline_home"), None), ("away", row.get("moneyline_away"), None))
            elif market == "spreads":
                pairs = (
                    ("home", row.get("home_spread_price"), row.get("home_spread")),
                    ("away", row.get("away_spread_price"), row.get("away_spread")),
                )
            elif market == "totals":
                pairs = (
                    ("over", row.get("over_price"), row.get("total")),
                    ("under", row.get("under_price"), row.get("total")),
                )
            else:
                continue
            for selection, price, line in pairs:
                if price is None:
                    continue
                quotes.append({**base, "market": market, "selection": selection, "price": price, "line": line})

        captured_at = dt.datetime.now(dt.timezone.utc).isoformat()
        # BY THE CENTRAL TIP DAY, when the league is listed in SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS (todo #869,
        # lane ncaab-prior-date-live-pricing; user 2026-11-28 chose "Both parts"). Off (absent, the default), every
        # quote of a run is filed under the run's date, as always. The bulk `/odds` call returns every event, so a
        # run files other days' games too. Measured 11-28: the 11-27 file held 12,830 pregame rows of 62 11-28 games;
        # the 11-29 file held the two late 11-27 games' in-play rows. On, each quote goes to the shard of its own
        # game's Central day (`kickoff_shard_date`, like NCAAF and soccer's change O). A quote with no kickoff stays
        # under the run's date. THE SAME SWITCH makes the book-grid tick price the previous date while its file
        # takes fresh quotes (`run_refresh_worker._book_grid_prior_live_due`): filed by tip day without that, a
        # game still live after midnight would leave the one file still priced. A BETTING CHANGE: window load only.
        listed = {token.strip().lower() for token in str(os.environ.get("SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS") or "").split(",")}
        if league not in listed or not quotes:
            append_book_quotes(sport=league, date_str=str(date_iso), rows=quotes, captured_at=captured_at)
            return
        from syndicate.features.shared.odds_book_quotes import kickoff_shard_date

        shards: dict[str, list[dict]] = {}
        for quote in quotes:
            shards.setdefault(kickoff_shard_date(quote) or str(date_iso), []).append(quote)
        for shard_date, shard_rows in sorted(shards.items()):
            append_book_quotes(sport=league, date_str=shard_date, rows=shard_rows, captured_at=captured_at)
        if set(shards) != {str(date_iso)}:
            print(f"[odds_book_quotes] QUOTE_SHARD_TIP_DAY league={league} run_date={date_iso} "
                  f"shards={','.join(f'{d}:{len(r)}' for d, r in sorted(shards.items()))}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[odds_book_quotes] ncaab append FAILED {type(exc).__name__}: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh NCAAB odds history through a Syndicate-owned runner.")
    parser.add_argument("--date", required=True)
    parser.add_argument("--source-root")
    parser.add_argument("--api-key")
    parser.add_argument("--region", default="us")
    parser.add_argument("--bookmakers")
    parser.add_argument("--markets", default=None, help="default: the league's full-game + segment markets")
    parser.add_argument("--league", default="ncaab", choices=("ncaab", "wncaab"))
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--mode", default="current", choices=("current", "history"))
    parser.add_argument("--refresh-mode", choices=("fast", "full"), default="full")
    parser.add_argument("--in-play-only", action="store_true",
                        help="the in-play lane: started games only (bulk full-game + their half lines)")
    args = parser.parse_args()

    source_root = Path(args.source_root).resolve() if args.source_root else None
    out_dir = Path(args.out_dir).resolve()
    date_iso = str(args.date).strip()
    from syndicate.features.college_basketball.league import league_for

    spec = league_for(args.league)
    league = spec.slug
    if args.markets is None:
        args.markets = ",".join(("h2h", "spreads", "totals", *(f"{m}_{seg}" for seg in spec.segments for m in ("spreads", "totals"))))
    TheOddsAPIAdapter = _load_source_adapter(source_root)
    try:
        adapter = TheOddsAPIAdapter(region=str(args.region or "us"), api_key=args.api_key)
    except TypeError:
        adapter = TheOddsAPIAdapter(region=str(args.region or "us"))
    if hasattr(adapter, "sport_key"):
        adapter.sport_key = spec.oddsapi_key
    adapter.league = league

    if args.in_play_only:
        rows = _fetch_in_play_rows(adapter=adapter, markets=str(args.markets or ""), bookmakers=args.bookmakers, league=league,
                                   segment_clock=True)
        if not rows:
            print(f"No in-play {spec.label} events.")
            return 0
        _append_ncaab_book_quotes(rows, date_iso=date_iso, league=league)
        # Its own file: the full-slate CSV must not be replaced by a few live games.
        _write_rows(out_dir / f"odds_{date_iso}_inplay.csv", rows)
        print(f"Wrote {len(rows)} in-play odds rows for {len({r.get('event_id') for r in rows})} events")
        return 0
    if args.mode == "history":
        rows = _fetch_history_rows(adapter=adapter, date_iso=date_iso, markets=str(args.markets or ""), bookmakers=args.bookmakers)
    else:
        rows = _fetch_current_rows(adapter=adapter, date_iso=date_iso, markets=str(args.markets or ""), bookmakers=args.bookmakers, league=league)

    out_path = out_dir / f"odds_{date_iso}.csv"
    input_hash = build_input_hash(
        {
            "step": f"{league}_odds_{args.mode}",
            "date": date_iso,
            "region": str(args.region or "us"),
            "bookmakers": str(args.bookmakers or ""),
            "markets": str(args.markets or ""),
            "rows": rows,
        }
    )
    if not should_recompute(f"{league}_odds_{args.mode}:{date_iso}", input_hash) and out_path.exists():
        print(f"Reused {len(rows)} odds rows at {out_path}")
        return 0
    _append_ncaab_book_quotes(rows, date_iso=date_iso, league=league)
    _write_rows(out_path, rows)
    record_refresh_state(
        f"{league}_odds_{args.mode}:{date_iso}",
        input_hash,
        outputs=[str(out_path)],
        metadata={
            "date": date_iso,
            "mode": args.mode,
            "region": str(args.region or "us"),
            "bookmakers": str(args.bookmakers or ""),
            "markets": str(args.markets or ""),
            "rows": len(rows),
        },
    )
    print(f"Wrote {len(rows)} odds rows to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())