"""The 'Your bet' rows on Ask's live college card: four short labelled rows (chance, what it needs against the pace, fair cash-out, hedge) plus the longer detail lines.
A PREVIEW: nothing here is saved or logged. Pure given (game, live lines, model); display only, never a bet call. The only chance shown is anchored to the live book prices."""
from __future__ import annotations

import re

from syndicate.features.scenario import hedge as HG
from syndicate.features.scenario import ncaab_chat as CH
from syndicate.features.scenario import ncaab_talk as NC
from syndicate.features.scenario.live_nba_talk import dec_of, fmt_price, pct

DROP = re.compile(r"^(Saved:|Tell me your price and stake|Which total\?)")


def _opp_price(lt: dict | None, line: float, side: str):
    oth = "over" if side == "under" else "under"
    rows = [b for b in NC.book_rows(lt, line) if b.get(oth) is not None]
    fan = next((b for b in rows if NC._is_fanatics(b)), None)
    if fan:
        return fan[oth], "Fanatics"
    if rows:
        b = max(rows, key=lambda r: dec_of(r[oth]))
        return b[oth], f"{b['book']} (not Fanatics)"
    return None, None


def rows(g: dict, lts: dict, model: dict | None, seg: str, side: str, line: float, price: int | None, stake: float | None, now: float) -> dict:
    kind = "h1" if seg == "h1" else "g"
    out: list[dict] = []
    c = CH.calc(g, model, kind)
    if isinstance(c, str):
        return {"rows": [{"label": "Chance", "text": c}], "details": []}
    px = CH.live_prices(lts, kind)
    c = CH.with_anchor(c, px)
    from syndicate.features.scenario import our_read as OR
    out.append({"label": "Based on", "text": OR.basis(g, None, now)})
    # chance
    pa, rg = CH.chance_range(c, side, line, px)
    pb = CH.book_share(px.get("over"), px.get("under"), side) if px and px.get("line") == line else None
    if rg:
        txt = f"about {rg} for the {side} {line:g} (the book's own number, nudged a little toward our past-game table; not a bet call)."
        if price is not None:
            txt += f" Your price {fmt_price(price)} needs {pct(1 / dec_of(price))}."
        lt = (lts or {}).get(kind) or {}
        age = lt.get("age_s")
        if age is not None and age > CH.FRESH_LINE_S:
            txt += f" The line is {CH.age_txt(age)} old and may have moved."
        out.append({"label": "Chance", "text": txt})
    else:
        out.append({"label": "Chance", "text": "none shown: no live line with both prices, and our table by itself is not good enough to price one."})
    # price check BEFORE betting: the price's break-even against the books' own chance range (price only; not a bet call)
    if rg and price is not None:
        be = 1 / dec_of(price)
        vals = [pa] + ([pb] if pb is not None else [])
        lo_p, hi_p = min(vals), max(vals)
        if be <= lo_p - 0.01:
            word = "Take on price: this price is better than the books' own number"
        elif be >= hi_p + 0.01:
            word = "Pass on price: this price is worse than the books' own number"
        else:
            word = "About the books' own price: no price edge either way"
        out.append({"label": "Price check", "text": f"{word} (the price needs {pct(be)}; the chance above is {rg}, the books' own number nudged a little toward our past-game table, which has not been shown to beat the books). This is the price only, not a call on the game; the pace read above says how the game is going."})
    # what it needs against the pace
    need = CH.need_pts(side, line, c["score"])
    if (need <= 0 and side == "over") or (need < 0 and side == "under"):
        out.append({"label": "Needs", "text": f"this {side} has already {'won' if side == 'over' else 'lost'} on points so far."})
    else:
        r = need / c["gmins"]
        t = f"{need:g} more points in {CH.clock_txt(c['gmins'])}: {r:.1f} a minute" if side == "over" else f"it can afford {need:g} more points in {CH.clock_txt(c['gmins'])}: {r:.1f} a minute"
        if c["elapsed"] > 0.5:
            t += f", against {c['score'] / c['elapsed']:.1f} so far."
        out.append({"label": "Needs", "text": t})
    # cash-out and hedge need a stake and a price
    if not stake or price is None:
        out.append({"label": "Fair cash-out", "text": "pick a stake to see it."})
        out.append({"label": "Hedge", "text": "pick a stake to see it."})
    else:
        out.append({"label": "Fair cash-out", "text": (f"about {CH.cash_text(stake, price, pa, pb)} (stake included; an offer well under that gives value away)." if pa is not None else "not given without live book prices.")})
        opp, who = _opp_price((lts or {}).get(kind), line, side)
        oth = "over" if side == "under" else "under"
        if opp is None:
            out.append({"label": "Hedge", "text": f"no live {oth} price at {line:g} to hedge with."})
        else:
            full = HG.hedge_numbers(stake, price, opp)
            out.append({"label": "Hedge", "text": f"${full['hedge_stake']:,.0f} on the {oth} {line:g} at {fmt_price(opp)} ({who}) locks {HG.money(full['if_bet_wins'])} either way if the prices hold."})
    # the longer lines, from the same engine, minus the repeated score line and anything that is not detail
    word = "first half " if seg == "h1" else "full game "
    names = f"{g.get('away')} {g.get('home')}"
    said = f"{names} I bet " + (f"${stake:g} on " if stake else "on ") + f"{word}{side} {line:g}" + (f" at {fmt_price(price)}" if price is not None else "")
    r = NC.reply(said, None, g, lts, model, now)
    det = [b["text"] for b in r.get("blocks", []) if b.get("type") == "text"]
    det = [t for t in det[1:] if not DROP.match(t)]
    # the number an open bet needs most: points the line allows from here against the points that normally still come (past games at this clock and lead; checked only on second-half men's full games)
    room = round(float(line) - float(c["score"]), 1)
    checked = kind == "g" and c.get("period") == 2 and not g.get("women")
    return {"rows": out, "details": det, "score": c["score"], "points_to_line": room, "to_go": round(float(c["to_go"]), 1), "to_go_n": c.get("n"), "to_go_checked": bool(checked),
            "to_go_label": "points normally still to come from here, past games at this clock and lead" + ("" if checked else " (this table has not been checked in this spot: a number, not a verdict)")}
