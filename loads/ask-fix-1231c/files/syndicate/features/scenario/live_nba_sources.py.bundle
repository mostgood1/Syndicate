"""Web-safe readers for the live NBA conversation. NO network, no book call: the in-play grid the live-odds worker already writes (parsed once per
file change by market.latest_inplay_grid), the stored score state the NBA cards read, and an OPTIONAL small box-score file
`<data root>/scenario/live_box_nba.json` (minutes, fouls, points, rebounds, assists per player) written by scripts/write_live_box_nba.py.
Without that file the conversation says plainly that minutes and fouls are not in the feed."""
from __future__ import annotations

import json
import re
import time
import unicodedata
from pathlib import Path
from typing import Any

STAT_OF_MARKET = {"player_points": "pts", "player_rebounds": "reb", "player_assists": "ast", "player_threes": "threes", "player_steals": "stl", "player_blocks": "blk",
                  "player_points_rebounds_assists": "pra", "player_points_rebounds": "pr", "player_points_assists": "pa", "player_rebounds_assists": "ra"}
BOX_MAX_AGE = 180.0


def nk(name: Any) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower().replace(".", "").replace("-", " ")
    s = re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()
    return s


def _root() -> Path:
    from syndicate.features.shared.refresh_state_store import data_root
    return Path(data_root())


def box_file() -> dict:
    try:
        return json.loads((_root() / "scenario" / "live_box_nba.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def live_events() -> list[dict]:
    """Games on the in-play grid right now, each {event_id, home, away, commence}."""
    from syndicate.features.scenario import market
    grid, meta = market.latest_inplay_grid("nba")
    return market.events(grid) if grid else []


def _player_cards(grid: dict, event_id: str) -> dict:
    out: dict[str, dict] = {}
    for c in grid.get("cards") or []:
        if c.get("event_id") != event_id or c.get("kind") != "prop" or not c.get("player_name"):
            continue
        stat = STAT_OF_MARKET.get(c.get("market"))
        if not stat:
            continue
        p = out.setdefault(nk(c["player_name"]), {"name": c["player_name"], "side": c.get("player_side"), "actual": {}, "proj": {}, "recent": {}, "quotes": []})
        if c.get("actual") is not None:
            p["actual"][stat] = float(c["actual"])
        if c.get("live_projection") is not None:
            p["proj"][stat] = float(c["live_projection"])
        if c.get("recent_values"):
            try:
                rv = [float(x) for x in c["recent_values"] if x is not None]
                if rv:
                    p["recent"][stat] = sum(rv) / len(rv)
            except (TypeError, ValueError):
                pass
        q = c.get("quote") or {}
        p["quotes"].append({"stat": stat, "side": c.get("side"), "line": c.get("line"), "price": c.get("odds"), "book": q.get("bookmaker"),
                            "age": q.get("book_age_seconds"), "seen_age": q.get("quote_seen_age_seconds"), "fair": q.get("fair_probability")})
    return out


def world_for(event: dict, grid: dict | None = None, state: dict | None = None, box: dict | None = None, now: float | None = None) -> dict:
    """Everything the conversation needs about ONE game, from stored files only. `grid`, `state`, `box` can be passed for tests and replays."""
    from syndicate.features.scenario import market
    now = now if now is not None else time.time()
    if grid is None:
        grid, _ = market.latest_inplay_grid("nba")
    cards = _player_cards(grid or {}, event["event_id"]) if grid else {}
    if state is None:
        try:
            from syndicate.features.scenario.nba_live import stored_state_for
            state = stored_state_for({"home": event["home"], "away": event["away"]})
        except Exception:  # noqa: BLE001
            state = None
    bx = (box if box is not None else box_file()) or {}
    bg = None
    for g in (bx.get("games") or {}).values():
        if nk(g.get("home")) == nk(event["home"]) and nk(g.get("away")) == nk(event["away"]):
            bg = g
    box_age = None
    if bg:
        try:
            from datetime import datetime
            box_age = now - datetime.fromisoformat(str(bg.get("updated")).replace("Z", "+00:00")).timestamp()
        except Exception:  # noqa: BLE001
            box_age = None
        if state is None or bg.get("period") is not None:
            state = {"period": bg.get("period"), "clock_seconds": bg.get("clock_seconds"), "home_pts": bg.get("home_pts"), "away_pts": bg.get("away_pts"),
                     "final": bool(bg.get("final")), "in_progress": not bg.get("final")}
    players: dict[str, dict] = {}
    for key, c in cards.items():
        players[key] = {"name": c["name"], "side": c.get("side"), "actual": dict(c["actual"]), "proj": dict(c["proj"]), "recent": dict(c["recent"]), "quotes": c["quotes"],
                        "min": None, "pf": None, "on": None, "box": False}
    if bg and box_age is not None and box_age <= BOX_MAX_AGE * 4:
        for p in bg.get("players") or []:
            key = nk(p.get("name"))
            q = players.setdefault(key, {"name": p.get("name"), "side": None, "actual": {}, "proj": {}, "recent": {}, "quotes": [], "min": None, "pf": None, "on": None, "box": False})
            q["side"] = q["side"] or p.get("side")
            q.update(min=p.get("min"), pf=p.get("pf"), on=p.get("on"), box=True, starter=p.get("starter"), out=bool(p.get("out")))
            for st in ("pts", "reb", "ast", "threes", "stl", "blk"):
                if p.get(st) is not None:
                    q["actual"][st] = float(p[st])
            q["actual"]["pra"] = sum(q["actual"].get(s, 0.0) for s in ("pts", "reb", "ast"))
            q["actual"]["pr"] = q["actual"].get("pts", 0.0) + q["actual"].get("reb", 0.0)
            q["actual"]["pa"] = q["actual"].get("pts", 0.0) + q["actual"].get("ast", 0.0)
            q["actual"]["ra"] = q["actual"].get("reb", 0.0) + q["actual"].get("ast", 0.0)
    note = None
    if state and state.get("home_pts") is not None and state.get("period") is not None:
        try:
            from syndicate.features.scenario import live_feed_read as LF
            g0 = {"event_id": event.get("event_id"), "home": event.get("home"), "away": event.get("away"), "final": state.get("final"), "period": state.get("period"),
                  "clock_seconds": state.get("clock_seconds"), "home_pts": state.get("home_pts"), "away_pts": state.get("away_pts")}
            g1 = LF.overlay(g0, "nba", _root(), now)
            if g1 is not g0:
                state = {**state, **{k: g1[k] for k in ("period", "clock_seconds", "home_pts", "away_pts") if k in g1}}
                note = g1.get("feed_note")
        except Exception:  # noqa: BLE001 -- the fast feed is optional: any trouble means the ESPN numbers stand
            note = None
    return {"event": event, "state": state or {}, "players": players, "has_box": bool(bg), "box_age": box_age, "now": now, "feed_note": note}
