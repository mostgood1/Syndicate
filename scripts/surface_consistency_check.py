"""Do the app's surfaces show the SAME line the SAME way? A read-only cross-surface check.

WHY THIS EXISTS `[2026-11-23, lane surface-consistency-oversight, todo #861]`. Every
surface that shows a bet starts from the same universe (the Layer 2 shortlist, or the
quote grid under it). Each then re-derives fair, price, EV and the pick with its own
rules. Measured on the fleet 2026-11-23 19:25-19:32Z
(`.syndicate/findings_2026-11-23_surface_consistency.md`):

- Layer 2 and the cheat sheet gave the same line at the SAME book and SAME price
  different EVs (+4.01 vs +2.83, +1.33 vs +4.64). Age cannot do that: the input price
  is identical.
- Ask's headline `top_opportunities` was the same 5 rows for an NBA question and for
  "best bets". They were ranked by model edge, and 4 of the 5 carried a verdict that
  the model LOSES to the market.
- 0 of 33 live orders shared a position_key with the Stage A plan.
- The NHL sport cards put the away team above the market's fair on 7 of 7 games.

One reading is not oversight. This turns that reading into a check that can be run
again and that exits non-zero, in the spirit of `sim_input_checklist.py`.

WHAT IT DOES. GETs from the fleet only (3 in flight at most: 12 at once drew 7
connection resets from web on 2026-11-23). It also POSTs two read-only Ask queries.
Then it joins lines on (event_id, market, player, side, line, segment) and reports one
block per check:

  same_price_ev      pairs at the same book and price whose EVs differ by more than 0.5
                     once the sheet is re-priced at the board's CURRENT fair (below)
  pick_flag          cheat-sheet rows whose verdict is not the board's pick (the Layer 2
                     Suggested flag the sheet copied when it was published)
  ask_headline       Ask headline rows that are not the board's picks, or not in
                     the asked sport (model-skill counts reported, not judged)
  sim_attribution    Ask card text "Our sim has ... at X%" where X is the market fair
                     and the sim's own ladder differs by more than 5 pp
  live_plan_follows_board
                     live venue plan positions that are not a Suggested row of the board
                     build they were made from (read fleet-side; replaced plan_vs_orders
                     2026-11-28, whose two key spaces could not meet)
  venue_price_hidden orders bought at a better price than the board's best for the
                     same line
  sport_card_bias    NHL sport-card win probability minus the Layer 1 consensus fair,
                     per side (mean signed pp)

THE CHEAT SHEET IS A SNAPSHOT `[2026-11-27, findings Reading 5]`. A sheet is published a
few times a day and frozen; the board rebuilds every few minutes. So a sheet row read
beside the CURRENT board is hours older than it, and the first two checks used to count
that age as disagreement. Measured 2026-11-27 15:29Z: of 25 same-price EV gaps, 10 were
this check comparing the board's GROSS `ev_pct` with the sheet's NET `ev_market` (the
board's own `ev_net_pct` matched), and 15 were a fair that moved after the 13:30Z sheets.
The fair is a consensus over every book, so it moves at an unchanged price; the 11-23
note "age cannot do that" was wrong. Now:
  * EV is the number the board judges: `ev_net_pct` where the row carries one, else
    `ev_pct`. The sheet's EV is moved to the board's current fair with the sheet's own
    formula (`cheat_sheets.ev_pct`, the board's fee). A pair still more than 0.5 apart
    disagrees on the RULE; one inside 0.5 only after that move is `fair_moved` (age),
    reported and not counted.
  * The sheet copies the board's flag at publish (`build_cheat_sheets`, "suggested") and
    its v4 verdict is that pick, so the flag is checked inside the sheet: `suggested`
    must equal verdict == "value". A board flag that changed since the sheet is
    `changed_since_sheet`, reported and not counted; without the board build the sheet
    read, a change cannot be told from an error.

It writes nothing to the fleet. Exit codes: 0 every check within its limit, 1 one or
more checks over, 2 a fetch failed (the reading is incomplete, so it is not a pass).
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import statistics
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[1]))  # the repo root: the sheet's own EV formula

MAX_IN_FLIGHT = 3
EV_TOLERANCE_PTS = 0.5
SIM_GAP_PP = 5.0
ASK_QUESTIONS = {
    "ask_all": "What are the best bets today?",
    "ask_nba": "Best NBA bets tonight?",
}
CHEAT_SPORTS = ("nba", "ncaab", "nhl", "nfl", "ncaaf", "soccer")


# ---------------------------------------------------------------- identity + maths


def american_to_prob(price: Any) -> float | None:
    try:
        a = float(price)
    except (TypeError, ValueError):
        return None
    if a == 0 or -100 < a < 100:
        return None
    return 100.0 / (a + 100.0) if a > 0 else -a / (-a + 100.0)


def norm_market(market: Any) -> str:
    m = str(market or "").strip().lower().replace(" ", "_")
    return re.sub(r"^player_", "", m)


def norm_side(side: Any) -> str:
    s = str(side or "").strip().lower()
    return {"yes": "over", "no": "under"}.get(s, s)


def norm_line(line: Any) -> float | None:
    try:
        return round(float(line) * 2) / 2
    except (TypeError, ValueError):
        return None


def line_key(event_id: Any, market: Any, player: Any, side: Any, line: Any, segment: Any = "full") -> tuple:
    return (
        str(event_id or ""),
        norm_market(market),
        str(player or "").strip().lower(),
        norm_side(side),
        norm_line(line),
        str(segment or "full").strip().lower(),
    )


def norm_team(name: Any) -> str:
    return re.sub(r"[^a-z]", "", str(name or "").lower())


# ---------------------------------------------------------------- extraction


#: The venues the live book buys at, as prefixes of the quote grid's book keys ("polymarket" and "polymarket_us").
LIVE_VENUE_PREFIXES = ("kalshi", "polymarket")


def _venue_key(book: Any) -> str | None:
    b = str(book or "").strip().lower()
    return next((p for p in LIVE_VENUE_PREFIXES if b.startswith(p)), None)


def _venue_grid(book_prices: Any) -> dict[str, Any]:
    """{venue: price} for the live venues the row's quote grid prices (the first key per venue)."""
    out: dict[str, Any] = {}
    if isinstance(book_prices, dict):
        for book, price in book_prices.items():
            v = _venue_key(book)
            if v and v not in out and price is not None:
                out[v] = price
    return out


def layer2_records(payload: dict) -> dict[tuple, dict]:
    out: dict[tuple, dict] = {}
    for r in payload.get("rows") or []:
        q = r.get("quote") or {}
        pj = r.get("projection") or {}
        sim_raw = pj.get("p_model_raw")
        if sim_raw is not None and norm_side(r.get("side")) == "under":
            sim_raw = 1.0 - float(sim_raw)
        k = line_key(r.get("event_id"), r.get("market"), r.get("player_name"), r.get("side"), r.get("line"), r.get("segment"))
        if not k[0]:
            continue
        v2 = r.get("score_v2") if isinstance(r.get("score_v2"), dict) else {}
        ev_net = v2.get("ev_net_pct", r.get("ev_net_pct"))
        fee = v2.get("fee_per_contract", r.get("fee_per_contract"))
        out.setdefault(
            k,
            {
                "fair": q.get("fair_probability"),
                "model": r.get("model_probability_cal"),
                "sim_raw": sim_raw,
                "ev": r.get("ev_pct"),
                # the EV the Suggested flag judges (net of the venue's fee); gross where the row carries no net
                "ev_judged": ev_net if ev_net is not None else r.get("ev_pct"),
                "fee": fee if isinstance(fee, (int, float)) and not isinstance(fee, bool) and fee >= 0 else 0.0,
                "book": q.get("bookmaker"),
                "price": q.get("price"),
                # step 1e: the card's `venue_prices` comes from this grid, so a venue priced here is SHOWN on the board
                "venue_grid": _venue_grid(q.get("book_prices")),
                "suggested": bool(r.get("suggested")),
                "live": bool(r.get("is_live")),
                "sport": r.get("sport"),
            },
        )
    return out


def _rebuilt_events(payload: dict) -> set:
    """Games the builder rebuilt from the quote logs (started before any sheet priced them): the board never judged
    their rows, so the sheet keeps its price rule there (`cheat_sheets.board_judgement` returns None)."""
    games = payload.get("games") or []
    games = games.values() if isinstance(games, dict) else games
    return {g.get("event_id") for g in games if isinstance(g, dict) and g.get("rebuilt")}


def cheat_records(payload: dict) -> dict[tuple, dict]:
    out: dict[tuple, dict] = {}
    rebuilt = _rebuilt_events(payload)
    for r in (payload.get("rows") or []) + (payload.get("game_lines") or []):
        ck = r.get("check") or {}
        k = line_key(r.get("event_id"), r.get("market"), r.get("player"), r.get("side"), r.get("line"))
        if not k[0]:
            continue
        out.setdefault(
            k,
            {
                "fair": ck.get("p_market"),
                "model": ck.get("p_model"),
                "ev": ck.get("ev_market"),
                "book": ck.get("book"),
                "price": ck.get("price"),
                "suggested": bool(r.get("suggested")),
                "verdict": ck.get("verdict"),
                "rebuilt": r.get("event_id") in rebuilt,
                "generated_at": payload.get("generated_at"),
            },
        )
    return out


def _same_number(a: Any, b: Any) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------- checks


def _fair_shift(a: dict, b: dict) -> float:
    """How far the sheet's EV moves when its fair moves to the board's, at the same price and the board's fee --
    the sheet's own formula, so a fair move is never read as a rule difference (or a rule difference as a move)."""
    from syndicate.features.shared.cheat_sheets import ev_pct

    if a.get("fair") is None or b.get("fair") is None:
        return 0.0
    now = ev_pct(float(a["fair"]), a.get("price"), float(a.get("fee") or 0.0))
    then = ev_pct(float(b["fair"]), a.get("price"), float(a.get("fee") or 0.0))
    return 0.0 if now is None or then is None else now - then


def check_same_price_ev(l2: dict, other: dict, *, name: str, tolerance: float = EV_TOLERANCE_PTS) -> dict:
    """Same line, same book, same price: once the other surface is moved to the board's current fair, the EVs must
    agree. The board's side is the EV its Suggested flag judges (`ev_judged`: net of the fee where carried)."""
    pairs = []
    for k, a in l2.items():
        b = other.get(k)
        if not b or a.get("live"):
            continue
        if not a.get("book") or a.get("book") != b.get("book") or not _same_number(a.get("price"), b.get("price")):
            continue
        if a.get("ev_judged") is None or b.get("ev") is None:
            continue
        delta = float(a["ev_judged"]) - float(b["ev"])
        pairs.append((k, float(a["ev_judged"]), float(b["ev"]), delta - _fair_shift(a, b), delta, a, b))
    bad = [p for p in pairs if abs(p[3]) > tolerance]
    moved = [p for p in pairs if abs(p[3]) <= tolerance and abs(p[4]) > tolerance]

    def ex(p):
        k, e1, e2, resid, _d, a, b = p
        return {"line": "|".join(map(str, k)), "book": a.get("book"), "price": a.get("price"), "layer2_ev": round(e1, 2),
                f"{name}_ev": round(e2, 2), "after_fair_move": round(resid, 2),
                "fair": [None if b.get("fair") is None else round(float(b["fair"]), 4),
                         None if a.get("fair") is None else round(float(a["fair"]), 4)]}

    stamps = sorted({str(b.get("generated_at")) for *_, b in pairs if b.get("generated_at")})
    return {
        "check": f"same_price_ev:{name}",
        "n": len(pairs),
        "bad": len(bad),
        "limit": 0,
        "fair_moved": len(moved),
        "sheets_generated": [stamps[0], stamps[-1]] if stamps else None,
        "examples": [ex(p) for p in sorted(bad, key=lambda p: -abs(p[3]))[:5]],
        "moved_examples": [ex(p) for p in sorted(moved, key=lambda p: -abs(p[4]))[:3]],
    }


def check_pick_flag(l2: dict, cheat: dict) -> dict:
    """Inside the sheet: its verdict is "value" exactly where the board's flag (copied at publish) is Suggested.
    A rebuilt game's rows were never judged by the board and keep the price rule, so they are not counted."""
    judged = [(k, b) for k, b in cheat.items() if not b.get("rebuilt")]
    # `held_out` is a deliberate hold-out (PR 198, SYNDICATE_SHEETS_HOLD_OUT_PREGAME_TOTALS): the board still flags the total
    # Suggested and the sheet withholds it on purpose, so it is not a mismatch. Counted apart so the board-side question stays
    # visible. First seen 2026-12-22 on the laptop's first reading: 3 NCAAB full-game totals, `held_out` + board flag true.
    held_out = [(k, b) for k, b in judged if b.get("verdict") == "held_out" and b["suggested"]]
    held_keys = {k for k, _ in held_out}
    bad = [(k, b) for k, b in judged if k not in held_keys and b["suggested"] != (b.get("verdict") == "value")]
    joined = [(k, l2[k], cheat[k]) for k in cheat if k in l2 and not l2[k].get("live")]
    changed = [(k, a, b) for k, a, b in joined if a["suggested"] != b["suggested"]]
    return {
        "check": "pick_flag:cheat_vs_board",
        "n": len(judged),
        "bad": len(bad),
        "limit": 0,
        "cheat_flagged": sum(1 for _, b in judged if b["suggested"]),
        "held_out_flagged": len(held_out),
        "on_board_now": len(joined),
        "changed_since_sheet": len(changed),
        "examples": [
            {"line": "|".join(map(str, k)), "board_flag_at_publish": b["suggested"], "verdict": b.get("verdict"), "cheat_ev": b.get("ev")}
            for k, b in bad[:5]
        ],
        "changed_examples": [
            {"line": "|".join(map(str, k)), "layer2_now": a["suggested"], "at_publish": b["suggested"],
             "layer2_ev": a.get("ev_judged"), "cheat_ev": b.get("ev")}
            for k, a, b in changed[:3]
        ],
    }


_LOSES_RE = re.compile(r"\blos(?:es|e|ing)\b", re.IGNORECASE)


def check_ask_headline(answer: dict, *, asked_sport: str | None) -> dict:
    """Ask's headline must be the BOARD'S picks, in the asked sport.

    Changed 2026-11-23 after step 1a was deployed (`d845fe345`). This first
    counted any row from a model measured to lose, or never measured, as bad.
    That was the shape of the defect when the headline ranked on model edge.
    Since the deploy, the headline rows are board picks chosen on PRICE, and the
    sim's skill verdict rides beside them as information. So a row is bad when
    it is not a board pick (`suggested` is not True) or is off-sport. The skill
    counts are still reported.
    """
    rows = ((answer.get("structured_response") or {}).get("top_opportunities")) or []
    # whole word: "beats the close" contains the letters "lose" (caught by the test)
    losing = [r for r in rows if _LOSES_RE.search(str(r.get("model_skill_verdict") or ""))]
    unmeasured = [r for r in rows if str(r.get("model_skill_status") or "") != "measured"]
    off_sport = [r for r in rows if asked_sport and str(r.get("sport") or "").lower() != asked_sport]
    not_a_pick = [r for r in rows if r.get("suggested") is not True]
    bad = {id(r) for r in not_a_pick + off_sport}
    return {
        "check": f"ask_headline:{asked_sport or 'all'}",
        "n": len(rows),
        "bad": len(bad),
        "limit": 0,
        "not_a_board_pick": len(not_a_pick),
        "off_sport": len(off_sport),
        "losing_model": len(losing),
        "unmeasured_model": len(unmeasured),
        "examples": [
            {"sport": r.get("sport"), "market": r.get("market"), "edge_pct": r.get("edge_pct"), "verdict": str(r.get("model_skill_verdict") or "")[:90]}
            for r in rows[:5]
        ],
    }


_OUR_SIM_RE = re.compile(r"Our sim has .*? at (\d+(?:\.\d+)?)%")


def check_sim_attribution(answer: dict, l2: dict, *, gap_pp: float = SIM_GAP_PP) -> dict:
    cards = ((answer.get("board_contract") or {}).get("cards")) or []
    n = 0
    bad = []
    for c in cards:
        m = _OUR_SIM_RE.search(str(c.get("detail") or ""))
        if not m:
            continue
        player = c.get("player") if isinstance(c.get("player"), str) else c.get("player_name")
        row = l2.get(line_key(c.get("event_id"), c.get("market"), player, c.get("side") or c.get("selection"), c.get("line"), c.get("segment")))
        if not row or row.get("sim_raw") is None or row.get("fair") is None:
            continue
        n += 1
        quoted = float(m.group(1)) / 100.0
        if abs(quoted - float(row["sim_raw"])) * 100 > gap_pp and abs(quoted - float(row["fair"])) * 100 <= 0.5:
            bad.append({"market": c.get("market"), "player": player, "quoted": round(quoted, 3), "sim_ladder": round(float(row["sim_raw"]), 3), "market_fair": round(float(row["fair"]), 3)})
    return {"check": "sim_attribution:ask_cards", "n": n, "bad": len(bad), "limit": 0, "examples": bad[:5]}


LIVE_VENUES = ("kalshi", "polymarket")


def _ts(value: Any) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else None  # a naive stamp cannot be ordered against an aware one: unknown, not a guess


def _fleet_key(x: dict) -> tuple:
    return line_key(x.get("event_id"), x.get("market"), x.get("player_name"), x.get("side"), x.get("line"), x.get("segment"))


def check_live_plan_follows_board(fleet: dict, live: dict, l2: dict) -> dict:
    """Is every live-plan position a board pick of the board build it was made from?

    Replaces `plan_vs_orders` `[2026-11-28, user "Sportsbook, live tag"]`, which compared live ORDERS with the Stage A
    plan. Those two key spaces cannot meet: the Stage A `position_key` carries the sportsbook and an order's carries the
    venue (D15). Orders against the CURRENT live plan do not work either: a plan drops a line once it is held or its game
    starts (11-28 19:30Z: 0 of 5 orders in the plans). So this reads the plans themselves, fleet-side
    (`portfolio_alignment_reader.py`, the board and both live plans in one read).

    Two tests per position:
      * the plan's own tag. A position carrying `live_ev_floor: 0` is a row the board refused on EV alone, admitted by
        the live EV floor. It is bad on every read.
      * the board's flag. A full build writes the board and then the plans; the fast refresh (about every 10 min)
        rewrites the board alone (fleet log 11-28: board 19:26:36Z, plans 19:28:15Z, board again 19:40:23Z). When the
        board read is NEWER than a plan, its flags may have moved since: that plan's untagged positions are
        `board_rebuilt`, reported and not counted.
    A venue with no live plan is bad (the executor then falls back to paper2's book). Today's orders ride along as
    information only.
    """
    board = (fleet or {}).get("board") or {}
    rows = [r for r in board.get("rows") or [] if isinstance(r, dict)]
    by_key: dict[tuple, dict] = {}
    for r in rows:
        by_key.setdefault(_fleet_key(r), r)
    board_at = _ts(board.get("written_at"))
    plans = (fleet or {}).get("plans") or {}
    n = bad = rebuilt = 0
    venues: dict[str, Any] = {}
    examples: list[dict] = []
    for v in LIVE_VENUES:
        lp = plans.get(f"live_{v}") or {}
        if not fleet or lp.get("absent") or not lp:
            venues[v] = {"plan": "absent"}
            bad += bool(fleet)
            continue
        plan_at = _ts(lp.get("generated_at"))
        same_build = board_at is not None and plan_at is not None and plan_at >= board_at
        pos = [p for p in lp.get("positions") or [] if isinstance(p, dict)]
        rec = Counter()
        for p in pos:
            n += 1
            if p.get("live_ev_floor") == 0:
                # The plan's OWN tag for a row the board refused on EV alone (`portfolio_commit` TAGs what the live EV
                # floor admitted). Not a board pick, and readable whatever build the board read is from.
                state = "ev_floor_extra"
            else:
                r = by_key.get(_fleet_key(p))
                state = "off_board" if r is None else ("suggested" if r.get("suggested") else "not_suggested")
            rec[state] += 1
            if state == "suggested":
                continue
            if state != "ev_floor_extra" and not same_build:
                rebuilt += 1
                continue
            bad += 1
            examples.append({"venue": v, "state": state, "market": p.get("market"), "side": p.get("side"), "line": p.get("line"), "player": p.get("player_name")})
        venues[v] = {"plan_at": lp.get("generated_at"), "same_build": same_build, "positions": len(pos), **dict(rec),
                     "not_placeable": sum(p.get("placeable") is False for p in pos)}
    orders = [o for o in live.get("orders") or [] if o.get("mode") == "live"]
    on_board = [l2.get(_fleet_key(o)) for o in orders]
    return {
        "check": "live_plan_follows_board",
        "n": n,
        "bad": bad,
        "limit": 0,
        "board_written_at": board.get("written_at"),
        "board_rebuilt": rebuilt,
        "venues": venues,
        "orders_today": len(orders),
        "orders_on_board_now": sum(1 for r in on_board if r),
        "orders_suggested_now": sum(1 for r in on_board if r and r.get("suggested")),
        "examples": examples[:5],
    }


# Subtrees a LIVE_TAG_SURFACES payload carries but no page renders. The Ask answer embeds the board's
# `board_contract` (25 Suggested cards on 11-29), and neither the Ask page (`syndicate.html`) nor the Ask bar
# (`ask_bar.js`) reads it: 0 references, checked 2026-11-29. Counting it read 25 of 35 Ask picks "missing" on the
# first post-load reading. The /intelligence board does render its own `board_contract`, and is stamped there.
UNRENDERED_KEYS = frozenset({"board_contract"})


def _tagged_items(payload: Any, out: list | None = None) -> list[dict]:
    """Every dict in a served payload that carries the board's `pick_id`: the surface's pick, with or without a tag.
    Subtrees under `UNRENDERED_KEYS` are skipped: they are data in the response, not a surface."""
    out = [] if out is None else out
    if isinstance(payload, dict):
        if payload.get("pick_id") and ("live_verdict" in payload or "suggested" in payload):
            out.append(payload)
        for key, value in payload.items():
            if key in UNRENDERED_KEYS:
                continue
            if isinstance(value, (dict, list)):
                _tagged_items(value, out)
    elif isinstance(payload, list):
        for value in payload:
            if isinstance(value, (dict, list)):
                _tagged_items(value, out)
    return out


LIVE_TAG_SURFACES = ("ask_all", "ask_nba", "nhl_cards", "cheat_page") + tuple(f"cheat_{s}" for s in CHEAT_SPORTS)


def cheat_page_picks(html: str) -> dict[str, Any]:
    """The cheat-sheet PAGE's own picks, from its embedded `const DATA = ...` (`cs.render_page` -> `cs.page_payload`).

    The tag is stamped in `page_payload` (`cs._stamp_live_verdict`), so only the page carries it:
    `/api/cheatsheets/<sport>/<day>` returns the sheet as written. Each pick's `suggested` is the stamp's own rule,
    `on_board is not False`. A pick keyed to a neighbouring day's shortlist carries that day's document, so it reads
    `doc_rewritten` against today's (reported, not counted).
    """
    marker = "const DATA = "
    at = html.find(marker)
    if at < 0:
        return {}
    try:
        data, _ = json.JSONDecoder().raw_decode(html, at + len(marker))
    except ValueError:
        return {}
    picks = []
    for sport, doc in (data or {}).items():
        if not isinstance(doc, dict):
            continue
        for p in doc.get("picks") or []:
            if isinstance(p, dict) and p.get("pick_id"):
                item = {"pick_id": p["pick_id"], "sport": sport, "suggested": p.get("on_board") is not False}
                if "live_verdict" in p:
                    item["live_verdict"] = p["live_verdict"]
                picks.append(item)
    return {"picks": picks}


def check_live_tag_follows_verdict(verdict: dict, got: dict) -> dict:
    """Every surface's live-buyer tag is the verdict document's, pick for pick (#861 step 3b).

    The expected tag is `live_verdict.tag_for` on the document read fleet-side, with the surface item's own
    `suggested`. Bad: a tag whose state or label differs, or a pick the document judges with no tag on the surface.
    A tag from another document version (`generated_at` differs: the build rewrote it between the two reads, or
    web's 60 s cache still held the old one) is `doc_rewritten`, reported and not counted. With no document the
    check counts nothing: a surface then shows no tag, which is the designed degraded state.
    """
    from syndicate.features.shared import live_verdict

    doc = (verdict or {}).get("doc")
    result: dict[str, Any] = {"check": "live_tag_follows_verdict", "n": 0, "bad": 0, "limit": 0,
                              "doc_generated_at": (doc or {}).get("generated_at"), "surfaces": {}, "examples": []}
    if not isinstance(doc, dict):
        result["no_document"] = True
        return result
    for surface in LIVE_TAG_SURFACES:
        stats = Counter()
        for item in _tagged_items(got.get(surface) or {}):
            expected = live_verdict.tag_for(item.get("pick_id"), doc, suggested=item.get("suggested") is True)
            served = item.get("live_verdict") if isinstance(item.get("live_verdict"), dict) else None
            if expected is None and served is None:
                continue
            stats["n"] += 1
            if served is not None and served.get("generated_at") != doc.get("generated_at"):
                stats["doc_rewritten"] += 1
                continue
            if served is None:
                stats["missing"] += 1
                why = "missing"
            elif expected is None:
                stats["unexpected"] += 1
                why = "unexpected"
            elif (served.get("state"), served.get("label")) != (expected.get("state"), expected.get("label")):
                stats["differs"] += 1
                why = "differs"
            else:
                stats["match"] += 1
                continue
            if len(result["examples"]) < 5:
                result["examples"].append({"surface": surface, "why": why, "pick_id": item.get("pick_id"),
                                           "served": (served or {}).get("label"), "expected": (expected or {}).get("label")})
        if stats:
            result["surfaces"][surface] = dict(stats)
            result["n"] += stats["n"]
            result["bad"] += stats["missing"] + stats["unexpected"] + stats["differs"]
    return result


def _tag_prices(verdict: dict | None) -> dict[tuple, dict[str, Any]]:
    """{line_key: {venue: price}} for the live buyer's bought / resting entries that name a price.

    Since `8869f8bad` (lane layer2-rail-monitor, 12-03) the live-buyer tag reads "bought at Kalshi -113" /
    "order resting at Kalshi -113" from the entry's `price`; before it the entry had none, and an older document
    still has none. The document keys lines by pick, so the line is re-keyed here the way the board's rows are.
    """
    doc = (verdict or {}).get("doc")
    out: dict[tuple, dict[str, Any]] = {}
    if not isinstance(doc, dict):
        return out
    for e in (doc.get("lines") or {}).values():
        if not isinstance(e, dict):
            continue
        # The document's lines carry no `segment` (12-09, live-rail owner): such a line is keyed `None` in the
        # segment slot, and `_tag_price_for` matches it on the other five fields only when exactly one fits.
        seg = e.get("segment")
        k = line_key(e.get("event_id"), e.get("market"), e.get("player_name"), e.get("side"), e.get("line"), seg)
        if not seg:
            k = k[:5] + (None,)
        for v, ve in (e.get("venues") or {}).items():
            vk = _venue_key(v)
            if vk and isinstance(ve, dict) and ve.get("state") in ("bought", "ordered") and ve.get("price") is not None:
                if seg:
                    out.setdefault(k, {})[vk] = ve["price"]
                else:  # every segment-less line that fits is kept, so a second one makes the match ambiguous
                    out.setdefault(k, {}).setdefault(vk, []).append(ve["price"])
    return out


def _tag_price_for(tag_prices: dict[tuple, dict[str, Any]], key: tuple, venue: str) -> tuple[Any, bool]:
    """(price, ambiguous) for one order's line at one venue.

    An exact key (the line carried its segment) wins. Otherwise a segment-less line matches on the other five
    fields, and only when exactly one such line names a price at that venue; more than one is AMBIGUOUS (not judged).
    12-08: two filled q2 alt orders counted as hidden because every segment-less line was keyed `full`.
    """
    exact = (tag_prices.get(key) or {}).get(venue)
    if exact is not None:
        return exact, False
    loose = (tag_prices.get(key[:5] + (None,)) or {}).get(venue) or []
    if len(loose) > 1:
        return None, True
    return (loose[0] if loose else None), False


def check_venue_price_hidden(live: dict, l2: dict, verdict: dict | None = None) -> dict:
    """A live order bought at a better price than the board's best, at a venue no surface shows a price for.

    Shown, in order:
    - on the board card: since step 1e (loaded 2026-11-27) the card shows Kalshi / Polymarket beside the best book
      wherever the row's quote grid prices them (`venue_prices`), and a venue that IS the best book is the Best price
      itself (`beat_best_but_shown`);
    - in the live-buyer tag, which every pick surface renders: "bought at Kalshi -113" names the price paid once
      `8869f8bad` is loaded (`shown_in_tag`). The 12-02 run found the gap this closes: Kalshi and Polymarket -113 on
      an alt spread whose row held no venue price, while the tag said only "order resting at Kalshi".
    Before step 1e was counted, the check flagged every order that beat the best book: 1 of 1 on 11-29 and 12-01.
    A shown price that differs from the order's (the board's aggregator grid, or a later fill, against the price the
    order asked) is counted in `shown_at_other_price`, not judged.
    """
    n = 0
    bad = []
    shown_better = 0
    shown_in_tag = 0
    tag_ambiguous = 0
    shown_other = []
    tag_prices = _tag_prices(verdict)
    for o in live.get("orders") or []:
        key = line_key(o.get("event_id"), o.get("market"), o.get("player_name"), o.get("side"), o.get("line"), o.get("segment"))
        row = l2.get(key)
        po, pb = american_to_prob(o.get("requested_price")), american_to_prob(row.get("price") if row else None)
        if not row or po is None or pb is None:
            continue
        n += 1
        if not po < pb - 1e-9:  # the order did not beat the board's best price: nothing better was hidden
            continue
        venue = _venue_key(o.get("book"))
        grid = row.get("venue_grid") or {}
        order_txt = f"{o.get('book')} {o.get('requested_price')}"
        if venue and (venue == _venue_key(row.get("book")) or venue in grid):
            shown_better += 1
            if venue in grid and american_to_prob(grid[venue]) != po:
                shown_other.append({"market": o.get("market"), "order": order_txt,
                                    "board_shows": f"{venue} {grid[venue]}", "board_best": f"{row.get('book')} {row.get('price')}"})
            continue
        tagged, ambiguous = _tag_price_for(tag_prices, key, venue) if venue else (None, False)
        if ambiguous:
            tag_ambiguous += 1
            continue
        if tagged is not None:
            shown_in_tag += 1
            if american_to_prob(tagged) != po:
                shown_other.append({"market": o.get("market"), "order": order_txt, "tag_shows": f"{venue} {tagged}",
                                    "board_best": f"{row.get('book')} {row.get('price')}"})
            continue
        bad.append({"market": o.get("market"), "order": order_txt,
                    "board_best": f"{row.get('book')} {row.get('price')}", "board_venues": sorted(grid),
                    "order_ev": o.get("ev_pct"), "board_ev": row.get("ev")})
    return {"check": "venue_price_hidden", "n": n, "bad": len(bad), "limit": 0, "examples": bad[:5],
            "beat_best_but_shown": shown_better, "shown_in_tag": shown_in_tag, "tag_ambiguous": tag_ambiguous,
            "shown_at_other_price": len(shown_other), "shown_examples": shown_other[:3]}


#: Layer 1 game states whose consensus is an in-play price. A pregame card's win probability is not comparable to
#: it: on 2026-11-29 22:34Z both NHL games were in play (one final at +262/-348, one live at +769/-1403) and the
#: check read +27.78 pp "away bias" off them. Absent / "unknown" is still compared, as before.
IN_PLAY_STATES = frozenset({"live", "final"})


def check_sport_card_bias(cards: dict, layer1: dict, *, limit_pp: float = 2.0, min_games: int = 5) -> dict:
    """The NHL card's away win probability against the no-vig consensus, pregame games, mean over the slate.

    A slate under `min_games` pregame games is reported (`thin`), not judged: 12-04 / 12-07 / 12-09 fired on 3-4 games,
    where a +-2 pp mean is ordinary noise (3 of 3 same sign is a coin-flip 1 in 4).
    """
    diffs = []
    skipped_in_play = 0
    for g in cards.get("games") or []:
        b = g.get("betting") or {}
        if b.get("p_away_win") is None:
            continue
        away, home = g.get("away_name") or (g.get("away") or {}).get("name"), g.get("home_name") or (g.get("home") or {}).get("name")
        for G in layer1.get("games") or []:
            if norm_team(G.get("away_team"))[:5] != norm_team(away)[:5] or norm_team(G.get("home_team"))[:5] != norm_team(home)[:5]:
                continue
            if str(G.get("state") or "").strip().lower() in IN_PLAY_STATES:
                skipped_in_play += 1
                break
            rows = [r for r in G.get("rows") or [] if r.get("market") == "h2h" and (r.get("segment") or "full") == "full"]
            if not rows:
                continue
            c = rows[0].get("consensus") or {}
            pa, ph = american_to_prob(c.get("away")), american_to_prob(c.get("home"))
            if pa is None or ph is None:
                continue
            diffs.append((float(b["p_away_win"]) - pa / (pa + ph)) * 100)
            break
    mean = statistics.mean(diffs) if diffs else None
    same_sign = max(sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)) if diffs else 0
    return {
        "check": "sport_card_bias:nhl_away_ml",
        "n": len(diffs),
        "bad": int(len(diffs) >= min_games and abs(mean) > limit_pp),
        "thin": 0 < len(diffs) < min_games,
        "limit": 0,
        "mean_signed_pp": round(mean, 2) if mean is not None else None,
        "same_sign_games": same_sign,
        "skipped_in_play": skipped_in_play,
    }


# ---------------------------------------------------------------- fetch + run


def _endpoints(day: str) -> dict[str, tuple[str, str, dict | None]]:
    eps: dict[str, tuple[str, str, dict | None]] = {
        "l2": ("GET", f"/api/board/layer2-shortlist?date={day}&limit=2000", None),
        "live": ("GET", f"/api/portfolio/live?date={day}", None),
        "l1_nhl": ("GET", f"/api/board/layer1?date={day}&sport=nhl", None),
        "nhl_cards": ("GET", f"/nhl/api/cards?date={day}", None),
        "cheat_page": ("GET", f"/cheatsheets?date={day}", None),  # HTML: `cheat_page_picks` reads its embedded data
    }
    for s in CHEAT_SPORTS:
        eps[f"cheat_{s}"] = ("GET", f"/api/cheatsheets/{s}/{day}", None)
    for k, q in ASK_QUESTIONS.items():
        eps[k] = ("POST", "/api/syndicate/query", {"question": q})
    return eps


def fetch_all(base_url: str, token: str, day: str, *, timeout: float = 150.0) -> tuple[dict[str, Any], dict[str, str]]:
    eps = _endpoints(day)

    def one(name: str):
        method, path, body = eps[name]
        headers = {"X-Admin-Token": token}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        req = urllib.request.Request(base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if name == "cheat_page":
                    return name, cheat_page_picks(raw.decode("utf-8", "replace")), None
                return name, json.loads(raw), None
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return name, {}, None  # no sheet for that sport today: absent, not failed
            return name, None, f"HTTP {exc.code}"
        except Exception as exc:  # noqa: BLE001 -- any failure makes the reading incomplete
            return name, None, type(exc).__name__

    got: dict[str, Any] = {}
    errors: dict[str, str] = {}
    with cf.ThreadPoolExecutor(MAX_IN_FLIGHT) as pool:
        for name, payload, err in pool.map(one, eps):
            if err:
                errors[name] = err
            else:
                got[name] = payload
    return got, errors


# LAPTOP (2026-12-22, `syndicate-box`): on Linux the fleet is this host, so the two fleet-side readers run `bash` directly
# (no `wsl` hop, no /mnt/c path rewrite) and the reader's `cd` goes to $HOME/Syndicate instead of the WSL user's home.
_LINUX = os.name != "nt"


def _linux_align_sh() -> str:
    """portfolio_monitor_probe.ALIGN_SH with its hard-coded WSL home made portable."""
    from portfolio_monitor_probe import ALIGN_SH

    return ALIGN_SH.replace("/home/amyn/Syndicate", '"$HOME/Syndicate"')


def _linux_fleet_reader(reader: Path, day: str, *, require_doc: bool) -> tuple[dict[str, Any], str | None]:
    """Run `reader` under refresh-worker's own interpreter at nice 19 (ALIGN_SH), on this host. Same parsing as the
    WSL path: `require_doc` is the alignment reader's rule (an empty document is an error), the verdict reader's is not."""
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory(prefix="scc_fleet_") as tmp:
        sh = Path(tmp) / "reader.sh"
        sh.write_bytes(_linux_align_sh().encode())  # LF only
        try:
            r = subprocess.run(["bash", str(sh), str(reader), day], capture_output=True, timeout=180)
        except Exception as exc:  # noqa: BLE001
            return {}, f"{type(exc).__name__}: {exc}"
    text = r.stdout.decode("utf-8", "replace").strip()
    tail = r.stderr.decode("utf-8", "replace").strip()[-200:]
    try:
        doc = json.loads(text) if text else {}
    except ValueError:
        return {}, f"reader output not JSON (rc {r.returncode}): {tail}"
    if doc.get("error"):
        return {}, str(doc["error"])
    if r.returncode or (require_doc and not doc):
        return {}, f"reader rc {r.returncode}: {tail}"
    return doc, None


def read_fleet_plans(day: str) -> tuple[dict[str, Any], str | None]:
    """The board and both live venue plans, read fleet-side in one pass (web serves neither whole).

    The portfolio monitor's own reader and runner (`portfolio_alignment_reader.py` under refresh-worker's interpreter,
    nice 19, through WSL): measured 2026-11-23 at 1.9 s and 205 MB peak on the fleet."""
    import tempfile

    if _LINUX:
        return _linux_fleet_reader(Path(__file__).resolve().parent / "portfolio_alignment_reader.py", day, require_doc=True)

    from portfolio_monitor_probe import fleet_alignment

    with tempfile.TemporaryDirectory(prefix="scc_fleet_") as tmp:
        # resolve(): the long name. TEMP can be an 8.3 path (TEMPAD~1), which WSL's /mnt/c does not resolve.
        return fleet_alignment(Path(tmp).resolve(), day)


def read_fleet_verdict(day: str) -> tuple[dict[str, Any], str | None]:
    """The day's live verdict document, read fleet-side (`live_verdict_fleet_reader.py` under refresh-worker's
    interpreter at nice 19, the portfolio monitor's own runner). Web serves it only as tags on each surface."""
    import subprocess
    import tempfile

    reader = Path(__file__).resolve().parent / "live_verdict_fleet_reader.py"
    if _LINUX:
        return _linux_fleet_reader(reader, day, require_doc=False)

    from portfolio_monitor_probe import ALIGN_SH, to_wsl_path

    with tempfile.TemporaryDirectory(prefix="scc_verdict_") as tmp:
        sh = Path(tmp).resolve() / "verdict.sh"
        sh.write_bytes(ALIGN_SH.encode())  # LF only: bash rejects CRLF
        try:
            r = subprocess.run(["wsl", "--", "bash", to_wsl_path(sh), to_wsl_path(reader), day],
                               capture_output=True, timeout=180)
        except Exception as exc:  # noqa: BLE001
            return {}, f"{type(exc).__name__}: {exc}"
    text = r.stdout.decode("utf-8", "replace").strip()
    try:
        doc = json.loads(text) if text else {}
    except ValueError:
        return {}, f"verdict reader output not JSON (rc {r.returncode}): {r.stderr.decode('utf-8', 'replace')[-200:]}"
    if doc.get("error") or r.returncode:
        return {}, str(doc.get("error") or f"verdict reader rc {r.returncode}")
    return doc, None


def run_checks(got: dict[str, Any]) -> list[dict]:
    l2 = layer2_records(got.get("l2") or {})
    cheat: dict[tuple, dict] = {}
    for s in CHEAT_SPORTS:
        for k, v in cheat_records(got.get(f"cheat_{s}") or {}).items():
            cheat.setdefault(k, v)
    checks = [
        check_same_price_ev(l2, cheat, name="cheat"),
        check_pick_flag(l2, cheat),
        check_ask_headline(got.get("ask_all") or {}, asked_sport=None),
        check_ask_headline(got.get("ask_nba") or {}, asked_sport="nba"),
        check_sim_attribution(got.get("ask_nba") or {}, l2),
        check_live_plan_follows_board(got.get("fleet") or {}, got.get("live") or {}, l2),
        check_live_tag_follows_verdict(got.get("verdict") or {}, got),
        check_venue_price_hidden(got.get("live") or {}, l2, got.get("verdict")),
        check_sport_card_bias(got.get("nhl_cards") or {}, got.get("l1_nhl") or {}),
    ]
    for c in checks:
        c["verdict"] = "OVER" if c["bad"] > c["limit"] else "OK"
    return checks


def main(argv: list[str] | None = None) -> int:
    from _base_url import admin_token, default_base_url

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-url", default=default_base_url())
    ap.add_argument("--date", default=None, help="slate date (default: today, America/Chicago)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write", default=None, help="write the full reading as JSON to this path")
    ap.add_argument("--history", default=None,
                    help="append one summary line (date, read window, rc, per-check n/bad/verdict) to this JSONL file")
    args = ap.parse_args(argv)

    if args.date:
        day = args.date
    else:
        from zoneinfo import ZoneInfo

        day = dt.datetime.now(ZoneInfo("America/Chicago")).date().isoformat()
    token = admin_token(args.base_url)
    if not token or len(token) > 256 or "\x00" in token:
        print("ADMIN TOKEN UNREADABLE (wsl.exe hop failed?) -- no reading taken", file=sys.stderr)
        return 2
    started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    got, errors = fetch_all(args.base_url.rstrip("/"), token, day)
    fleet, fleet_err = read_fleet_plans(day)
    if fleet_err:
        errors["fleet"] = fleet_err  # the live-plan check cannot be judged: the reading is incomplete, not a pass
    else:
        got["fleet"] = fleet
    verdict, verdict_err = read_fleet_verdict(day)
    if verdict_err:
        errors["verdict"] = verdict_err  # the live-tag check cannot be judged: incomplete, not a pass
    else:
        got["verdict"] = verdict
    finished = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    checks = run_checks(got)
    reading = {"date": day, "base_url": args.base_url, "read_from": started, "read_to": finished, "fetch_errors": errors, "checks": checks}
    if args.write:
        Path(args.write).write_text(json.dumps(reading, indent=1, default=str), encoding="utf-8")
    if args.json:
        print(json.dumps(reading, indent=1, default=str))
    else:
        print(f"surface consistency  date={day}  read {started} .. {finished}")
        for c in checks:
            extra = {k: v for k, v in c.items() if k not in ("check", "n", "bad", "limit", "verdict") and not k.endswith("examples")}
            print(f"  {c['verdict']:4s} {c['check']:34s} bad {c['bad']:>4} of {c['n']:<5} {json.dumps(extra, default=str) if extra else ''}")
        if errors:
            print(f"  FETCH ERRORS (reading incomplete): {errors}")
    rc = reading_rc(checks, errors)
    if args.history:
        with open(args.history, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(history_line(reading, rc), default=str) + "\n")
    return rc


def reading_rc(checks: list[dict], errors: dict) -> int:
    """0 every check within its limit / 1 any OVER / 2 the reading is incomplete (a fetch failed)."""
    if errors:
        return 2
    return 1 if any(c["verdict"] == "OVER" for c in checks) else 0


def history_line(reading: dict, rc: int) -> dict:
    """The one-line summary `--history` appends: enough to see a check drift across days, none of the examples."""
    return {
        "date": reading.get("date"),
        "read_from": reading.get("read_from"),
        "read_to": reading.get("read_to"),
        "rc": rc,
        "fetch_errors": reading.get("fetch_errors") or {},
        "checks": {c["check"]: {"n": c.get("n"), "bad": c.get("bad"), "verdict": c.get("verdict")}
                   for c in reading.get("checks") or []},
    }


if __name__ == "__main__":
    raise SystemExit(main())
