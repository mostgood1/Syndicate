#!/usr/bin/env python3
"""Write the small live college football file the Ask conversation reads (score, quarter, clock, possession, total yards, turnovers, first downs, time of possession). Same
shape as live_box_nba.json (home_pts / away_pts hold POINTS) so Ask's live list and card read it the same way. No player rows. ESPN's home/away on a neutral-site bowl is its own
listing order (the record carries `neutral`); a game total does not depend on it.

Reads ESPN's public college football scoreboard and summary (no odds API, no book, nothing is sent anywhere) and writes ONE small file atomically:
    <data root>/scenario/live_box_ncaaf.json
The web never calls ESPN: it only reads this file. Without it the conversation says minutes and fouls are not in the feed.
Run it where the data root is writable, every 20-30 seconds while a game is on (a worker tick or a cron loop). Nothing starts it by itself.
    python scripts/write_live_box_ncaaf.py --once            one pass
    python scripts/write_live_box_ncaaf.py --loop 20         until Ctrl-C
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

SB = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?groups=80&limit=200"
SUM = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/summary?event="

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


def game_from_summary(d: dict, comp_sb: dict | None = None) -> dict | None:
    """One game's record from an ESPN summary (pure function: tested on a stored summary). `comp_sb` is the scoreboard event's competition, which carries the
    live situation (possession, down, distance, yard line) and the neutral-site flag."""
    try:
        comp = d["header"]["competitions"][0]
        st = comp["status"]
        side = {c["homeAway"]: c for c in comp["competitors"]}
        home, away = side["home"]["team"]["displayName"], side["away"]["team"]["displayName"]
        by_team = {side["home"]["team"]["id"]: "home", side["away"]["team"]["id"]: "away"}
        stats: dict = {"home": {}, "away": {}}
        for t in (d.get("boxscore") or {}).get("teams") or []:
            who = by_team.get((t.get("team") or {}).get("id"))
            if who:
                stats[who] = {s.get("name"): s.get("displayValue") for s in t.get("statistics") or []}
        num = lambda who, k: int(float(str(stats[who].get(k) or 0).split("-")[0] or 0))
        sc = (comp_sb or {}).get("status") or {}
        period = st.get("period") if st.get("period") is not None else sc.get("period")
        clock = st.get("displayClock") if st.get("displayClock") is not None else sc.get("displayClock")
        sit = (comp_sb or {}).get("situation") or d.get("situation")
        situation = None
        if sit and sit.get("possession") is not None and sit.get("yardLine") is not None:
            situation = {"poss": by_team.get(str(sit["possession"])), "yards_to_goal": sit.get("yardLine"), "down": sit.get("down"), "distance": sit.get("distance"), "text": sit.get("possessionText")}
        return {"home": home, "away": away, "neutral": bool((comp_sb or {}).get("neutralSite") or comp.get("neutralSite")), "period": period, "clock_seconds": _clock_seconds(clock),
                "home_pts": int(float(side["home"]["score"])), "away_pts": int(float(side["away"]["score"])),
                "home_yards": num("home", "totalYards"), "away_yards": num("away", "totalYards"), "home_turnovers": num("home", "turnovers"), "away_turnovers": num("away", "turnovers"),
                "home_first_downs": num("home", "firstDowns"), "away_first_downs": num("away", "firstDowns"),
                "home_top": stats["home"].get("possessionTime"), "away_top": stats["away"].get("possessionTime"), "situation": situation,
                "final": bool(st["type"].get("completed")), "state": st["type"].get("state"), "players": []}
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def _fetch_one(e: dict):
    return game_from_summary(_get(SUM + e["id"]), (e.get("competitions") or [{}])[0])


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
        if state == "pre":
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
            print(f"LIVE_BOX_college football_GAME_FAILED {e.get('id')} {type(exc).__name__}: {exc}", flush=True)
            code = getattr(exc, "code", 0) or 0
            if code == 429 or code >= 500:
                one_pass.limited = True                       # told to slow down: the loop backs off
            return None
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(fetch) or 1))) as ex:
        results = list(ex.map(safe, fetch))
    for e, g in zip(fetch, results):
        if g:
            games[e["id"]] = {**g, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}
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
    ap.add_argument("--out", default=None, help="default: <data root>/scenario/live_box_ncaaf.json")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=int, default=0, help="seconds between passes (fixed)")
    ap.add_argument("--live", type=int, default=0, help="seconds between passes while a game is in play (e.g. 5); with --idle this replaces --loop")
    ap.add_argument("--idle", type=int, default=60, help="seconds between passes when no game is in play (used with --live)")
    a = ap.parse_args()
    if a.out:
        out = Path(a.out)
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from syndicate.features.shared.refresh_state_store import data_root
        out = Path(data_root()) / "scenario" / "live_box_ncaaf.json"
    wait = a.live or a.loop
    while True:
        slowed = False
        try:
            n = one_pass(out)
            slowed = bool(getattr(one_pass, "limited", False))
            one_pass.limited = False
            print(f"LIVE_BOX_college football games={n} -> {out}", flush=True)
        except Exception as exc:  # noqa: BLE001
            slowed = True
            print(f"LIVE_BOX_college football_FAILED {type(exc).__name__}: {exc}", flush=True)
        wait = next_wait(wait, slowed, a.live, a.idle, a.loop, getattr(one_pass, "live", 0))
        if a.once or not (a.loop or a.live):
            return 0
        time.sleep(wait)


if __name__ == "__main__":
    raise SystemExit(main())
