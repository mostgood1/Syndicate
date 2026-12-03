"""#780 paper track: the PASSED PREREG_780 rule, forward, at real book prices. READ-ONLY, no stakes.

Lane college-basketball-owner (user "proceed", 2026-12-03). The registered grade PASSED on 12-02 (n 200, hit 0.640,
lower bound 0.584 vs 0.524; `.syndicate/findings_2026-11-13_ncaab_edge20_prereg.md`). Its registration licenses ONLY
this next step: a paper track of the same rule at real taken prices. It licenses no stakes.

THE RULE (unchanged from PREREG_780, `scripts/live_totals_grade.py`): NCAAB priced full-game live totals; each game's
FIRST state with |engine P(over) - market fair| >= 20 pp at quote age <= 30 s; bet the model's side. Engine number =
`model_home_win_prob_unscaled`, else `_uncalibrated`, else the served number (amendments 1 and 3).

THE PRICE (what "taken" means here, fixed before any outcome is read): from the NCAAB book-quote shards
(`<data root>/ncaab_source/tracking/book_quotes/<date>.jsonl`, the ledger date and the day after), every quote for the
same event, totals / full, the model's side and the SAME line, CAPTURED (`captured_at`: the quote was standing then) at
or before the state's `recorded_at` and no more than 120 s before it (the board's pricing ceiling); per bookmaker the
newest such capture. Reported: the BEST American
price among those books (the price a bettor shopping the quoted books could take) and the count of books. A pick with no
such quote is recorded as `no_price` and excluded from ROI (counted).

POPULATION: ledger dates >= 2026-12-02 (after the registered grade). Outcomes are NOT read before 2026-12-16
(`GRADE_FROM`): the live-edge thread's pre-registered R1/R2 population (12-02..12-15, `scripts/live_edge_prereg_1202.py`)
includes NCAAB totals flags and must stay unread until it is graded.

    record:  python3 scripts/prereg_780_paper_track.py record   # picks + prices, no outcomes
    grade:   python3 scripts/prereg_780_paper_track.py grade    # refuses before GRADE_FROM; hit, ROI at taken prices
Run on the fleet host at nice 19.
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import os
import sys
from collections import defaultdict

DATA = os.environ.get("SYNDICATE_DATA_ROOT") or os.path.expanduser("~/syndicate-prod/data")
FROM = "2026-12-02"
GRADE_FROM = dt.date(2026, 12, 16)
EDGE_PP = 20.0
MAX_QUOTE_AGE_S = 30.0
MAX_PRICE_AGE_S = 120.0  # the board's own quote ceiling; set 12-03 before any outcome, after 30 s priced 31 of 60


def ts(s):
    s = str(s or "").strip().replace("Z", "+00:00")
    if not s:
        return None
    if " " in s and "T" not in s:
        s = s.replace(" ", "T", 1)
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def engine_prob(r):
    for key in ("model_home_win_prob_unscaled", "model_home_win_prob_uncalibrated", "model_home_win_prob"):
        if r.get(key) is not None:
            return float(r[key])
    return None


def first_states(until=None):
    rows = []
    for f in sorted(glob.glob(f"{DATA}/ncaab_source/data/live_gameline_ledger/live_gameline_ledger_*.jsonl")):
        d = f[-16:-6]
        if d < FROM or (until and d > until):
            continue
        seen = set()
        for line in open(f):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("market") != "totals" or r.get("segment") != "full" or not r.get("priceable"):
                continue
            pm, pf = engine_prob(r), r.get("market_fair_prob")
            if pm is None or pf is None or r.get("line") is None:
                continue
            key = (r.get("event_id"), r.get("live_state_as_of") or r.get("recorded_at"), float(r["line"]))
            if key in seen:
                continue
            seen.add(key)
            qa = r.get("quote_age_seconds")
            rows.append({"g": r.get("event_id"), "date": d, "t": r.get("recorded_at"), "line": float(r["line"]),
                         "pm": pm, "pf": float(pf), "edge": abs(pm - float(pf)) * 100.0, "qa": qa,
                         "side": "over" if pm > float(pf) else "under", "home": r.get("home_team"),
                         "away": r.get("away_team")})
    first = {}
    for x in sorted(rows, key=lambda x: ts(x["t"]) or dt.datetime.max.replace(tzinfo=dt.timezone.utc)):
        if x["g"] in first:
            continue
        if x["edge"] >= EDGE_PP and x["qa"] is not None and float(x["qa"]) <= MAX_QUOTE_AGE_S:
            first[x["g"]] = x
    return sorted(first.values(), key=lambda x: ts(x["t"]))


def attach_prices(picks):
    by_date = defaultdict(list)
    for p in picks:
        by_date[p["date"]].append(p)
    for d, ps in by_date.items():
        want = {(p["g"], p["side"], p["line"]) for p in ps}
        quotes = defaultdict(list)
        day = dt.date.fromisoformat(d)
        for shard in (day, day + dt.timedelta(days=1)):
            path = f"{DATA}/ncaab_source/tracking/book_quotes/{shard.isoformat()}.jsonl"
            if not os.path.exists(path):
                continue
            for line in open(path):
                try:
                    q = json.loads(line)
                except ValueError:
                    continue
                if q.get("market") != "totals" or q.get("segment") != "full" or q.get("line") is None:
                    continue
                k = (q.get("event_id"), str(q.get("selection") or "").lower(), float(q["line"]))
                if k in want and q.get("price") is not None:
                    quotes[k].append((ts(q.get("captured_at")), q.get("bookmaker"), int(q["price"])))
        for p in ps:
            t = ts(p["t"])
            newest = {}
            for (u, book, price) in quotes.get((p["g"], p["side"], p["line"]), []):
                if u is None or t is None or u > t or (t - u).total_seconds() > MAX_PRICE_AGE_S:
                    continue
                if book not in newest or u > newest[book][0]:
                    newest[book] = (u, price)
            prices = [v[1] for v in newest.values()]
            p["books"] = len(prices)
            p["best_price"] = max(prices, key=lambda a: a / 100.0 if a > 0 else 100.0 / -a) if prices else None
    return picks


def payout(price):
    return price / 100.0 if price > 0 else 100.0 / -price


def main():
    mode = (sys.argv[1] if len(sys.argv) > 1 else "record").strip().lower()
    if mode not in ("record", "grade"):
        raise SystemExit("mode is record or grade")
    if mode == "grade" and dt.date.today() < GRADE_FROM and os.environ.get("PAPER_780_GRADE_EARLY") != "1":
        raise SystemExit(f"grade refuses before {GRADE_FROM}: the 12-02..12-15 R1/R2 population stays unread")
    picks = attach_prices(first_states())
    by_date = defaultdict(int)
    for p in picks:
        by_date[p["date"]] += 1
    priced = [p for p in picks if p.get("best_price") is not None]
    print(f"#780 paper track: {len(picks)} picks on ledger dates {FROM}.. ; with a taken price {len(priced)} "
          f"(no_price {len(picks) - len(priced)}); per date {dict(sorted(by_date.items()))}; "
          f"sides over {sum(p['side'] == 'over' for p in picks)} / under {sum(p['side'] == 'under' for p in picks)}")
    if priced:
        best = sorted(p["best_price"] for p in priced)
        print(f"  best taken price: median {best[len(best) // 2]}, books per pick median "
              f"{sorted(p['books'] for p in priced)[len(priced) // 2]}")
    if mode == "record":
        return
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
    import live_totals_grade as g  # ESPN finals, the registered grade's own matcher

    finals_by_date = {}
    won = lost = push = 0
    units = 0.0
    for p in priced:
        if p["date"] not in finals_by_date:
            d0 = dt.date.fromisoformat(p["date"])
            idx = {}
            for d in (d0, d0 + dt.timedelta(days=1)):
                idx.update(g.finals("ncaab", d))
            finals_by_date[p["date"]] = idx
        hit = g.match(finals_by_date[p["date"]], p["home"], p["away"])
        if hit is None:
            continue
        total = finals_by_date[p["date"]][hit][2]
        if total == p["line"]:
            push += 1
            continue
        win = (total > p["line"]) == (p["side"] == "over")
        won, lost = won + win, lost + (not win)
        units += payout(p["best_price"]) if win else -1.0
    n = won + lost
    print(f"  GRADED {n} (push {push}): hit {won / n:.3f}, paper ROI at taken prices {units / n:+.3f} per unit"
          if n else "  GRADED 0")


if __name__ == "__main__":
    main()
