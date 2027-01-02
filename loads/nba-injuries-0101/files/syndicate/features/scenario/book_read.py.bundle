"""The books' view of one live total or spread, for Ask's college card and any other sport's card: the middle number across the sportsbooks that are posting it now, how many
books and how old, the best number for each side, what the middle needs against the pace so far, and the Fanatics number to look for. Pure and display only: it reads
rows the card already has, calls no network and no book, and never uses Kalshi or Polymarket. It claims no edge: it is the books' own view plus arithmetic on the score.
A chance built on quotes older than OLD_S is not shown: the numbers are shown and marked old."""
from __future__ import annotations

import statistics

from syndicate.features.scenario import ncaab_chat as CH
from syndicate.features.scenario.live_nba_talk import dec_of, fmt_price

OLD_S = 180                     # a quote we last checked longer ago than this is "old": shown, never turned into a chance
BE_110 = 1 / dec_of(-110)       # the break-even of a -110 price
EXCHANGES = ("kalshi", "polymarket", "novig", "prophetx")
NEVER_LEAD = ("mybookie",)      # not a book Amyn bets at (2026-12-31): shown in the list, never the best number or the Fanatics-vs-middle lead. Used for hockey only


def _age(r) -> float | None:
    a = r.get("seen_age_s")
    return a if a is not None else r.get("age_s")


def _ok(r) -> bool:
    return not any(x in str(r.get("book") or "").lower() for x in EXCHANGES)


def _fmt(x) -> str:
    return f"{x:g}"


def _ago(s) -> str:
    if s is None:
        return "age unknown"
    return f"{round(s)} s old" if s < 100 else f"{round(s / 60)} min old"


def _plural(n: int, w: str) -> str:
    return f"{n} {w}{'s' if n != 1 else ''}"


def total_read(rows: list[dict], g: dict | None, kind: str, model: dict | None, minutes_left: float | None, elapsed_min: float | None, score: float, fan: dict | None, unit: str = "point") -> dict | None:
    """rows: the card's book rows for one total ({book, fanatics, line, over, under, age_s, seen_age_s, gone}). g, model, kind feed the table that turns a line into a chance."""
    live = [r for r in rows if r.get("line") is not None and not r.get("gone") and _ok(r)]
    if not live:
        return None
    fresh = [r for r in live if _age(r) is not None and _age(r) <= OLD_S]
    use = fresh or live
    old = not fresh
    lines = [float(r["line"]) for r in use]
    mid = float(statistics.median(lines))
    oldest = max((_age(r) or 0) for r in use)
    n = len(use)
    out: dict = {"n": n, "old": old, "oldest_s": oldest, "middle": mid, "low": min(lines), "high": max(lines), "fresh_limit_s": OLD_S, "lines": []}
    L = out["lines"]
    spread = f" (they range {_fmt(min(lines))} to {_fmt(max(lines))})" if min(lines) != max(lines) else ""
    if old:
        L.append(f"Every quote here is older than {OLD_S // 60} minutes, so no chance is shown. The books last had the total at about {_fmt(mid)} ({_plural(n, 'book')}, oldest {_ago(oldest)}){spread}.")
    else:
        L.append(f"The books' middle number is {_fmt(mid)} ({_plural(n, 'book')}, oldest check {_ago(oldest)}){spread}.")
    near = [r for r in use if abs(float(r["line"]) - mid) <= 0.5 and r.get("over") is not None and r.get("under") is not None]
    pov = [CH.book_share(r["over"], r["under"], "over") for r in near]
    if pov and not old:
        lo, hi = min(pov), max(pov)
        out["p_over_mid"] = [round(lo, 3), round(hi, 3)]
        rng = f"{round(lo * 100)}%" if round(lo * 100) == round(hi * 100) else f"{round(lo * 100)}% to {round(hi * 100)}%"
        L.append(f"At about that number the books' own no-vig chance of the over is {rng} (from {_plural(len(near), 'book')} near it; the books' view, not ours).")
    if minutes_left and minutes_left > 0:
        need = mid - score
        out["needs_pts"] = round(need, 1)
        if need <= 0:
            L.append(f"The middle number ({_fmt(mid)}) is already reached on {unit}s.")
        else:
            rate = need / minutes_left
            out["needs_per_min"] = round(rate, 2)
            t = f"To reach {_fmt(mid)} it needs {need:g} more {unit}s in {CH.clock_txt(minutes_left)}: {rate:.1f} a minute"
            if elapsed_min and elapsed_min >= 2:
                pace = score / elapsed_min
                out["pace_so_far"] = round(pace, 2)
                t += f", against {pace:.1f} so far."
                ratio = rate / pace if pace > 0 else None
                if ratio is not None:
                    if ratio > 1.05:
                        t += " So the books are assuming the game speeds up from here."
                        out["assumes"] = "speed up"
                    elif ratio < 0.95:
                        t += " So the books are assuming the game slows down from here."
                        out["assumes"] = "slow down"
                    else:
                        t += " So the books are assuming about the pace so far."
                        out["assumes"] = "same"
            else:
                t += "."
            L.append(t)
    hockey = unit == "goal"
    if hockey:
        # HOCKEY (2026-12-31, coordinator): the best over and under come only from books AT THE MAIN NUMBER; another number is an "alternate line". The main number is the rail's rule (display
        # `live_rail`, "alternate line, main is N"): Fanatics' line, else DraftKings', else the books' middle. MyBookie never leads.
        fan_ok = fan is not None and fan.get("line") is not None and not fan.get("gone")
        dk = next((r for r in use if "draftking" in str(r.get("book") or "").lower()), None)
        main = float(fan["line"]) if fan_ok else (float(dk["line"]) if dk is not None else mid)
        out["main_line"] = main
        leadable = [r for r in use if not any(x in str(r.get("book") or "").lower() for x in NEVER_LEAD)]
        pool = [r for r in leadable if float(r["line"]) == main]
        alts = [r for r in leadable if float(r["line"]) != main]
        out["alternate_lines"] = [{"book": r["book"], "line": float(r["line"]), "over": r.get("over"), "under": r.get("under")} for r in alts]
    else:
        pool = use
    ov = [r for r in pool if r.get("over") is not None]
    un = [r for r in pool if r.get("under") is not None]
    best = {}
    if ov:
        r = min(ov, key=lambda x: (float(x["line"]), -dec_of(x["over"])))
        best["over"] = {"book": r["book"], "line": float(r["line"]), "price": r["over"], "from_middle": round(float(r["line"]) - mid, 1), "fanatics": bool(r.get("fanatics"))}
    if un:
        r = max(un, key=lambda x: (float(x["line"]), dec_of(x["under"])))
        best["under"] = {"book": r["book"], "line": float(r["line"]), "price": r["under"], "from_middle": round(float(r["line"]) - mid, 1), "fanatics": bool(r.get("fanatics"))}
    out["best"] = best
    for side in ("over", "under"):
        b = best.get(side)
        if b:
            d = b["from_middle"]
            where = "at the middle" if d == 0 else f"{abs(d):g} {unit}{'s' if abs(d) != 1 else ''} {'below' if d < 0 else 'above'} the middle"
            L.append(f"Best {side}: {side} {_fmt(b['line'])} at {fmt_price(b['price'])} ({'Fanatics' if b['fanatics'] else b['book'] + ', not Fanatics'}), {where}.")
    if hockey and out.get("alternate_lines"):
        alt_txt = "; ".join(f"{a['book']} {_fmt(a['line'])} (over {fmt_price(a['over']) if a.get('over') is not None else '-'}, under {fmt_price(a['under']) if a.get('under') is not None else '-'})" for a in out["alternate_lines"])
        L.append(f"Alternate line, main is {_fmt(out['main_line'])}: {alt_txt}. Not a like-for-like price.")
    look = _look_for(use, mid, g, kind, model, old)
    out["look_for"] = look
    L.extend(look.get("lines", []))
    if fan and fan.get("line") is not None and not fan.get("gone"):
        d = float(fan["line"]) - mid
        fa = _age(fan)
        out["fanatics_vs_middle"] = round(d, 1)
        tail = "" if fa is None or fa <= OLD_S else f" (that Fanatics quote is {_ago(fa)}: check the app)"
        L.append(f"Fanatics has {_fmt(fan['line'])}, " + ("right on the middle" if d == 0 else f"{abs(d):g} {unit}{'s' if abs(d) != 1 else ''} {'below' if d < 0 else 'above'} the middle") + tail + ".")
    return out


def _look_for(use: list[dict], mid: float, g: dict | None, kind: str, model: dict | None, old: bool) -> dict:
    """'Under at 73.5 or higher, -110 or better': the lines where the books' view (nudged by our past-game table when it can price the spot) beats a -110 price."""
    out: dict = {"lines": []}
    if old:
        return out
    # the past-game table has been checked only on second-half full-game spots; first-half states and the women's game use the books' middle alone until their tables pass a held-out check
    c = CH.calc(g, model, kind) if (g and kind == "g" and int(g.get("period") or 0) == 2 and not g.get("women")) else "table not checked for this spot"
    cand = [r for r in use if r.get("over") is not None and r.get("under") is not None]
    px = None
    if cand:
        r = min(cand, key=lambda x: (abs(float(x["line"]) - mid), x["book"]))
        px = {"line": float(r["line"]), "over": r["over"], "under": r["under"]}
    if isinstance(c, dict) and px:
        c = CH.with_anchor(c, px)
        if c.get("anchor"):
            grid = sorted({round((mid + k * 0.5) * 2) / 2 for k in range(-16, 17)})
            u = next((x for x in grid if CH.p_side(c, "under", x) >= BE_110), None)
            o = next((x for x in reversed(grid) if CH.p_side(c, "over", x) >= BE_110), None)
            parts = []
            if u is not None:
                out["under_at"] = u
                parts.append(f"under {_fmt(u)} or higher at -110 or better")
            if o is not None:
                out["over_at"] = o
                parts.append(f"over {_fmt(o)} or lower at -110 or better")
            if parts:
                out["lines"].append("Fanatics number to look for: " + "; ".join(parts) + ". At those numbers the books' view (nudged a little by our past-game table) is at or above -110's break-even. Not a bet call.")
                return out
    out["lines"].append(f"Fanatics number to look for: the middle, {_fmt(mid)}. Under {_fmt(mid)} or higher, or over {_fmt(mid)} or lower, at -110 or better is at least as good as the books' middle. Not a bet call.")
    return out


def spread_read(rows: list[dict], home: str, away: str, margin: float, minutes_left: float | None, fan: dict | None) -> dict | None:
    """rows: the card's spread rows ({book, fanatics, home_line, home_price, away_price, age_s, seen_age_s, gone}). Arithmetic and the books' own no-vig share at the middle only."""
    live = [r for r in rows if r.get("home_line") is not None and not r.get("gone") and _ok(r)]
    if not live:
        return None
    fresh = [r for r in live if _age(r) is not None and _age(r) <= OLD_S]
    use = fresh or live
    old = not fresh
    hl = [float(r["home_line"]) for r in use]
    mid = float(statistics.median(hl))
    n = len(use)
    oldest = max((_age(r) or 0) for r in use)
    out: dict = {"n": n, "old": old, "oldest_s": oldest, "middle_home": mid, "lines": []}
    L = out["lines"]
    rng = f" (they range {home} {min(hl):+g} to {max(hl):+g})" if min(hl) != max(hl) else ""
    if old:
        L.append(f"Every quote here is older than {OLD_S // 60} minutes, so no chance is shown. The books last had {home} at about {mid:+g} ({_plural(n, 'book')}, oldest {_ago(oldest)}){rng}.")
    else:
        L.append(f"The books' middle is {home} {mid:+g}, {away} {-mid:+g} ({_plural(n, 'book')}, oldest check {_ago(oldest)}){rng}.")
    near = [r for r in use if abs(float(r["home_line"]) - mid) <= 0.5 and r.get("home_price") is not None and r.get("away_price") is not None]
    ph = [CH.book_share(r["home_price"], r["away_price"], "over") for r in near]
    if ph and not old:
        lo, hi = min(ph), max(ph)
        out["p_home_mid"] = [round(lo, 3), round(hi, 3)]
        t = f"{round(lo * 100)}%" if round(lo * 100) == round(hi * 100) else f"{round(lo * 100)}% to {round(hi * 100)}%"
        L.append(f"At about that number the books' own no-vig chance that {home} cover is {t} (the books' view, not ours).")
    cushion = margin + mid
    if cushion > 0:
        L.append(f"{home} {mid:+g} is covering right now by {cushion:g}.")
    elif cushion < 0:
        t = f"{home} {mid:+g} is short by {-cushion:g}: it needs to outscore {away} by more than {-cushion:g} over the rest"
        if minutes_left and minutes_left > 0:
            t += f" ({-cushion / minutes_left:.1f} net points a minute for {CH.clock_txt(minutes_left)})"
        L.append(t + ".")
    else:
        L.append(f"{home} {mid:+g} is exactly on the number right now (a push).")
    hb = max(use, key=lambda r: (float(r["home_line"]), dec_of(r["home_price"]) if r.get("home_price") is not None else 0))
    ab = min(use, key=lambda r: (float(r["home_line"]), -(dec_of(r["away_price"]) if r.get("away_price") is not None else 0)))
    out["best"] = {"home": {"book": hb["book"], "line": float(hb["home_line"]), "price": hb.get("home_price")}, "away": {"book": ab["book"], "line": -float(ab["home_line"]), "price": ab.get("away_price")}}
    for team, b, d in ((home, out["best"]["home"], float(hb["home_line"]) - mid), (away, out["best"]["away"], -(float(ab["home_line"]) - mid))):
        word = "at the middle" if d == 0 else f"{abs(d):g} point{'s' if abs(d) != 1 else ''} {'better' if d > 0 else 'worse'} than the middle"
        L.append(f"Best for {team}: {b['line']:+g} at {fmt_price(b['price'])} ({b['book']}), {word}.")
    L.append(f"Fanatics number to look for: {home} {mid:+g} or better, or {away} {-mid:+g} or better, at -110 or better is at least as good as the books' middle. Not a bet call.")
    if fan and fan.get("home_line") is not None and not fan.get("gone"):
        d = float(fan["home_line"]) - mid
        fa = _age(fan)
        out["fanatics_vs_middle"] = round(d, 1)
        tail = "" if fa is None or fa <= OLD_S else f" (that Fanatics quote is {_ago(fa)}: check the app)"
        L.append(f"Fanatics has {home} {float(fan['home_line']):+g}, " + ("right on the middle" if d == 0 else f"{abs(d):g} point{'s' if abs(d) != 1 else ''} {'better' if d > 0 else 'worse'} for {home} than the middle") + tail + ".")
    return out
