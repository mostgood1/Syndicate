"""Injuries, inactives and the kickoff forecast for Ask, read from ONE small file a script writes (`<data root>/scenario/nfl_status.json`, built by
scripts/build_nfl_game_status.py every 20 minutes). Display only: it changes no chance, price or ticket number. Web-safe: one small file, cached by its
modified time, no network.

Rules (they come from the file's own notes and the 2026-12-27 week-16 check): a file built more than 3 hours ago is MISSING; a player absent from the list is
"not on the report", never "healthy"; a status is "confirmed" only when two sources agree, otherwise it says "unconfirmed"; reserve-list players count as
unavailable; inactives are ESPN's flag alone, so they are worded as ESPN's.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_AGE_SECONDS = 3 * 3600
_cache: dict[str, Any] = {"mtime": None, "path": None, "doc": None}


def path_of(root=None) -> Path:
    if root is None:
        from syndicate.features.shared.refresh_state_store import data_root

        root = data_root()
    return Path(root) / "scenario" / "nfl_status.json"


def load(root=None, *, now: datetime | None = None) -> dict | None:
    """The status document, or None when the file is missing, unreadable, or built more than 3 hours ago."""
    p = path_of(root)
    try:
        mt = p.stat().st_mtime
        if _cache["path"] != str(p) or _cache["mtime"] != mt:
            _cache.update(path=str(p), mtime=mt, doc=json.loads(p.read_text(encoding="utf-8")))
        doc = _cache["doc"]
    except (OSError, ValueError):
        return None
    try:
        built = datetime.fromisoformat(str(doc.get("built")).replace("Z", "+00:00"))
        if built.tzinfo is None:
            built = built.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, AttributeError):
        return None
    if ((now or datetime.now(timezone.utc)) - built).total_seconds() > MAX_AGE_SECONDS:
        return None
    return doc if isinstance(doc, dict) and isinstance(doc.get("games"), dict) else None


def _forms(abbr: str, doc: dict) -> list[str]:
    """The spellings of one team the file may use: ours first, then the file's own (LA -> LAR, WAS -> WSH). It is a lookup, so a wrong guess finds nothing, never a wrong team."""
    inv = {v: k for k, v in (doc.get("abbr_map") or {}).items()}
    return [abbr] + ([inv[abbr]] if abbr in inv else [])


def entry(doc: dict | None, game: dict | None) -> dict | None:
    if not doc or not game:
        return None
    games = doc.get("games") or {}
    for a in _forms(game["away_abbr"], doc):
        for h in _forms(game["home_abbr"], doc):
            if f"{a} @ {h}" in games:
                return games[f"{a} @ {h}"]
    return None


def team_key(doc: dict, abbr: str, e: dict | None = None) -> str:
    teams = (e or {}).get("teams") or {}
    for f in _forms(abbr, doc):
        if f in teams:
            return f
    return abbr


def weather_text(e: dict | None) -> str:
    wx = (e or {}).get("weather") or {}
    st = wx.get("status")
    if st == "indoor":
        return "indoors"
    if st == "forecast":
        bits = []
        if wx.get("temp_f") is not None:
            bits.append(f"{wx['temp_f']:.0f}\u00b0F")
        if wx.get("wind_mph") is not None:
            bits.append(f"wind {wx['wind_mph']:.0f} mph" + (f" (gusts {wx['gust_mph']:.0f})" if wx.get("gust_mph") else ""))
        if wx.get("precip_pct") is not None:
            bits.append(f"{wx['precip_pct']:.0f}% chance of precipitation")
        if wx.get("sky"):
            bits.append(str(wx["sky"]).lower())
        roof = "retractable roof (roof state not known until game day); " if (e or {}).get("roof") == "retractable" else ""
        return roof + (", ".join(bits) or "forecast listed without numbers")
    return "no forecast available"


def nk(name: Any) -> str:
    s = re.sub(r"[^a-z ]", "", str(name or "").lower().replace(".", ""))
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", s).strip()


# What one week of reports showed (2026 week 16, 30 of 32 teams; the inactive flags were read after the games): small sample, said as such
MEASURED = {
    "questionable": "Questionable means uncertain, not out: in week 16 about 6 in 10 questionable players played (one week of data)",
    "out": "Listed out has not meant playing: in week 16 none of the players listed out played (one week of data)",
    "inactive": "in week 16 none of the 190 players it flagged played",
}


def _word(x: dict) -> str:
    st = str(x.get("status") or "").lower()
    if x.get("list") == "reserve":
        return "on the reserve list (unavailable)"
    s = {"out": "out", "doubtful": "doubtful", "questionable": "questionable"}.get(st, st)
    return s


def _sources(x: dict) -> str:
    return "both sources agree" if x.get("confirmed") else "unconfirmed: one source"


def flag_for(e: dict | None, doc: dict | None, team: str | None, name: str) -> dict | None:
    """What the file says about ONE player (by team and name), or None when he is not listed (which is not 'healthy')."""
    if not e or not doc or not team:
        return None
    t = (e.get("teams") or {}).get(team_key(doc, team, e)) or {}
    for x in t.get("injuries") or []:
        if nk(x.get("name")) == nk(name):
            return x
    return None


def caution_for(e: dict | None, doc: dict | None, team: str | None, name: str) -> str | None:
    """One line for a leg's player when he is on the list, else None."""
    x = flag_for(e, doc, team, name)
    if not x:
        return None
    if x.get("active_per_inactives"):
        return f"{name} was listed {str(x.get('report_status') or 'questionable').lower()} ({x.get('injury') or 'no reason given'}) but is not on the team's announced inactive list, so he is playing; the injury can still limit him."
    st = str(x.get("status") or "").lower()
    bits = f"{name} is {_word(x)} ({x.get('injury') or 'no reason given'}; {_sources(x)})"
    if x.get("inactive"):
        bits += f". ESPN lists him inactive (ESPN's flag alone: check the team report; {MEASURED['inactive']})"
    elif st in MEASURED:
        bits += f". {MEASURED[st]}"
    down = st in ("out", "doubtful") or x.get("list") == "reserve" or x.get("inactive")
    return bits + (". The chance assumes he plays, which the report says he probably will not." if down else ". The chance assumes he plays.")


def injuries_text(e: dict | None, doc: dict | None, game: dict, relevant, *, limit: int = 5) -> str:
    """The 'Injuries:' line for a game. `relevant(name, pos, team) -> bool` is the caller's usage filter. Absent players are 'not on the report', never healthy."""
    if not e or not doc:
        return ""
    built = str(doc.get("built") or "")[11:16]
    parts: list[str] = []
    announced = None
    for abbr in (game["away_abbr"], game["home_abbr"]):
        t = (e.get("teams") or {}).get(team_key(doc, abbr, e)) or {}
        if t.get("inactives") is not None:
            announced = True
        for x in t.get("injuries") or []:
            if x.get("status") not in ("Out", "Doubtful", "Questionable") and x.get("list") != "reserve" and not x.get("active_per_inactives"):
                continue
            if relevant(x.get("name"), x.get("pos"), abbr):
                tag = "inactive per ESPN" if x.get("inactive") else (f"active (was listed {str(x.get('report_status') or 'questionable').lower()})" if x.get("active_per_inactives") else _word(x))
                parts.append((0 if _word(x).startswith(("out", "on the")) or x.get("inactive") else 1, f"{x['name']} ({x.get('pos')}) {tag}, {x.get('injury') or 'no reason given'}, {_sources(x)}"))
    parts.sort(key=lambda z: z[0])
    shown = [p for _, p in parts[:limit]]
    head = f"Injuries (read {built}Z): " if built else "Injuries: "
    if shown:
        extra = f" and {len(parts) - limit} more" if len(parts) > limit else ""
        tail = " ESPN's inactive flag is a single source: check the team report." if any("inactive per ESPN" in p for p in shown) else ""
        return head + "; ".join(shown) + extra + "." + tail
    note = "Game-day inactives are not announced yet." if not announced else "ESPN has announced inactives."
    return head + f"no usual starters are listed out, doubtful or questionable (that means not on the report, not that everyone is healthy: in week 16 five regulars got no snaps without being listed anywhere). {note}"
