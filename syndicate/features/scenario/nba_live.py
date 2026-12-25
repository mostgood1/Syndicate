"""NBA game state and pregame total from ESPN's public endpoints. WORKER / LOGGER SIDE ONLY: the web path never calls this.

state_for(game) -> the state.summarize() shape (period, clock_seconds, scores, per-period points); pregame_for(game) -> {"total",
"spread"(home-favoured positive), "gameday"} from the summary's pickcenter (a book's number shown by ESPN; its time is not stated, so
the page names it 'ESPN pickcenter total', never 'closing')."""
from __future__ import annotations

import json
import time
import urllib.request

BOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={eid}"
_C: dict = {}


def _get(url: str, ttl: float, timeout: float = 8.0):
    hit = _C.get(url)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "scenario-engine"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return hit[1] if hit else None
    _C[url] = (time.time(), d)
    return d


def _clock(text) -> int | None:
    try:
        m, s = str(text).split(":")[:2]
        return int(m) * 60 + int(float(s))
    except Exception:  # noqa: BLE001
        try:
            return int(float(text))            # ESPN shows "45.2" seconds in the last minute
        except Exception:  # noqa: BLE001
            return None


def espn_id_for(home: str, away: str) -> str | None:
    d = _get(BOARD, 20.0)
    for e in (d or {}).get("events", []):
        names = {c["homeAway"]: c["team"]["displayName"] for c in e["competitions"][0]["competitors"]}
        if names.get("home") == home and names.get("away") == away:
            return e["id"]
    return None


def state_from_summary(d: dict, eid: str) -> dict | None:
    try:
        comp = d["header"]["competitions"][0]
        st = comp["status"]
        side = {c["homeAway"]: c for c in comp["competitors"]}
        ls = lambda c: [int(float(x.get("displayValue", x.get("value", 0)))) for x in (c.get("linescores") or [])]
        state = st["type"]["state"]
        return {"event_id": eid, "period": st.get("period"), "clock": st.get("displayClock"), "home_pts": int(side["home"]["score"]), "away_pts": int(side["away"]["score"]),
                "home_linescores": ls(side["home"]), "away_linescores": ls(side["away"]), "in_progress": state == "in", "final": bool(st["type"].get("completed")),
                "status": st["type"].get("description"), "situation": {}}
    except (KeyError, TypeError, ValueError):
        return None


def state_for(game: dict) -> dict | None:
    from syndicate.features.scenario.state import summarize
    eid = espn_id_for(game["home"], game["away"])
    if not eid:
        return None
    d = _get(SUMMARY.format(eid=eid), 10.0)
    s = state_from_summary(d, eid) if d else None
    return summarize(s) if s else None


def pregame_from_summary(d: dict, gameday: str | None) -> dict | None:
    try:
        pc = d["pickcenter"][0]
        total = float(pc["overUnder"])
        spread = float(pc["spread"])
        home_fav = bool(pc["homeTeamOdds"].get("favorite"))
        return {"total": total, "spread": spread if home_fav else -spread, "gameday": gameday, "source": "ESPN pickcenter"}
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def pregame_for(game: dict) -> dict | None:
    eid = espn_id_for(game["home"], game["away"])
    if not eid:
        return None
    d = _get(SUMMARY.format(eid=eid), 300.0)
    return pregame_from_summary(d, (game.get("commence") or "")[:10]) if d else None
