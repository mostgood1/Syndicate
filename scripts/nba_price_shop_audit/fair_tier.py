"""READ-ONLY: what was each NBA live pregame game-line order's fair benchmarked against?

Evaluation owner, 2026-12-03, on the basketball owner's lead: 582 settled NBA pregame orders, stake-weighted
claimed ev_pct +3.86% gross, realised ROI -7.5% [-17.1, +1.4]. Orders do not store `fair_method`; the board's
decision record does (`MarketFair.fair_method`), and since 2026-11-10 each build's PREGAME records are kept per line
key in `<date>.pregame_lines.jsonl.gz` (`decision_record.read_pregame_lines`). Orders and records share
`decision_record.line_key` (book-free). This joins them and splits realised ROI by the fair tier, the books behind
it, and how far the order's own claimed fair sat from the record's p_market. Writes nothing.

Run on the fleet: bash scripts/nba_price_shop_audit/run.sh fair_tier.py   (from ~/Syndicate at a commit carrying it)
"""
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import census as c  # noqa: E402  (loads c.rows: live filled NBA orders; prints nothing on import beyond its table)

from syndicate.features.shared import decision_record as dr  # noqa: E402


def f(o, k):
    try:
        return float(o.get(k) or 0)
    except (TypeError, ValueError):
        return 0.0


def net_profit(price):
    p = float(price)
    if p >= 100:
        return p / 100.0
    if p <= -100:
        return 100.0 / -p
    if 1.0 < p < 100:  # decimal
        return p - 1.0
    return None


pre = [o for o in c.rows if c.fam(o.get("market")) == "game" and c.phase(o) == "pregame"
       and o.get("outcome") in ("won", "lost", "push")]
by_date = collections.defaultdict(list)
for o in pre:
    by_date[str(o.get("selected_date"))].append(o)

index = {}
for day in sorted(by_date):
    for row in dr.read_pregame_lines(day):
        rec = row.get("last") or row.get("first") or {}
        index[(day, row["k"])] = rec

joined, missing = [], collections.Counter()
for day, os_ in by_date.items():
    for o in os_:
        rec = index.get((day, dr.line_key(o)))
        if rec is None:
            missing["no_record" if day >= "2026-11-10" else "before_keep_started"] += 1
            continue
        joined.append((o, rec))
print(f"\npregame settled game-line orders {len(pre)}; joined {len(joined)}; unjoined {dict(missing)}")


def order_fair(o):
    np_ = net_profit(o.get("requested_price") or o.get("fill_price") or 0)
    if np_ is None or o.get("ev_pct") is None:
        return None
    return (f(o, "ev_pct") / 100.0 + 1.0) / (np_ + 1.0)


def summ(title, keyf):
    print("\n" + title)
    g = collections.defaultdict(list)
    for o, rec in joined:
        g[keyf(o, rec)].append(o)
    for k in sorted(g, key=str):
        os_ = g[k]
        st = sum(f(o, "fill_stake_dollars") for o in os_)
        pn = sum(f(o, "pnl_dollars") for o in os_)
        ev = sum(f(o, "ev_pct") * f(o, "fill_stake_dollars") for o in os_) / st if st else 0
        fairs = [x for x in (order_fair(o) for o in os_) if x is not None]
        dec = [o for o in os_ if o.get("outcome") in ("won", "lost")]
        wr = sum(o.get("outcome") == "won" for o in dec) / len(dec) if dec else float("nan")
        ci = c.boot([f(o, "pnl_dollars") for o in os_], [f(o, "fill_stake_dollars") for o in os_],
                    [o.get("event_id") for o in os_])
        cis = f"[{ci[0]:+.3f}, {ci[1]:+.3f}]" if ci else "n/a"
        mf = sum(fairs) / len(fairs) if fairs else float("nan")
        print(f"  {str(k):34} n={len(os_):4} games={len({o.get('event_id') for o in os_}):3} stake=${st:8.2f} "
              f"roi={pn / st if st else 0:+.3f} {cis:>18} claimed_ev={ev:+.2f}% mean_fair={mf:.3f} win={wr:.3f}")


def mk(rec):
    return rec.get("market") or {}


def books_bucket(o, rec):
    b = mk(rec).get("books_quoting")
    if b is None:
        return "books=?"
    b = int(b)
    return "books=1" if b <= 1 else "books=2-3" if b <= 3 else "books=4-6" if b <= 6 else "books=7+"


def gap_bucket(o, rec):
    pm, of = mk(rec).get("p_market"), order_fair(o)
    if pm is None or of is None:
        return "gap=?"
    d = (of - float(pm)) * 100
    return "order_fair-record_p_market " + ("<-1pp" if d < -1 else "-1..+1pp" if d <= 1 else ">+1pp")


summ("by fair_method (the tier that produced the fair)", lambda o, rec: mk(rec).get("fair_method"))
summ("by devig_method", lambda o, rec: mk(rec).get("devig_method"))
summ("by books_quoting behind the fair", books_bucket)
summ("by venue x fair_method", lambda o, rec: f"{o.get('venue')}|{mk(rec).get('fair_method')}")
summ("order's claimed fair vs the record's p_market (same line, last pregame build)", gap_bucket)
summ("suspect_stale on the record", lambda o, rec: f"suspect_stale={mk(rec).get('suspect_stale')}")
