"""READ-ONLY follow-up: NBA live pregame game-line orders, split by sim_view and model-edge sign/size."""
import collections, sys
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import census as c  # reuses its loaded rows (prints its table first)

pre = [o for o in c.rows if c.fam(o.get("market")) == "game" and c.phase(o) == "pregame"
       and o.get("outcome") in ("won", "lost", "push")]


def bucket(o):
    me = float(o.get("model_edge_pct") or 0)
    if abs(me) < 0.1:
        return "eq(|e|<0.1)"
    s = "+" if me > 0 else "-"
    a = abs(me)
    return f"{s}{'0.1-2' if a < 2 else '2-5' if a < 5 else '5+'}"


def show(title, keyf):
    print("\n" + title)
    g = collections.defaultdict(list)
    for o in pre:
        g[keyf(o)].append(o)
    for k in sorted(g):
        os_ = g[k]
        st = sum(float(o.get("fill_stake_dollars") or 0) for o in os_)
        pn = sum(float(o.get("pnl_dollars") or 0) for o in os_)
        ev = sum(float(o.get("ev_pct") or 0) * float(o.get("fill_stake_dollars") or 0) for o in os_) / st if st else 0
        ci = c.boot([float(o.get("pnl_dollars") or 0) for o in os_], [float(o.get("fill_stake_dollars") or 0) for o in os_],
                    [o.get("event_id") for o in os_])
        cis = f"[{ci[0]:+.3f}, {ci[1]:+.3f}]" if ci else "n/a"
        games = len({o.get('event_id') for o in os_})
        print(f"  {str(k):28} n={len(os_):4} games={games:3} stake=${st:8.2f} pnl=${pn:8.2f} roi={pn/st if st else 0:+.3f} {cis:>18} stake-wtd ev_pct={ev:+.2f}")


show("by sim_view", lambda o: str(o.get("sim_view")))
show("by model_edge_pct bucket (sign = model vs the bet side)", bucket)
show("by market family", lambda o: str(o.get("market")).split("_")[0] + ("_alt" if "_alt" in str(o.get("market")) else ""))
show("by venue", lambda o: str(o.get("venue")))
show("by month", lambda o: str(o.get("selected_date"))[:7])
