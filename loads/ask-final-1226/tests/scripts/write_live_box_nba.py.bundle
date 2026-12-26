#!/usr/bin/env python3
"""Write the small live box-score file the Ask conversation reads (minutes, fouls, points, rebounds, assists per player, score and clock).

Reads ESPN's public NBA scoreboard and summary (no odds API, no book, nothing is sent anywhere) and writes ONE small file atomically:
    <data root>/scenario/live_box_nba.json
The web never calls ESPN: it only reads this file. Without it the conversation says minutes and fouls are not in the feed.
Run it where the data root is writable, every 20-30 seconds while a game is on (a worker tick or a cron loop). Nothing starts it by itself.
    python scripts/write_live_box_nba.py --once            one pass
    python scripts/write_live_box_nba.py --loop 20         until Ctrl-C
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

SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
SUM = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event="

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


def game_from_summary(d: dict) -> dict | None:
    """One game's record from an ESPN summary (pure function: tested on a stored summary)."""
    try:
        comp = d["header"]["competitions"][0]
        st = comp["status"]
        side = {c["homeAway"]: c for c in comp["competitors"]}
        home, away = side["home"]["team"]["displayName"], side["away"]["team"]["displayName"]
        by_team = {side["home"]["team"]["id"]: "home", side["away"]["team"]["id"]: "away"}
        players = []
        for team in (d.get("boxscore") or {}).get("players") or []:
            tid = (team.get("team") or {}).get("id")
            stats = (team.get("statistics") or [{}])[0]
            keys = stats.get("keys") or []
            for a in stats.get("athletes") or []:
                row = dict(zip(keys, a.get("stats") or []))
                if a.get("didNotPlay") or not row.get("minutes") or row.get("minutes") in ("--", "0"):
                    continue
                f = lambda k: float(str(row.get(k) or 0).split("-")[0] or 0)
                pf = int(f("fouls"))
                players.append({"name": a["athlete"]["displayName"], "side": by_team.get(tid), "min": f("minutes"), "pf": pf, "pts": f("points"), "reb": f("rebounds"), "ast": f("assists"),
                                "threes": float(str(row.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted") or "0-0").split("-")[0]), "stl": f("steals"), "blk": f("blocks"),
                                "starter": bool(a.get("starter")), "active": bool(a.get("active")), "on": None, "out": bool(a.get("ejected")) or pf >= 6})
        return {"home": home, "away": away, "period": st.get("period"), "clock_seconds": _clock_seconds(st.get("displayClock")),
                "home_pts": int(float(side["home"]["score"])), "away_pts": int(float(side["away"]["score"])),
                "final": bool(st["type"].get("completed")), "state": st["type"].get("state"), "players": players}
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
    for e in (_get(SB).get("events") or []):
        state = (e.get("status") or {}).get("type", {}).get("state")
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
            print(f"LIVE_BOX_NBA_GAME_FAILED {e.get('id')} {type(exc).__name__}: {exc}", flush=True)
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
    doc = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "ESPN public summary", "games": games}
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
    ap.add_argument("--out", default=None, help="default: <data root>/scenario/live_box_nba.json")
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
        out = Path(data_root()) / "scenario" / "live_box_nba.json"
    wait = a.live or a.loop
    while True:
        slowed = False
        try:
            n = one_pass(out)
            slowed = bool(getattr(one_pass, "limited", False))
            one_pass.limited = False
            print(f"LIVE_BOX_NBA games={n} -> {out}", flush=True)
        except Exception as exc:  # noqa: BLE001
            slowed = True
            print(f"LIVE_BOX_NBA_FAILED {type(exc).__name__}: {exc}", flush=True)
        wait = next_wait(wait, slowed, a.live, a.idle, a.loop, getattr(one_pass, "live", 0))
        if a.once or not (a.loop or a.live):
            return 0
        time.sleep(wait)


if __name__ == "__main__":
    raise SystemExit(main())
