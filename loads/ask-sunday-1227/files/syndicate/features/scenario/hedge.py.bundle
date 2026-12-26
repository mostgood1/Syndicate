"""Hedge and cash-out arithmetic for one live bet. Pure arithmetic on the stake, the two prices and a chance: no model, no network.

Rules (measured on a lost live under, 2026-12-25): the chance used starts from the live line, so when our own estimate is higher than the books' number the
books' number is used for hold, hedge and cash-out advice; and a hedge that locks a profit or a break-even exit is recommended at no less than half size,
and that advice is not reversed unless the score or the price changed."""
from __future__ import annotations


def dec_of(american: float) -> float:
    return 1 + american / 100 if american > 0 else 1 + 100 / -american


def american_of_dec(dec: float) -> int:
    return round((dec - 1) * 100) if dec >= 2 else round(-100 / (dec - 1))


def money(x: float) -> str:
    return f"{'+' if x >= 0 else '-'}${abs(x):,.0f}"


def usable_chance(ours: float | None, books: float | None) -> float | None:
    """Our chance, but never above the books' own number for this bet."""
    if ours is None:
        return books
    if books is None:
        return ours
    return min(ours, books)


def even_out_price(bet_price: float) -> int:
    """The opposite price at which hedging the full amount leaves exactly zero either way: +125 against a -125 bet."""
    d = dec_of(bet_price)
    return american_of_dec(d / (d - 1))


def hedge_numbers(stake: float, bet_price: float, opp_price: float, fraction: float = 1.0) -> dict:
    """Payoffs after laying `fraction` of the full hedge on the opposite side. Full hedge H = stake * dec_bet / dec_opp makes both outcomes equal."""
    db, do = dec_of(bet_price), dec_of(opp_price)
    full = stake * db / do
    h = full * fraction
    if_bet_wins = stake * (db - 1) - h
    if_hedge_wins = h * (do - 1) - stake
    return {"hedge_stake": h, "full_hedge_stake": full, "if_bet_wins": if_bet_wins, "if_hedge_wins": if_hedge_wins}


def middle_numbers(stake: float, bet_price: float, opp_price: float) -> dict:
    """Both bets win (the total lands between the two lines): the original profit plus the full-size hedge's profit. Only one loses otherwise."""
    h = hedge_numbers(stake, bet_price, opp_price)
    do = dec_of(opp_price)
    return {"both_win": stake * (dec_of(bet_price) - 1) + h["full_hedge_stake"] * (do - 1), "one_wins": h["if_bet_wins"], "hedge_stake": h["full_hedge_stake"]}


def cash_out_fair(stake: float, bet_price: float, chance: float) -> float:
    """What the bet is worth now, stake included: chance x the full payout."""
    return chance * stake * dec_of(bet_price)


def advise(stake: float, bet_price: float, chance: float, opp_price: float | None, previous: dict | None = None, key: tuple | None = None) -> dict:
    """One recommendation. `previous` is the last one given with its `key` (score, opposite price); the same key keeps the same advice."""
    if previous and key is not None and previous.get("key") == key:
        return previous
    fair = cash_out_fair(stake, bet_price, chance)
    out: dict = {"key": key, "fair": fair, "action": "hold", "fraction": 0.0, "text": ""}
    if opp_price is None:
        out["text"] = f"Hold unless you can get the other side at {money_price(even_out_price(bet_price))} or better; a cash-out below about ${fair:,.0f} is a bad sell."
        return out
    full = hedge_numbers(stake, bet_price, opp_price)
    locked = min(full["if_bet_wins"], full["if_hedge_wins"])
    if locked >= -0.5:
        out.update(action="hedge", fraction=1.0)
        out["text"] = (f"Hedge: ${full['full_hedge_stake']:,.0f} on the other side at {money_price(opp_price)} locks {money(locked)} whichever way it lands. "
                       f"At least half of it ({'$' + format(full['full_hedge_stake'] / 2, ',.0f')}) is worth taking now.")
    else:
        be = even_out_price(bet_price)
        out["text"] = (f"At {money_price(opp_price)} the other side does not get you out even (that takes {money_price(be)} or better): a full hedge locks {money(locked)}. "
                       f"Your bet is worth about ${fair:,.0f} now, so {'hold' if chance * dec_of(bet_price) >= 1 else 'a cash-out near that is fair'}.")
    return out


def money_price(p: float) -> str:
    return f"+{int(p)}" if p > 0 else str(int(p))


def line_gap(bet_side: str, bet_line: float, hedge_line: float) -> int:
    """Whole-number results on which BOTH a bet on `bet_side` at `bet_line` and its hedge on the opposite side at `hedge_line` lose. 0 means no gap.
    Over 18.5 with under 17.5 loses both on exactly 18; over 18.5 with under 19.5 loses never and wins both on 19 (a middle)."""
    over_line, under_line = (bet_line, hedge_line) if bet_side == "over" else (hedge_line, bet_line)
    # an over loses on x < over_line, an under on x > under_line (equal is a push, which is not a loss)
    return sum(1 for x in range(0, 400) if x < over_line and x > under_line)


def same_line_hedge(bet_side: str, bet_line: float) -> dict:
    """The only hedge line suggested: the opposite side at the SAME line, which leaves no gap."""
    return {"side": "under" if bet_side == "over" else "over", "line": bet_line}


def lock_in_table(stake: float, ticket_dec: float, chance: float, opp_prices: tuple[int, ...] = (-110, -130, -150)) -> dict:
    """One ticket leg left: the fair cash-out and, at each opposite price, the exact hedge stake and what it locks. Ticket decimal includes any boost."""
    bet_price = american_of_dec(ticket_dec)
    rows = []
    for op in opp_prices:
        h = hedge_numbers(stake, bet_price, op)
        rows.append({"opp": op, "hedge": h["full_hedge_stake"], "locks": min(h["if_bet_wins"], h["if_hedge_wins"]), "if_win": h["if_bet_wins"], "if_lose": h["if_hedge_wins"]})
    return {"fair": cash_out_fair(stake, bet_price, chance), "rows": rows, "payout": stake * ticket_dec}
