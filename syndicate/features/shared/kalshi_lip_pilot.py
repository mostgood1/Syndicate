"""Kalshi liquidity-reward (LIP) maker pilot -- behind `SYNDICATE_KALSHI_LIP_PILOT` (lane portfolio-monitor, F24).

WHY. Study S8 (`.syndicate/findings_2026-11-20_s8_lip_shadow.md`, lane s8-lip-shadow, CLOSED GOAL MET) shadowed
two-sided resting bids at the reward reference price on Kalshi's `liquidity` incentive programs (non-sports
markets) and PASSED both pre-registered looks: net $161.8/day [$46.0, $317.3] on a $2,500 book over 5.15 days.
User 2026-12-14 ("go on the portfolio S8", relayed by the coordinator): build the capped $500 pilot, default-off,
for the 12-22 betting-change window; the user's LOAD YES is still needed that night.

WHAT IT DOES, each tick (about 60 s, `scripts/run_kalshi_lip_pilot.py`):
  * the day's book: the active `liquidity` programs with >= 6 h left, scored by S8's own static rule
    (`scripts/s8_lip_shadow.static_entry`) at S contracts a side, greedy by $/day per $ of resting capital until
    the CAP less the inventory already held is used;
  * per market and leg, ONE resting post-only bid at that side's reference price (S8's quote), expiring at
    `now + EXPIRY_MINUTES` (or the program's end, whichever is first). A bid whose price moved, or that is within
    `REPOST_MINUTES` of expiry, is cancelled and re-posted. If this loop dies, every order is gone within
    EXPIRY_MINUTES with no cancel of ours needed;
  * at most MAX_FILLS_PER_SIDE fills per side per market per Central day (S8's cap); after that the side rests
    nothing for the day. Filled contracts are held to settlement (S8's markout).

WHAT IT NEVER DOES.
  * Take. Every order is `post_only`: the venue refuses one that would cross. So the maker-only pause
    (`live_maker_only`, takers refused since 12-11) neither blocks nor is weakened by it.
  * Touch the sports book. No row in `execution_ledger` (repricing would flood its 3,000-row cap and the scale-up
    gate's counts); its own state document instead. Its `client_order_id`s start `lip-`, which reconcile reads as
    `foreign_client` (not our key shape), never as a lost ledger row.
  * Exceed the CAP. `SYNDICATE_KALSHI_LIP_PILOT_CAPITAL_DOLLARS` (default 500, CEILING 500, the env cannot raise
    it). Capital in use = cost of every resting order (both legs counted in full, the conservative reading) + cost
    of every filled contract not yet settled. Checked before every post; a post that would cross it is not sent.

MODES (re-read every tick):
  absent / anything else  OFF: the job returns at once and sends no request.
  `shadow`                public GETs only: logs `LIP_PILOT WOULD_POST` / `WOULD_CANCEL` and writes its state with
                          `mode=shadow`. Places nothing, needs no credentials. NOT a betting change.
  `live`                  posts, but only while `execution_mode() == live` and `live_execution_armed()`. Disarmed
                          (ARMED=0 or the kill switch) -> every resting pilot order is cancelled and nothing posts.
                          A betting change: loads only in a betting-change window on the user's LOAD YES.

KEPT APART FROM THE SPORTS BOOK (coordinator 2026-12-14: no subaccount; the code keeps them apart):
  * `venue_balances.read_venue_balances` takes the unused part of the cap (cap - what the pilot holds) off the
    Kalshi row and the pilot's shard while `live`, so sports sizing never counts money the pilot re-posts;
  * KILL, latched: each live tick reads the VENUE's open `lip-` orders; resting + unsettled fills over the cap, or
    our own tracked holdings over it, cancels everything and posts nothing until a person clears `killed` in
    `<data root>/reports/intelligence/kalshi_lip_pilot/state.json`. Line: `LIP_PILOT KILLED reason=...`.

REWARDS ARE TRADING CREDIT (user 2026-12-14, "i believe its just trading credit"): the +7 d read values them as
credit, not cash, beside the fill P&L.

Log lines are all `[kalshi_lip_pilot] LIP_PILOT <WHAT> ...`, one `TICK` summary a tick.
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import json
import os
import secrets
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

SWITCH = "SYNDICATE_KALSHI_LIP_PILOT"
CAP_ENV = "SYNDICATE_KALSHI_LIP_PILOT_CAPITAL_DOLLARS"
SIZE_ENV = "SYNDICATE_KALSHI_LIP_PILOT_CONTRACTS"
CAP_DEFAULT = 500.0
CAP_CEILING = 500.0
SIZE_DEFAULT = 100
SIZE_CEILING = 100
MAX_FILLS_PER_SIDE = 3
EXPIRY_MINUTES = 20.0
REPOST_MINUTES = 5.0
MIN_HOURS_LEFT = 6.0
PREFILTER_PROGRAMS = 300   # books read for the richest N programs only (a full read is ~5,500 GETs)
CLIENT_PREFIX = "lip-"
CST = _dt.timezone(_dt.timedelta(hours=-6))
LEGS = ("yes", "no")


def mode() -> str:
    raw = str(os.environ.get(SWITCH) or "").strip().lower()
    return raw if raw in ("shadow", "live") else "off"


def _bounded(env: str, default: float, ceiling: float) -> float:
    try:
        value = float(str(os.environ.get(env) or "").strip())
    except ValueError:
        return default
    if value != value or value <= 0:  # NaN or non-positive
        return default
    return min(value, ceiling)


def capital_cap() -> float:
    return _bounded(CAP_ENV, CAP_DEFAULT, CAP_CEILING)


def contracts_per_side() -> int:
    return int(_bounded(SIZE_ENV, SIZE_DEFAULT, SIZE_CEILING))


def central_day(now: _dt.datetime) -> str:
    return now.astimezone(CST).date().isoformat()


def _ts(value: Any) -> _dt.datetime | None:
    if not value:
        return None
    try:
        return _dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------------ pure decision core
@dataclasses.dataclass(frozen=True)
class Quote:
    ticker: str
    leg: str          # "yes" | "no"
    price: float      # dollars, the leg's own price (a NO bid at 0.40 costs 0.40 a contract)
    count: int
    expires_at: _dt.datetime

    @property
    def cost(self) -> float:
        return round(self.price * self.count, 4)


def resting_cost(resting: Sequence[Mapping[str, Any]]) -> float:
    return round(sum(float(o.get("price") or 0) * float(o.get("remaining") or o.get("count") or 0)
                     for o in resting), 4)


def desired_quotes(book: Sequence[Mapping[str, Any]], books: Mapping[str, tuple[Sequence, Sequence]],
                   fills_today: Mapping[tuple[str, str], int], size: int, now: _dt.datetime) -> list[Quote]:
    """One quote per (market, leg) at the leg's CURRENT reference price, unless its fill cap is used up or its
    side of the book is empty. `book` rows carry ticker, target, end (ISO)."""
    from scripts.s8_lip_shadow import reference_price

    out: list[Quote] = []
    for m in book:
        ticker = str(m["ticker"])
        levels = books.get(ticker)
        if not levels:
            continue
        end = _ts(m.get("end")) or (now + _dt.timedelta(hours=1))
        expires = min(now + _dt.timedelta(minutes=EXPIRY_MINUTES), end)
        for leg, side in zip(LEGS, levels):
            if fills_today.get((ticker, leg), 0) >= MAX_FILLS_PER_SIDE:
                continue
            ref = reference_price(side, float(m.get("target") or 0))
            if ref is None or not (0.01 <= ref <= 0.99):
                continue
            out.append(Quote(ticker, leg, round(ref, 4), int(size), expires))
    return out


def plan_tick(desired: Sequence[Quote], resting: Sequence[Mapping[str, Any]], inventory_cost: float, cap: float,
              now: _dt.datetime) -> tuple[list[Quote], list[Mapping[str, Any]], dict[str, float]]:
    """(posts, cancels, capital). An existing order is KEPT when the same (ticker, leg) is still wanted at the same
    price and has more than REPOST_MINUTES left; everything else resting is cancelled. Posts are admitted in order
    while inventory + kept resting + admitted posts stays <= cap; the rest are not sent this tick."""
    want = {(q.ticker, q.leg): q for q in desired}
    keep, cancels = [], []
    for o in resting:
        q = want.get((str(o.get("ticker")), str(o.get("leg"))))
        exp = _ts(o.get("expires_at"))
        fresh = exp is not None and (exp - now).total_seconds() > REPOST_MINUTES * 60
        if q is not None and fresh and abs(float(o.get("price") or 0) - q.price) < 1e-9 \
                and (q.ticker, q.leg) not in {(str(k.get("ticker")), str(k.get("leg"))) for k in keep}:
            keep.append(o)
        else:
            cancels.append(o)
    used = round(inventory_cost + resting_cost(keep), 4)
    held = {(str(o.get("ticker")), str(o.get("leg"))) for o in keep}
    posts = []
    for q in desired:
        if (q.ticker, q.leg) in held:
            continue
        if used + q.cost > cap + 1e-9:
            continue
        posts.append(q)
        used = round(used + q.cost, 4)
    return posts, cancels, {"inventory": round(inventory_cost, 4), "kept_resting": resting_cost(keep),
                            "in_use_after": used, "cap": cap}


def select_book(programs: Sequence[Mapping[str, Any]], books: Mapping[str, tuple[Sequence, Sequence]],
                budget: float, size: int) -> list[dict[str, Any]]:
    """S8's own static score and greedy fill, at this pilot's size and budget."""
    from scripts.s8_lip_shadow import greedy_book, static_entry

    entries = []
    for p in programs:
        t = str(p.get("market_ticker") or "")
        if t not in books:
            continue
        e = static_entry(p, books[t][0], books[t][1], size)
        if e:
            entries.append({**e, "ticker": t, "end": p.get("end_date"), "event": p.get("event_ticker"),
                            "series": p.get("series_ticker"), "program_id": p.get("id")})
    return [dict(e) for e in greedy_book(entries, budget)]


def fills_by_side(orders: Sequence[Mapping[str, Any]], day: str) -> dict[tuple[str, str], int]:
    """Fills today per (ticker, leg): one per pilot order that filled any contracts on that Central day."""
    out: dict[tuple[str, str], int] = {}
    for o in orders:
        if float(o.get("filled") or 0) > 0 and o.get("fill_day") == day:
            k = (str(o.get("ticker")), str(o.get("leg")))
            out[k] = out.get(k, 0) + 1
    return out


def inventory_cost(orders: Sequence[Mapping[str, Any]]) -> float:
    """Cost of filled pilot contracts whose market has not settled."""
    return round(sum(float(o.get("filled") or 0) * float(o.get("price") or 0)
                     for o in orders if float(o.get("filled") or 0) > 0 and not o.get("settled")), 4)


def reserved_dollars() -> tuple[float, str]:
    """(dollars the sports book must not see, the shard to take them from): the cap less what the pilot holds now,
    per its last tick. 0 while killed (everything is cancelled; inventory is already out of the venue balance)."""
    st = load_state()
    if st.get("killed"):
        return 0.0, "0"
    cap = capital_cap()
    in_use = float((st.get("capital") or {}).get("in_use_after") or 0.0)
    return max(0.0, round(cap - in_use, 4)), str(st.get("reserve_shard") or "0")


def new_client_order_id() -> str:
    return CLIENT_PREFIX + secrets.token_hex(8)


def order_body(q: Quote, client_order_id: str, exchange_index: int) -> dict[str, Any]:
    """CreateOrderV2 body, quoted from the YES leg as the venue requires: a YES bid at P is `bid` P; a NO bid at Q
    is `ask` 1-Q. Always post_only, good-till-cancelled with an expiry."""
    from syndicate.features.shared.kalshi_orders import _SUBACCOUNT_OMITTED, _v2_subaccount

    side, price = ("bid", q.price) if q.leg == "yes" else ("ask", round(1.0 - q.price, 4))
    body: dict[str, Any] = {
        "ticker": q.ticker, "client_order_id": client_order_id, "side": side, "count": f"{q.count:.2f}",
        "price": f"{price:.4f}", "time_in_force": "good_till_canceled", "self_trade_prevention_type": "maker",
        "post_only": True, "cancel_order_on_pause": True, "reduce_only": False, "exchange_index": int(exchange_index),
        "expiration_time": int(q.expires_at.timestamp()),
    }
    sub = _v2_subaccount()
    if sub is not _SUBACCOUNT_OMITTED:
        body["subaccount"] = sub
    return body


# ------------------------------------------------------------------------------------------------------- state + I/O
def state_path() -> Path:
    root = Path(os.environ.get("SYNDICATE_DATA_ROOT") or "data")
    return root / "reports" / "intelligence" / "kalshi_lip_pilot" / "state.json"


def load_state() -> dict[str, Any]:
    try:
        payload = json.loads(state_path().read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: Mapping[str, Any]) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


def log(what: str, **fields: Any) -> None:
    print(f"[kalshi_lip_pilot] LIP_PILOT {what} " + " ".join(f"{k}={v}" for k, v in fields.items()), flush=True)


def armed_live() -> bool:
    from syndicate.features.shared.execution_guard import kill_switch_engaged
    from syndicate.features.shared.execution_ledger import execution_mode, live_execution_armed

    if execution_mode() != "live" or not live_execution_armed():
        return False
    return not bool(kill_switch_engaged().get("engaged"))


@dataclasses.dataclass
class Venue:
    """The pilot's only venue calls; injected in tests. `get` is a PUBLIC GET; the rest need credentials."""
    get: Callable[[str, Mapping[str, Any] | None], Mapping[str, Any]]
    post: Callable[[dict[str, Any]], Mapping[str, Any]] | None = None
    cancel: Callable[[str, int | None, str], Mapping[str, Any]] | None = None
    read_order: Callable[[str], Mapping[str, Any]] | None = None
    list_orders: Callable[[], Mapping[str, Any]] | None = None


def default_venue(live: bool) -> Venue:
    from syndicate.features.shared.kalshi_maker_shadow import public_get_json

    def get(path, params=None):
        return public_get_json(path, params)

    if not live:
        return Venue(get=get)
    from syndicate.features.shared import kalshi_orders as ko
    from syndicate.features.shared.kalshi_auth import signed_request

    def post(body):
        return signed_request("POST", ko._orders_url(), body=body)

    def cancel(order_id, exchange_index, ticker):
        return ko.cancel_order(order_id, exchange_index=exchange_index, market_ticker=ticker)

    def read_order(order_id):
        return ko.fetch_order(order_id)

    def list_orders():
        return ko.fetch_orders(limit=200)

    return Venue(get=get, post=post, cancel=cancel, read_order=read_order, list_orders=list_orders)


def _books(venue: Venue, tickers: Sequence[str]) -> dict[str, tuple[list, list]]:
    from scripts.s8_lip_shadow import parse_book

    out = {}
    for t in tickers:
        try:
            out[t] = parse_book(venue.get(f"/markets/{t}/orderbook", None))
        except Exception as exc:  # a book we cannot read is quoted nothing this tick
            log("BOOK_UNREADABLE", ticker=t, error=type(exc).__name__)
    return out


def _programs(venue: Venue, now: _dt.datetime) -> list[dict[str, Any]]:
    from scripts.s8_lip_shadow import program_usd_per_day

    out, cursor = [], ""
    for _ in range(50):
        params: dict[str, Any] = {"status": "active", "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        page = venue.get("/incentive_programs", params)
        out += list(page.get("incentive_programs") or [])
        cursor = str(page.get("next_cursor") or "")
        if not cursor:
            break
    live = []
    for p in out:
        start, end = _ts(p.get("start_date")), _ts(p.get("end_date"))
        if p.get("incentive_type") != "liquidity" or not start or not end or not (start <= now < end):
            continue
        if (end - now).total_seconds() >= MIN_HOURS_LEFT * 3600:
            live.append(p)
    live.sort(key=lambda p: -program_usd_per_day(p))
    return live[:PREFILTER_PROGRAMS]


def _refresh_orders(venue: Venue, orders: list[dict[str, Any]], now: _dt.datetime) -> None:
    """Read each still-open pilot order back from the venue: remaining, filled, and the day it filled."""
    if venue.read_order is None:
        return
    for o in orders:
        if o.get("closed"):
            continue
        r = venue.read_order(str(o.get("order_id")))
        if r.get("status") != "ok":
            continue
        raw = r.get("order") or {}
        from syndicate.features.shared.kalshi_orders import venue_order_view

        v = venue_order_view(raw)
        filled = float(v.get("filled_count") or 0)
        if filled > float(o.get("filled") or 0):
            o["fill_day"] = central_day(now)
            log("FILL", ticker=o.get("ticker"), leg=o.get("leg"), price=o.get("price"), filled=filled)
        o["filled"] = filled
        o["remaining"] = float(v.get("remaining_count") or 0)
        if not v.get("open_at_venue"):
            o["closed"] = True
    # Filled inventory leaves the cap only once its market has a result (S8 held fills to settlement).
    for o in orders:
        if float(o.get("filled") or 0) > 0 and o.get("closed") and not o.get("settled"):
            try:
                market = (venue.get(f"/markets/{o['ticker']}", None) or {}).get("market") or {}
            except Exception:
                continue
            if str(market.get("result") or "") in ("yes", "no"):
                o["settled"] = True
                o["result"] = market.get("result")
                log("SETTLED", ticker=o.get("ticker"), leg=o.get("leg"), result=market.get("result"))


def run_tick(venue: Venue, *, now: _dt.datetime | None = None, live: bool | None = None,
             state: dict[str, Any] | None = None) -> dict[str, Any]:
    """One pass. Returns the tick summary (also logged). Never raises on a venue answer; an unexpected exception
    is the caller's (the job logs it and the orders expire on their own)."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    m = mode()
    if m == "off":
        return {"mode": "off"}
    live = (m == "live") if live is None else live
    state = state if state is not None else load_state()
    orders: list[dict[str, Any]] = list(state.get("orders") or [])
    day = central_day(now)
    cap, size = capital_cap(), contracts_per_side()

    if live and not armed_live():
        for o in orders:
            if not o.get("closed") and o.get("order_id") and venue.cancel is not None:
                r = venue.cancel(str(o["order_id"]), o.get("exchange_index"), str(o["ticker"]))
                if r.get("status") == "ok":
                    o["closed"] = True
                log("CANCEL", reason="disarmed", ticker=o.get("ticker"), leg=o.get("leg"), status=r.get("status"))
        state.update(orders=orders, last_tick=now.isoformat(), mode=m)
        save_state(state)
        log("TICK", mode=m, armed=False, posts=0)
        return {"mode": m, "armed": False}

    if state.get("killed"):
        log("TICK", mode=m, killed=state["killed"], posts=0)
        return {"mode": m, "killed": state["killed"]}
    if live:
        _refresh_orders(venue, orders, now)
        breach = _venue_breach(venue, orders, cap)
        if breach:
            _kill(venue, state, orders, breach, now)
            return {"mode": m, "killed": breach}
    if state.get("book_day") != day or not state.get("book"):
        programs = _programs(venue, now)
        books = _books(venue, [str(p.get("market_ticker")) for p in programs])
        state["book"] = select_book(programs, books, cap, size)
        state["book_day"] = day
        log("SELECT", day=day, programs=len(programs), markets=len(state["book"]),
            capital=round(sum(e["capital"] for e in state["book"]), 2))
    book = state["book"]
    books = _books(venue, [str(e["ticker"]) for e in book])
    desired = desired_quotes(book, books, fills_by_side(orders, day), size, now)
    for o in orders:  # an order we hold no venue id for cannot be cancelled; it is counted until its expiry passes
        exp = _ts(o.get("expires_at"))
        if not o.get("closed") and not o.get("order_id") and live and exp is not None and exp <= now:
            o["closed"] = True
    resting = [o for o in orders if not o.get("closed") and float(o.get("remaining") or o.get("count") or 0) > 0]
    inv = inventory_cost(orders)
    posts, cancels, capital = plan_tick(desired, resting, inv, cap, now)
    if inv + resting_cost(resting) > cap + 0.01 and live:
        # Tracked holdings over the cap before this tick posts anything: never expected (every post is checked),
        # so it is a defect -- stop, do not trade around it.
        _kill(venue, state, orders, f"tracked_over_cap:{round(inv + resting_cost(resting), 2)}", now)
        return {"mode": m, "killed": state["killed"]}

    for o in cancels:
        if live and venue.cancel is not None and o.get("order_id"):
            r = venue.cancel(str(o["order_id"]), o.get("exchange_index"), str(o["ticker"]))
            if r.get("status") == "ok":
                o["closed"] = True  # a failed cancel leaves it resting and counted, and retries next tick
            log("CANCEL", ticker=o.get("ticker"), leg=o.get("leg"), price=o.get("price"), status=r.get("status"))
        elif not live:
            o["closed"] = True
            log("WOULD_CANCEL", ticker=o.get("ticker"), leg=o.get("leg"), price=o.get("price"))
    posted = 0
    for q in posts:
        cid = new_client_order_id()
        row = {"client_order_id": cid, "ticker": q.ticker, "leg": q.leg, "price": q.price, "count": q.count,
               "remaining": q.count, "filled": 0.0, "expires_at": q.expires_at.isoformat(), "posted_at": now.isoformat(),
               "mode": m}
        if live and venue.post is not None:
            shard = _shard_for(venue, q.ticker)
            if shard is None:
                log("POST_SKIPPED", ticker=q.ticker, reason="shard_unknown")
                continue
            try:
                resp = venue.post(order_body(q, cid, shard))
            except Exception as exc:  # a refused post (post_only cross, funds) rests nothing
                log("POST_REFUSED", ticker=q.ticker, leg=q.leg, price=q.price, error=str(exc)[:160])
                continue
            order = (resp.get("order") or resp) if isinstance(resp, Mapping) else {}
            row.update(order_id=order.get("order_id") or order.get("id"), exchange_index=shard)
            state["reserve_shard"] = str(shard)
            if not row["order_id"]:
                log("POST_UNKNOWN", ticker=q.ticker, leg=q.leg, client_order_id=cid)
            log("POST", ticker=q.ticker, leg=q.leg, price=q.price, count=q.count, order_id=row["order_id"])
        else:
            row.update(order_id=None, closed=False)
            log("WOULD_POST", ticker=q.ticker, leg=q.leg, price=q.price, count=q.count, cost=q.cost)
        orders.append(row)
        posted += 1
    keep_after = now - _dt.timedelta(days=14)
    orders = [o for o in orders if not o.get("closed") or (_ts(o.get("posted_at")) or now) >= keep_after
              or (float(o.get("filled") or 0) > 0 and not o.get("settled"))]
    state.update(orders=orders, last_tick=now.isoformat(), mode=m, capital=capital)
    save_state(state)
    summary = {"mode": m, "markets": len(book), "desired": len(desired), "posts": posted, "cancels": len(cancels),
               **capital}
    log("TICK", **summary)
    return summary


def _venue_breach(venue: Venue, orders: Sequence[Mapping[str, Any]], cap: float) -> str | None:
    """The VENUE's view, not ours: every open order carrying a `lip-` id, at its own price and remaining size, plus
    our unsettled fills. Over the cap = a breach. A failed list read is not a breach (the post check still holds)."""
    if venue.list_orders is None:
        return None
    read = venue.list_orders()
    if read.get("status") != "ok":
        return None
    resting = 0.0
    for o in read.get("orders") or []:
        if not str(o.get("client_order_id") or "").startswith(CLIENT_PREFIX):
            continue
        from syndicate.features.shared.kalshi_orders import venue_order_view

        v = venue_order_view(o)
        if not v.get("open_at_venue"):
            continue
        price = _order_cost_per_contract(o, v)
        resting += price * float(v.get("remaining_count") or 0)
    total = round(resting + inventory_cost(orders), 4)
    return f"venue_over_cap:{total}" if total > cap + 0.01 else None


def _order_cost_per_contract(raw: Mapping[str, Any], view: Mapping[str, Any]) -> float:
    """What one resting contract ties up: a YES bid ties up its yes price; our NO-leg order (a YES `ask`, or a NO
    buy) ties up 1 - yes price. Unreadable prices count as $1 (the most a contract can tie up)."""
    yes = view.get("yes_price")
    side, action = str(raw.get("side") or "").lower(), str(raw.get("action") or "").lower()
    buys_yes = side == "bid" or (side == "yes" and action in ("", "buy"))
    if yes is None:
        no = view.get("no_price")
        if no is None:
            return 1.0
        return 1.0 - float(no) if buys_yes else float(no)
    return float(yes) if buys_yes else 1.0 - float(yes)


def _kill(venue: Venue, state: dict[str, Any], orders: list[dict[str, Any]], reason: str,
          now: _dt.datetime) -> None:
    """LATCHED: cancel every pilot order we know of and post nothing until a person clears `killed` in the state
    document (or deletes it). Logged as `LIP_PILOT KILLED`."""
    for o in orders:
        if not o.get("closed") and o.get("order_id") and venue.cancel is not None:
            r = venue.cancel(str(o["order_id"]), o.get("exchange_index"), str(o["ticker"]))
            if r.get("status") == "ok":
                o["closed"] = True
    if venue.list_orders is not None:
        read = venue.list_orders()
        for o in (read.get("orders") or []) if read.get("status") == "ok" else []:
            if str(o.get("client_order_id") or "").startswith(CLIENT_PREFIX) and venue.cancel is not None \
                    and str(o.get("status") or "").lower() == "resting":
                venue.cancel(str(o.get("order_id")), None, str(o.get("ticker") or ""))
    state.update(orders=orders, killed=reason, killed_at=now.isoformat(), last_tick=now.isoformat())
    save_state(state)
    log("KILLED", reason=reason)


def _shard_for(venue: Venue, ticker: str) -> int | None:
    try:
        market = (venue.get(f"/markets/{ticker}", None) or {}).get("market") or {}
        return int(market["exchange_index"]) if market.get("exchange_index") is not None else None
    except Exception:
        return None
