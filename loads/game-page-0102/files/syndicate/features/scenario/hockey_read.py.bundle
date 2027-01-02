"""OUR READ for a live NHL game on Ask: what the game itself shows so far (goals, shots, power plays, pace). Display only, web-safe (no file, no network).

No past-game table has been checked for hockey yet, so there is NO chance here and no call: the books' view sits in its own panel. Every number is the game's own or a
plain sum of them, and the lines say so."""
from __future__ import annotations

from syndicate.features.scenario import hockey_ot as OT


def lines(g: dict, elapsed_min: float | None, left_min: float | None, mid: float | None, plen_min: float = 20.0, periods: int = 3) -> list[str]:
    home, away = str(g.get("home") or "Home"), str(g.get("away") or "Away")
    h, a = int(g.get("home_pts") or 0), int(g.get("away_pts") or 0)
    goals = h + a
    p = int(g.get("period") or 1)
    out: list[str] = []
    if p > periods:
        out.append(f"{away} {a}, {home} {h}: the game is in overtime, so the regulation pace read does not apply.")
    elif elapsed_min is None or elapsed_min < 5:
        out.append(f"{away} {a}, {home} {h}: {goals} goal{'s' if goals != 1 else ''} so far, too early for a pace read (under 5 minutes played).")
    else:
        pace = goals / elapsed_min * 60.0
        out.append(f"{away} {a}, {home} {h}: {goals} goal{'s' if goals != 1 else ''} in {elapsed_min:.0f} minutes, a pace of {pace:.1f} goals per 60 minutes if it held (a straight-line sum of this game, not a forecast).")
        if mid is not None and left_min and left_min > 0:
            ot = OT.extra_goals(h - a, left_min)
            if ot is not None:
                # Books settle with overtime and the shootout (a shootout winner is credited one goal), so their number includes a share of that one extra goal.
                x = ot["extra"]
                out.append(f"The books' total includes overtime and the shootout (a shootout winner is credited one goal). In {ot['games']} past games, about {x * 100:.0f}% were tied in a spot like this one, so the books' number includes about {x:.2f} for overtime.")
                need = mid - x - goals
                if need <= 0:
                    out.append(f"The books' middle ({mid:g}) less that overtime share ({x:.2f}) is already reached on goals.")
                else:
                    out.append(f"On that same basis (the middle less {x:.2f} for overtime = {mid - x:.2f}) the game needs about {need:.1f} more goal{'s' if need != 1 else ''} in the {left_min:.0f} minutes of regulation left: {need / left_min * 60.0:.1f} per 60 minutes, against {pace:.1f} so far.")
            else:
                need = mid - goals
                if need <= 0:
                    out.append(f"The books' middle total ({mid:g}) is already reached on goals.")
                else:
                    out.append(f"To reach the books' middle ({mid:g}) the game needs {need:g} more goal{'s' if need != 1 else ''} in the {left_min:.0f} minutes left: {need / left_min * 60.0:.1f} per 60 minutes, against {pace:.1f} so far.")
    hs, as_ = g.get("home_shots"), g.get("away_shots")
    if hs is not None and as_ is not None and (hs or as_):
        out.append(f"Shots on goal: {away} {as_}, {home} {hs}.")
    hp, ap = g.get("home_pp_opps"), g.get("away_pp_opps")
    if hp is not None and ap is not None:
        out.append(f"Power plays so far: {away} {ap}, {home} {hp}; penalty minutes {away} {int(g.get('away_pim') or 0)}, {home} {int(g.get('home_pim') or 0)}.")
    out.append("No past-game table has been checked for hockey yet, so no chance is shown here. Empty-net goals late in a one-goal game and power plays move totals fast. This is a read of the game so far, not a bet call.")
    return out
