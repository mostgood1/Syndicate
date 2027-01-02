"""The men's blowout-under flag on Ask's live college list and card. DISPLAY ONLY: it never places or sizes a bet and says so.

The rule (passed its registered test on 2025-26, see .syndicate/data_2026-12-29_w6_scaled_grade_2025-26.txt): men's game, second half, lead 20+, 3:00 to 6:00 left,
the FANATICS full-game total at least 4.2 points a minute above the score (line minus points so far, over the minutes left), that line under 60 seconds old, and the
Fanatics under at -125 or better. A game that is in the spot but fails only on Fanatics' line or price says which. A quieter 'getting close' flag shows at lead 18+
with under 9:00 left. Pure: given the box game, the Fanatics row and the time, no model, no network."""
from __future__ import annotations

import time
from datetime import datetime

from syndicate.features.scenario import blowout_records as BR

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
STAKE_STRONG = "Plan size for a lead of 30+: $50."
STAKE_WEAK = "Plan size for a lead of 20 to 29: $25, and it is not proven (see the record above)."
CHECK = "Check that your Fanatics screen shows the same line and price before you act."
# Second line when Fanatics fails and another SPORTSBOOK fits the same rule (never Kalshi or Polymarket). The record is the pooled non-Fanatics group from
# .syndicate/data_2026-12-29_w6_lead_split.txt section C (rule as shown, lines under 60 s old, any price, last season), not that one book's own record.
ALT_BOOKS = ("betmgm", "betrivers", "bovada", "draftkings", "fanduel", "williamhill_us", "caesars")   # the books in that record (Caesars = williamhill_us)
ALT_NAMES = {"betmgm": "BetMGM", "betrivers": "BetRivers", "bovada": "Bovada", "draftkings": "DraftKings", "fanduel": "FanDuel", "williamhill_us": "Caesars", "caesars": "Caesars"}
ALT_RECORD_STRONG = "At the other sportsbooks pooled (not Fanatics) last season, with a lead of 30+ and this rule, the under won 73% of 190 games, +34% return at the prices then (range +21% to +46%)."
ALT_RECORD_WEAK = "At the other sportsbooks pooled (not Fanatics) last season, with a lead of 20 to 29 and this rule, the under won 66% of 333 games, +22% return at the prices then (range +12% to +32%)."
ALT_RECORD_NOTE = "That record is the whole group of books, at any price (about -111 on average), not this one book's own; the lead split was found after the fact. Past results, not a promise."
ALT_OUTLIER_PTS = 3.0       # a book this far above every other book's total may be about to move
# Stoppages (measured on 52,537 play-to-play gaps in the 3:00-7:00 window of last season's 20+ point second halves, .syndicate/data_2026-12-30_clock_stoppages.txt): the clock sits still more than
# 20 s in 12% of gaps, 60 s in 4%, 180 s in 0.7%, 300 s in 0.2%; media timeouts run to about 4 minutes. So a still clock is a WARNING from 20 s and hides the flag only at 5 minutes.
CLOCK_WARN_S = 20.0         # the clock has been still this long between our reads: keep the flag, say so, and ask for a look at the screen
CLOCK_HIDE_S = 300.0        # still this long: not a normal stoppage (media timeouts end by about 4 minutes), most likely a stalled feed: no flag
CLOCK_SCORE_HIDE_S = 120.0  # still this long AND the score changed this long after the clock froze (free throws come in the first seconds): the feed is moving but its clock is not
SCORE_AFTER_S = 60.0
BOX_STALE_S = 90.0          # no record of when the clock last moved (older box writer): a game record not refreshed for this long is hidden


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _t(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def clock_still(g: dict, now: float) -> tuple[bool, float | None]:
    """(hide, still_s): how long the game clock has sat unchanged between our box writer's reads (`clock_moved_at`) and whether that hides the flag. Without that record
    (older box writer), only a game record not refreshed for BOX_STALE_S hides it and still_s is None."""
    moved = _t(g.get("clock_moved_at"))
    if moved is None:
        upd = _t(g.get("updated"))
        return (upd is not None and now - upd >= BOX_STALE_S), None
    still = max(0.0, now - moved)
    scored = _t(g.get("score_moved_at"))
    late_score = scored is not None and scored - moved >= SCORE_AFTER_S
    return (still >= CLOCK_HIDE_S or (still >= CLOCK_SCORE_HIDE_S and late_score)), still


STOPPED_FEED_DEAD_S = 180.0  # a clock that stopped is sent (marked); a whole game record this old means the feed itself is down: still hidden


def clock_gate(g: dict, now: float) -> tuple[bool, float | None, bool]:
    """(hide, still_s, stopped). A stopped clock no longer swallows a qualifying spot [2026-12-31, Northeastern at Charleston]: it is sent at once with stopped=True ("clock stopped, check the
    score"; a stoppage is when you can place the bet). Hidden only when there is no clock record to measure (game record 90 s old) or the whole game record is 180 s old (feed down)."""
    hide, still = clock_still(g, now)
    if not hide or still is None:
        return hide, still, False
    upd = _t(g.get("updated"))
    return (upd is not None and now - upd >= STOPPED_FEED_DEAD_S), still, True


def _still_line(still: float | None, stopped: bool = False) -> str | None:
    if stopped and still is not None:
        t = f"{int(still)} seconds" if still < 90 else f"{int(still // 60)} min {int(still % 60)} s"
        return f"Clock stopped for {t}, check the score on your screen before you act: the feed may be behind."
    if still is None or still < CLOCK_WARN_S:
        return None
    t = f"{int(still)} seconds" if still < 90 else f"{int(still // 60)} min {int(still % 60)} s"
    return f"The game clock has not moved for {t} (a stoppage or a slow feed): check your screen before you act."


def _fresh(row: dict) -> str | None:
    """None when the row's age passes the rule, else the reason (same test the Fanatics line gets)."""
    age, seen = row.get("age_s"), row.get("seen_age_s")
    if row.get("gone"):
        return "not offering this total in our latest check"
    if seen is not None:
        moved = (age - seen) if age is not None else None
        if seen >= CHECK_MAX_AGE_S or moved is None or moved >= LINE_MAX_AGE_S:
            return "line too old"
    elif age is None or age >= LINE_MAX_AGE_S:
        return "line too old"
    return None


def alt_fit(g: dict, rows: list[dict] | None, fan: dict | None) -> dict | None:
    """When Fanatics fails, the best OTHER sportsbook (from `rows`: {book, line, over, under, age_s, seen_age_s, gone}) that passes the same rule, or None.
    Best = the highest total (the most room for the under), then the better under price. Only the books in the record are used."""
    if not rows:
        return None
    pts = _int(g.get("home_pts")) + _int(g.get("away_pts"))
    mins = float(g.get("clock_seconds") or 0) / 60.0
    lead = abs(_int(g.get("home_pts")) - _int(g.get("away_pts")))
    if mins <= 0:
        return None
    fits = []
    for r in rows:
        key = str(r.get("book") or "").lower().replace(" ", "_")
        if key not in ALT_BOOKS or r.get("line") is None or r.get("under") is None:
            continue
        if _fresh(r) or (float(r["line"]) - pts) / mins < RATE_MIN or _int(r["under"]) < PRICE_MIN:
            continue
        fits.append((float(r["line"]), _int(r["under"]), key, r))
    if not fits:
        return None
    line, under, key, r = max(fits, key=lambda x: (x[0], x[1]))
    others = [float(x["line"]) for x in rows if x is not r and x.get("line") is not None and not _fresh(x)]
    if fan and fan.get("line") is not None and not _fresh(fan):
        others.append(float(fan["line"]))
    name = ALT_NAMES.get(key, key.title())
    gap = (line - pts) / mins
    lines = [f"Fits at {name}: under {line:g} at {under:+d} ({gap:.1f} points a minute above the score; the rule needs {RATE_MIN:g}; last moved {int(r['age_s'])} s ago"
             + (f", checked {int(r['seen_age_s'])} s ago" if r.get("seen_age_s") is not None else "") + ").",
             *_vs_fanatics(name, line, fan, r.get("age_s")),
             *BR.lines("men", "other", "30+" if lead >= STRONG_LEAD else "20-29", "At the highest other sportsbook line (not Fanatics)", "30+" if lead >= STRONG_LEAD else "20 to 29",
                       [ALT_RECORD_STRONG if lead >= STRONG_LEAD else ALT_RECORD_WEAK, ALT_RECORD_NOTE, STAKE_STRONG if lead >= STRONG_LEAD else STAKE_WEAK])]
    if key == "betmgm":      # a single-book lead the evaluation owner tracks on paper: said as a lead, never as a proven rule
        lines.extend(BR.lead_lines("men", "BetMGM"))
    outlier = bool(others) and line - max(others) >= ALT_OUTLIER_PTS
    if outlier:
        lines.append(f"{name}'s total is {line - max(others):g} points above every other book's right now, so it may move soon. Check it before you act.")
    lines.append(f"Check that your {name} screen shows the same line and price. Fanatics comes first for you; this is the second line. Display only: this never places a bet.")
    return {"book": name, "line": line, "under": under, "age_s": r.get("age_s"), "seen_age_s": r.get("seen_age_s"), "outlier": outlier, "title": f"Fits at {name}: under {line:g} at {under:+d}", "lines": lines}


FAR_APART_PTS = 5.0      # the usual gap between Fanatics and the best other book is about 1.5 points; more than this is most likely an old line or a different one


def _age_words(age) -> str:
    try:
        a = int(float(age))
    except (TypeError, ValueError):
        return "age unknown"
    return f"{a} s old" if a < 120 else f"{a // 60} min old"


def _vs_fanatics(name: str, line: float, fan: dict | None, alt_age=None) -> list[str]:
    """One line that puts the other book's line beside Fanatics' so the higher one is easy to see: 'BetMGM under 152.5, Fanatics 151: BetMGM's line is 1.5 points higher.'
    More than FAR_APART_PTS apart is NOT sold as a better line: it says the lines are far apart, to check both on the screen, and how old each one is."""
    try:
        fl = None if not fan or fan.get("line") is None else float(fan["line"])
    except (TypeError, ValueError):
        fl = None
    if fl is None:
        return [f"{name} under {line:g}. Fanatics has no live total for this game right now."]
    d = line - fl
    if abs(d) > FAR_APART_PTS:
        return [f"{name} under {line:g}, Fanatics {fl:g}: these lines are far apart ({abs(d):g} points; the usual gap is about 1.5). Check both on your screen. "
                f"{name}'s line is {_age_words(alt_age)}; Fanatics' is {_age_words((fan or {}).get('age_s'))}."]
    tail = f"{name}'s line is {d:g} points higher." if d > 0.04 else ("the same line." if abs(d) <= 0.04 else f"Fanatics' line is {-d:g} points higher.")
    return [f"{name} under {line:g}, Fanatics {fl:g}: {tail}"]


def flag(g: dict, fan: dict | None, now: float | None = None, others: list[dict] | None = None) -> dict | None:
    """None when the game is not near the spot. Else {"state": "qualifies"|"fails_fanatics"|"close", "title", "lines": [...]} (a fails_fanatics flag may carry "alt": the
    second line for another sportsbook that fits). `fan` is Fanatics' live full-game row {line, over, under, age_s} or None when Fanatics has no live total;
    `others` is the other sportsbooks' live full-game rows. A game clock that has sat still gets a warning line; the flag hides only for a long stall."""
    now = time.time() if now is None else now
    if int(g.get("period") or 1) != 2 or g.get("state") not in (None, "in") or g.get("final"):
        return None
    hide, still, stopped = clock_gate(g, now)
    if hide:
        return None
    out = _flag(g, fan, now, others)
    wl = _still_line(still, stopped)
    if out and wl:
        out["still_s"] = int(still)
        if stopped:
            out["clock_stopped"] = True
        out["lines"] = out["lines"][:1] + [wl] + out["lines"][1:]
        if out.get("alt"):
            out["alt"]["lines"] = [wl] + out["alt"]["lines"]
    return out


def _flag(g: dict, fan: dict | None, now: float, others: list[dict] | None) -> dict | None:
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
                    "lines": [f"{leader} lead by {lead} with {int(left // 60)}:{int(left % 60):02d} left. The spot needs {need} (and then a Fanatics total well above the pace). Not a bet call."], "left_s": left, "lead": lead}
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
        out = {"state": "fails_fanatics", "title": "In the blowout-under spot, but not on Fanatics' line or price",
               "lines": [head + " The game is in the spot, but:"] + fails + ["Not a bet call."]}
        alt = alt_fit(g, others, fan)
        if alt:
            out["alt"] = alt
        return out
    strong = lead >= STRONG_LEAD
    return {"state": "qualifies" if strong else "weaker",
            "title": "Blowout-under spot: qualifies at Fanatics" if strong else "Blowout-under spot, weaker (lead 20 to 29): not proven",
            "lines": [head, f"Fanatics total {float(line):g}, under {_int(under):+d} (last moved {int(age)} s ago" + (f", checked {int(seen)} s ago" if seen is not None else "") + f"): {gap:.1f} points a minute above the score (the rule needs {RATE_MIN:g}).",
                      *BR.lines("men", "fanatics", "30+" if strong else "20-29", "At Fanatics", "30+" if strong else "20 to 29", [RECORD_STRONG if strong else RECORD_WEAK, STAKE_STRONG if strong else STAKE_WEAK]),
                      *([("The rule, in the record file's words: " + BR.page_wording("fanatics_men"))] if BR.page_wording("fanatics_men") else []),
                      CHECK, "Display only: this never places a bet."]}


# ---- Women's college: 4th quarter, 2:00 to 6:00 left, lead 20+, total at least 3.8 points a minute above the score, under -125 or better, line under 60 s old.
# Pre-registered 2026-12-30 (.syndicate/prereg_2026-12-30_womens_blowout_under_forward_test.md). It was shaped on this season's games, so the record below is a DEVELOPMENT result,
# not proof; only games from 2026-12-30 on count in the forward test. Our feed has no Fanatics women's lines, and the flag says so.
W_RATE_MIN = 3.8
W_LEFT_MIN_S, W_LEFT_MAX_S = 120.0, 360.0
W_CLOSE_LEFT_S = 540.0
W_BOOKS = ALT_BOOKS + ("espnbet", "hardrockbet", "fanatics")
W_NAMES = {**ALT_NAMES, "espnbet": "ESPN BET", "hardrockbet": "Hard Rock Bet", "fanatics": "Fanatics"}
W_NO_FANATICS = "Fanatics has no women's college lines in our feed, so this is not a Fanatics line: check the book named here, and never read it as Fanatics."
W_RECORD_STRONG = "That record is every sportsbook pooled, not this one book's own. On this season's saved quotes (the rule was shaped on those games, so this is a development result, not proof), a lead of 30+ earned +46.5% over 118 games. The forward test started 2026-12-30 and has no result yet (it needs 40 games)."
W_RECORD_WEAK = "That record is every sportsbook pooled, not this one book's own. On this season's saved quotes (shaped on those games), a lead of 20 to 29 earned +11.4% over 75 games, with a range of -5.8% to +28.9%: not proven. The forward test started 2026-12-30 and has no result yet (it needs 60 games)."
W_STAKE_STRONG = "Plan size for a lead of 30+: $25."
W_STAKE_WEAK = "No plan size for a lead of 20 to 29: not proven."


def flag_women(g: dict, rows: list[dict] | None, now: float | None = None) -> dict | None:
    """The women's blowout-under flag. `rows` = every live full-game sportsbook row {book, line, over, under, age_s, seen_age_s, gone} (Fanatics included if it ever appears).
    None when the game is not near the spot. State: qualifies (lead 30+), weaker (20 to 29, not proven), no_book (in the spot, no book fits; says why), close."""
    now = time.time() if now is None else now
    if int(g.get("period") or 1) != 4 or g.get("state") not in (None, "in") or g.get("final"):
        return None
    hide, still, stopped = clock_gate(g, now)
    if hide:
        return None
    home, away = _int(g.get("home_pts")), _int(g.get("away_pts"))
    lead, left, pts = abs(home - away), float(g.get("clock_seconds") or 0), home + away
    leader = g.get("home") if home > away else g.get("away")
    if lead < CLOSE_LEAD or left > W_CLOSE_LEFT_S or left <= 0:
        return None
    mins = left / 60.0
    head = f"{leader} lead by {lead} with {int(left // 60)}:{int(left % 60):02d} left in the 4th quarter."
    wl = _still_line(still, stopped)
    def done(out):
        if wl:
            out["still_s"] = int(still)
            if stopped:
                out["clock_stopped"] = True
            out["lines"] = out["lines"][:1] + [wl] + out["lines"][1:]
        return out
    if not (lead >= LEAD_MIN and W_LEFT_MIN_S <= left <= W_LEFT_MAX_S):
        need = "a 20-point lead" if lead < LEAD_MIN else ("2:00 to 6:00 left" if left > W_LEFT_MAX_S else "more than 2:00 left")
        return done({"state": "close", "title": "Women's game: getting close to the blowout-under spot",
                     "lines": [f"{head} The spot needs {need}, and then a total well above the pace. Not a bet call."], "left_s": left, "lead": lead})
    fits, why = [], []
    for r in rows or []:
        key = str(r.get("book") or "").lower().replace(" ", "_")
        if key not in W_BOOKS or r.get("line") is None or r.get("under") is None:
            continue
        nm = W_NAMES.get(key, key.title())
        f = _fresh(r)
        gap = (float(r["line"]) - pts) / mins
        if f:
            why.append(f"{nm}: {f}.")
        elif gap < W_RATE_MIN:
            why.append(f"{nm}: total {float(r['line']):g} is only {gap:.1f} points a minute above the score; the rule needs {W_RATE_MIN:g}.")
        elif _int(r["under"]) < PRICE_MIN:
            why.append(f"{nm}: under {_int(r['under']):+d}; the rule needs {PRICE_MIN} or better.")
        else:
            fits.append((float(r["line"]), _int(r["under"]), nm, gap, r))
    if not fits:
        return done({"state": "no_book", "title": "Women's game in the blowout-under spot, but no book fits",
                     "lines": [head + " The game is in the spot, but no sportsbook passes the rule:"] + (why[:4] or ["No sportsbook has a live total for this game in our quotes right now."]) + [W_NO_FANATICS, "Not a bet call."]})
    # Fanatics first, then DraftKings, then the best other book (highest total, better price); the one named is never read as Fanatics.
    pref = [f for f in fits if f[2] == "Fanatics"] or [f for f in fits if f[2] == "DraftKings"] or fits
    line, under, nm, gap, r = max(pref, key=lambda x: (x[0], x[1], x[2]))
    strong = lead >= STRONG_LEAD
    age = f"last moved {int(r['age_s'])} s ago" if r.get("age_s") is not None else "age unknown"
    if r.get("seen_age_s") is not None:
        age += f", checked {int(r['seen_age_s'])} s ago"
    out = {"state": "qualifies" if strong else "weaker", "book": nm, "line": line, "under": under, "age_s": r.get("age_s"), "seen_age_s": r.get("seen_age_s"),
           "title": f"Women's blowout-under spot: qualifies at {nm}" if strong else f"Women's blowout-under spot at {nm}, weaker (lead 20 to 29): not proven",
           "lines": [head, f"{nm} total {line:g}, under {under:+d} ({age}): {gap:.1f} points a minute above the score; the rule needs {W_RATE_MIN:g}.",
                     *BR.lines("women", "other", "30+" if strong else "20-29", "At the highest sportsbook line", "30+" if strong else "20 to 29", [W_RECORD_STRONG if strong else W_RECORD_WEAK, W_STAKE_STRONG if strong else W_STAKE_WEAK]), W_NO_FANATICS,
                     f"Check that your {nm} screen shows the same line and price. Display only: the app places no bet."]}
    return done(out)
