"""The men's blowout-under flag on Ask's live college list and card. DISPLAY ONLY: it never places or sizes a bet and says so.

The rule (passed its registered test on 2025-26, see .syndicate/data_2026-12-29_w6_scaled_grade_2025-26.txt): men's game, second half, lead 20+, 3:00 to 6:00 left,
the FANATICS full-game total at least 4.2 points a minute above the score (line minus points so far, over the minutes left), that line under 60 seconds old, and the
Fanatics under at -125 or better. A game that is in the spot but fails only on Fanatics' line or price says which. A quieter 'getting close' flag shows at lead 18+
with under 9:00 left. Pure: given the box game, the Fanatics row and the time, no model, no network."""
from __future__ import annotations

LEAD_MIN = 20
CLOSE_LEAD = 18
LEFT_MIN_S, LEFT_MAX_S = 180.0, 360.0
CLOSE_LEFT_S = 540.0
RATE_MIN = 4.2
LINE_MAX_AGE_S = 60.0       # the book's last change must be within this of OUR check (how the rule was graded: age at the snapshot)
CHECK_MAX_AGE_S = 70.0      # and our check itself must be this recent
STRONG_LEAD = 30
PRICE_MIN = -125           # American price needed on the Fanatics under: -125 or better
# Records from .syndicate/data_2026-12-29_w6_lead_split.txt: Fanatics, last season, rule as coded (lines under 60 s old).
# The lead split was found after the fact, so the 30+ sample is small; 20 to 29 is not proven at Fanatics.
RECORD_STRONG = "At Fanatics last season, with a lead of 30+ and this rule, the under won 76% of 59 games, +45% return at the prices then (range +22% to +64%). That sample is small and the lead split was found after the fact. Past results, not a promise."
RECORD_WEAK = "At Fanatics last season, with a lead of 20 to 29 and this rule, the under won 53% of 97 games, about break-even (-1%, range -19% to +17%): not proven at Fanatics. Past results, not a promise."
CHECK = "Check that your Fanatics screen shows the same line and price before you act."


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def flag(g: dict, fan: dict | None, now: float | None = None) -> dict | None:
    """None when the game is not near the spot. Else {"state": "qualifies"|"fails_fanatics"|"close", "title", "lines": [...]}.
    `fan` is Fanatics' live full-game row {line, over, under, age_s} or None when Fanatics has no live total."""
    if int(g.get("period") or 1) != 2 or g.get("state") not in (None, "in") or g.get("final"):
        return None
    home, away = _int(g.get("home_pts")), _int(g.get("away_pts"))
    lead = abs(home - away)
    left = float(g.get("clock_seconds") or 0)
    pts = home + away
    leader = g.get("home") if home > away else g.get("away")
    if lead < CLOSE_LEAD or left > CLOSE_LEFT_S or left <= 0:
        return None
    mins = left / 60.0
    in_spot = lead >= LEAD_MIN and LEFT_MIN_S <= left <= LEFT_MAX_S
    if not in_spot:
        if lead >= CLOSE_LEAD and left < CLOSE_LEFT_S:
            need = "a 20-point lead" if lead < LEAD_MIN else "3:00 to 6:00 left"
            return {"state": "close", "title": "Getting close to the blowout-under spot",
                    "lines": [f"{leader} lead by {lead} with {int(left // 60)}:{int(left % 60):02d} left. The spot needs {need} (and then a Fanatics total well above the pace). Not a bet call."]}
        return None
    fails = []
    line = fan.get("line") if fan else None
    under = fan.get("under") if fan else None
    age = fan.get("age_s") if fan else None
    seen = fan.get("seen_age_s") if fan else None
    gap = None
    if fan is None or line is None:
        fails.append("Fanatics has no live total for this game in our quotes right now.")
    else:
        gap = (float(line) - pts) / mins
        if fan.get("gone"):
            fails.append("Fanatics is not offering this total in our latest check, so the number we hold is not live.")
        elif seen is not None:           # apples to apples with the grade: last change within 60 s of our check, and our check recent
            moved = (age - seen) if age is not None else None
            if seen >= CHECK_MAX_AGE_S:
                fails.append(f"Our last check of Fanatics' total is {int(seen)} s old; the rule needs under {int(CHECK_MAX_AGE_S)} s.")
            elif moved is None or moved >= LINE_MAX_AGE_S:
                fails.append(f"Fanatics' total last moved {'at an unknown time' if moved is None else f'{int(moved)} s before our check'}; the rule needs it moved within {int(LINE_MAX_AGE_S)} s of our check.")
        elif age is None or age >= LINE_MAX_AGE_S:
            fails.append(f"Fanatics' total is too old to use ({'age unknown' if age is None else f'{int(age)} s'}; the rule needs under {int(LINE_MAX_AGE_S)} s).")
        if gap < RATE_MIN:
            fails.append(f"Fanatics' total {float(line):g} is only {gap:.1f} points a minute above the score; the rule needs {RATE_MIN:g}.")
        if under is None:
            fails.append("Fanatics' under price is missing.")
        elif _int(under) < PRICE_MIN:
            fails.append(f"Fanatics' under is {_int(under):+d}; the rule needs {PRICE_MIN} or better.")
    head = f"{leader} lead by {lead} with {int(left // 60)}:{int(left % 60):02d} left."
    if fails:
        return {"state": "fails_fanatics", "title": "In the blowout-under spot, but not on Fanatics' line or price",
                "lines": [head + " The game is in the spot, but:"] + fails + ["Not a bet call."]}
    strong = lead >= STRONG_LEAD
    return {"state": "qualifies" if strong else "weaker",
            "title": "Blowout-under spot: qualifies at Fanatics" if strong else "Blowout-under spot, weaker (lead 20 to 29): not proven",
            "lines": [head, f"Fanatics total {float(line):g}, under {_int(under):+d} (last moved {int(age)} s ago" + (f", checked {int(seen)} s ago" if seen is not None else "") + f"): {gap:.1f} points a minute above the score (the rule needs {RATE_MIN:g}).",
                      RECORD_STRONG if strong else RECORD_WEAK, CHECK, "Display only: this never places a bet."]}
