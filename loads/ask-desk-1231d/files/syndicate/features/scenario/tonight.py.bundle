"""Tonight's drive and team numbers from ESPN's public game summary (one read per game per worker tick; never in a request).

compact() turns the summary into a small dict; lines() writes it as plain sentences; the worker appends every compact record to
scenario/tonight_<espn id>.jsonl so it builds history. The web path never calls fetch()."""
from __future__ import annotations

import json
import time
import urllib.request

URL = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={eid}"
_CACHE: dict[str, tuple[float, dict]] = {}
TTL = 12.0


def fetch(espn_id: str, timeout: float = 8.0) -> dict | None:
    hit = _CACHE.get(espn_id)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    try:
        req = urllib.request.Request(URL.format(eid=espn_id), headers={"User-Agent": "scenario-engine"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    c = compact(d)
    if c:
        _CACHE[espn_id] = (time.time(), c)
    return c


def _num(x, default=None):
    try:
        return float(str(x).split("/")[0].split("-")[0])
    except (TypeError, ValueError):
        return default


def _pair(x):
    try:
        a, b = str(x).split("-")[:2]
        return int(a), int(b)
    except (TypeError, ValueError):
        return None


def compact(d: dict) -> dict | None:
    try:
        teams = {}
        for t in d["boxscore"]["teams"]:
            s = {x["name"]: x["displayValue"] for x in t["statistics"]}
            att = s.get("completionAttempts", "0/0").split("/")[1] if "/" in s.get("completionAttempts", "") else None
            plays = _num(s.get("totalOffensivePlays"), 0)
            teams[t["team"]["abbreviation"]] = {
                "plays": plays, "yards": _num(s.get("totalYards"), 0), "ypp": _num(s.get("yardsPerPlay")), "first_downs": _num(s.get("firstDowns")),
                "third": _pair(s.get("thirdDownEff")), "red_zone": _pair(s.get("redZoneAttempts")), "turnovers": _num(s.get("turnovers"), 0),
                "possession": s.get("possessionTime"), "sacks_taken": _pair(s.get("sacksYardsLost"))[0] if _pair(s.get("sacksYardsLost")) else None,
                "pass_attempts": float(att) if att else None, "rush_attempts": _num(s.get("rushingAttempts")), "drives": _num(s.get("totalDrives"), 0),
                "penalties": _pair(s.get("totalPenaltiesYards"))}
        drives = []
        for dr in (d.get("drives") or {}).get("previous", []):
            drives.append({"team": dr["team"]["abbreviation"], "plays": dr.get("offensivePlays"), "yards": dr.get("yards"),
                           "result": dr.get("shortDisplayResult") or dr.get("displayResult"), "score": bool(dr.get("isScore"))})
        st = d["header"]["competitions"][0]["status"]
        return {"at": time.time(), "period": st.get("period"), "clock": st.get("displayClock"), "teams": teams, "drives": drives}
    except (KeyError, TypeError, IndexError):
        return None


def lines(c: dict, home_abbr: str, away_abbr: str, home: str, away: str) -> list[str]:
    out = []
    for ab, nm in ((away_abbr, away), (home_abbr, home)):
        t = c["teams"].get(ab)
        if not t:
            continue
        bits = [f'{t["plays"]:.0f} plays, {t["yards"]:.0f} yards ({t["ypp"]:.1f} a play)' if t.get("ypp") is not None else f'{t["plays"]:.0f} plays, {t["yards"]:.0f} yards']
        if t.get("pass_attempts") is not None and t.get("rush_attempts") is not None and (t["pass_attempts"] + t["rush_attempts"] + (t.get("sacks_taken") or 0)) > 0:
            tot = t["pass_attempts"] + t["rush_attempts"] + (t.get("sacks_taken") or 0)
            bits.append(f'{(t["pass_attempts"] + (t.get("sacks_taken") or 0)) / tot * 100:.0f}% passes')
        if t.get("third"):
            bits.append(f'third downs {t["third"][0]} of {t["third"][1]}')
        if t.get("red_zone"):
            bits.append(f'red zone {t["red_zone"][0]} of {t["red_zone"][1]}')
        if t.get("turnovers"):
            bits.append(f'{t["turnovers"]:.0f} turnover' + ("s" if t["turnovers"] != 1 else ""))
        if t.get("possession"):
            bits.append(f'{t["possession"]} with the ball')
        out.append(f"{nm}: " + ", ".join(bits) + ".")
    ds = c.get("drives") or []
    if ds:
        out.append("Drives: " + "; ".join(f'{d["team"]} {d["plays"]}p {d["yards"]}y {d["result"]}' for d in ds[-6:]) + ".")
    return out
