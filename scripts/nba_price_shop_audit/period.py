"""READ-ONLY: NBA live pregame game-line orders, realised vs claimed, before/after 2026-11-10 (decision-record keep start)
and by fair - win calibration. Evaluation owner 2026-12-03."""
import collections, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import census as c  # noqa: E402

pre = [o for o in c.rows if c.fam(o.get("market")) == "game" and c.phase(o) == "pregame"
       and o.get("outcome") in ("won", "lost", "push")]
f = lambda o, k: float(o.get(k) or 0)
g = collections.defaultdict(list)
for o in pre:
    d = str(o.get("selected_date"))
    g["a 10-20..11-09" if d < "2026-11-10" else "b 11-10..12-02"].append(o)
    g["week " + d[:8] + ("0-" if d[8] < "1" else "1-" if d[8] < "2" else "2-" if d[8] < "3" else "3-")].append(o)
print()
for k in sorted(g):
    os_ = g[k]
    st = sum(f(o, "fill_stake_dollars") for o in os_); pn = sum(f(o, "pnl_dollars") for o in os_)
    fees = sum(f(o, "fees_dollars") for o in os_)
    ev = sum(f(o, "ev_pct") * f(o, "fill_stake_dollars") for o in os_) / st if st else 0
    ci = c.boot([f(o, "pnl_dollars") for o in os_], [f(o, "fill_stake_dollars") for o in os_], [o.get("event_id") for o in os_])
    cis = f"[{ci[0]:+.3f}, {ci[1]:+.3f}]" if ci else "n/a"
    print(f"{k:20} n={len(os_):4} stake=${st:8.2f} roi={pn/st if st else 0:+.3f} {cis:>18} claimed_ev={ev:+.2f}% fees={fees/st if st else 0:.3f}")
