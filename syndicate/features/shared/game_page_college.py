"""College football extras for the game page, read from files the workers write (display only, never fetched at request time):

- our record in spots like this: the football card's own record lines (same `scenario/season_record_cards.json`, same matching), so the page never keeps a second copy;
- who is out: the playoff's OFFICIAL availability report (`scenario/cfb_availability_typed*.csv`; an official report is the source, so one source is enough);
  a game with no row says the report has not been read yet, never "none";
- weather: `cfb_weather_forecast_<date>.csv` (event_id, venue, forecast_for, temp_f, wind_mph, precip_pct, short_forecast, collected_at); no row, no card.
Every reader returns None / [] on a missing or broken file."""
from __future__ import annotations

import csv
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _latest(root, folder: str, pattern: str) -> Path | None:
    for d in (Path(root) / folder, Path(root)):
        try:
            hits = sorted(d.glob(pattern))
        except OSError:
            hits = []
        if hits:
            return hits[-1]
    return None


def _rows(path: Path | None) -> list[dict]:
    if not path:
        return []
    try:
        with path.open(newline="", encoding="utf-8") as fh:
            return [dict(r) for r in csv.DictReader(fh)]
    except (OSError, csv.Error, UnicodeDecodeError):
        return []


def _key(s: Any) -> str:
    return re.sub(r"[^a-z0-9 ]", "", str(s or "").lower()).strip()


def _hit(team: str, names: list[str]) -> bool:
    t = _key(team)
    return bool(t) and any(t == _key(n) or t in _key(n).split(" | ") or _key(n).startswith(t + " ") or t.startswith(_key(n) + " ") for n in names if n)


def football_card(sport: str, root, g: dict, now: float) -> dict | None:
    """The football card's own sections (our number, the books' number, the gap, why, how it has measured), so this page and the board card read one source."""
    try:
        from syndicate.features.scenario import football_pregame as fp
        return fp.for_game(sport, root, g, now)
    except Exception:  # noqa: BLE001 - the football card may not be on this tree yet
        return None


def record_lines(sport: str, root, g: dict, now: float) -> list[str]:
    return [str(x) for x in ((football_card(sport, root, g, now) or {}).get("record_lines") or []) if str(x).strip()]


def _when(ts: str) -> str:
    try:
        from zoneinfo import ZoneInfo
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(ZoneInfo("America/Chicago"))
        return d.strftime("%-I:%M %p CT").replace("AM", "AM")
    except (ValueError, ImportError):
        return ""


def out_list(root, home: str, away: str) -> dict:
    rows = _rows(_latest(root, "scenario", "cfb_availability_typed*.csv"))
    if not rows:
        return {"read": False, "text": "The official availability report has not been read yet.", "teams": []}
    mine = [r for r in rows if _hit(r.get("team"), [home, away])]
    if not mine:
        return {"read": False, "text": "The official availability report has not been read yet for this game.", "teams": []}
    teams = []
    for name in (away, home):
        ps = [r for r in mine if _hit(r.get("team"), [name])]
        if ps:
            teams.append({"team": name, "players": [{"name": r.get("player"), "pos": r.get("position"), "status": "Out" if str(r.get("status")).lower() == "out" else str(r.get("status") or "").capitalize()} for r in ps]})
    at = _when(max((r.get("report_time_utc") or "" for r in mine), default=""))
    return {"read": True, "text": "Official report%s." % (", %s" % at if at else ""), "teams": teams}


def weather(root, eid: str) -> dict | None:
    for r in reversed(_rows(_latest(root, "scenario", "cfb_weather_forecast_*.csv"))):
        if str(r.get("event_id")) == str(eid):
            bits = []
            if r.get("temp_f") not in (None, ""):
                bits.append("%s°F" % r["temp_f"])
            if r.get("wind_mph") not in (None, ""):
                bits.append("wind %s mph" % r["wind_mph"])
            if r.get("precip_pct") not in (None, ""):
                bits.append("%s%% chance of precipitation" % r["precip_pct"])
            if not bits and not r.get("short_forecast"):
                return None
            return {"venue": r.get("venue"), "text": ", ".join(bits), "short": r.get("short_forecast"), "at": _when(r.get("collected_at") or "")}
    return None
