"""The live buyer's verdict on every board pick, written by the buyer's own build (todo #861 step 3b).

**Why this exists.** The board says "Suggested" and every surface repeats it, but the live buyer is a separate
judge. It prices each pick at the venue's own quote, takes the venue's fee, and runs its own gates. A surface
could only guess whether a pick was actually bought. The live plans
(`portfolio_live_plan_<venue>_<date>`) list just the lines being bought right now. Every other line is a
refusal COUNT, so "why is this pick not bought" had no answer anywhere [user 2026-11-28: "Sportsbook, live tag",
then "In the buyer's build"].

**What it is.** One small document per slate date, `reports/intelligence/live_verdict_<date>.json`, written
by refresh-worker's portfolio build right after both live plans (`pipeline/portfolio_commit.py`). Per board
pick (keyed by the board's own `layer2_ledger.pick_id`, which every board card and cheat-sheet pick already
carries) and per live venue, it records one of:

- `bought` -- a FILLED live order on that position, with its fill price (since 12-03);
- `ordered` -- a live order sent and not filled (resting), with the price it asked (since 12-03);
- `buying` -- a position in that venue's live plan, with the plan's own price and net EV;
- `not_bought` -- with the STAGE and REASON the buyer's own code refused it for.

The reasons come from the buyer's own stages, through an observer callback (`RefusalSink`) passed to
`scope_rows_to_venue` and `commit_portfolio`. The callback only records; it decides nothing, so
attaching it changes no position, stake or refusal count (pinned by `tests/test_live_verdict.py`).
That is why this is a display change and not a betting change.

**Population.** Every Suggested row, plus any board row that holds a live order or a live-plan position.
Live buys Suggested rows only unless the 0% EV floor is on, and that floor's extras are in the plans.

**Live venues.** `SYNDICATE_EXECUTION_VENUE`, the list the executor itself places at. If the key is absent,
the document names NO venue rather than guessing (an unknown must not read as "buying").

**Web.** `read_live_verdict` (a 60 s process cache, the `board_game_picks` pattern; never `lru_cache`, because
gunicorn workers do not recycle) and `tag_for`, which turns one pick's entry into the chip every surface
shows. A pick the document does not hold, while the board still calls it Suggested, is `pending`: the board
was rebuilt after the buyer's last full build. It is never shown as "not bought".
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

SCHEMA = "live_verdict/1"

STATE_BOUGHT = "bought"
STATE_ORDERED = "ordered"
STATE_BUYING = "buying"
STATE_NOT_BOUGHT = "not_bought"
STATE_PENDING = "pending"
# Best first: a pick's overall verdict is its best venue's.
_STATE_RANK = {STATE_BOUGHT: 0, STATE_ORDERED: 1, STATE_BUYING: 2, STATE_NOT_BOUGHT: 3}

STAGE_SCOPE = "scope"
STAGE_CELL_GATE = "cell_gate"
STAGE_PLACEABLE = "placeable"
STAGE_SIZING = "sizing"
STAGE_COMPOUNDING = "compounding"
STAGE_STAKE_BAND = "stake_band"
STAGE_NO_PLAN = "no_live_plan"
STAGE_NOT_SUGGESTED = "not_suggested"
STAGE_ORDER = "order"
STAGE_UNACCOUNTED = "unaccounted"

REASON_NOT_SUGGESTED = "not_a_suggested_pick"
REASON_ORDER_REJECTED = "order_rejected"
REASON_UNACCOUNTED = "no_reason_recorded"

_FILLED = "filled"
_SUBMITTED = "submitted"


# --------------------------------------------------------------------------------------------------------------
# Writer side (refresh-worker's portfolio build)
# --------------------------------------------------------------------------------------------------------------


def _pick_id(row: Mapping[str, Any]) -> str:
    from syndicate.features.shared.layer2_ledger import pick_id

    return pick_id(row)


class RefusalSink:
    """An observer for one stage: `sink(row, reason)` records the reason per pick, and nothing else.

    It must never raise into the stage it observes, so a row it cannot key is counted and skipped. The FIRST
    reason per pick is kept: a row is refused once per stage, and the build runs each stage once per venue.
    """

    def __init__(self, stage: str) -> None:
        self.stage = stage
        self.by_pick: dict[str, tuple[str, str]] = {}
        self.unkeyed = 0

    def __call__(self, row: Any, reason: Any) -> None:
        try:
            if not isinstance(row, Mapping):
                self.unkeyed += 1
                return
            self.by_pick.setdefault(_pick_id(row), (self.stage, str(reason or "unknown")))
        except Exception:  # noqa: BLE001 -- an observer never costs the stage it watches
            self.unkeyed += 1


def merge_refusals(*sinks: RefusalSink | None) -> dict[str, tuple[str, str]]:
    """The first stage's reason wins, in pipeline order."""
    out: dict[str, tuple[str, str]] = {}
    for sink in sinks:
        if sink is None:
            continue
        for pid, value in sink.by_pick.items():
            out.setdefault(pid, value)
    return out


def execution_venues(environ: Mapping[str, str] | None = None) -> tuple[str, ...] | None:
    """The venues the executor places at (`SYNDICATE_EXECUTION_VENUE`), or None when the key is absent."""
    env = os.environ if environ is None else environ
    raw = env.get("SYNDICATE_EXECUTION_VENUE")
    if raw is None:
        return None
    seen: list[str] = []
    for token in str(raw).split(","):
        name = token.strip().lower()
        if name and name not in seen:
            seen.append(name)
    return tuple(seen)


def venue_position_key(row: Mapping[str, Any], venue: str) -> str:
    """The key a live order or plan position at `venue` carries for this board row.

    `position_key` hashes the identity, side, line and the quote's bookmaker; `scope_rows_to_venue` sets
    that bookmaker to the venue, so this is the scoped row's key without scoping it. Measured on the fleet
    2026-11-28: all 9 live orders on that day's board lines matched this key.
    """
    from syndicate.features.shared.portfolio_commit import position_key

    quote = dict(row.get("quote") or {}) if isinstance(row.get("quote"), Mapping) else {}
    quote["bookmaker"] = str(venue).strip().lower()
    return position_key({**row, "quote": quote})


def read_live_orders(venues: Sequence[str]) -> list[dict[str, Any]]:
    """Live orders at `venues` in the execution ledger's operational document (any slate date).

    Any date, because a position key carries the event: an order placed under the previous slate date on a
    game still on the board is the same bet.
    """
    from syndicate.features.shared.execution_ledger import LIVE, _load

    wanted = {str(v).strip().lower() for v in venues}
    out: list[dict[str, Any]] = []
    for order in (_load() or {}).get("orders") or []:
        if not isinstance(order, Mapping) or order.get("mode") != LIVE:
            continue
        if str(order.get("venue") or "").strip().lower() in wanted:
            out.append(dict(order))
    return out


def _num(value: Any, nd: int = 2) -> float | None:
    try:
        return round(float(value), nd)
    except (TypeError, ValueError):
        return None


def _price_american(value: Any) -> int | None:
    """An order's price as whole American odds, from either American odds or a probability.

    Both forms occur on a live order (`execution_ledger._price_as_probability`): `requested_price` is usually
    American (the plan's price), and a fill read back from a venue is in probability dollars. Magnitude decides: a
    probability is strictly inside (0, 1), and American odds are at least 100 from zero. Anything between is
    ambiguous and returns None, so the tag shows no price rather than a guessed one.
    """
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if value != value:  # NaN
        return None
    if 0.0 < value < 1.0:
        # The one registered conversion (scripts/probability_differential.py), so this cannot drift from it.
        from syndicate.features.shared.venue_quote_adapters import probability_to_american

        return probability_to_american(value)
    if abs(value) >= 100.0:
        return int(round(value))
    return None


def _order_entry(orders: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The best order on one position at one venue: filled, then resting, then rejected/failed.

    THE ORDER'S PRICE IS CARRIED (lead from lane surface-consistency-oversight, 12-03; user "Yes, build them"): a
    bought entry carries the latest fill's price (else the price it asked), and a resting entry carries the price it
    asked. On an alt line the board's quote grid can lack the venue, so this is the only place the price the buyer
    paid shows. American odds, `price` (the key a `buying` entry already uses); absent when unknown.
    """
    if not orders:
        return None
    filled = [o for o in orders if o.get("status") == _FILLED]
    if filled:
        last = max(filled, key=lambda o: str(o.get("submitted_at") or ""))
        entry = {"state": STATE_BOUGHT, "at": last.get("venue_filled_at") or last.get("submitted_at"),
                 "orders": len(filled)}
        price = _price_american(last.get("fill_price"))
        if price is None:
            price = _price_american(last.get("requested_price"))
        if price is not None:
            entry["price"] = price
        return entry
    resting = [o for o in orders if o.get("status") == _SUBMITTED]
    if resting:
        last = max(resting, key=lambda o: str(o.get("submitted_at") or ""))
        entry = {"state": STATE_ORDERED, "at": last.get("submitted_at"), "orders": len(resting)}
        price = _price_american(last.get("requested_price"))
        if price is not None:
            entry["price"] = price
        return entry
    return {"state": "rejected", "at": max(str(o.get("submitted_at") or "") for o in orders) or None,
            "orders": len(orders)}


def build_live_verdict(
    board_rows: Iterable[Any],
    *,
    selected_date: str,
    venues: Sequence[str] | None,
    runs: Mapping[str, Mapping[str, Any]],
    orders: Sequence[Mapping[str, Any]],
    board_meta: Mapping[str, Any] | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Pure: the verdict document. Writes nothing.

    `runs[venue]` is what the build saw for that venue: `plan` (the live plan it wrote, or None), `refusals`
    (pick_id -> (stage, reason), from the sinks), and `error` (why there is no plan).
    """
    venue_list = tuple(str(v).strip().lower() for v in (venues or ()))
    orders_by_key: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for order in orders or ():
        key = (str(order.get("venue") or "").strip().lower(), str(order.get("position_key") or ""))
        orders_by_key.setdefault(key, []).append(order)

    plan_positions: dict[str, dict[str, Mapping[str, Any]]] = {}
    held_out: dict[str, dict[str, tuple[str, str]]] = {}
    for venue in venue_list:
        plan = (runs.get(venue) or {}).get("plan")
        positions = {}
        refused: dict[str, tuple[str, str]] = {}
        if isinstance(plan, Mapping):
            for p in plan.get("positions") or ():
                if isinstance(p, Mapping) and p.get("position_key"):
                    positions[str(p["position_key"])] = p
            for key in ((plan.get("compounding") or {}).get("refused_keys") or ()):
                refused.setdefault(str(key), (STAGE_COMPOUNDING, "compounding_refused"))
            for key in ((plan.get("stake_band") or {}).get("refused_keys") or ()):
                refused.setdefault(str(key), (STAGE_STAKE_BAND, "stake_band_refused"))
        plan_positions[venue] = positions
        held_out[venue] = refused

    lines: dict[str, dict[str, Any]] = {}
    counts: dict[str, dict[str, int]] = {v: {} for v in venue_list}
    stages: dict[str, dict[str, int]] = {v: {} for v in venue_list}
    matched_positions: dict[str, set[str]] = {v: set() for v in venue_list}

    # NO VENUES, NO CLAIMS: with the executor's venue list unknown, every pick would read "not bought"
    # while one may be buying. The document then holds no lines and every surface shows no tag.
    for row in (board_rows or ()) if venue_list else ():
        if not isinstance(row, Mapping):
            continue
        suggested = row.get("suggested") is True
        keys = {v: venue_position_key(row, v) for v in venue_list}
        has_live = any((v, keys[v]) in orders_by_key or keys[v] in plan_positions[v] for v in venue_list)
        if not suggested and not has_live:
            continue
        pid = _pick_id(row)
        per_venue: dict[str, dict[str, Any]] = {}
        for venue in venue_list:
            vkey = keys[venue]
            run = runs.get(venue) or {}
            entry: dict[str, Any]
            order = _order_entry(orders_by_key.get((venue, vkey)) or [])
            position = plan_positions[venue].get(vkey)
            if position is not None:
                matched_positions[venue].add(vkey)
            if order is not None and order["state"] in (STATE_BOUGHT, STATE_ORDERED):
                entry = dict(order)
            elif position is not None:
                entry = {"state": STATE_BUYING, "price": _num(position.get("price"), 0),
                         "ev_net_pct": _num(position.get("ev_pct_net_of_fee")),
                         "suggested": position.get("suggested", True) is not False}
                if order is not None:
                    entry["earlier_order"] = order["state"]
            elif not isinstance(run.get("plan"), Mapping):
                entry = {"state": STATE_NOT_BOUGHT, "stage": STAGE_NO_PLAN,
                         "reason": str(run.get("error") or "plan_not_built")}
            elif pid in (run.get("refusals") or {}):
                stage, reason = run["refusals"][pid]
                entry = {"state": STATE_NOT_BOUGHT, "stage": stage, "reason": reason}
            elif vkey in held_out[venue]:
                stage, reason = held_out[venue][vkey]
                entry = {"state": STATE_NOT_BOUGHT, "stage": stage, "reason": reason}
            elif order is not None:
                entry = {"state": STATE_NOT_BOUGHT, "stage": STAGE_ORDER, "reason": REASON_ORDER_REJECTED,
                         "at": order.get("at")}
            elif not suggested:
                entry = {"state": STATE_NOT_BOUGHT, "stage": STAGE_NOT_SUGGESTED, "reason": REASON_NOT_SUGGESTED}
            else:
                entry = {"state": STATE_NOT_BOUGHT, "stage": STAGE_UNACCOUNTED, "reason": REASON_UNACCOUNTED}
            per_venue[venue] = entry
            counts[venue][entry["state"]] = counts[venue].get(entry["state"], 0) + 1
            if entry["state"] == STATE_NOT_BOUGHT:
                stage_key = f"{entry.get('stage')}:{entry.get('reason')}"
                stages[venue][stage_key] = stages[venue].get(stage_key, 0) + 1
        best = min((e["state"] for e in per_venue.values()), key=lambda s: _STATE_RANK.get(s, 9),
                   default=STATE_NOT_BOUGHT)
        lines[pid] = {
            "state": best,
            "suggested": suggested,
            "sport": row.get("sport"),
            "market": row.get("market"),
            "side": row.get("side"),
            "line": row.get("line"),
            "player_name": row.get("player_name"),
            "event_id": row.get("event_id"),
            "venues": per_venue,
        }

    venue_meta: dict[str, Any] = {}
    for venue in venue_list:
        run = runs.get(venue) or {}
        plan = run.get("plan") if isinstance(run.get("plan"), Mapping) else None
        positions = plan_positions[venue]
        venue_meta[venue] = {
            "plan_generated_at": (plan or {}).get("generated_at"),
            "plan_positions": len(positions),
            # THE SELF-CHECK: a live-plan position no board row maps to. The plans are built from this
            # build's board rows, so non-zero is a key mismatch, never noise.
            "plan_positions_off_board": len(set(positions) - matched_positions[venue]),
            "error": run.get("error"),
            "counts": dict(sorted(counts[venue].items())),
            "not_bought_by_stage": dict(sorted(stages[venue].items(), key=lambda kv: (-kv[1], kv[0]))),
        }

    meta = dict(board_meta or {})
    return {
        "schema": SCHEMA,
        "selected_date": selected_date,
        "generated_at": generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "board_written_at": meta.get("written_at") or meta.get("generated_at") or meta.get("index_written_at"),
        "venues_source": "SYNDICATE_EXECUTION_VENUE" if venues is not None else "absent",
        "venue_order": list(venue_list),
        "venues": venue_meta,
        "picks": len(lines),
        "suggested_picks": sum(1 for e in lines.values() if e["suggested"]),
        "unaccounted": sum(1 for e in lines.values()
                           for v in e["venues"].values() if v.get("stage") == STAGE_UNACCOUNTED),
        "lines": lines,
    }


def live_verdict_path(selected_date: str) -> Path:
    from syndicate.features.shared.refresh_state_store import reports_root

    suffix = str(selected_date or "").strip().replace("-", "_")
    return reports_root() / "intelligence" / f"live_verdict_{suffix}.json"


def report_line(doc: Mapping[str, Any]) -> str:
    """One log line. `logger.info` never reached Render's collector -- print this."""
    per_venue = " ".join(
        f"{venue}={(meta or {}).get('counts')} off_board={(meta or {}).get('plan_positions_off_board')}"
        for venue, meta in (doc.get("venues") or {}).items()
    )
    return (
        f"[live_verdict] LIVE_VERDICT_WRITTEN date={doc.get('selected_date')} picks={doc.get('picks')} "
        f"suggested={doc.get('suggested_picks')} unaccounted={doc.get('unaccounted')} "
        f"venues_source={doc.get('venues_source')} {per_venue}"
    )


# --------------------------------------------------------------------------------------------------------------
# Reader side (web): one cached read, one chip per pick
# --------------------------------------------------------------------------------------------------------------

CACHE_SECONDS = 60.0
_CACHE_MAX_DATES = 4
_CACHE: dict[str, tuple[float, dict[str, Any] | None]] = {}
_LOCK = threading.Lock()


def read_live_verdict(selected_date: str | None,
                      reader: Callable[[Path], Any] | None = None) -> dict[str, Any] | None:
    """The day's verdict document, or None. Cached 60 s per process; a failed read is cached as None too."""
    day = str(selected_date or "").strip()[:10]
    if not day:
        return None
    now = time.monotonic()
    with _LOCK:
        hit = _CACHE.get(day)
        if hit is not None and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    try:
        if reader is None:
            from syndicate.features.shared.refresh_state_store import read_json_file as reader
        payload = reader(live_verdict_path(day))
        doc = payload if isinstance(payload, dict) and payload.get("schema") == SCHEMA else None
    except Exception as exc:  # noqa: BLE001 -- a verdict read must never cost the page it decorates
        print(f"[live_verdict] READ_FAILED date={day} error={type(exc).__name__}: {str(exc)[:160]}", flush=True)
        doc = None
    with _LOCK:
        _CACHE[day] = (now, doc)
        while len(_CACHE) > _CACHE_MAX_DATES:
            _CACHE.pop(min(_CACHE, key=lambda k: _CACHE[k][0]))
    return doc


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


_VENUE_NAMES = {"kalshi": "Kalshi", "polymarket": "Polymarket", "novig": "Novig", "prophetx": "ProphetX"}

# The buyer's own refusal names, in words. A name not listed falls back to its stage's words.
_REASON_TEXT = {
    "venue_not_quoting": "{v} doesn't list it",
    "venue_lists_prop_orders_off": "{v} lists it, but our {v} prop orders are off",
    "no_book_prices": "no price to scope",
    "unusable_venue_price": "{v}'s price is unusable",
    "no_best_price": "no sportsbook price to compare",
    "no_ev_pct": "no EV to carry over",
    "fair_out_of_range": "fair price out of range",
    "venue_ev_implausible": "{v}'s price implies an implausible edge",
    "aggregator_priced": "{v}'s own feed doesn't price it",
    "no_venue_contract": "no contract matched",
    "below_min_ev_pct": "below the EV floor at its price",
    "below_min_ev_pct_after_fair_noise": "below the EV floor after fair-price noise",
    "below_min_ev_pct_net_of_fee": "below the EV floor after its fee",
    "beyond_max_positions": "past the plan's position cap",
    "below_min_stake": "stake below the minimum",
    "zero_kelly_stake": "no stake at its price",
    "sizing_failed": "could not be sized",
    "key_player_out": "a key player is out",
    "in_play_market_fair": "in-play market-fair cell is off",
    "compounding_refused": "under one contract at the account's size",
    "stake_band_refused": "outside the live stake band",
    REASON_NOT_SUGGESTED: "not a Suggested pick",
    REASON_ORDER_REJECTED: "{v} rejected the order",
    REASON_UNACCOUNTED: "no reason recorded",
    "plan_not_built": "{v}'s live plan was not built",
}
_STAGE_TEXT = {
    STAGE_SCOPE: "{v} can't price it",
    STAGE_CELL_GATE: "its live cell is paused",
    STAGE_PLACEABLE: "{v} can't place it",
    STAGE_SIZING: "refused at sizing",
    STAGE_COMPOUNDING: "under one contract at the account's size",
    STAGE_STAKE_BAND: "outside the live stake band",
    STAGE_NO_PLAN: "{v}'s live plan failed this build",
}


def venue_name(venue: str) -> str:
    return _VENUE_NAMES.get(str(venue).lower(), str(venue).title())


def reason_text(entry: Mapping[str, Any], venue: str) -> str:
    name = venue_name(venue)
    reason = str(entry.get("reason") or "")
    template = _REASON_TEXT.get(reason) or _STAGE_TEXT.get(str(entry.get("stage") or "")) or reason or "not bought"
    return template.format(v=name)


def _american(price: Any) -> str | None:
    value = _num(price, 0)
    if value is None:
        return None
    return f"+{int(value)}" if value > 0 else str(int(value))


def _central_clock(stamp: Any) -> str | None:
    try:
        from zoneinfo import ZoneInfo

        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        if moment.tzinfo is None:
            return None
        local = moment.astimezone(ZoneInfo("America/Chicago"))
        # By hand: `%-I` is not portable (Windows strftime has no `-` flag).
        return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'} CT"
    except Exception:  # noqa: BLE001
        return None


_BOARD_LIST_KEYS = ("recommendations", "top_opportunities", "ranked_all")


def stamp_board_payload(payload: dict[str, Any], dates: Sequence[str | None],
                        reader: Callable[[Path], Any] | None = None) -> dict[str, Any]:
    """The /intelligence board response with `live_verdict` on every pick card. Returns a NEW top-level dict.

    COPY ON WRITE, because the board response is a cached object other requests serialise concurrently: adding a
    key to a shared card while `json.dumps` walks it raises "dictionary changed size during iteration". So every
    list and nested dict this touches is replaced by a shallow copy, and only the cards that get a tag are copied.
    Cards without a tag (non-picks the buyer never saw) are passed through as the same objects.
    """
    docs = [d for d in (read_live_verdict(day, reader=reader) for day in dict.fromkeys(
        str(x or "").strip()[:10] for x in dates if x)) if d is not None]
    if not docs:
        return payload
    known: set[str] = set()
    for doc in docs:
        known.update((doc.get("lines") or {}).keys())
    tags: dict[str, dict[str, Any] | None] = {}

    def _tag(item: Mapping[str, Any]) -> dict[str, Any] | None:
        pid = str(item.get("pick_id") or "")
        if not pid or (pid not in known and item.get("suggested") is not True):
            return None
        key = f"{pid}|{item.get('suggested') is True}"
        if key not in tags:
            holder = next((d for d in docs if pid in (d.get("lines") or {})), docs[0])
            tags[key] = tag_for(pid, holder, suggested=item.get("suggested") is True)
        return tags[key]

    def _stamp_list(items: Any) -> Any:
        if not isinstance(items, list):
            return items
        out = []
        for item in items:
            tag = _tag(item) if isinstance(item, Mapping) else None
            out.append({**item, "live_verdict": tag} if tag is not None else item)
        return out

    def _stamp_container(container: Any) -> Any:
        if not isinstance(container, Mapping):
            return container
        copy = dict(container)
        for key in _BOARD_LIST_KEYS:
            if key in copy:
                copy[key] = _stamp_list(copy[key])
        contract = copy.get("board_contract")
        if isinstance(contract, Mapping) and isinstance(contract.get("cards"), list):
            copy["board_contract"] = {**contract, "cards": _stamp_list(contract["cards"])}
        return copy

    out = _stamp_container(payload)
    for nested in ("response", "analysis"):
        if isinstance(out.get(nested), Mapping):
            out[nested] = _stamp_container(out[nested])
    return out


def tag_for_dates(pick_id: str | None, dates: Sequence[str | None], *, suggested: bool | None = None,
                  reader: Callable[[Path], Any] | None = None) -> dict[str, Any] | None:
    """`tag_for` over several shortlist dates (a surface that spans dates, or does not know which shortlist a pick
    came from): the first date whose document holds the pick; else `pending` against the first readable document,
    when the caller says the pick is Suggested."""
    first: dict[str, Any] | None = None
    seen: set[str] = set()
    for day in dates:
        key = str(day or "").strip()[:10]
        if not key or key in seen:
            continue
        seen.add(key)
        doc = read_live_verdict(key, reader=reader)
        if doc is None:
            continue
        if first is None:
            first = doc
        if str(pick_id or "") in (doc.get("lines") or {}):
            return tag_for(pick_id, doc, suggested=suggested)
    return tag_for(pick_id, first, suggested=suggested) if first is not None else None


def tag_for(pick_id: str | None, doc: Mapping[str, Any] | None, *, suggested: bool | None = None) -> dict[str, Any] | None:
    """The chip a surface shows for one pick, or None (no document, or a non-pick the buyer never saw).

    `{"state", "label", "detail", "venues": {venue: {"state", "text"}}, "as_of"}`. `label` is the short chip text,
    `detail` the one-line explanation (a tooltip, or a second line).
    """
    if not isinstance(doc, Mapping) or not pick_id or not doc.get("venue_order"):
        return None
    as_of = _central_clock(doc.get("generated_at"))
    entry = (doc.get("lines") or {}).get(str(pick_id))
    if not isinstance(entry, Mapping):
        if suggested:
            # "Not in", never "Picked after": on the cheat sheets a pick's `on_board` dates from the sheet's own
            # refresh, which can be OLDER than the buyer's build, so "picked after" can be untrue there. This is
            # true on every surface (lead from lane surface-consistency-oversight, 11-29; user "Yes, build them").
            return {"state": STATE_PENDING, "label": "Live buyer: not judged yet",
                    "detail": "Not in the live buyer's last build" + (f" ({as_of})" if as_of else ""),
                    "venues": {}, "as_of": as_of, "generated_at": doc.get("generated_at")}
        return None
    venues: dict[str, dict[str, str]] = {}
    parts: list[str] = []
    for venue in doc.get("venue_order") or list((entry.get("venues") or {}).keys()):
        v_entry = (entry.get("venues") or {}).get(venue)
        if not isinstance(v_entry, Mapping):
            continue
        name = venue_name(venue)
        state = str(v_entry.get("state") or STATE_NOT_BOUGHT)
        if state == STATE_BOUGHT:
            price = _american(v_entry.get("price"))
            text = f"bought at {name}" + (f" {price}" if price else "")
        elif state == STATE_ORDERED:
            price = _american(v_entry.get("price"))
            text = f"order resting at {name}" + (f" {price}" if price else "")
        elif state == STATE_BUYING:
            bits = [b for b in (_american(v_entry.get("price")),
                                (f"{v_entry['ev_net_pct']:+.1f}% net" if v_entry.get("ev_net_pct") is not None else None)) if b]
            text = f"buying at {name}" + (f" {', '.join(bits)}" if bits else "")
        else:
            why = reason_text(v_entry, venue)
            # The venue named once: a reason that opens with it reads as is ("Kalshi doesn't list it"); any
            # other is prefixed ("Polymarket: not a Suggested pick").
            text = why if why.startswith(name) else f"{name}: {why}"
        venues[venue] = {"state": state, "text": text}
        parts.append(text)
    state = str(entry.get("state") or STATE_NOT_BOUGHT)
    # "Live buyer", not "Live": the board's own "Live" badge means IN-PLAY.
    label = {STATE_BOUGHT: "Live buyer: bought", STATE_ORDERED: "Live buyer: order resting",
             STATE_BUYING: "Live buyer: buying"}.get(state, "Live buyer: passed")
    detail = "; ".join(parts) + (f" (as of {as_of})" if as_of else "")
    # `generated_at`: which document this tag came from, so a check can tell a stale tag from a wrong one.
    return {"state": state, "label": label, "detail": detail, "venues": venues, "as_of": as_of,
            "generated_at": doc.get("generated_at")}
