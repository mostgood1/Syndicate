"""Who is out, for one game, in ONE shape for every sport (Ask's cards and the game page call the same function). Display only and web-safe: small files, cached by modified time, no network.

    for_game(root, sport, game, now=None) -> {"available", "reason", "read_at", "read_age_minutes", "teams": {"home"|"away": {"name", "players": [...], "none_listed", "note"}}, "footer"}

A player: {"name", "pos", "status", "detail", "source", "as_of", "age_minutes", "confirmed", "confirmation", "return_date"}.
Sources: nfl = `scenario/nfl_status.json` (game_status.py; two sources agree = confirmed); nba / nhl = `news/_state/<sport>_injuries.json` (one news feed: never confirmed);
ncaaf = the playoff's own official report, copied to `scenario/cfb_availability_latest.csv` (the report is the source itself: confirmed, and "final report still to come" while it is not the last one).
College basketball and everything else: not available (no feed). A player not listed is never called healthy. A feed older than 3 hours is not shown."""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

MAX_AGE_S = 3 * 3600
CENTRAL = ZoneInfo("America/Chicago")
FOOTER = "Only players on the report are listed. Anyone else may still be hurt."
_CACHE: dict = {}
NEWS_SPORTS = {"nba": "nba_injuries.json", "nhl": "nhl_injuries.json"}


def _no(reason):
    return {"available": False, "reason": reason, "read_at": None, "read_age_minutes": None, "teams": {}, "footer": FOOTER}


def _ts(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def ago(minutes):
    if minutes is None:
        return "age unknown"
    return "%d minutes ago" % minutes if minutes < 120 else "%d hours ago" % (minutes // 60)


def _age_min(t, now):
    return None if t is None else max(0, int((now - t.timestamp()) // 60))


def _cached(path: Path, loader):
    try:
        st = path.stat()
    except OSError:
        return None, None
    key = (str(path), st.st_mtime_ns, st.st_size)
    if _CACHE.get(str(path), (None,))[0] != key:
        try:
            _CACHE[str(path)] = (key, loader(path))
        except (OSError, ValueError, csv.Error):
            return None, None
    return _CACHE[str(path)][1], st.st_mtime


def _nk(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _match_team(full_name, want):
    a, b = _nk(full_name), _nk(want)
    return bool(a and b and (a == b or a.startswith(b) or b.startswith(a) or b in a or a in b))


def _news(root, sport, game, now):
    doc, mtime = _cached(Path(root) / "news" / "_state" / NEWS_SPORTS[sport], lambda p: json.loads(p.read_text(encoding="utf-8")))
    if not isinstance(doc, dict):
        return _no("no injury feed file")
    age = now - mtime
    if age > MAX_AGE_S:
        return _no("the injury feed is %d minutes old" % (age // 60))
    teams = {}
    for side in ("home", "away"):
        want = game.get(side) or ""
        players = []
        for x in doc.values():
            if not isinstance(x, dict) or not _match_team(x.get("team"), want):
                continue
            t = _ts(x.get("source_updated_at"))
            players.append({"name": x.get("athlete"), "pos": x.get("pos"), "status": x.get("status"), "detail": x.get("detail_type"), "source": "ESPN injury news feed", "as_of": t.isoformat() if t else None,
                            "age_minutes": _age_min(t, now), "confirmed": False, "confirmation": "one source, not confirmed", "return_date": x.get("return_date")})
        players.sort(key=lambda p: (0 if str(p["status"]).lower().startswith("out") else 1, str(p["name"])))
        teams[side] = {"name": want, "players": players, "none_listed": not players, "note": None}
    return {"available": True, "reason": None, "read_at": datetime.fromtimestamp(mtime, timezone.utc).isoformat(timespec="seconds"), "read_age_minutes": int(age // 60), "teams": teams, "footer": FOOTER}


def _official(root, game, now):
    rows, mtime = _cached(Path(root) / "scenario" / "cfb_availability_latest.csv", lambda p: list(csv.DictReader(open(p, encoding="utf-8", newline=""))))
    if rows is None:
        return _no("the official availability report has not been read yet")
    age = now - mtime
    if age > 6 * 3600:
        return _no("the official report copy is %d minutes old" % (age // 60))
    away, home = game.get("away") or "", game.get("home") or ""
    mine = [r for r in rows if "@" in str(r.get("game")) and _match_team(r["game"].split("@")[0], away) and _match_team(r["game"].split("@")[1], home)]
    if not mine:
        return _no("the official availability report has not been read yet for this game")
    teams = {}
    for side, want in (("home", home), ("away", away)):
        pl, notes = [], set()
        for r in mine:
            if not _match_team(r.get("team"), want):
                continue
            t = _ts(r.get("report_time_utc"))
            note = str(r.get("note") or "")
            if "final report still to come" in note.lower():
                notes.add("Final report still to come.")
            if t:
                notes.add("Report of %s CT." % t.astimezone(CENTRAL).strftime("%a %b %-d, %-I:%M %p"))
            pl.append({"name": r.get("player"), "pos": r.get("position"), "status": str(r.get("status") or "").title(), "detail": None, "source": "official report", "as_of": t.isoformat() if t else None,
                       "age_minutes": _age_min(t, now), "confirmed": True, "confirmation": "official report", "return_date": None})
        teams[side] = {"name": want, "players": pl, "none_listed": not pl, "note": " ".join(sorted(notes, key=lambda x: (not x.startswith("Report of"), x))) or None}
    return {"available": True, "reason": None, "read_at": datetime.fromtimestamp(mtime, timezone.utc).isoformat(timespec="seconds"), "read_age_minutes": int(age // 60), "teams": teams, "footer": FOOTER}


def _nfl(root, game, now):
    from syndicate.features.scenario import game_status as GS
    doc = GS.load(root, now=datetime.fromtimestamp(now, timezone.utc))
    from syndicate.features.scenario.ticket_sources import ABBR      # the board's games carry full names; the status file is keyed by abbreviation
    game = {**game, "home_abbr": game.get("home_abbr") or ABBR.get(game.get("home")), "away_abbr": game.get("away_abbr") or ABBR.get(game.get("away"))}
    e = GS.entry(doc, game) if doc and game.get("away_abbr") and game.get("home_abbr") else None
    if not doc or not e:
        return _no("no NFL status file or the game is not in it")
    built = _ts(doc.get("built"))
    teams = {}
    for side in ("home", "away"):
        abbr = GS.team_key(doc, str(game.get(side + "_abbr") or ""), e)
        t = ((e.get("teams") or {}).get(abbr)) or {}
        pl = []
        for x in t.get("injuries") or []:
            at = _ts(x.get("as_of"))
            conf = bool(x.get("confirmed"))
            pl.append({"name": x.get("name"), "pos": x.get("pos"), "status": x.get("status"), "detail": x.get("injury"), "source": GS._sources(x), "as_of": at.isoformat() if at else None,
                       "age_minutes": _age_min(at, now), "confirmed": conf, "confirmation": "confirmed by two sources" if conf else "one source, not confirmed", "return_date": None})
        teams[side] = {"name": game.get(side), "players": pl, "none_listed": not pl, "note": None}
    return {"available": True, "reason": None, "read_at": built.isoformat() if built else None, "read_age_minutes": _age_min(built, now), "teams": teams, "footer": FOOTER, "weather": GS.weather_text(e) or None}


def for_game(root, sport, game, now=None):
    import time as _t
    now = _t.time() if now is None else now
    try:
        if sport == "nfl":
            return _nfl(root, game, now)
        if sport in NEWS_SPORTS:
            return _news(root, sport, game, now)
        if sport == "ncaaf":
            return _official(root, game, now)
    except Exception as exc:  # noqa: BLE001  a card never breaks for this
        return _no("could not be read (%s)" % type(exc).__name__)
    return _no("no injury feed for this sport")


def lines(av, limit=6):
    """Plain lines for a card from for_game()'s answer (empty list when not available)."""
    if not av or not av.get("available"):
        return []
    out = []
    for side in ("away", "home"):
        t = av["teams"].get(side) or {}
        ps = t.get("players") or []
        if not ps:
            out.append("%s: no one listed." % t.get("name"))
            continue
        bits = ["%s%s %s%s, %s" % (p["name"], " (%s)" % p["pos"] if p.get("pos") else "", str(p["status"]).lower(), ", " + p["detail"] if p.get("detail") else "", p["confirmation"]) for p in ps[:limit]]
        out.append("%s: %s%s." % (t.get("name"), "; ".join(bits), " (+%d more)" % (len(ps) - limit) if len(ps) > limit else ""))
        if t.get("note"):
            out.append("%s: %s" % (t.get("name"), t["note"]))
    if av.get("weather"):
        out.append("Weather: %s" % av["weather"])
    out.append("Read %s." % ago(av.get("read_age_minutes")) + (" The feed has not been refreshed for over an hour, so this may be out of date." if (av.get("read_age_minutes") or 0) >= 60 else ""))
    out.append(av["footer"])
    return out
