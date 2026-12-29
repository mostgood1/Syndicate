"""Ask's read of the Kalshi-first live feed file (`<data root>/live/feed_<sport>.json`, written by the live feed writer).

OFF BY DEFAULT: switch file `<data root>/scenario/ask_live_feed.json {"on": true}` or env SYNDICATE_ASK_LIVE_FEED=1.
Off, `overlay` returns the game it was given, unchanged.

On, a game from the ESPN box file takes its score, period, clock and situation from the feed when the feed is fresh for that game
(file `updated_at` <= 15 s old, the game's `read_at` <= 20 s old) and never behind the box. Player counts stay ESPN's, so when the
feed score is ahead of the box the game carries `feed_note`, which every answer ends with. Anything missing in the feed is null and
the box's own value is kept; a drive is never priced from a mix of the two sources. Display only: nothing here places or sizes a bet.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

ENV = "SYNDICATE_ASK_LIVE_FEED"
ENV_COLLEGE = "SYNDICATE_ASK_LIVE_FEED_COLLEGE"    # men's college has its OWN switch (scenario/ask_live_feed_college.json): off even when the NFL/NBA read is on
FILE_MAX_AGE = 15.0
GAME_MAX_AGE = 20.0
MEMORY_S = 180.0
SAME = {"JAC": "JAX", "WAS": "WSH", "LA": "LAR"}
LIVE = {"inprogress", "halftime"}
_last: dict[str, dict] = {}        # event id -> what the feed last showed (score, period, clock, when): so a fall back to ESPN can say it is behind


def enabled(root: Path | str | None = None, sport: str | None = None) -> bool:
    env, name = (ENV_COLLEGE, "ask_live_feed_college.json") if sport == "ncaamb" else (ENV, "ask_live_feed.json")
    if str(os.environ.get(env) or "").strip().lower() in {"1", "on", "true", "yes"}:
        return True
    if root is None:
        return False
    try:
        return bool(json.loads((Path(root) / "scenario" / name).read_text(encoding="utf-8")).get("on"))
    except Exception:  # noqa: BLE001
        return False


# ESPN-style abbreviation -> (full name, other spellings seen in feeds and odds files)
NBA_TEAMS = {
    "ATL": ("Atlanta Hawks", ()), "BOS": ("Boston Celtics", ()), "BKN": ("Brooklyn Nets", ("BRK", "NJN")), "CHA": ("Charlotte Hornets", ("CHO",)),
    "CHI": ("Chicago Bulls", ()), "CLE": ("Cleveland Cavaliers", ()), "DAL": ("Dallas Mavericks", ()), "DEN": ("Denver Nuggets", ()),
    "DET": ("Detroit Pistons", ()), "GS": ("Golden State Warriors", ("GSW",)), "HOU": ("Houston Rockets", ()), "IND": ("Indiana Pacers", ()),
    "LAC": ("LA Clippers", ("Los Angeles Clippers",)), "LAL": ("Los Angeles Lakers", ("LA Lakers",)), "MEM": ("Memphis Grizzlies", ()),
    "MIA": ("Miami Heat", ()), "MIL": ("Milwaukee Bucks", ()), "MIN": ("Minnesota Timberwolves", ()), "NO": ("New Orleans Pelicans", ("NOP", "NOH")),
    "NY": ("New York Knicks", ("NYK",)), "OKC": ("Oklahoma City Thunder", ()), "ORL": ("Orlando Magic", ()), "PHI": ("Philadelphia 76ers", ()),
    "PHX": ("Phoenix Suns", ("PHO",)), "POR": ("Portland Trail Blazers", ()), "SAC": ("Sacramento Kings", ()), "SA": ("San Antonio Spurs", ("SAS",)),
    "TOR": ("Toronto Raptors", ()), "UTAH": ("Utah Jazz", ("UTA",)), "WSH": ("Washington Wizards", ("WAS",)),
}


def _nba_key(x) -> str:
    import re
    return re.sub(r"[^a-z0-9]", "", str(x or "").lower())


_NBA_LOOKUP: dict[str, str] = {}
for _a, (_n, _alts) in NBA_TEAMS.items():
    for _v in (_a, _n, _n.split()[-1] if _a not in ("POR",) else "Trail Blazers", *_alts):
        _NBA_LOOKUP[_nba_key(_v)] = _a
_NBA_LOOKUP[_nba_key("Trail Blazers")] = "POR"
_NBA_LOOKUP[_nba_key("76ers")] = "PHI"


def nba_abbr(x) -> str | None:
    """The feed's abbreviation for a team given as a name, a nickname or any common abbreviation; None when it matches no team."""
    return _NBA_LOOKUP.get(_nba_key(x))


def _abbr(x, sport: str = "nfl") -> str:
    if sport == "nba":
        return nba_abbr(x) or "?" + _nba_key(x)
    try:
        from syndicate.features.football.features.team_identity import canonical_team_abbr
        a = canonical_team_abbr(x)
    except Exception:  # noqa: BLE001
        a = str(x or "").upper()
    return SAME.get(a, a)


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def read(sport: str, root: Path | str, now: float) -> dict | None:
    try:
        doc = json.loads((Path(root) / "live" / f"feed_{sport}.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    ua = _num(doc.get("updated_at"))
    if ua is None or now - ua > FILE_MAX_AGE or ua - now > 60 or not isinstance(doc.get("games"), dict):
        return None
    return doc


def _match(doc: dict, game: dict, now: float, sport: str = "nfl") -> dict | None:
    if sport == "ncaamb":                                                         # college games are matched on the ESPN id the feed writer already carries, never on names
        eid = str(game.get("event_id") or "")
        for g in doc["games"].values():
            if isinstance(g, dict) and eid and str(g.get("espn_id") or "") == eid:
                ra = _num(g.get("read_at"))
                return g if ra is not None and now - ra <= GAME_MAX_AGE else None
        return None
    a, h = _abbr(game.get("away"), sport), _abbr(game.get("home"), sport)
    for g in doc["games"].values():
        if isinstance(g, dict) and _abbr(g.get("away"), sport) == a and _abbr(g.get("home"), sport) == h:
            ra = _num(g.get("read_at"))
            if ra is None or now - ra > GAME_MAX_AGE:
                return None
            return g
    return None


def _total(p, q) -> int | None:
    return None if p is None or q is None else int(p) + int(q)


def _situation(game: dict, g: dict, same_score: bool) -> dict | None:
    """From the feed only if it gives the team with the ball and yards to the goal; else the box's own only when it cannot be a different play; else none."""
    side = None
    pt = g.get("poss_team")
    if pt:
        side = "home" if _abbr(pt) == _abbr(game.get("home")) else "away" if _abbr(pt) == _abbr(game.get("away")) else None
    y2g, down, dist = _num(g.get("yards_to_goal")), _num(g.get("down")), _num(g.get("distance"))
    if side and y2g is not None:
        txt = (f"{int(down)}{'st' if int(down) == 1 else 'nd' if int(down) == 2 else 'rd' if int(down) == 3 else 'th'} and {int(dist) if dist is not None else '?'}" if down else "")
        return {"poss": side, "yards_to_goal": int(y2g), "text": txt}
    box = game.get("situation")
    if box and same_score and (side is None or box.get("poss") == side) and not (pt and side is None):
        return box
    return None


def overlay(game: dict, sport: str, root: Path | str | None, now: float | None = None) -> dict:
    """The box game, or a copy of it with the fresh feed's score/period/clock/situation, plus `feed_note` when it matters."""
    now = time.time() if now is None else now
    if root is None or not enabled(root, sport) or game.get("final"):
        return game
    eid = str(game.get("event_id") or f"{game.get('away')}@{game.get('home')}")
    doc = read(sport, root, now)
    g = _match(doc, game, now, sport) if doc else None
    box_tot = _total(game.get("home_pts"), game.get("away_pts"))
    prev = _last.get(eid)
    if g is None or str(g.get("status") or "") not in LIVE:
        return _fallback(game, prev, box_tot, now)
    hp, ap, per, clk = g.get("home_pts"), g.get("away_pts"), g.get("period"), _num(g.get("clock_s"))
    f_tot = _total(hp, ap)
    bp, bc = game.get("period"), _num(game.get("clock_seconds"))
    if f_tot is None or per is None or clk is None:
        return _fallback(game, prev, box_tot, now)
    behind = (box_tot is not None and f_tot < box_tot) or (bp is not None and int(per) < int(bp)) or (bp is not None and int(per) == int(bp) and bc is not None and clk > bc + 1)
    if prev and now - prev["at"] <= MEMORY_S and (f_tot < prev["home_pts"] + prev["away_pts"] or int(per) < prev["period"]):
        behind = True                                                            # the feed itself stepped back (it fell to its ESPN source): same as behind the box
    if behind:                                                                   # the feed is never allowed to take the game backwards; the box is newer here (ESPN was first)
        return _fallback(game, prev, box_tot, now)
    out = dict(game)
    out.update(home_pts=int(hp), away_pts=int(ap), period=int(per), clock_seconds=clk, score_source="feed", score_updated=now)
    if sport == "nfl":
        out["situation"] = _situation(game, g, same_score=(f_tot == box_tot))
    _last[eid] = {"home_pts": int(hp), "away_pts": int(ap), "period": int(per), "clock_seconds": clk, "at": now}
    if box_tot is not None and f_tot != box_tot:
        out["feed_note"] = "The score is ahead of the player box (the box comes from ESPN, a play or two later), so player counts may be one play behind."
    return out


def _fallback(game: dict, prev: dict | None, box_tot: int | None, now: float) -> dict:
    """Back to the ESPN box. If the feed showed more a moment ago, say the score is a play or two behind rather than let it jump back."""
    if prev and now - prev["at"] <= MEMORY_S:
        if box_tot is not None and box_tot < prev["home_pts"] + prev["away_pts"]:
            out = dict(game)
            out["feed_note"] = (f"The fast score feed dropped out, so this is the slower ESPN score, which is behind what I showed a moment ago "
                                f"(it was {prev['away_pts']} to {prev['home_pts']}, away to home). It will catch up.")
            return out
    return game
