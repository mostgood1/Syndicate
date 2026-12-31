#!/usr/bin/env python3
"""Write the small live college-basketball state file the Ask conversation reads: score, clock, team fouls in the current half (and who is in the bonus), possessions.

Reads ESPN's public men's college basketball scoreboard and summary (free public pages: no odds API, no book, nothing is sent anywhere) and writes ONE small file atomically:
    <data root>/scenario/live_box_ncaab.json
The web never calls ESPN: it only reads this file. The fleet's own college state runs about two minutes behind; this one is meant to be 10 to 20 seconds old.
Team fouls in the half are counted from the play-by-play (PersonalFoul plays, by the fouling team, in the current period). Run it where the data root is writable, every
15 seconds while a game is on. Nothing starts it by itself.
    python scripts/write_live_box_ncaab.py --once            one pass
    python scripts/write_live_box_ncaab.py --live 15 --idle 90   until Ctrl-C
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?groups=50&limit=400"
SUM = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event="
BONUS_FOULS = 7          # team fouls in a half: one-and-one from the 7th
DOUBLE_BONUS_FOULS = 10

MAX_BACKOFF_S = 120
RATE_LIMIT_WAIT_S = 15


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "syndicate-live-box/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def _clock_seconds(text) -> float | None:
    try:
        s = str(text)
        if ":" in s:
            m, sec = s.split(":")[:2]
            return int(m) * 60 + float(sec)
        return float(s)
    except (TypeError, ValueError):
        return None


def _stat(team: dict, name: str) -> float | None:
    for s in team.get("statistics") or []:
        if s.get("name") == name:
            try:
                return float(str(s.get("displayValue")).split("-")[0])
            except ValueError:
                return None
    return None


def _made_att(team: dict, name: str) -> tuple[float, float] | None:
    for s in team.get("statistics") or []:
        if s.get("name") == name:
            try:
                a, b = str(s.get("displayValue")).split("-")[:2]
                return float(a), float(b)
            except ValueError:
                return None
    return None


def _possessions(team: dict) -> float | None:
    """The usual box-score estimate: shots tried, less offensive rebounds, plus turnovers, plus 0.475 of the free throws tried."""
    fg, ft = _made_att(team, "fieldGoalsMade-fieldGoalsAttempted"), _made_att(team, "freeThrowsMade-freeThrowsAttempted")
    orb, tov = _stat(team, "offensiveRebounds"), _stat(team, "totalTurnovers")
    if fg is None or ft is None or orb is None or tov is None:
        return None
    return fg[1] - orb + tov + 0.475 * ft[1]


def _team_box(team: dict | None) -> dict | None:
    """One team's live shooting and ball-control totals from the same ESPN summary (made and tried by type, turnovers, rebounds), or None when the summary has none yet."""
    if not team:
        return None
    fg = _made_att(team, "fieldGoalsMade-fieldGoalsAttempted")
    tp = _made_att(team, "threePointFieldGoalsMade-threePointFieldGoalsAttempted")
    ft = _made_att(team, "freeThrowsMade-freeThrowsAttempted")
    if fg is None or ft is None:
        return None
    out = {"fgm": fg[0], "fga": fg[1], "ftm": ft[0], "fta": ft[1], "tpm": tp[0] if tp else None, "tpa": tp[1] if tp else None}
    for key, name in (("orb", "offensiveRebounds"), ("drb", "defensiveRebounds"), ("tov", "totalTurnovers"), ("stl", "steals"), ("blk", "blocks")):
        out[key] = _stat(team, name)
    return out


def team_fouls_by_period(plays: list[dict]) -> dict[int, dict[str, int]]:
    """{period: {team id: personal fouls}} from the play-by-play (technicals are other play types and are not counted)."""
    out: dict[int, dict[str, int]] = {}
    for p in plays or []:
        if (p.get("type") or {}).get("text") != "PersonalFoul":
            continue
        per = (p.get("period") or {}).get("number")
        tid = str((p.get("team") or {}).get("id") or "")
        if per is None or not tid:
            continue
        out.setdefault(int(per), {})
        out[int(per)][tid] = out[int(per)].get(tid, 0) + 1
    return out


def game_from_summary(d: dict) -> dict | None:
    """One game's record from an ESPN summary (pure function: tested on a stored summary)."""
    try:
        comp = d["header"]["competitions"][0]
        st = comp["status"]
        side = {c["homeAway"]: c for c in comp["competitors"]}
        hid, aid = str(side["home"]["team"]["id"]), str(side["away"]["team"]["id"])
        period = st.get("period")
        fouls = team_fouls_by_period(d.get("plays") or [])
        # the half in play: periods 1 and 2 are halves; overtime periods (3+) each count their own fouls
        cur = fouls.get(int(period), {}) if period else {}
        hf, af = cur.get(hid, 0), cur.get(aid, 0)
        teams = {str(t["team"]["id"]): t for t in (d.get("boxscore") or {}).get("teams") or []}
        ph, pa = (_possessions(teams[hid]) if hid in teams else None), (_possessions(teams[aid]) if aid in teams else None)
        poss = round((ph + pa) / 2, 1) if ph is not None and pa is not None else None
        plays = d.get("plays") or []
        last_wall = next((p.get("wallclock") for p in reversed(plays) if p.get("wallclock")), None)
        return {"home": side["home"]["team"]["displayName"], "away": side["away"]["team"]["displayName"],
                "home_abbr": side["home"]["team"].get("abbreviation"), "away_abbr": side["away"]["team"].get("abbreviation"), "home_id": hid, "away_id": aid,
                "period": period, "clock_seconds": _clock_seconds(st.get("displayClock")),
                "home_pts": int(float(side["home"]["score"])), "away_pts": int(float(side["away"]["score"])),
                "home_fouls_half": hf, "away_fouls_half": af,
                "bonus_teams": int(hf >= BONUS_FOULS) + int(af >= BONUS_FOULS), "double_bonus_teams": int(hf >= DOUBLE_BONUS_FOULS) + int(af >= DOUBLE_BONUS_FOULS),
                "possessions": poss, "home_box": _team_box(teams.get(hid)), "away_box": _team_box(teams.get(aid)), "conference": bool(comp.get("conferenceCompetition")), "neutral": bool(comp.get("neutralSite")),
                "last_play_at": last_wall, "final": bool((st.get("type") or {}).get("completed")), "state": (st.get("type") or {}).get("state")}
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def _fetch_one(e: dict):
    return game_from_summary(_get(SUM + e["id"]))


def one_pass(out: Path, workers: int = 6) -> int:
    """One scoreboard call, then the live games' summaries FETCHED SIDE BY SIDE (a thread each, at most `workers`). A finished game already in the
    file is not fetched again, and one game that fails keeps its last record instead of failing the whole pass."""
    from concurrent.futures import ThreadPoolExecutor
    prev: dict = {}
    try:
        prev = (json.loads(out.read_text(encoding="utf-8")).get("games") or {})
    except (OSError, ValueError):
        pass
    todo = []
    upcoming = []
    for e in (_get(SB).get("events") or []):
        state = (e.get("status") or {}).get("type", {}).get("state")
        if state == "pre":                                   # not started: only its tip time and names, from the same scoreboard call (Ask's opening list)
            try:
                side = {c["homeAway"]: c for c in e["competitions"][0]["competitors"]}
                upcoming.append({"id": str(e["id"]), "start": e.get("date"), "home": side["home"]["team"]["displayName"], "away": side["away"]["team"]["displayName"]})
            except (KeyError, IndexError, TypeError):
                pass
        if state not in ("in", "post"):
            continue
        todo.append((e, state))
    games: dict = {}
    fetch = [e for e, state in todo if not (state == "post" and (prev.get(e["id"]) or {}).get("final"))]
    for e, state in todo:
        if e not in fetch:
            games[e["id"]] = prev[e["id"]]

    def safe(e):
        try:
            return _fetch_one(e)
        except Exception as exc:  # noqa: BLE001
            print(f"LIVE_BOX_NCAAB_GAME_FAILED {e.get('id')} {type(exc).__name__}: {exc}", flush=True)
            code = getattr(exc, "code", 0) or 0
            if code == 429 or code >= 500:
                one_pass.limited = True                       # told to slow down: the loop backs off
            return None
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(fetch) or 1))) as ex:
        results = list(ex.map(safe, fetch))
    for e, g in zip(fetch, results):
        if g:
            nowiso = datetime.now(timezone.utc).isoformat(timespec="seconds")
            p = prev.get(e["id"]) or {}
            same = p.get("period") == g.get("period") and p.get("clock_seconds") == g.get("clock_seconds") and p.get("clock_moved_at")
            sc_same = (p.get("home_pts"), p.get("away_pts")) == (g.get("home_pts"), g.get("away_pts")) and p.get("score_moved_at")
            games[e["id"]] = {**g, "updated": nowiso, "clock_moved_at": p["clock_moved_at"] if same else nowiso,    # when the game clock / the score last CHANGED between our reads
                              "score_moved_at": p["score_moved_at"] if sc_same else nowiso}
        elif e["id"] in prev:
            games[e["id"]] = prev[e["id"]]
    doc = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "ESPN public summary", "games": games, "upcoming": upcoming}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)
    one_pass.live = sum(1 for g in games.values() if g.get("state") == "in")
    return len(games)


def next_wait(prev: float, slowed: bool, live: int, idle: int, loop: int, n_live: int) -> float:
    """Seconds to sleep before the next pass. After a 429, a 5xx or a failed pass: at least 15 s, doubling each time up to two minutes. After a good pass:
    `live` seconds while a game is in play, `idle` when none is (with --live), else the fixed --loop."""
    if slowed:
        return min(MAX_BACKOFF_S, max(RATE_LIMIT_WAIT_S, prev * 2))
    if live:
        return live if n_live else idle
    return loop


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="default: <data root>/scenario/live_box_ncaab.json (live_box_wncaab.json with --women)")
    ap.add_argument("--women", action="store_true", help="women's college basketball: four 10-minute quarters, a quarter's fouls, bonus at 5 team fouls")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=int, default=0, help="seconds between passes (fixed)")
    ap.add_argument("--live", type=int, default=0, help="seconds between passes while a game is in play (e.g. 15); with --idle this replaces --loop")
    ap.add_argument("--idle", type=int, default=60, help="seconds between passes when no game is in play (used with --live)")
    a = ap.parse_args()
    global SB, SUM, BONUS_FOULS, DOUBLE_BONUS_FOULS
    if a.women:
        SB = SB.replace("mens-college-basketball", "womens-college-basketball")
        SUM = SUM.replace("mens-college-basketball", "womens-college-basketball")
        BONUS_FOULS, DOUBLE_BONUS_FOULS = 5, 99
    if a.out:
        out = Path(a.out)
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from syndicate.features.shared.refresh_state_store import data_root
        out = Path(data_root()) / "scenario" / ("live_box_wncaab.json" if a.women else "live_box_ncaab.json")
    wait = a.live or a.loop
    while True:
        slowed = False
        try:
            n = one_pass(out)
            slowed = bool(getattr(one_pass, "limited", False))
            one_pass.limited = False
            print(f"LIVE_BOX_NCAAB games={n} -> {out}", flush=True)
        except Exception as exc:  # noqa: BLE001
            slowed = True
            print(f"LIVE_BOX_NCAAB_FAILED {type(exc).__name__}: {exc}", flush=True)
        wait = next_wait(wait, slowed, a.live, a.idle, a.loop, getattr(one_pass, "live", 0))
        if a.once or not (a.loop or a.live):
            return 0
        time.sleep(wait)


if __name__ == "__main__":
    raise SystemExit(main())
