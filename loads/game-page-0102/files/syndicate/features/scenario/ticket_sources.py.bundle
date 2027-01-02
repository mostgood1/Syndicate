"""Offers (lines and prices), story numbers and games for the ticket conversation, from small files the app already holds.
Web-safe: reads only the Most Likely candidate file (written by a worker) and the scenario board snapshot's game list; no grid parse, no network."""
from __future__ import annotations

import json
import re
from typing import Any

from syndicate.features.scenario import ticket_talk as T

MARKET_KEYS = [("reception_yds", "rec_yds"), ("receiving_yds", "rec_yds"), ("receptions", "rec"), ("rush_attempts", "car"), ("rushing_attempts", "car"),
               ("rush_yds", "rush_yds"), ("rushing_yds", "rush_yds"), ("pass_attempts", "att"), ("pass_yds", "pass_yds"), ("passing_yds", "pass_yds"), ("pass_tds", "pass_td"),
               ("passing_tds", "pass_td"), ("passing_attempts", "att"), ("passing_yards", "pass_yds"), ("receiving_yards", "rec_yds"), ("rushing_yards", "rush_yds")]
ABBR = {"Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF", "Carolina Panthers": "CAR", "Chicago Bears": "CHI",
        "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL", "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
        "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX", "Kansas City Chiefs": "KC", "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC",
        "Los Angeles Rams": "LA", "Miami Dolphins": "MIA", "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
        "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "San Francisco 49ers": "SF", "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB",
        "Tennessee Titans": "TEN", "Washington Commanders": "WAS"}


def games_from_board(board_games: list[dict]) -> list[dict]:
    out = []
    for g in board_games or []:
        h, a = ABBR.get(g.get("home")), ABBR.get(g.get("away"))
        if h and a:
            out.append({"event_id": g["event_id"], "home": g["home"], "away": g["away"], "home_abbr": h, "away_abbr": a})
    return out


def games_from_candidates(cands: list[dict]) -> list[dict]:
    """Today's games from the candidate rows (a game-line row carries 'Away @ Home' and the event id): so a game is listed BEFORE it is live. The board alone
    is built from the in-play grid, which holds only games that are on or about to start."""
    out, seen = [], set()
    for c in cands or []:
        mu = str(c.get("matchup") or "")
        if " @ " not in mu or not c.get("event_id") or c["event_id"] in seen:
            continue
        a, h = [_team_name(x.strip()) for x in mu.split(" @ ", 1)]
        if a and h:
            seen.add(c["event_id"])
            out.append({"event_id": c["event_id"], "home": h, "away": a, "home_abbr": ABBR[h], "away_abbr": ABBR[a]})
    return out


_SHORT = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}


def _team_name(token: str) -> str | None:
    """'Los Angeles Rams' or 'LAR' (the candidate rows use abbreviations) -> the full team name."""
    if token in ABBR:
        return token
    code = _SHORT.get(token.upper(), token.upper())
    return next((n for n, a in ABBR.items() if a == code), None)


def merge_games(*lists: list[dict]) -> list[dict]:
    """First list wins when the same two teams appear twice."""
    out, seen = [], set()
    for lst in lists:
        for g in lst:
            k = frozenset((g["home"], g["away"]))
            if k not in seen:
                seen.add(k)
                out.append(g)
    return out


def _stat_of(market: str | None) -> str | None:
    m = re.sub(r"[^a-z]+", "_", str(market or "").lower()).strip("_")      # "Passing TDs" and "player_pass_tds" are the same market
    for key, stat in MARKET_KEYS:
        if key in m:
            return stat
    return None


def _own_spread_line(c: dict) -> float | None:
    """The spread this pick carries, read from the sign in its own label ('Colts +9.5'). Candidate files written before 2026-12-26 put the AWAY
    side's number in `line` for both sides, so the label is the one source that is right in old and new files; `line` is the fallback."""
    m = re.search(r"([+-]\d+(?:\.\d+)?)\s*$", str(c.get("pick") or ""))
    if m:
        return float(m.group(1))
    try:
        return None if c.get("line") is None else float(c["line"])
    except (TypeError, ValueError):
        return None


def _before_kickoff(commence: str | None) -> bool:
    from datetime import datetime, timezone

    try:
        d = datetime.fromisoformat(str(commence).replace("Z", "+00:00"))
    except ValueError:
        return False
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)) > datetime.now(timezone.utc)


def offers_for(game: dict, candidates: list[dict]) -> list[dict]:
    """Candidate rows for this game (matched by team names in the matchup), merged to one offer per leg with a price per book."""
    nicks = (game["home"].split()[-1].lower(), game["away"].split()[-1].lower())
    merged: dict[tuple, dict] = {}
    for c in candidates or []:
        mu = str(c.get("matchup") or "").lower()
        same_event = bool(c.get("event_id")) and c.get("event_id") == game.get("event_id")
        if not (same_event or all(n in mu for n in nicks)):
            continue
        mk = str(c.get("market") or "").lower()
        side = str(c.get("side") or "").lower()
        if c.get("player") and _stat_of(mk) and side in ("over", "under"):
            pl = T.form()["players"].get(T.nk(c["player"]))
            if not pl:
                continue
            key = ("player", T.nk(c["player"]), _stat_of(mk), side, c.get("line"))
            o = merged.setdefault(key, {"kind": "player", "player": pl["name"], "team": pl["team"], "pos": pl["pos"], "stat": _stat_of(mk), "side": side, "line": c.get("line"),
                                        "p_market": c.get("p_market"), "prices": {}})
        elif "total" in mk and side in ("over", "under") and not c.get("player"):
            key = ("total", side, c.get("line"))
            o = merged.setdefault(key, {"kind": "total", "side": side, "line": c.get("line"), "p_market": c.get("p_market"), "prices": {}})
        elif "spread" in mk and not c.get("player") and side in ("home", "away") and _own_spread_line(c) is not None:
            own = _own_spread_line(c)
            key = ("spread", side, own)
            o = merged.setdefault(key, {"kind": "spread", "side": side, "line": own, "p_market": c.get("p_market"), "prices": {}})
        elif mk in ("h2h", "moneyline") and not c.get("player"):
            team = game["home_abbr"] if side == "home" else game["away_abbr"] if side == "away" else None
            if not team:
                continue
            key = ("side", team)
            o = merged.setdefault(key, {"kind": "side", "side": "win", "team": team, "line": None, "p_market": c.get("p_market"), "prices": {}})
        elif "anytime" in mk and c.get("player") and side == "yes":
            pl = T.form()["players"].get(T.nk(c["player"]))
            if not pl:
                continue
            key = ("td", T.nk(c["player"]))
            o = merged.setdefault(key, {"kind": "td", "player": pl["name"], "team": pl["team"], "pos": pl["pos"], "stat": "td", "side": "yes", "line": None, "p_market": None, "prices": {}})
        else:
            continue
        o["books"] = max(int(o.get("books") or 0), int(c.get("books") or 0))      # how many books quote this line: the game's MAIN line has the most
        q = c.get("dk_fanatics")
        if isinstance(q, dict) and q.get("price") is not None:
            if q.get("source") == "saved pull" and not _before_kickoff(c.get("commence_time")):
                continue      # a saved pregame price is never shown once the game has started
            o["prices"][q.get("book")] = q["price"]
            if q.get("captured_at"):
                o.setdefault("asof", {})[q.get("book")] = q["captured_at"]
        # BOTH books' own price at this line (candidate field `book_quotes`, 2026-12-30): `dk_fanatics` holds only the better of the two.
        bq = c.get("book_quotes")
        if isinstance(bq, dict):
            for bk in ("fanatics", "draftkings"):
                v = bq.get(bk)
                if isinstance(v, dict) and v.get("price") is not None and o["prices"].get(bk) is None:
                    o["prices"][bk] = v["price"]
                    if v.get("age_seconds") is not None:
                        o.setdefault("age", {})[bk] = v["age_seconds"]
            fo = bq.get("fanatics_other_line")
            if isinstance(fo, dict) and fo.get("price") is not None:
                o["fanatics_other_line"] = {"line": fo.get("line"), "price": fo["price"]}
    return list(merged.values())


def story_for(game: dict, offers: list[dict]) -> dict:
    tot = [o for o in offers if o["kind"] == "total" and o.get("line")]
    # the candidate rows carry no segment, so a half or quarter line looks like a game line: a full NFL game total is 30 or more,
    # and the main line is the one nearest an even chance (the alternates sit far from it)
    full = [o for o in tot if o["line"] >= 30 and o.get("p_market") is not None]
    total = min(full, key=lambda o: abs(o["p_market"] - 0.5))["line"] if full else None
    sp = [o for o in offers if o["kind"] == "spread" and o["side"] == "home" and o.get("line") is not None and o.get("p_market") is not None]
    spread = min(sp, key=lambda o: abs(o["p_market"] - 0.5))["line"] if sp else None      # home line: negative = home favoured
    return {"spread": spread, "total": total, "game_total": total, "notes": []}
