"""Game clock stamped on each saved live quote (NFL, NBA). RECORD-ONLY, default OFF, zero extra fetches and zero odds credits.

WHY. `<sport>_source/tracking/book_quotes/<date>.jsonl.gz` is the change log of every book's price. It carries no game state, so every timing study
(how far the line moves after a drive, whether a book lags a run) had to estimate the clock afterwards from wall time and public play-by-play, and could not
see suspended markets. The refresh worker already READS each live game's period, clock and score (NFL: the ESPN scoreboard behind
`nfl/live_game_state.persist_week`; NBA: the ESPN scoreboard behind `nba/live_tick/tick._live_build_scoreboard_games`). Those two call sites hand the
state they already hold to `record_states()`, which keeps one small file per sport; `append_book_quotes` then stamps each quote it APPENDS.

WHAT IS WRITTEN. One extra key on an appended live quote row: `game_state` = {"p": period, "c": clock seconds left in the period, "h": home score,
"a": away score, "r": epoch seconds the state was read}. Absent when off, when the game is not in progress, when no state is known, or when the state is
older than MAX_AGE_SECONDS. Nothing else in the row changes; no key, price, line or write decision depends on it; every reader that picks fields by name is untouched.

  SYNDICATE_QUOTE_GAME_CLOCK=1   turn on (anything else: `record_states` and `stamp_rows` do nothing)

The state file is `<data_root>/live/game_clock_<sport>.json`: {"read_at": epoch, "games": {"AWAY@HOME": {"p","c","h","a","live"}}}, replaced atomically, tiny.
Never raises into a caller: a failure here must cost the stamp, never a quote or a board.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Iterable, Mapping

MAX_AGE_SECONDS = 180.0
_FLAG = "SYNDICATE_QUOTE_GAME_CLOCK"

# nickname -> ESPN/NBA tricode. Quotes name teams in full ("Denver Broncos"); the scoreboards use abbreviations.
NFL_NICK = {"cardinals": "ARI", "falcons": "ATL", "ravens": "BAL", "bills": "BUF", "panthers": "CAR", "bears": "CHI", "bengals": "CIN", "browns": "CLE", "cowboys": "DAL",
            "broncos": "DEN", "lions": "DET", "packers": "GB", "texans": "HOU", "colts": "IND", "jaguars": "JAX", "chiefs": "KC", "raiders": "LV", "chargers": "LAC",
            "rams": "LAR", "dolphins": "MIA", "vikings": "MIN", "patriots": "NE", "saints": "NO", "giants": "NYG", "jets": "NYJ", "eagles": "PHI", "steelers": "PIT",
            "49ers": "SF", "seahawks": "SEA", "buccaneers": "TB", "titans": "TEN", "commanders": "WSH"}
NBA_NICK = {"hawks": "ATL", "celtics": "BOS", "nets": "BKN", "hornets": "CHA", "bulls": "CHI", "cavaliers": "CLE", "mavericks": "DAL", "nuggets": "DEN", "pistons": "DET",
            "warriors": "GS", "rockets": "HOU", "pacers": "IND", "clippers": "LAC", "lakers": "LAL", "grizzlies": "MEM", "heat": "MIA", "bucks": "MIL", "timberwolves": "MIN",
            "pelicans": "NO", "knicks": "NY", "thunder": "OKC", "magic": "ORL", "76ers": "PHI", "suns": "PHX", "blazers": "POR", "kings": "SAC", "spurs": "SA",
            "raptors": "TOR", "jazz": "UTAH", "wizards": "WSH"}
# the same team under the other spellings the feeds use
_ALIASES = {"nba": {"GSW": "GS", "NOP": "NO", "NYK": "NY", "SAS": "SA", "PHO": "PHX", "UTA": "UTAH", "WAS": "WSH", "BRK": "BKN", "CHO": "CHA"},
            "nfl": {"WAS": "WSH", "LA": "LAR", "JAC": "JAX", "OAK": "LV", "LVR": "LV"}}


def enabled() -> bool:
    return os.environ.get(_FLAG, "").strip().lower() in ("1", "true", "on", "yes")


def _abbr(sport: str, name: Any) -> str | None:
    """A full team name ("Denver Broncos") or an abbreviation ("DEN") -> the scoreboard abbreviation, or None."""
    text = str(name or "").strip()
    if not text:
        return None
    table = NFL_NICK if sport == "nfl" else NBA_NICK if sport == "nba" else {}
    nick = re.sub(r"[^a-z0-9 ]", "", text.lower()).split()
    if nick and nick[-1] in table:
        return table[nick[-1]]
    up = text.upper()
    return _ALIASES.get(sport, {}).get(up, up) if len(up) <= 5 and " " not in up else None


def _seconds(clock: Any) -> float | None:
    """'10:35' / 635 / 'PT10M35.00S' -> seconds left in the period."""
    try:
        if clock is None or isinstance(clock, bool):
            return None
        if isinstance(clock, (int, float)):
            return float(clock) if clock == clock else None
        s = str(clock).strip()
        m = re.match(r"^PT(?:(\d+)M)?(\d+(?:\.\d+)?)S$", s)
        if m:
            return int(m.group(1) or 0) * 60 + float(m.group(2))
        if ":" in s:
            a, b = s.split(":")[:2]
            return int(a) * 60 + float(b)
        return float(s)
    except (TypeError, ValueError):
        return None


def _path(sport: str) -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / "live" / f"game_clock_{sport}.json"


def record_states(sport: str, states: Iterable[Mapping[str, Any]], read_at: float | None = None) -> int:
    """Keep the state the caller already holds. Each state: home, away (abbreviations), period, clock (display text or seconds), home_pts, away_pts, in_progress.
    Returns games kept. Does nothing when off."""
    if not enabled():
        return 0
    try:
        from flask import has_request_context

        if has_request_context():  # a web request never writes; only the workers keep the state
            return 0
    except Exception:  # noqa: BLE001
        pass
    try:
        games: dict[str, dict] = {}
        for s in states or ():
            if not isinstance(s, Mapping):
                continue
            home = _abbr(sport, s.get("home") or s.get("home_abbr"))
            away = _abbr(sport, s.get("away") or s.get("away_abbr"))
            if not home or not away:
                continue
            games[f"{away}@{home}"] = {"p": s.get("period"), "c": _seconds(s.get("clock") if s.get("clock") is not None else s.get("clock_seconds")),
                                       "h": s.get("home_pts"), "a": s.get("away_pts"), "live": bool(s.get("in_progress")) and not bool(s.get("final"))}
        if not games:
            return 0
        path = _path(sport)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"read_at": float(read_at if read_at is not None else time.time()), "games": games}, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
        return len(games)
    except Exception:  # noqa: BLE001 -- never cost a caller its board
        return 0


def _load(sport: str) -> dict | None:
    try:
        d = json.loads(_path(sport).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("games"), dict) else None
    except Exception:  # noqa: BLE001
        return None


def stamp_rows(sport: str, rows: Iterable[dict], now: float | None = None) -> int:
    """Add `game_state` to each LIVE game quote row in `rows` (in place). Returns rows stamped. Does nothing when off or when no fresh state is known."""
    if not enabled() or sport not in ("nfl", "nba"):
        return 0
    try:
        rows = [r for r in rows if isinstance(r, dict) and r.get("kind") == "game"]
        if not rows:
            return 0
        d = _load(sport)
        now = float(now if now is not None else time.time())
        if not d or now - float(d.get("read_at") or 0.0) > MAX_AGE_SECONDS:
            return 0
        n = 0
        for r in rows:
            home, away = _abbr(sport, r.get("home_team")), _abbr(sport, r.get("away_team"))
            g = d["games"].get(f"{away}@{home}") if home and away else None
            if not g or not g.get("live"):
                continue
            r["game_state"] = {"p": g.get("p"), "c": g.get("c"), "h": g.get("h"), "a": g.get("a"), "r": int(d["read_at"])}
            n += 1
        return n
    except Exception:  # noqa: BLE001
        return 0
