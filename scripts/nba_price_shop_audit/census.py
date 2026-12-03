"""READ-ONLY: live NBA orders split by whether the model had an independent view.

Question (basketball-owner lane, 2026-12-02 CAUSE line, "not yet measured on settled
orders"): ~75% of NBA pregame game-line rows carry model == market (anchored). Do live-money
NBA orders come from those rows, and how have model-view vs no-model-view orders done?
Oversight idle item, 2026-12-03. Writes nothing.
"""
import collections, datetime as dt, math, random, sys
from syndicate.features.shared import execution_ledger as el

live_doc = list(el._load().get("orders") or [])
if not live_doc:
    print("REFUSE: live document empty"); sys.exit(4)
rows = [o for o in el.full_history_orders()
        if str(o.get("sport", "")).lower() == "nba" and o.get("mode") == "live"
        and o.get("status") == "filled"]


def ts(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def fam(m):
    m = str(m or "")
    return "game" if m.split("_")[0] in ("h2h", "spreads", "totals") else "prop"


def view(o):
    me = o.get("model_edge_pct")
    try:
        me = float(me)
    except (TypeError, ValueError):
        me = None
    sv = str(o.get("sim_view") or "none")
    if me is None:
        return "no_model_field"
    return "model_eq_market" if abs(me) < 0.1 else "model_view"


def phase(o):
    s, c = ts(o.get("submitted_at")), ts(o.get("commence_time"))
    if not s or not c:
        return "unknown"
    return "pregame" if s < c else "inplay"


cells = collections.defaultdict(list)
for o in rows:
    key = (fam(o.get("market")), phase(o), view(o))
    cells[key].append(o)


def boot(pnls, stakes, games, n=2000, seed=7):
    by = collections.defaultdict(lambda: [0.0, 0.0])
    for p, s, g in zip(pnls, stakes, games):
        by[g][0] += p; by[g][1] += s
    gs = list(by.values())
    if len(gs) < 5:
        return None
    rnd = random.Random(seed); out = []
    for _ in range(n):
        smp = [gs[rnd.randrange(len(gs))] for _ in gs]
        st = sum(x[1] for x in smp)
        out.append(sum(x[0] for x in smp) / st if st else 0)
    out.sort()
    return out[int(0.025 * n)], out[int(0.975 * n)]


print(f"live filled NBA orders: {len(rows)}; dates {min(o['selected_date'] for o in rows)}..{max(o['selected_date'] for o in rows)}")
print(f"{'family':5} {'phase':8} {'view':16} {'n':>5} {'settled':>7} {'stake$':>9} {'pnl$':>9} {'roi':>7} {'95% CI (game boot)':>20}  sim_view mix / side_picked_by")
for key in sorted(cells):
    os_ = cells[key]
    st = [o for o in os_ if o.get("outcome") in ("won", "lost", "push")]
    stake = sum(float(o.get("fill_stake_dollars") or 0) for o in st)
    pnl = sum(float(o.get("pnl_dollars") or 0) for o in st)
    ci = boot([float(o.get("pnl_dollars") or 0) for o in st], [float(o.get("fill_stake_dollars") or 0) for o in st],
              [o.get("event_id") for o in st])
    cis = f"[{ci[0]:+.3f}, {ci[1]:+.3f}]" if ci else "n/a"
    mix = collections.Counter(str(o.get("sim_view")) for o in os_).most_common(3)
    spb = collections.Counter(str(o.get("side_picked_by")) for o in os_).most_common(2)
    print(f"{key[0]:5} {key[1]:8} {key[2]:16} {len(os_):5} {len(st):7} {stake:9.2f} {pnl:9.2f} {pnl/stake if stake else 0:+7.3f} {cis:>20}  {mix} {spb}")
