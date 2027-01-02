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


# ---- web-safe: the live state the app's own NBA cards already read (written by the live-odds worker into the keyvalue store) ----
_TRI = {"Atlanta Hawks": "ATL", "Brooklyn Nets": "BKN", "Boston Celtics": "BOS", "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE",
        "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET", "Golden State Warriors": "GSW", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
        "LA Clippers": "LAC", "Los Angeles Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM", "Miami Heat": "MIA", "Milwaukee Bucks": "MIL",
        "Minnesota Timberwolves": "MIN", "New Orleans Pelicans": "NOP", "New York Knicks": "NYK", "Oklahoma City Thunder": "OKC", "Orlando Magic": "ORL",
        "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX", "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SAS", "Toronto Raptors": "TOR",
        "Utah Jazz": "UTA", "Washington Wizards": "WAS"}


def stored_state_for(game: dict) -> dict | None:
    """The state.summarize() shape from `live_state_<date>.jsonl` (what the NBA cards show), or None. NO network: a keyvalue read,
    cached by the cards module. Quarter-by-quarter points are not in that record, so quarter windows past the first say so."""
    from datetime import datetime, timedelta, timezone
    from syndicate.features.scenario.state import summarize
    try:
        from syndicate.features.nba.cards import _canonical_nba_tri, _local_live_state_payload
    except Exception:  # noqa: BLE001
        return None
    home, away = _TRI.get(game["home"]), _TRI.get(game["away"])
    if not home or not away:
        return None
    now = datetime.now(timezone.utc) - timedelta(hours=5)
    for day in (now.strftime("%Y-%m-%d"), (now - timedelta(days=1)).strftime("%Y-%m-%d")):
        try:
            payload = _local_live_state_payload(day)
        except Exception:  # noqa: BLE001
            payload = None
        for row in (payload or {}).get("games") or []:
            if _canonical_nba_tri(str(row.get("home") or "")) == home and _canonical_nba_tri(str(row.get("away") or "")) == away:
                try:
                    return summarize({"event_id": row.get("event_id"), "period": row.get("period"), "clock": row.get("clock"),
                                      "home_pts": int(float(row["home_pts"])), "away_pts": int(float(row["away_pts"])),
                                      "home_linescores": [], "away_linescores": [], "in_progress": bool(row.get("in_progress")),
                                      "final": bool(row.get("final")), "status": row.get("status"), "situation": {}})
                except (KeyError, TypeError, ValueError):
                    return None
    return None
