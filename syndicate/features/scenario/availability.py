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
import unicodedata
from datetime import datetime, timedelta, timezone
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
    out = {"available": True, "reason": None, "read_at": datetime.fromtimestamp(mtime, timezone.utc).isoformat(timespec="seconds"), "read_age_minutes": int(age // 60), "teams": teams, "footer": FOOTER}
    if sport == "nba":      # the league's own report is the second source for NBA only
        try:
            _merge_official(root, game, teams, now, out)
        except Exception:  # noqa: BLE001  the feed alone still shows
            pass
    return out


def _toks(name):
    """Name tokens without accents or punctuation; the league's report writes 'Last, First' and the feed 'First Last'."""
    t = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    return set(re.findall(r"[a-z0-9]+", t))


def _same_player(a, b):
    ta, tb = _toks(a), _toks(b)
    return bool(ta and tb and len(ta) >= 2 and len(tb) >= 2 and (ta <= tb or tb <= ta))


def _cls(status):
    """The claim a status makes. 'Day-to-day' is ESPN's own wording and is NOT the league's 'questionable' or 'probable' (a probable player usually plays, a questionable one is close to a coin flip), so it has a class of its own."""
    t = str(status or "").strip().lower()
    for k in ("out", "doubtful", "questionable", "probable", "available"):
        if t.startswith(k):
            return k
    return "day-to-day" if t.startswith("day") else t


def _pretty_official(name):
    parts = [x.strip() for x in str(name or "").split(",", 1)]
    return "%s %s" % (parts[1], parts[0]) if len(parts) == 2 and parts[1] else parts[0]


def _et_report_time(fname):
    m = re.search(r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})_(\d{2})(AM|PM)", str(fname or ""))
    if not m:
        return None
    try:
        t = datetime.strptime("%s %s:%s %s" % m.groups(), "%Y-%m-%d %I:%M %p").replace(tzinfo=ZoneInfo("America/New_York"))
    except ValueError:
        return None
    return t.astimezone(timezone.utc)


def _nba_official(root, game, now):
    """What the league's own injury report says about one NBA game, from the copies the collector's files are put in (`scenario/nba_official_latest.csv` rows, `scenario/nba_official_polls.csv` polls).
    -> {"read": bool, "due": str|None, "rows": {team name: [{name, status, detail}]}, "report_time", "read_at"}"""
    rows, mt = _cached(Path(root) / "scenario" / "nba_official_latest.csv", lambda p: list(csv.DictReader(open(p, encoding="utf-8", newline=""))))
    polls, _pm = _cached(Path(root) / "scenario" / "nba_official_polls.csv", lambda p: list(csv.DictReader(open(p, encoding="utf-8", newline=""))))
    start = _ts(game.get("start"))
    due = None
    if start:
        due = "The league's official injury report is read from 60 minutes before the game (about %s CT); until then this is the ESPN feed alone." % (start.astimezone(CENTRAL) - timedelta(minutes=60)).strftime("%-I:%M %p")
    if rows is None or polls is None or not start:
        return {"read": False, "due": due, "rows": {}, "report_time": None, "read_at": None}
    lo, hi = start.timestamp() - 3600 - 120, start.timestamp() + 900
    hits = []
    for r in polls:
        t = _ts(r.get("captured_at"))
        if t and lo <= t.timestamp() <= hi and str(r.get("ok")) == "1":
            hits.append((t, r))
    if not hits:
        return {"read": False, "due": due if now < start.timestamp() - 3600 else "The league's official injury report was not read for this game.", "rows": {}, "report_time": None, "read_at": None}
    t, r = max(hits, key=lambda x: x[0])
    m = re.search(r"Injury-Report_[^ ]+\.pdf", str(r.get("note") or ""))
    latest = {}
    for x in rows:
        if str(x.get("game_id")) != str(game.get("id")) or x.get("kind") != "injury_report":
            continue
        k = (x.get("team_abbr"), _nk(x.get("player_name")))
        if k not in latest or str(x.get("first_seen_at")) >= str(latest[k].get("first_seen_at")):
            latest[k] = x
    teams = {}
    for (team, _n), x in latest.items():
        det = re.sub(r"\s*Injury Report:.*$", "", str(x.get("detail") or "")).strip()
        teams.setdefault(team, []).append({"name": _pretty_official(x.get("player_name")), "status": str(x.get("status") or ""), "detail": det or None})
    return {"read": True, "due": None, "rows": teams, "report_time": _et_report_time(m.group(0) if m else None), "read_at": t}


def _merge_official(root, game, teams, now, out):
    """Two agreeing sources = confirmed. Where the feed and the league's report differ, both are shown and the line says so."""
    if game.get("status") not in (None, "pre", "in"):
        return
    off = _nba_official(root, game, now)
    if not off["read"]:
        if off["due"]:
            out["notes"] = [off["due"]]
        return
    for side in ("home", "away"):
        t = teams[side]
        mine = []
        for team, pl in off["rows"].items():
            if _match_team(team, t["name"]):
                mine = pl
        used = set()
        for p in t["players"]:
            hit = next((i for i, o in enumerate(mine) if i not in used and _same_player(p["name"], o["name"])), None)
            if hit is None:
                p["confirmation"] = "on the ESPN feed only; not on the league's official report"
                continue
            used.add(hit); o = mine[hit]
            if _cls(p["status"]) == _cls(o["status"]):
                p["confirmed"] = True
                p["confirmation"] = "confirmed by two sources (ESPN feed and the league's report)"
                p["detail"] = p.get("detail") or o["detail"]
            elif _cls(p["status"]) == "day-to-day":
                p["confirmation"] = "not confirmed: ESPN feed says day-to-day, the league's report says %s (not the same claim)" % o["status"].lower()
            else:
                p["confirmation"] = "the two sources disagree: ESPN feed says %s, the league's report says %s" % (str(p["status"]).lower(), o["status"].lower())
        for i, o in enumerate(mine):
            if i in used or str(o["status"]).strip().lower() in ("available", ""):
                continue
            t["players"].append({"name": o["name"], "pos": None, "status": o["status"], "detail": o["detail"], "source": "official report", "as_of": off["read_at"].isoformat() if off["read_at"] else None,
                                 "age_minutes": _age_min(off["read_at"], now), "confirmed": False, "confirmation": "on the league's official report only; not on the ESPN feed", "return_date": None})
        t["players"].sort(key=lambda p: (0 if str(p["status"]).lower().startswith("out") else 1, 0 if p.get("confirmed") else 1, str(p["name"])))
        t["none_listed"] = not t["players"]
    rt = off["report_time"]
    out["notes"] = ["The league's official report of %s CT was read %s." % (rt.astimezone(CENTRAL).strftime("%-I:%M %p"), ago(_age_min(off["read_at"], now))) if rt else "The league's official report was read %s." % ago(_age_min(off["read_at"], now))]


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
    out.extend(av.get("notes") or [])
    out.append("Read %s." % ago(av.get("read_age_minutes")) + (" The feed has not been refreshed for over an hour, so this may be out of date." if (av.get("read_age_minutes") or 0) >= 60 else ""))
    out.append(av["footer"])
    return out
