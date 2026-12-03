"""READ-ONLY: do NBA prop orders where the sim has a view beat those where it doesn't, at the same claimed EV?

All settled NBA prop orders (paper + live, pregame, full game). Realised ROI minus claimed ev_pct,
split by sim_view and by model_edge_pct bucket, game bootstrap. If sim 'agrees' rows beat 'neutral'
rows on (ROI - claimed EV), the prop model carries information the fair does not. Writes nothing.
"""
import collections, datetime as dt, random, sys
from syndicate.features.shared import execution_ledger as el

if not list(el._load().get("orders") or []):
    print("REFUSE: live document empty"); sys.exit(4)


def ts(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


f = lambda o, k: float(o.get(k) or 0)
rows = []
for o in el.full_history_orders():
    if str(o.get("sport", "")).lower() != "nba" or not str(o.get("market", "")).startswith("player_"):
        continue
    if o.get("status") != "filled" or o.get("outcome") not in ("won", "lost", "push"):
        continue
    if str(o.get("segment") or "full") != "full":
        continue
    s, c = ts(o.get("submitted_at")), ts(o.get("commence_time"))
    if not s or not c or s >= c:
        continue
    if f(o, "fill_stake_dollars") <= 0:
        continue
    rows.append(o)


def edge_bucket(o):
    me = o.get("model_edge_pct")
    if me is None:
        return "none"
    me = float(me)
    if abs(me) < 0.1:
        return "0 eq"
    a = abs(me)
    b = "0.1-2" if a < 2 else "2-5" if a < 5 else "5-10" if a < 10 else "10+"
    return ("+" if me > 0 else "-") + b


def boot_diff(os_, n=2000, seed=11):
    # per-game sums of pnl, stake, and claimed ev dollars; stat = (pnl - ev$) / stake
    by = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    for o in os_:
        g = by[o.get("event_id")]
        g[0] += f(o, "pnl_dollars"); g[1] += f(o, "fill_stake_dollars"); g[2] += f(o, "ev_pct") / 100 * f(o, "fill_stake_dollars")
    gs = list(by.values())
    if len(gs) < 10:
        return None
    rnd = random.Random(seed); out = []
    for _ in range(n):
        smp = [gs[rnd.randrange(len(gs))] for _ in gs]
        st = sum(x[1] for x in smp)
        out.append((sum(x[0] for x in smp) - sum(x[2] for x in smp)) / st)
    out.sort()
    return out[int(.025 * n)], out[int(.975 * n)]


def show(title, keyf, sub=None):
    print("\n" + title)
    g = collections.defaultdict(list)
    for o in (sub or rows):
        g[keyf(o)].append(o)
    for k in sorted(g):
        os_ = g[k]
        st = sum(f(o, "fill_stake_dollars") for o in os_)
        pn = sum(f(o, "pnl_dollars") for o in os_)
        ev = sum(f(o, "ev_pct") / 100 * f(o, "fill_stake_dollars") for o in os_) / st
        ci = boot_diff(os_)
        cis = f"[{ci[0]:+.3f}, {ci[1]:+.3f}]" if ci else "n/a"
        print(f"  {str(k):26} n={len(os_):5} games={len({o.get('event_id') for o in os_}):4} stake=${st:9.2f} "
              f"roi={pn/st:+.3f} claimed_ev={ev:+.3f} roi-ev={pn/st-ev:+.3f} {cis}")


print(f"NBA settled pregame full-game prop orders: {len(rows)}; "
      f"{min(o['selected_date'] for o in rows)}..{max(o['selected_date'] for o in rows)}; "
      f"mode {collections.Counter(o.get('mode') for o in rows)}")
show("by sim_view (all)", lambda o: str(o.get("sim_view")))
show("by model_edge_pct bucket (all)", edge_bucket)
show("by mode x sim_view", lambda o: (o.get("mode"), str(o.get("sim_view"))))
show("by market x sim_view", lambda o: (o.get("market"), str(o.get("sim_view"))))
show("by month x sim_view", lambda o: (str(o.get("selected_date"))[:7], str(o.get("sim_view"))))
