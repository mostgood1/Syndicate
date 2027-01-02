"""OUR READ for a live college football game on Ask: what the game itself shows so far (points, drives, yards, turnovers, possession). Display only, web-safe.

No football past-game table has been checked on games it was not built from, so there is NO chance and no call here: the books' view sits in its own panel. Every number is
the game's own or a plain sum of them, and the lines say so."""
from __future__ import annotations


def _ordinal(n) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}.get(int(n or 0), "")


def lines(g: dict, seg: str, elapsed_min: float | None, left_min: float | None, mid: float | None) -> list[str]:
    home, away = str(g.get("home") or "Home"), str(g.get("away") or "Away")
    h, a = int(g.get("home_pts") or 0), int(g.get("away_pts") or 0)
    pts = h + a
    p = int(g.get("period") or 1)
    what = "first half" if seg == "h1" else "game"
    out: list[str] = []
    if p > 4:
        out.append(f"{away} {a}, {home} {h}: the game is in overtime, so the regulation pace read does not apply.")
    elif elapsed_min is None or elapsed_min < 8:
        out.append(f"{away} {a}, {home} {h}: {pts} point{'s' if pts != 1 else ''} so far, too early for a pace read (under 8 minutes played).")
    else:
        rate = pts / elapsed_min
        out.append(f"{away} {a}, {home} {h}: {pts} points in {elapsed_min:.0f} minutes of the {what}, {rate * 15:.1f} a quarter if it held (a straight-line sum of this game, not a forecast; scoring comes in drives, so one drive changes it).")
        if mid is not None and left_min and left_min > 0:
            need = mid - pts
            if need <= 0:
                out.append(f"The books' middle {what} total ({mid:g}) is already reached on points.")
            else:
                out.append(f"To reach the books' middle ({mid:g}) the {what} needs {need:g} more points in the {left_min:.0f} minutes left: {need / left_min * 15:.1f} a quarter, against {rate * 15:.1f} so far.")
    sit = g.get("situation")
    if sit and sit.get("poss"):
        team = home if sit["poss"] == "home" else away
        dn = f"{_ordinal(sit.get('down'))} and {sit.get('distance')}, " if sit.get("down") else ""
        where = f"{sit['text']}" if sit.get("text") else f"{sit.get('yards_to_goal')} yards from the goal line"
        out.append(f"{team} have the ball: {dn}{where}.")
    hy, ay = g.get("home_yards"), g.get("away_yards")
    if hy is not None and ay is not None and (hy or ay):
        out.append(f"Total yards: {away} {ay}, {home} {hy}. Turnovers: {away} {int(g.get('away_turnovers') or 0)}, {home} {int(g.get('home_turnovers') or 0)}."
                   + (f" Time of possession: {away} {g.get('away_top')}, {home} {g.get('home_top')}." if g.get("home_top") and g.get("away_top") else ""))
    out.append("No football past-game table has been checked yet, so no chance is shown here. Turnovers and drives that end in field goals move totals; the clock stops and starts, so minutes are rough. This is a read of the game so far, not a bet call.")
    return out
