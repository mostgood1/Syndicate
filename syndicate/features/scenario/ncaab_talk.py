"""Men's college basketball, live: first-half and full-game totals in the Ask conversation. Starts from the books' line, gives the basketball reasons, what the next
minutes do to the fair total, and the exit plan (hold, hedge, cash out). Pure: the web hands it the game record, the live lines and the model; nothing is fetched here.

Rules this module keeps (the owner's): refuse advice when the score is older than 60 s or the line older than 60 s; every price opinion says 'Not proven yet'; never 'bet this'."""
from __future__ import annotations

import re
import time
from typing import Any

from syndicate.features.scenario import hedge as HG
from syndicate.features.scenario import ncaab_chat as CH0
from syndicate.features.scenario import ncaab_totals as NT
from syndicate.features.scenario.live_nba_talk import chips, dec_of, fmt_price, parse_price, pct

STALE_S = 60                 # score or line older than this: no price advice
PLAY_QUIET_S = 150           # no new play for this long: a timeout or a stale feed
NOT_PROVEN = "Not proven yet."
H1_WORDS = r"\b(?:1h|1st half|first half|first-half|1st-half|half total|the half)\b"
G_WORDS = r"\b(?:game total|full game|whole game|total points|the total|full-game|final total)\b"
VIEW = r"\b(?:what'?s|whats|what is|how'?s|how is|give me|show me|where'?s)\s+the\s+(?:total|line|over.?under|o/u|number)\b|^\s*(?:the )?total\??\s*$"
STOP = {"the", "of", "university", "state", "college", "a", "and", "at", "st", "saint"}


def _words(name: str) -> list[str]:
    return [w for w in re.sub(r"[^a-z0-9 ]", " ", (name or "").lower()).split() if w not in STOP and len(w) >= 3]


def find_games(text: str, games: list[dict]) -> list[dict]:
    """Live games whose team names appear in the text: every game named by at least one distinctive word of a team, the better matches first."""
    t = " " + re.sub(r"[^a-z0-9 ]", " ", (text or "").lower()) + " "
    scored = []
    for g in games:
        hits = 0
        for side in ("home", "away"):
            ws = _words(g.get(side) or "")
            full = " ".join(ws)
            if full and f" {full} " in t:
                hits += 2
            elif g.get("nba") and ws and (f" {ws[-1]} " in t or (len(ws) > 1 and f" {' '.join(ws[:-1])} " in t)):
                hits += 1  # pros go by nickname or city ("Raptors", "Toronto")
            elif any(f" {w} " in t for w in ws[:-1] or ws) and ws:
                hits += 1
        if hits:
            scored.append((hits, g))
    scored.sort(key=lambda x: -x[0])
    if scored and len(scored) > 1 and scored[0][0] > scored[1][0]:
        return [scored[0][1]]
    return [g for _, g in scored]


def both_named(text: str, games: list[dict]) -> list[dict]:
    """College games whose TWO teams are both named in the text (a full name, a distinctive word like 'Delaware' or 'Rutgers', or a nickname beside a team that is named more firmly).
    A message that names both teams of a live college game is about that game, whatever pro team shares a nickname ('Hornets', 'Bulls', 'Hawks'): the router tries this BEFORE the NBA and NFL
    nickname matches. A lone nickname ('Hornets') names no college game."""
    t = " " + re.sub(r"[^a-z0-9 ]", " ", (text or "").lower()) + " "
    out = []
    for g in games:
        if g.get("nba"):
            continue
        vals = []
        for side in ("home", "away"):
            ws = _words(g.get(side) or "")
            full = " ".join(ws)
            if not ws:
                vals.append(0)
            elif full and f" {full} " in t:
                vals.append(2)
            elif any(f" {w} " in t for w in ws[:-1]):
                vals.append(1)
            elif f" {ws[-1]} " in t:
                vals.append(0.5)          # a nickname alone: counts only beside a firmly named team
            else:
                vals.append(0)
        if min(vals) > 0 and max(vals) >= 1:
            out.append(g)
    return out


def nick(n: str) -> str:
    return (n or "").split()[-1] if n else ""


def game_line(g: dict, now: float | None = None) -> str:
    p = int(g.get("period") or 1)
    c = float(g.get("clock_seconds") or 0)
    if g.get("women"):
        per = f"Q{p}" if p <= 4 else f"OT{p - 4}"
        c = float(g.get("clock_seconds") or 0)
        base = f"{g.get('away')} {g.get('away_pts')}, {g.get('home')} {g.get('home_pts')}, {per} {int(c // 60)}:{int(c % 60):02d}."
        age = feed_age(g, now)
        return base + (f" Feed {age} old." if age else "")
    per = "1st half" if p == 1 else "2nd half" if p == 2 else f"OT{p - 2}"
    base = f"{g.get('away')} {g.get('away_pts')}, {g.get('home')} {g.get('home_pts')}, {per} {int(c // 60)}:{int(c % 60):02d}."
    age = feed_age(g, now)
    return base + (f" Feed {age} old." if age else "")


def feed_age_s(g: dict, now: float | None = None) -> float | None:
    from datetime import datetime
    try:
        return (now or time.time()) - datetime.fromisoformat(str(g["updated"]).replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError, TypeError):
        return None


def feed_age(g: dict, now: float | None = None) -> str:
    a = feed_age_s(g, now)
    if a is None:
        return ""
    return f"{int(a)} s" if a < 90 else f"{int(a // 60)} min"


def play_quiet_s(g: dict, now: float | None = None) -> float | None:
    from datetime import datetime
    try:
        return (now or time.time()) - datetime.fromisoformat(str(g["last_play_at"]).replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError, TypeError):
        return None


def minutes_left(g: dict) -> float:
    return float(g.get("clock_seconds") or 0) / 60.0


def assess_kind(text: str, st: dict | None) -> str:
    """'what about this game 1H' answers the FIRST HALF: 1H, first half, 1st half, 'half' (not 2nd half / second half / halftime). Else the full game."""
    tl = (text or "").lower()
    if re.search(H1_WORDS, tl):
        return "h1"
    if re.search(r"\bhalf\b", tl) and not re.search(r"\b(?:2nd|second|2h)\s*half\b|\b2h\b|\bhalftime\b|\bhalf-time\b", tl):
        return "h1"
    return "g"


def understand(text: str, st: dict | None, g: dict | None) -> dict:
    t = (text or "").strip()
    tl = t.lower()
    had = (st or {}).get("tbet") or {}
    price = parse_price(t)
    if re.search(VIEW, tl):
        return {"intent": "view", "text": t}
    if re.search(r"\b(?:totals?|o/u|over.?under)\s*\??\s*$", tl) and not re.search(r"\d|\$|\bhave\b|\bbet\b|\bhedge\b|\bcash", tl) and not had.get("line"):
        return {"intent": "view", "text": t}
    kind = "h1" if re.search(H1_WORDS, tl) else "g" if re.search(G_WORDS, tl) or re.search(r"\bgame\b", tl) else None
    m = re.search(r"\b(under|over|u|o)\s?(\d{2,3}(?:\.\d)?)\b", tl) or re.search(r"\b(\d{2,3}(?:\.\d)?)\s?(under|over)\b", tl)
    side = line = None
    if m:
        a, b = m.groups()
        side, line = (a, b) if a in ("under", "over", "u", "o") else (b, a)
        side = "under" if side in ("under", "u") else "over"
        line = float(line)
    if line is not None and kind is None:
        kind = "h1" if line <= 95 else "g"
    hedge = bool(re.search(r"\b(hedge|hedging|cash ?out|cashout|middle|get out|exit)\b", tl))
    if hedge and line is None and not had:
        return {"intent": "hedge_help", "text": t}
    if line is None and kind is not None and not had.get("line") and re.search(r"\b(total|line|1h|first half|full game|game)\b", tl) and not re.search(r"\$|\bhave\b|\bbet\b", tl):
        return {"intent": "view", "kind": kind, "text": t}
    if line is None and not (had and (hedge or price or re.search(r"\b(now|again|update|recheck|check|thoughts)\b", tl))):
        return {"intent": "unknown", "text": t}
    return {"intent": "hedge" if hedge else "total", "text": t, "kind": kind or had.get("kind"), "side": side or had.get("side"),
            "line": line if line is not None else had.get("line"), "price": price.get("price"), "stake": price.get("stake")}


def book_rows(lt: dict | None, line: float | None = None) -> list[dict]:
    def fresh(b):    # moved within 5 minutes, or re-checked within 5 minutes and still listed (first-half lines are re-quoted about every 4 minutes, so a steady one is often over 300 s since it MOVED)
        if b.get("age_s") is None or b["age_s"] <= 300:
            return True
        sa = b.get("seen_age_s")
        return sa is not None and sa <= 300 and not b.get("gone")
    return [b for b in (lt or {}).get("books") or [] if b.get("line") is not None and (line is None or b["line"] == line) and fresh(b)]


def _is_fanatics(b: dict) -> bool:
    return "fanatic" in str(b.get("book") or "").lower()


def fanatics_first(rows: list[dict]) -> list[dict]:
    """Fanatics is Amyn's primary book: its row leads, then DraftKings, then the rest in their own order."""
    return sorted(rows, key=lambda b: 0 if _is_fanatics(b) else (1 if "draftking" in str(b.get("book") or "").lower() else 2))


def fan_elsewhere(lt: dict | None, line: float) -> str:
    """Fanatics has a fresh total, but not at the number asked about: say what its number is (never pass another book off as Fanatics)."""
    f = next((b for b in fanatics_first(book_rows(lt)) if _is_fanatics(b)), None)
    if not f or f["line"] == line:
        return ""
    age = f" ({int(f['age_s'])} s old)" if f.get("age_s") is not None else ""
    return f"Fanatics' own total is {f['line']:g} (o {fmt_price(f.get('over'))}, u {fmt_price(f.get('under'))}){age}, not {line:g}. "


def view_blocks(g: dict, lts: dict, now: float | None = None) -> list[dict]:
    out = [{"type": "text", "text": game_line(g, now)}]
    for kind, name in (("g", "Full game"), ("h1", "First half")):
        if kind == "h1" and (g.get("women") or int(g.get("period") or 1) >= 2):
            continue
        lt = (lts or {}).get(kind)
        rows = book_rows(lt)
        if not rows:
            out.append({"type": "text", "text": f"{name}: no fresh live line in our quotes right now."})
            continue
        rows = fanatics_first(rows)
        if not any(_is_fanatics(b) for b in rows):
            out.append({"type": "text", "text": f"{name}: Fanatics has no live line in our quotes right now. Showing {rows[0].get('book')} first (DraftKings, else the freshest book); these are NOT Fanatics' numbers, so check your Fanatics screen."})
        per = "; ".join(f"{b['book']} {b['line']:g} (o {fmt_price(b.get('over'))}, u {fmt_price(b.get('under'))}" + (f", {int(b['age_s'])} s old)" if b.get("age_s") is not None else ")") for b in rows[:5])
        out.append({"type": "text", "text": f"{name}: {per}."})
    out.append({"type": "text", "text": "College quotes can be minutes old (first-half lines about every 4 minutes, full-game lines about every 90 seconds). Say 'under 141.5 at -110, $100' and I'll price it."})
    return out


def need_line(g: dict, side: str, line: float, score: float, mins: float, elapsed: float, period: int, bonus_k) -> str:
    """What the bet needs, in plain numbers: points still needed (or the most the other side can allow), the points a minute that takes against the pace so far, and the team fouls."""
    import math
    span = "half" if (period == 1 or mins <= 20 and period == 1) else "game"
    left = f"{int(mins)}:{int(round(mins % 1 * 60)):02d}"
    pace = score / elapsed if elapsed and elapsed > 0.5 else None
    if side == "over":
        pts = math.floor(line) + 1 - score
        if pts <= 0:
            txt = f"The over {line:g} has already cleared ({score:g} points)."
        else:
            txt = f"The over needs {pts:g} more points in the {left} left"
            if mins > 0:
                txt += f", {pts / mins:.1f} a minute" + (f" against {pace:.1f} a minute so far" if pace else "")
            txt += "."
    else:
        room = math.ceil(line) - 1 - score
        if room < 0:
            txt = f"The under {line:g} is already dead ({score:g} points)."
        else:
            txt = f"The under can afford only {room:g} more points in the {left} left"
            if mins > 0:
                txt += f", {room / mins:.1f} a minute" + (f" against {pace:.1f} a minute so far" if pace else "")
            txt += "."
    hf, af = g.get("home_fouls_half"), g.get("away_fouls_half")
    if hf is not None and af is not None:
        txt += f" Team fouls this half: {g.get('home')} {hf}, {g.get('away')} {af}; " + ("both teams are in the bonus." if (bonus_k or 0) >= 2 else "one team is in the bonus." if bonus_k == 1 else "neither team is in the bonus yet (7 fouls puts a team there).")
    return txt


def _reasons(cell: dict, g: dict, kind: str, margin: float, shift: float, bonus_k: int, evidence: dict | None, mins_left: float = 10.0) -> list[str]:
    out = []
    band = NT.margin_band(margin)
    mc = cell.get("mean_minus_clock_only")
    if mc is not None:
        out.append(f"Margin {int(abs(margin))} (band {band}): teams in this spot scored {mc:+.1f} points over the clock alone (n={cell.get('n')}).")
    if band == "20+":
        out.append("Blowouts score about 4 fewer points than medium-margin games: starters sit and the clock runs.")
    elif band in ("0-2", "3-5"):
        out.append("A close game late: fouling and stopped clocks add points to the clock-only count" + (" (about 3 in the last 5 minutes, measured over 6,269 games)." if mins_left <= 6 else "."))
    if bonus_k:
        out.append(f"{bonus_k} team{'s are' if bonus_k > 1 else ' is'} in the bonus (7+ team fouls in the half): free throws stop the clock and add about a point in a close game (measured, not tested at prices).")
    if abs(shift) >= 0.5:
        out.append(f"This game is running {'faster' if shift > 0 else 'slower'} than usual: that moves the table's number {shift:+.1f}.")
    if g.get("conference") is not None:
        out.append("Conference game." if g.get("conference") else "Non-conference game.")
    return out


def total_blocks(g: dict, st: dict, intent: dict, lts: dict, model: dict | None, now: float | None = None) -> tuple[list[dict], dict]:
    """The answer to a total question or a logged total bet. Returns (blocks, bet)."""
    bet = dict(st.get("tbet") or {})
    for k in ("kind", "side", "line", "price", "stake"):
        if intent.get(k) is not None:
            bet[k] = intent[k]
    if intent.get("kind") and bet.get("kind") and intent["kind"] != (st.get("tbet") or {}).get("kind") and intent.get("line") is None:
        bet = {k: intent[k] for k in ("kind", "side", "line", "price", "stake") if intent.get(k) is not None}
    if g.get("women"):
        from syndicate.features.scenario import ncaab_chat as CH
        if g.get("final"):
            return [{"type": "text", "text": "That game is over."}], bet
        return CH.women_bet_blocks(g, st, bet, lts, model, now), bet
    head = [{"type": "text", "text": game_line(g, now)}]
    age = feed_age_s(g, now)
    if g.get("final"):
        return head + [{"type": "text", "text": "That game is over."}], bet
    if age is not None and age > STALE_S:
        return head + [{"type": "text", "text": f"The score feed is {int(age)} seconds old, so I won't give a price opinion on a live total now. {NOT_PROVEN}"}], bet
    if not model:
        return head + [{"type": "text", "text": "The college totals table is not loaded here, so I can't price a total."}], bet
    kind = bet.get("kind")
    period = int(g.get("period") or 1)
    if bet.get("line") is None or not kind:
        return head + [{"type": "text", "text": "Which total? For example: 1H under 68.5, or game over 141.5."}, chips(("First half", "first half total"), ("Full game", "game total"))], bet
    ctx = NT.context_for(kind, period)
    score = float(g.get("home_pts") or 0) + float(g.get("away_pts") or 0)
    label = ("first-half" if kind == "h1" else "full-game") + f" {bet.get('side') or 'over'} {bet['line']:g}"
    if ctx is None:
        if kind == "h1" and period >= 2 or kind == "g" and period > 2:
            return head + [{"type": "text", "text": ("The first half is over." if kind == "h1" else "It is overtime.") + (f" It finished {score:g} in that span (the half's own points are in the box score)." if kind == "h1" else " The table has no overtime rows, so I can't price it.")}], bet
    mins = minutes_left(g)
    if kind == "h1" and mins < NT.H1_MIN_LEFT:
        return head + [{"type": "text", "text": f"Inside the last {int(NT.H1_MIN_LEFT)}:00 of a half the points still to come depend on fouling and the stopped clock, so I don't price a first-half total now."}], bet
    margin = float(g.get("home_pts") or 0) - float(g.get("away_pts") or 0)
    bonus_k = int(g.get("bonus_teams") or 0) if (period == 2 or mins <= 10) else None
    conf = "CONF" if g.get("conference") else "NONCONF"
    cell = NT.lookup(model, ctx, mins, margin, bonus_k, conf)
    if cell is None:
        return head + [{"type": "text", "text": f"With {int(mins)}:{int(round(mins % 1 * 60)):02d} left I have no past games close enough in the table to price that (the table runs from 18 minutes to 1 minute left, and withholds spots with under 30 games)."}], bet
    # points per second over the current half for the two first-half contexts, over the whole game so far for the second-half one; the table's span to go
    # is the minutes left in the half, or those plus the 20 of the second half for a full-game question asked in the first half
    elapsed = (20.0 - mins) if period == 1 else (40.0 - mins)
    to_go_min = mins + 20.0 if ctx == "game_total_from_h1" else mins
    shift = NT.pace_shift(cell, score, elapsed, to_go_min)
    to_go = cell["mean"] + shift
    sd = cell["sd"] or 8.0
    side = bet.get("side") or "under"
    from syndicate.features.scenario import ncaab_chat as CH
    emp = CH.emp({"kind": kind, "period": period, "mins": mins, "margin": margin, "score": score, "elapsed": elapsed}, float(bet["line"]))
    if emp:
        to_go = emp["mean_to_go"]
        fair = NT.fair_line(score, to_go)
    p_over = emp["p"] if emp else NT.chance_over(score, float(bet["line"]), to_go, sd)
    p = p_over if side == "over" else 1 - p_over
    fair = NT.fair_line(score, to_go)
    out = list(head)
    lt = (lts or {}).get(kind)
    rows = book_rows(lt, float(bet["line"]))
    if rows:
        key = side
        priced = [b for b in rows if b.get(key) is not None]
        fan = next((b for b in priced if _is_fanatics(b)), None)
        top = sorted(priced, key=lambda b: -dec_of(b[key]))
        age = lambda b: f" ({int(b['age_s'])} s old)" if b.get("age_s") is not None else ""
        if fan:
            msg = f"Fanatics {side} {bet['line']:g}: {fmt_price(fan[key])}{age(fan)}."
            if top and top[0] is not fan and dec_of(top[0][key]) > dec_of(fan[key]):
                msg += f" Better elsewhere: {fmt_price(top[0][key])} at {top[0]['book']}{age(top[0])}."
            out.append({"type": "text", "text": msg + " Quotes reach us up to about a minute after a book posts them."})
        elif top:
            b = top[0]
            out.append({"type": "text", "text": fan_elsewhere(lt, float(bet['line'])) + f"Fanatics has no live quote for the {bet['line']:g} line in our data right now, so check your Fanatics screen. For comparison, {b['book']} (not Fanatics) has the {side} {bet['line']:g} at {fmt_price(b[key])}{age(b)}."})
    lt_age = (lt or {}).get("age_s")
    if lt and lt.get("line") is not None:
        out.append({"type": "text", "text": f"Live line {lt['line']:g} ({lt.get('book') or 'books'}" + (f", {int(lt_age)} s old" if lt_age is not None else "") + ")." + ("" if "fanatic" in str(lt.get("book") or "").lower() else " That is not a Fanatics line; Fanatics has none fresh in our quotes.")})
    elif not rows:
        if fan_elsewhere(lt, float(bet["line"])):
            out.append({"type": "text", "text": fan_elsewhere(lt, float(bet["line"])).strip()})
        out.append({"type": "text", "text": f"I have no live book quote for this game, so I'm using the line you typed ({bet['line']:g}) and the price you give. Type the line you see if it has moved."})
    need = float(bet["line"]) - score
    msg = f"{label[0].upper() + label[1:]}: {score:g} points so far, {int(mins)}:{int(round(mins % 1 * 60)):02d} left in the {'half' if (kind == 'h1' or period == 1) else 'game'}."
    out.append({"type": "text", "text": msg})
    out.append({"type": "text", "text": need_line(g, side, float(bet["line"]), score, to_go_min, elapsed, period, bonus_k)})
    for r in _reasons(cell, g, kind, margin, shift, bonus_k or 0, (model or {}).get("evidence"), mins):
        out.append({"type": "text", "text": r})
    stale_line = lt_age is not None and lt_age > STALE_S
    p_book_here = None
    rows_both = [b for b in rows if b.get("over") is not None and b.get("under") is not None]
    if rows_both:
        fb = next((b for b in rows_both if _is_fanatics(b)), rows_both[0])
        ov, un = 1 / dec_of(fb["over"]), 1 / dec_of(fb["under"])
        p_book_here = (ov if side == "over" else un) / (ov + un)
    if p_book_here is not None:
        pa = CH0.anchored(p, p_book_here)
        lo_p, hi_p = sorted((p_book_here, pa))
        rg = pct(lo_p) if round(lo_p * 100) == round(hi_p * 100) else f"{pct(lo_p)} to {pct(hi_p)}"
        verdict = f"Book chance for the {side} {bet['line']:g}: about {rg} (the book's own number, nudged a little toward our past-game table; not a bet call)."
        if bet.get("price") is not None:
            verdict += f" At {fmt_price(bet['price'])} the price needs {pct(1 / dec_of(bet['price']))}."
    else:
        verdict = f"I have no live line with both prices at {bet['line']:g}, so I show no chance."
        if bet.get("price") is not None:
            verdict += f" At {fmt_price(bet['price'])} the price needs {pct(1 / dec_of(bet['price']))}."
    if stale_line:
        verdict += f" The line is {CH.age_txt(lt_age)} old and may have moved."
    out.append({"type": "text", "text": verdict + " " + NOT_PROVEN})
    quiet = play_quiet_s(g, now)
    if quiet is not None and quiet > PLAY_QUIET_S:
        out.append({"type": "text", "text": f"No new play for {int(quiet)} seconds: a timeout or TV break, or a stale feed. Check the score before you act."})
    rpm = NT.per_minute(model, ctx, mins, margin, bonus_k, conf)
    if rpm:
        empty = rpm * 20 / 60
        out.append({"type": "text", "text": f"Rough guide for the next minutes: the number past games point to falls about {rpm:.1f} points a minute with nothing scored. A possession of about 20 seconds with no score takes it down about {empty:.1f}; a made three then lifts it about {3 - empty:.1f}, a made two about {2 - empty:.1f}. A book's line moves by similar arithmetic, a little late."})
    out += exit_plan(g, bet, p, lt, mins)
    ev = re.split(r"\s*Say 'Not proven", str((model.get("evidence") or {}).get("headline") or ""))[0].strip()
    if ev:
        out.append({"type": "text", "text": f"What last season's price tests said: {ev}"})
    return out, bet


def exit_plan(g: dict, bet: dict, p: float, lt: dict | None, mins: float) -> list[dict]:
    """Hold, hedge and cash-out in dollars once the stake and price are known; otherwise how to ask for them."""
    if bet.get("price") is None or not bet.get("stake"):
        return [{"type": "text", "text": "Tell me your price and stake ('under 141.5 at -110, $100') and I'll give hold, hedge and cash-out in dollars."}]
    stake, bp, side, line = float(bet["stake"]), bet["price"], bet.get("side") or "under", float(bet["line"])
    rows = book_rows(lt, line)
    oth = "over" if side == "under" else "under"
    opp = next((b[oth] for b in sorted(rows, key=lambda b: -dec_of(b[oth])) if b.get(oth) is not None), None) if rows else None
    p_book = None
    if rows and rows[0].get("over") is not None and rows[0].get("under") is not None:
        a, b = 1 / dec_of(rows[0]["over"]), 1 / dec_of(rows[0]["under"])
        p_book = (b / (a + b)) if side == "under" else (a / (a + b))
    pt = p  # the table's own chance
    ch = CH0.anchored(p, p_book) if p_book is not None else p  # main chance: the book's number nudged by the table when a live line has both prices; else the table alone
    out = []
    be = HG.even_out_price(bp)
    out.append({"type": "text", "text": f"Exit plan for your ${stake:g} {side} {line:g} at {fmt_price(bp)}: the {oth} at {fmt_price(be)} or better at the same line gets you out even."})
    if p_book is not None:
        out.append({"type": "text", "text": f"The fair cash-out is about {CH0.cash_text(stake, bp, ch, p_book)} (from the book's own chance, {pct(min(p_book, ch))}" + ("" if round(p_book * 100) == round(ch * 100) else f" to {pct(max(p_book, ch))}") + ", nudged a little toward our past-game table); an offer well under that gives away value."})
    else:
        out.append({"type": "text", "text": "I have no live line with both prices at this number, so I give no fair cash-out (our past-game table by itself is not good enough to price one)."})
    if opp is not None:
        full = HG.hedge_numbers(stake, bp, opp)
        out.append({"type": "text", "text": f"Full hedge now: ${full['hedge_stake']:,.0f} on the {oth} {line:g} at {fmt_price(opp)} locks {HG.money(full['if_bet_wins'])} either way if the prices hold. Quotes can be a minute old."})
    out.append({"type": "text", "text": "Best moments to act: right after a stoppage (timeout, media break) when the quote has caught up, and before the bonus starts to bring free throws late."})
    return out


def reply(text: str, st: dict | None, g: dict, lts: dict, model: dict | None, now: float | None = None) -> dict:
    from syndicate.features.scenario import ncaab_chat as CH
    now = now or time.time()
    st = dict(st or {"sport": "ncaab_live"})
    st["sport"] = "ncaab_live"
    st["game"] = {"event_id": g.get("event_id"), "home": g.get("home"), "away": g.get("away")}
    if g.get("women"):
        st["women"] = True
    if g.get("nba"):
        st["nba"] = True
    typed, rest = CH.parse_state(text)
    rest = re.sub(r"(?<=\d)\.(?=\s|$)", " ", rest or "").strip(" ,;")
    if typed:
        prev = st.get("typed") or {}
        for k in ("total", "over", "under"):
            if k not in typed and k in prev and now - float(prev.get("at") or 0) <= CH.TYPED_TTL_S and not typed.get("fresh_total"):
                typed[k] = prev[k]
        typed["at"] = now
        st["typed"] = typed
    elif st.get("typed") and now - float(st["typed"].get("at") or 0) > CH.TYPED_TTL_S:
        st.pop("typed", None)
    if re.search(r"\b(?:use|back to) the feed\b", (text or "").lower()):
        st.pop("typed", None)
    ty = st.get("typed")
    g = CH.apply_state(g, ty, now)
    lts = CH.lines_with_typed(lts, ty)
    CH.remember_line(st, ty, None, now)
    lts = CH.lines_with_last(lts, st, ty, now)
    note = []
    if ty:
        note.append({"type": "text", "text": f"Using your numbers: {ty['score'][0]}-{ty['score'][1]}, " + ("halftime" if ty.get("halftime") else f"{CH.clock_txt(ty['clock_s'] / 60)} left") + (f", total {ty['total']:g}" if ty.get("total") is not None else "") + (f" {fmt_price(ty['over'])}/{fmt_price(ty['under'])}" if ty.get("over") is not None else "") + " (typed numbers win over our feed, which runs 20 to 60 seconds behind a book's screen)."})
    if ty:
        st["trail"] = st.get("trail") or []
    CH.trail_add(st, g, now)
    ci = CH.chat_intent(rest, st) if (rest or typed) else None
    if ci == "status":
        return {"state": st, "blocks": note + CH.status_blocks(g, st, lts, model, now)}
    if ci == "assess":
        return {"state": st, "blocks": note + CH.assess_blocks(g, st, lts, model, now, assess_kind(rest, st))}
    intent = understand(rest, st, g)
    it = intent["intent"]
    if it == "view":
        if intent.get("kind") and not st.get("tbet"):
            st["tbet"] = {"kind": intent["kind"]}
        return {"state": st, "blocks": note + view_blocks(g, lts, now)}
    if it == "hedge_help":
        return {"state": st, "blocks": note + [{"type": "text", "text": game_line(g, now)}, {"type": "text", "text": "Tell me the bet, its price and your stake, for example \"I have $125 on the under 141.5 at -110\", and I'll give hold, hedge and cash-out in dollars."}]}
    if it in ("total", "hedge"):
        blocks, bet = total_blocks(g, st, intent, lts, model, now)
        st["tbet"] = bet
        CH.save_bet(st, bet)
        CH.remember_line(st, None, bet, now)
        saved = [b for b in st.get("tbets") or [] if CH.bet_key(b) == CH.bet_key({**bet, "kind": bet.get("kind") or "g"})]
        if saved:
            blocks = blocks + [{"type": "text", "text": f"Saved: ${saved[0]['stake']:g} {saved[0]['side']} {saved[0]['line']:g} at {fmt_price(saved[0]['price'])}" + (f" ({len(st['tbets'])} bets on this game; say 'where are we' to see them together)." if len(st["tbets"]) > 1 else ". Say 'where are we' for points needed, chance, cash-out and protection.")}]
        return {"state": st, "blocks": note + blocks}
    return {"state": st, "blocks": note + CH.assess_blocks(g, st, lts, model, now, assess_kind(rest, st))} if typed else {"state": st, "blocks": [{"type": "text", "text": game_line(g, now)}, {"type": "text", "text": "I price live college totals: first-half and full game. Ask 'what about this game', 'what is the total', or say 'under 141.5 at -110, $100'."}, chips(("What about this game", "what about this game"), ("What is the total", "what is the total"))]}
