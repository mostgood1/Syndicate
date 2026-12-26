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


def one_pass(out: Path) -> int:
    games = {}
    for e in (_get(SB).get("events") or []):
        state = (e.get("status") or {}).get("type", {}).get("state")
        if state not in ("in", "post"):
            continue
        g = game_from_summary(_get(SUM + e["id"]))
        if g:
            games[e["id"]] = {**g, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    doc = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "ESPN public summary", "games": games}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)
    return len(games)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="default: <data root>/scenario/live_box_nba.json")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=int, default=0)
    a = ap.parse_args()
    if a.out:
        out = Path(a.out)
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from syndicate.features.shared.refresh_state_store import data_root
        out = Path(data_root()) / "scenario" / "live_box_nba.json"
    while True:
        try:
            n = one_pass(out)
            print(f"LIVE_BOX_NBA games={n} -> {out}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"LIVE_BOX_NBA_FAILED {type(exc).__name__}: {exc}", flush=True)
        if a.once or not a.loop:
            return 0
        time.sleep(a.loop)


if __name__ == "__main__":
    raise SystemExit(main())
