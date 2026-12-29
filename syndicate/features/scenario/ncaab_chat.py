"""Live college totals, the conversation Amyn had by hand: what about this game, typed numbers that win over our feed, saved bets (several on one game), where we stand,
protection tables and a stretch ahead. Pure and plain code: the web hands in the game record, the lines and the table; nothing is fetched and no AI is called.
Chances come from past games at the same clock, lead and points needed (ncaab_totals tables) and are checked against the book's own number. Every opinion says 'Not proven yet'."""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.scenario import hedge as HG
from syndicate.features.scenario import ncaab_totals as NT
from syndicate.features.scenario.live_nba_talk import dec_of, fmt_price, pct

NOT_PROVEN = "Not proven yet."
TYPED_TTL_S = 180
LEAN_EDGE = 0.06            # our chance must beat the price's break-even by this much for a "lean"
CLOSE_EXTRA = 0.02          # close games (lead of 5 or less): the held-out check was off by up to 3 points, either way, so a lean needs this much more
FRESH_LINE_S = 90           # the quote log records changes only, so an unmoved line shows as old; 90 s is fine between baskets (shown with its age)
LEANS_ENABLED = False       # replay of 357 games with this season's saved in-play lines (2026-12-29): the table said 68%, leans won 56%, ROI +5.7% [-2.5, +13.3], first half of dates -4.3%; pass mark failed, so no "lean"
ANCHOR_B = 0.15             # book's chance moved this far (in log-odds) toward the table's: fit on the first dates, better than either alone on the later dates (Brier 0.2470 vs 0.2497 book, 0.2499 table)
REPLAY_NOTE = ("In a replay of 357 games with this season's saved in-play lines, when the table said about 68% and disagreed with the book, those picks won 56% and returned +5.7% at the price you could get 30 seconds later "
               "(range -2.5% to +13.3%, negative in the first half of the dates), so I do not call these.")
STATE_RE = re.compile(r"(?<![\d.])(\d{1,3})\s?[-\u2013]\s?(\d{1,3})(?![\d/.])")
CLOCK_RE = re.compile(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)")


def parse_state(text: str) -> tuple[dict | None, str]:
    """'72-66, 5:23 left, total 162.5 -110/-120' -> ({score: (72, 66), clock_s: 323, total: 162.5, over: -110, under: -120, period?}, the text with those pieces cut out)."""
    t = text or ""
    sm, cm = STATE_RE.search(t), CLOCK_RE.search(t)
    half = re.search(r"\b(?:half ?time|at the half|at half)\b", t, flags=re.I)
    if not sm or not (cm or half):
        return None, t
    out = {"score": (int(sm.group(1)), int(sm.group(2))), "clock_s": (int(cm.group(1)) * 60 + int(cm.group(2))) if cm else None}
    if not cm:
        out["halftime"] = True
    rest = t[:sm.start()] + " " + t[sm.end():]
    rest = CLOCK_RE.sub(" ", rest, count=1)
    rest = re.sub(r"\b(?:half ?time|at the half|at half)\b", " ", rest, flags=re.I)
    qm = re.search(r"\bq([1-4])\b|\b([1-4])(?:st|nd|rd|th)\s*(?:q|quarter)\b", t, flags=re.I)
    if qm:
        out["quarter"] = int(qm.group(1) or qm.group(2))
        rest = rest.replace(qm.group(0), " ")
    rest = re.sub(r"\b(?:left|remaining|to go)\b", " ", rest, flags=re.I)
    tl = t.lower()
    if re.search(r"\b(?:2nd|second|h2)\b", tl):
        out["period"] = 2
    elif re.search(r"\b(?:1st|first|h1)\b", tl):
        out["period"] = 1
    tm = re.search(r"\btotal\s*(?:is|at|of)?\s*(\d{2,3}(?:\.\d)?)(?:\s*(?:with|at)?\s*([+-]\d{3})\s*/\s*([+-]\d{3}))?", t, flags=re.I)
    if tm:
        out["total"] = float(tm.group(1))
        if tm.group(2):
            out["over"], out["under"] = int(tm.group(2)), int(tm.group(3))
        rest = rest.replace(tm.group(0), " ")
    return out, re.sub(r"\s+", " ", rest).strip()


def apply_state(g: dict, typed: dict | None, now: float) -> dict:
    if not typed:
        return g
    a, b = typed["score"]
    g2 = dict(g)
    g2["home_pts"], g2["away_pts"] = max(a, b), min(a, b)
    women = bool(g.get("women"))
    if typed.get("halftime"):
        g2["period"], g2["clock_seconds"] = ((3, 720.0 if g.get("nba") else 600.0) if women else (2, 1200.0))
    else:
        g2["clock_seconds"] = typed["clock_s"]
        if typed.get("quarter") and women:
            g2["period"] = typed["quarter"]
        elif typed.get("period") and not women:
            g2["period"] = typed["period"]
    g2["updated"] = datetime.fromtimestamp(now, timezone.utc).isoformat()
    g2["last_play_at"] = g2["updated"]
    return g2


def age_txt(sec: float) -> str:
    sec = float(sec)
    return f"{int(sec)} seconds" if sec < 120 else (f"{sec / 60:.0f} minutes" if sec < 7200 else f"{sec / 3600:.1f} hours")


def remember_line(st: dict, typed: dict | None, bet: dict | None, now: float) -> None:
    """Keep the last total line the user typed (a total with prices, or the line of a full-game bet) so the next question uses it, with its age, until a newer one arrives."""
    if typed and typed.get("total") is not None:
        st["last_line"] = {"line": typed["total"], "over": typed.get("over"), "under": typed.get("under"), "at": now}
    elif bet and bet.get("kind", "g") == "g" and bet.get("line") is not None:
        side, price = bet.get("side"), bet.get("price")
        st["last_line"] = {"line": float(bet["line"]), "over": price if side == "over" else None, "under": price if side == "under" else None, "at": now}


def lines_with_last(lts: dict, st: dict, typed: dict | None, now: float) -> dict:
    """With no book line and no number typed in this message, use the last line the user typed, showing how old it is."""
    ll = st.get("last_line")
    if not ll or (typed and typed.get("total") is not None) or (lts or {}).get("g"):
        return lts or {}
    age = max(0.0, now - float(ll["at"]))
    row = {"book": "the line you typed", "line": ll["line"], "over": ll.get("over"), "under": ll.get("under"), "age_s": age}
    out = dict(lts or {})
    out["g"] = {"line": ll["line"], "book": "the line you typed", "age_s": age, "fresh": age <= 60, "books": [row]}
    return out


def lines_with_typed(lts: dict, typed: dict | None) -> dict:
    if not typed or typed.get("total") is None:
        return lts or {}
    row = {"book": "your number", "line": typed["total"], "over": typed.get("over"), "under": typed.get("under"), "age_s": 0}
    out = dict(lts or {})
    out["g"] = {"line": typed["total"], "book": "your number", "age_s": 0, "fresh": True, "books": [row]}
    return out


WSPOTS = Path(__file__).with_name("wncaab_spots_v1.json")


NSPOTS = Path(__file__).with_name("nba_spots_v1.json")


def calc_women(g: dict) -> dict | str:
    """Quarter games (women's college: 10-minute quarters; NBA, flagged g['nba']: 12-minute quarters): the full-game total only, chances counted from past games at the same
    minute and lead (wncaab_spots_v1.json / nba_spots_v1.json). The flag name 'women' means 'four quarters'."""
    nba = bool(g.get("nba"))
    qm_len = 12.0 if nba else 10.0
    period = int(g.get("period") or 1)
    if period > 4:
        return "It is overtime, where the table has no numbers."
    qmins = float(g.get("clock_seconds") or 0) / 60.0
    mins = (4 - period) * qm_len + qmins
    elapsed = 4 * qm_len - mins
    sp = NT.load_spots(NSPOTS if nba else WSPOTS)
    if not sp:
        return f"The {'NBA' if nba else 'women' + chr(39) + 's'} table is not loaded here."
    score = float(g.get("home_pts") or 0) + float(g.get("away_pts") or 0)
    margin = float(g.get("home_pts") or 0) - float(g.get("away_pts") or 0)
    e = NT.spots_chance_over(sp, mins, margin, score, elapsed, score + (110 if nba else 30))
    if not e:
        return f"The table covers {int(sp.get('max_mins', 35))}:00 down to 1:00 left in the game; this spot is outside it, or no past games sit close enough."
    return {"women": True, "nba": nba, "gmins": mins, "score": score, "mins": mins, "elapsed": elapsed, "period": period, "ctx": "w", "kind": "g", "margin": margin, "bonus_k": 0,
            "to_go": e["mean_to_go"], "sd": 10.0, "n": e["n"], "fair": NT.fair_line(score, e["mean_to_go"])}


def calc(g: dict, model: dict | None, kind: str = "g") -> dict | str:
    """The table's read of the game now, or a plain reason it cannot give one."""
    if g.get("women"):
        return calc_women(g)
    if not model:
        return "The college totals table is not loaded here."
    period = int(g.get("period") or 1)
    ctx = NT.context_for(kind, period)
    if ctx is None:
        return "That span is over, or it is overtime, where the table has no numbers."
    mins = float(g.get("clock_seconds") or 0) / 60.0
    if mins < NT.MIN_MIN_LEFT:
        return "Inside the last minute fouling and stopped clocks make the numbers too blunt to price."
    margin = float(g.get("home_pts") or 0) - float(g.get("away_pts") or 0)
    bonus_k = int(g.get("bonus_teams") or 0) if (period == 2 or mins <= 10) else None
    conf = "CONF" if g.get("conference") else "NONCONF"
    cell = NT.lookup(model, ctx, mins, margin, bonus_k, conf)
    if cell is None:
        return f"With {int(mins)}:{int(round(mins % 1 * 60)):02d} left I have no past games close enough in the table."
    score = float(g.get("home_pts") or 0) + float(g.get("away_pts") or 0)
    elapsed = (20.0 - mins) if period == 1 else (40.0 - mins)
    to_go_min = mins + 20.0 if ctx == "game_total_from_h1" else mins
    shift = NT.pace_shift(cell, score, elapsed, to_go_min)
    out = {"gmins": to_go_min, "score": score, "mins": mins, "elapsed": elapsed, "period": period, "ctx": ctx, "kind": kind, "margin": margin, "bonus_k": bonus_k, "conf": conf,
           "cell": cell, "to_go": cell["mean"] + shift, "sd": cell["sd"] or 8.0, "n": cell["n"], "fair": NT.fair_line(score, cell["mean"] + shift)}
    e = emp(out, score + cell["mean"])
    if e:
        out["to_go"], out["n"], out["fair"] = e["mean_to_go"], e["n"], NT.fair_line(score, e["mean_to_go"])
    return out


def emp(c: dict, line: float) -> dict | None:
    """The share of past games at this clock, lead and points needed (second half, 10:00 to 1:00 left), or None."""
    if c.get("women"):
        return NT.spots_chance_over(NT.load_spots(NSPOTS if c.get("nba") else WSPOTS), c["mins"], c["margin"], c["score"], c["elapsed"], line)
    if c.get("kind") != "g" or c.get("period") != 2:
        return None
    return NT.spots_chance_over(NT.load_spots(), c["mins"], c["margin"], c["score"], c["elapsed"], line)


def p_over_raw(c: dict, line: float) -> float:
    """The table's own chance of a final total above the line."""
    e = emp(c, line)
    if e:
        return e["p"]
    return NT.chance_over(c["score"], line, c["to_go"], c["sd"])


def p_over(c: dict, line: float) -> float:
    """The main chance: with a live line anchored (c["anchor"]), the book's number nudged by the table, spread over every line by scaling the table's mass above and below the live line; else the table's own."""
    p = p_over_raw(c, line)
    a = c.get("anchor")
    if not a:
        return p
    pt, pa, L = a["pt"], a["pa"], a["line"]
    if line >= L:
        return min(1.0, p * pa / pt)
    return min(1.0, pa + (p - pt) * (1 - pa) / (1 - pt))


def with_anchor(c: dict, px: dict | None) -> dict:
    """c with its anchor set when a live line has both prices (the book's no-vig chance is then known); else c unchanged (table only)."""
    if not px or px.get("over") is None or px.get("under") is None:
        return c
    pt = p_over_raw(c, px["line"])
    pb = book_share(px["over"], px["under"], "over")
    pa = anchored(pt, pb)
    if pa is None or not 0.001 < pt < 0.999:
        return c
    return dict(c, anchor={"pt": pt, "pa": pa, "line": px["line"], "pb": pb})


def chance_range(c: dict, side: str, line: float, px: dict | None) -> tuple[float | None, str | None]:
    """The ONLY chance Ask shows: anchored to the live book prices, as a range from the book's own no-vig number (at its own line) to that number nudged by the past-game table.
    (None, None) when no live line has both prices: there is then no chance to show (the table alone failed its price test)."""
    if not c.get("anchor"):
        return None, None
    pa = p_side(c, side, line)
    pb = book_share(px.get("over"), px.get("under"), side) if px and px.get("line") == line else None
    vals = [pa] + ([pb] if pb is not None else [])
    lo, hi = pct(min(vals)), pct(max(vals))
    return pa, (lo if lo == hi else f"{lo} to {hi}")


def cash_text(stake: float, price: int, pa: float, pb: float | None) -> str:
    """Fair cash-out as a dollar range: from the book's own chance to the table-nudged one (one number when they agree)."""
    vals = sorted(HG.cash_out_fair(stake, price, x) for x in ([pa] if pb is None else [pa, pb]))
    return f"${vals[0]:,.0f}" if round(vals[0]) == round(vals[-1]) else f"${vals[0]:,.0f} to ${vals[-1]:,.0f}"


def p_side_raw(c: dict, side: str, line: float) -> float:
    p = p_over_raw(c, line)
    return p if side == "over" else 1 - p


def p_side(c: dict, side: str, line: float) -> float:
    p = p_over(c, line)
    return p if side == "over" else 1 - p


def period_name(c: dict) -> str:
    return f"Q{c['period']}" if c.get("women") else ("2nd half" if c["period"] == 2 else "1st half")


def advance(g: dict, secs: float) -> dict:
    """The game `secs` seconds later at the same pace of the clock (quarters for women, halves for men), no new points."""
    g2 = dict(g)
    left = float(g.get("clock_seconds") or 0) - secs
    per = int(g.get("period") or 1)
    qlen = (720.0 if g.get("nba") else 600.0) if g.get("women") else 1200.0
    last = 4 if g.get("women") else 2
    while left < 0 and per < last:
        per += 1
        left += qlen
    g2["period"], g2["clock_seconds"] = per, max(0.0, left)
    return g2


def clock_txt(mins: float) -> str:
    return f"{int(mins)}:{int(round(mins % 1 * 60)) % 60:02d}"


def need_pts(side: str, line: float, score: float) -> float:
    """Over: points still needed to win (0 or less: already won). Under: points the game can still add and the under still win (negative: already lost)."""
    return (math.floor(line) + 1 - score) if side == "over" else (math.ceil(line) - 1 - score)


def live_prices(lts: dict, kind: str = "g") -> dict | None:
    """The live line and the best price each side has at it: {line, over, under, book_over, book_under, age_s}."""
    lt = (lts or {}).get(kind)
    if not lt or lt.get("line") is None:
        return None
    line = float(lt["line"])
    rows = [b for b in lt.get("books") or [] if b.get("line") == line and (b.get("age_s") is None or b["age_s"] <= 300)]
    out = {"line": line, "age_s": lt.get("age_s"), "over": None, "under": None, "book_over": None, "book_under": None}
    for s in ("over", "under"):
        have = [b for b in rows if b.get(s) is not None]
        if have:
            b = max(have, key=lambda r: dec_of(r[s]))
            out[s], out["book_" + s] = b[s], b.get("book")
    return out


def book_share(over: int | None, under: int | None, side: str) -> float | None:
    if over is None or under is None:
        return None
    a, b = 1 / dec_of(over), 1 / dec_of(under)
    return (a if side == "over" else b) / (a + b)


def trail_add(st: dict, g: dict, now: float) -> None:
    c = float(g.get("clock_seconds") or 0) / 60.0
    per = int(g.get("period") or 1)
    el = (20.0 - c) if per == 1 else (40.0 - c)
    sc = float(g.get("home_pts") or 0) + float(g.get("away_pts") or 0)
    tr = [x for x in (st.get("trail") or []) if x[2] != round(sc) or x[1] != round(el, 2)]
    tr.append([round(now, 1), round(el, 2), round(sc)])
    st["trail"] = tr[-40:]


def pace_text(st: dict, c: dict) -> str:
    sofar = f"{c['score'] / c['elapsed']:.1f} a minute so far" if c["elapsed"] > 0.5 else "too early for a pace"
    tr = [x for x in (st.get("trail") or []) if x[1] <= c["elapsed"] + 1e-6]
    base = None
    for x in tr:
        if c["elapsed"] - x[1] >= 2.0:
            base = x
    if base is None:
        return sofar + "; no earlier reading in this chat yet for the last five minutes (ask again in a few minutes)"
    span = min(5.0, c["elapsed"] - base[1])
    prior = [x for x in tr if c["elapsed"] - x[1] >= span] or [base]
    b = prior[-1]
    d = c["elapsed"] - b[1]
    return sofar + (f", {(c['score'] - b[2]) / d:.1f} a minute over the last {d:.0f} minutes" if d > 0 else "")


def fouls_text(g: dict, c: dict) -> str:
    hf, af = g.get("home_fouls_half"), g.get("away_fouls_half")
    if hf is None or af is None:
        return ""
    k = int(g.get("bonus_teams") or 0)
    w = bool(g.get("women"))
    return (f"Team fouls this {'quarter' if w else 'half'}: {g.get('home')} {hf}, {g.get('away')} {af}; " + ("both teams are in the bonus." if k >= 2 else "one team is in the bonus." if k == 1 else f"neither team is in the bonus yet ({5 if w else 7} fouls puts a team there)."))


def lead_text(g: dict) -> str:
    h, a = float(g.get("home_pts") or 0), float(g.get("away_pts") or 0)
    if h == a:
        return "Tied."
    lead, trail, n = (g.get("home"), g.get("away"), h - a) if h > a else (g.get("away"), g.get("home"), a - h)
    return f"{lead} leads by {n:g}."


def call_for(c: dict, px: dict | None, g: dict, now_quiet: float | None = None) -> tuple[str, str]:
    """(call, reason): nocall (table and book disagree; leans are switched off) / pass / wait; lean only when LEANS_ENABLED."""
    if not px:
        return "wait", "I have no live book line for this game, so there is nothing to compare the table against. Type the line you see ('total 162.5 -110/-120')."
    if px.get("age_s") is not None and px["age_s"] > FRESH_LINE_S:
        return "wait", f"The line I have is {age_txt(px['age_s'])} old" + (" (probably the pregame line)" if px['age_s'] > 900 else "") + ". Type what your screen shows and I'll use it."
    best = None
    for s in ("over", "under"):
        pr = px.get(s)
        if pr is None:
            continue
        p = p_side(c, s, px["line"])
        be = 1 / dec_of(pr)
        if best is None or p - be > best[0]:
            best = (p - be, s, p, be, pr)
    if best is None:
        return "wait", "I have the line but no prices for it."
    edge, s, p, be, pr = best
    pb = book_share(px.get("over"), px.get("under"), s)
    need = need_pts(s, px["line"], c["score"])
    why = (f"{s.capitalize()} {px['line']:g} needs {need:g} more in {clock_txt(c['gmins'])}, {need / c['gmins']:.1f} a minute; past games at this clock and lead finished about {c['fair']:g}, "
           f"the table says {pct(p)} for the {s} at {fmt_price(pr)}, which needs {pct(be)}" + (f" (the book's own number is {pct(pb)})" if pb is not None else "") + ".")
    need_edge = LEAN_EDGE + (CLOSE_EXTRA if abs(c["margin"]) <= 5 else 0.0)
    pa = anchored(p, pb)
    if pa is not None:
        why += f" The book's number nudged by the table: {pct(pa)}."
    if edge >= need_edge and not LEANS_ENABLED:
        return "nocall", why + f" Our table and the book disagree by {abs(p - (pb if pb is not None else be)) * 100:.0f} points. " + REPLAY_NOTE
    if edge >= need_edge:
        return f"lean {s}", why + (" The edge is against our table's count, not against the book's own number." if pb is not None else "") + (" Close game: the table's close-game chances were off by up to 3 points in the check, so I asked for 2 points more edge." if abs(c["margin"]) <= 5 else "")
    return "pass", why


def anchored(p_table: float, p_book: float | None) -> float | None:
    """The book's chance moved a small way toward the table's (log-odds, weight ANCHOR_B)."""
    if p_book is None:
        return None
    lg = lambda x: math.log(min(.999, max(.001, x)) / (1 - min(.999, max(.001, x))))  # noqa: E731
    return 1 / (1 + math.exp(-(lg(p_book) + ANCHOR_B * (lg(p_table) - lg(p_book)))))


def say_call(call: str, why: str) -> str:
    verb = {"pass": "Pass", "wait": "Wait", "nocall": "No call"}.get(call, "Lean " + call.split()[-1] if call.startswith("lean") else call)
    return f"{verb}: {why} {NOT_PROVEN}"


def bet_key(b: dict) -> tuple:
    return (b.get("kind") or "g", b.get("side"), b.get("line"))


def save_bet(st: dict, bet: dict) -> None:
    if bet.get("price") is None or not bet.get("stake") or bet.get("line") is None or not bet.get("side"):
        return
    row = {k: bet.get(k) for k in ("kind", "side", "line", "price", "stake")}
    row["kind"] = row["kind"] or "g"
    bets = [b for b in st.get("tbets") or [] if bet_key(b) != bet_key(row)]
    bets.append(row)
    st["tbets"] = bets


def pnl(bet: dict, final: float) -> float:
    s, d = float(bet["stake"]), dec_of(bet["price"])
    won = final > bet["line"] if bet["side"] == "over" else final < bet["line"]
    return s * (d - 1) if won else -s


def ranges(c: dict, bets: list[dict], extra_lines: list[float] | None = None) -> list[dict]:
    """Final-total ranges cut at every bet's line (and any extra): [{label, lo, hi, chance, rep}] with rep a final total inside the range."""
    cuts = sorted({float(b["line"]) for b in bets} | set(extra_lines or []))
    out, lo = [], None
    pts = cuts + [None]
    for hi in pts:
        a = 1.0 if lo is None else p_over(c, lo)
        z = 0.0 if hi is None else p_over(c, hi)
        lbl = (f"{math.floor(hi):g} or fewer" if lo is None else f"{math.floor(lo) + 1:g} or more" if hi is None else f"{math.floor(lo) + 1:g} to {math.floor(hi):g}")
        rep = (hi - 1) if lo is None else (lo + 1) if hi is None else (lo + hi) / 2
        out.append({"label": lbl, "chance": max(0.0, a - z), "rep": rep})
        lo = hi
    return out


def table_blocks(c: dict, bets: list[dict], protect: dict | None, stakes=(50, 100)) -> list[str]:
    cuts = [float(protect["line"])] if protect else []
    rs = ranges(c, bets, cuts)
    heads = ["hold alone"] + ([f"+${s} {protect['side']} {protect['line']:g} at {fmt_price(protect['price'])}" for s in stakes] if protect else [])
    lines = ["Final total | chance | " + " | ".join(heads)]
    evs = [0.0] * len(heads)
    wins = [0.0] * len(heads)
    for r in rs:
        row = []
        for i in range(len(heads)):
            allb = list(bets) + ([{**protect, "stake": stakes[i - 1]}] if protect and i else [])
            v = sum(pnl(b, r["rep"]) for b in allb)
            row.append(HG.money(v))
            evs[i] += v * r["chance"]
            wins[i] += r["chance"] if v > 0 else 0
        lines.append(f"{r['label']} | {pct(r['chance'])} | " + " | ".join(row))
    lines.append(("Expected, by the book's number nudged by the table" if c.get("anchor") else "Expected, by our table") + " | | " + " | ".join(HG.money(e) for e in evs))
    lines.append("Chance you end ahead | | " + " | ".join(pct(w) for w in wins))
    return lines


SMALL_TABLE_GAMES = 2500
SMALL_TABLE_CAVEAT = "This table rests on about 1,700 past NBA games (two seasons), and in the check, halves of it differed from what happened by up to 3 points in the middle chances, so treat these chances as a little rough."


def small_table_note(g: dict) -> list[dict]:
    if not g.get("nba"):
        return []
    sp = NT.load_spots(NSPOTS) or {}
    return [{"type": "text", "text": SMALL_TABLE_CAVEAT}] if int(sp.get("games") or 0) < SMALL_TABLE_GAMES else []


def status_blocks(g: dict, st: dict, lts: dict, model: dict | None, now: float) -> list[dict]:
    out = _status_blocks(g, st, lts, model, now)
    return out + (small_table_note(g) if out else [])


def _status_blocks(g: dict, st: dict, lts: dict, model: dict | None, now: float) -> list[dict]:
    bets = st.get("tbets") or []
    c = calc(g, model)
    if isinstance(c, str):
        return [{"type": "text", "text": c}]
    px = live_prices(lts)
    c = with_anchor(c, px)
    anch = bool(c.get("anchor"))
    out = []
    pace = pace_text(st, c)
    tot = 0.0
    for b in bets:
        if b.get("kind", "g") != "g":
            continue
        p = p_side(c, b["side"], b["line"])
        need = need_pts(b["side"], b["line"], c["score"])
        ch = p
        pt = p_side_raw(c, b["side"], b["line"])
        pb = book_share(px.get("over"), px.get("under"), b["side"]) if px and px["line"] == b["line"] else None
        fair = HG.cash_out_fair(b["stake"], b["price"], p)  # same fair number as the exit plan: main chance times payout
        tot += fair if anch else 0.0
        if (need <= 0 and b["side"] == "over") or (need < 0 and b["side"] == "under"):
            line = f"Your ${b['stake']:g} {b['side']} {b['line']:g} at {fmt_price(b['price'])} has already {'won' if b['side'] == 'over' else 'lost'}."
        else:
            line = (f"Your ${b['stake']:g} {b['side']} {b['line']:g} at {fmt_price(b['price'])}: {'needs' if b['side'] == 'over' else 'can afford only'} {need:g} more points in {clock_txt(c['gmins'])}, "
                    f"{need / c['gmins']:.1f} a minute against {pace}. " +
                    (f"Book chance about {chance_range(c, b['side'], b['line'], px)[1]} (the book's own number, nudged a little toward our past-game table); fair cash-out about {cash_text(b['stake'], b['price'], p, pb)}" +
                     " (stake included; an offer well under that gives value away)." if anch else "No live line with both prices, so I show no chance and no fair cash-out for this one."))
        out.append(line)
    if not out:
        return [{"type": "text", "text": "I have no bet saved on this game. Say 'I bet $100 on over 160.5 at -125'."}]
    head = [f"{g.get('away')} {g.get('away_pts')}, {g.get('home')} {g.get('home_pts')}, {period_name(c)} {clock_txt(c['mins'] if not c.get('women') else float(g.get('clock_seconds') or 0) / 60)}. {lead_text(g)} {c['score']:g} points so far.", fouls_text(g, c)]
    blocks = [{"type": "text", "text": " ".join(x for x in head if x)}] + [{"type": "text", "text": o} for o in out]
    # hold / cash out / protect for the biggest bet
    main = max((b for b in bets if b.get("kind", "g") == "g"), key=lambda b: b["stake"])
    pm = p_side(c, main["side"], main["line"])
    who = "the book's number nudged by the table" if anch else "the table alone (no live line with prices)"
    opp_side = "under" if main["side"] == "over" else "over"
    protect = None
    if px and px.get(opp_side) is not None:
        protect = {"side": opp_side, "line": px["line"], "price": px[opp_side]}
    if not anch:
        verdict = "With no live line with both prices I do not say hold or protect. The table below shows what each choice pays."
    elif pm >= 0.80:
        verdict = f"Hold looks stronger: the book-anchored chance for your main bet is about {chance_range(c, main['side'], main['line'], px)[1]}. Protection costs more than it saves unless you need to lock a result."
    elif pm <= 0.30:
        verdict = f"Protect or cut is worth thinking about: the book-anchored chance for your main bet is only about {chance_range(c, main['side'], main['line'], px)[1]}."
    else:
        verdict = f"Between hold and protect: the book-anchored chance for your main bet is about {chance_range(c, main['side'], main['line'], px)[1]}. The table below shows what each choice pays."
    blocks.append({"type": "text", "text": verdict + " " + NOT_PROVEN})
    if protect is None:
        blocks.append({"type": "text", "text": f"I have no live {opp_side} price to build protection from. Type it ('total 162.5 -110/-120') and ask 'protect'."})
    elif not anch:
        blocks.append({"type": "text", "text": f"Protection: the {opp_side} {protect['line']:g} at {fmt_price(protect['price'])}. I show no chance table without a live line with both prices."})
    else:
        blocks.append({"type": "text", "text": f"Protection: the {opp_side} {protect['line']:g} at {fmt_price(protect['price'])}.\n" + "\n".join(table_blocks(c, bets, protect))})
    if len(bets) > 1:
        blocks.append({"type": "text", "text": f"All {len(bets)} bets together, fair cash-out about ${tot:,.0f} against ${sum(b['stake'] for b in bets):,.0f} staked."})
    return blocks


def assess_blocks(g: dict, st: dict, lts: dict, model: dict | None, now: float, kind: str = "g") -> list[dict]:
    out = _assess_blocks(g, st, lts, model, now, kind)
    return out + (small_table_note(g) if out else [])


def _fan_line_text(lt: dict | None, name: str) -> str:
    """Fanatics' own total first; if it has none say so plainly and name the other book (never passed off as Fanatics)."""
    if not lt or lt.get("line") is None:
        return f"No live {name} total in our quotes right now."
    age = lt.get("age_s")
    old = f" It is {age_txt(age)} old and may have moved." if age is not None and age > FRESH_LINE_S else (f" ({age_txt(age)} old)" if age is not None else "")
    book = str(lt.get("book") or "books")
    pr = f"over {fmt_price(lt.get('over'))}, under {fmt_price(lt.get('under'))}"
    if "fanatic" in book.lower():
        return f"Fanatics {name} total {lt['line']:g}: {pr}.{old}"
    return f"Fanatics has no live {name} total in our quotes right now. {book} (not Fanatics) has {lt['line']:g}: {pr}.{old} Check your Fanatics screen."


def _assess_blocks(g: dict, st: dict, lts: dict, model: dict | None, now: float, kind: str = "g") -> list[dict]:
    if g.get("women") or int(g.get("period") or 1) > 2:
        kind = "g"
    score = float(g.get("home_pts") or 0) + float(g.get("away_pts") or 0)
    if kind == "h1" and int(g.get("period") or 1) >= 2:
        return [{"type": "text", "text": f"The first half is over. Ask about the full game, or type what you need ('first half under 68.5 was ...' is already settled by the box score)."}]
    c = calc(g, model, kind)
    if isinstance(c, str):
        return [{"type": "text", "text": c}]
    name = "first-half" if kind == "h1" else "full-game"
    span = "in the half" if kind == "h1" else ""
    px = live_prices(lts, kind)
    c = with_anchor(c, px)
    pace = pace_text(st, c)
    head = (f"{g.get('away')} {g.get('away_pts')}, {g.get('home')} {g.get('home_pts')}, {period_name(c)} {clock_txt(c['mins'] if not c.get('women') else float(g.get('clock_seconds') or 0) / 60)}. {lead_text(g)} "
            f"{c['score']:g} points so far{(' ' + span) if span else ''}, pace {pace}. {fouls_text(g, c)}")
    out = [{"type": "text", "text": head.strip()}]
    out.append({"type": "text", "text": _fan_line_text((lts or {}).get(kind), name)})
    if px:
        for s_ in ("over", "under"):
            need = need_pts(s_, px["line"], c["score"])
            if s_ == "over":
                txt = f"The over {px['line']:g} needs {need:g} more points in {clock_txt(c['gmins'])}: {need / c['gmins']:.1f} a minute."
            else:
                txt = f"The under {px['line']:g} can afford {need:g} more points in {clock_txt(c['gmins'])}: {need / c['gmins']:.1f} a minute."
            if c["elapsed"] > 0.5:
                rate = c["score"] / c["elapsed"]
                r = need / c["gmins"]
                txt += (f" That is {'above' if r > rate else 'below'} the {rate:.1f} a minute so far" +
                        (", so the game has to speed up." if (s_ == "over" and r > rate) else ", which helps the under." if (s_ == "under" and r > rate) else ", so the game has to slow down." if s_ == "under" else ", which helps the over."))
            out.append({"type": "text", "text": txt})
        parts = []
        for s_ in ("over", "under"):
            _, rg = chance_range(c, s_, px["line"], px)
            if rg:
                parts.append(f"{s_} {rg}")
        if parts:
            out.append({"type": "text", "text": f"Book chance at {px['line']:g}: about " + "; ".join(parts) + ". That is the book's own number, nudged a little toward our past-game table. This is not a bet call. " + NOT_PROVEN})
        else:
            out.append({"type": "text", "text": "No live line with both prices, so I show no chance. This is not a bet call."})
    out += [{"type": "text", "text": t} for t in stretch_lines(g, c, px, model)]
    # the blowout-under paragraph is held back until its past-game test result is in (blowout_under_text stays for then)
    return out


def blowout_under_text(c: dict, px: dict | None) -> str | None:
    """Men's game, 20+ lead, about 3 to 7 minutes left, and the total at least 21 above the score: the bench is coming in, so mention the blowout under with what past games did. Never a bet call."""
    if not px or c.get("women") or c.get("kind") != "g" or c.get("period") != 2 or abs(c["margin"]) < 20 or not (3.0 <= c["mins"] <= 7.0) or px["line"] - c["score"] < 21:
        return None
    e = emp(c, px["line"])
    if not e:
        return None
    under = 1 - e["p"]
    return (f"Blowout under: a {abs(c['margin']):g}-point lead with {clock_txt(c['mins'])} left and the total {px['line'] - c['score']:g} above the score is the spot where benches empty. "
            f"Counted from {e['n']:,}+ past games like this, {pct(under)} finished under {px['line']:g}. "
            "In a replay of 114 games from 12-13 to 12-23 with the saved in-play lines, the under in this spot won 67% and returned +19% (range +4% to +32%, positive in both halves of the dates). Those games overlap the ones the rule was found on, and there are fewer than the 150 I asked for. Not confirmed yet.")


def stretch_lines(g: dict, c: dict, px: dict | None, model: dict | None) -> list[str]:
    """One stretch ahead in plain points: three minutes at a slow, the current and a fast pace, and what the live line would then need. No chances, no thresholds."""
    out = []
    rate = c["score"] / c["elapsed"] if c["elapsed"] > 0.5 else None
    if rate and c["gmins"] > 4.5 and (c["mins"] > 4.5 or c.get("women")):
        parts = []
        for name, f in (("a slow", 0.8), ("the current", 1.0), ("a fast", 1.2)):
            add = rate * f * 3
            left = c["gmins"] - 3.0
            txt = f"{name} pace ({rate * f:.1f} a minute) puts about {c['score'] + add:.0f} points on the board with {clock_txt(left)} left"
            if px and left > 0:
                need = (math.floor(px["line"]) + 1) - (c["score"] + add)
                txt += f", and the {px['line']:g} line would then need {max(need, 0):.0f} more ({max(need, 0) / left:.1f} a minute)"
            parts.append(txt)
        out.append("Three minutes ahead: " + "; ".join(parts) + ".")
    return out


CHAT = {
    "assess": r"\b(what about|what do you think|thoughts|how does (?:this|it) look|any (?:play|bet|edge)|what'?s the play|should i (?:bet|take|play)|assess|analy[sz]e|this game)\b",
    "status": r"\b(where are we|where am i|status|how'?s (?:it|my bet|the bet|this)|cash ?out|cash-out|hedge|protect|protection|should i hold|hold or)\b",
}


def chat_intent(text: str, st: dict) -> str | None:
    tl = (text or "").lower()
    has_bets = bool(st.get("tbets"))
    if re.search(CHAT["status"], tl) and has_bets and not re.search(r"\b(?:over|under)\s?\d", tl):
        return "status"
    if re.search(CHAT["assess"], tl) and not re.search(r"\b(?:over|under)\s?\d{2}", tl):
        return "assess"
    if not tl.strip():
        return "assess"
    return None


def women_bet_blocks(g: dict, st: dict, bet: dict, lts: dict, model, now: float) -> list[dict]:
    """A typed women's bet: saved when it has a side, line, price and stake, then the same where-we-stand read as the men's."""
    if bet.get("line") is None or not bet.get("side"):
        return [{"type": "text", "text": "Which total? For example: over 126.5 at -110, $100 (women's games: full-game totals only)."}]
    bet = {**bet, "kind": "g"}
    save_bet(st, bet)
    blocks = status_blocks(g, st, lts, model, now) if any(CH_key(b) == CH_key(bet) for b in st.get("tbets") or []) else assess_blocks(g, st, lts, model, now)
    if not any(CH_key(b) == CH_key(bet) for b in st.get("tbets") or []):
        blocks.append({"type": "text", "text": "Tell me your price and stake ('over 126.5 at -110, $100') and I will save the bet and show points needed, chance, cash-out and protection."})
    return blocks


CH_key = bet_key
