"""READ-ONLY: pooled NBA live pregame game-line ROI vs claimed EV (gross and net)."""
import sys
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import census as c

pre = [o for o in c.rows if c.fam(o.get("market")) == "game" and c.phase(o) == "pregame"
       and o.get("outcome") in ("won", "lost", "push")]
f = lambda o, k: float(o.get(k) or 0)
st = sum(f(o, "fill_stake_dollars") for o in pre)
pn = sum(f(o, "pnl_dollars") for o in pre)
fees = sum(f(o, "fees_dollars") for o in pre)
evg = sum(f(o, "ev_pct") * f(o, "fill_stake_dollars") for o in pre) / st
netrows = [o for o in pre if o.get("ev_net_pct") is not None]
stn = sum(f(o, "fill_stake_dollars") for o in netrows)
evn = sum(f(o, "ev_net_pct") * f(o, "fill_stake_dollars") for o in netrows) / stn if stn else float("nan")
ci = c.boot([f(o, "pnl_dollars") for o in pre], [f(o, "fill_stake_dollars") for o in pre], [o.get("event_id") for o in pre])
print(f"\nPOOLED pregame game-line live NBA: n={len(pre)} games={len({o.get('event_id') for o in pre})} stake=${st:.2f} pnl=${pn:.2f} "
      f"roi={pn/st:+.3f} CI [{ci[0]:+.3f}, {ci[1]:+.3f}] fees=${fees:.2f} ({fees/st:.3f} of stake) "
      f"claimed ev_pct gross {evg:+.2f}% / net {evn:+.2f}% on {len(netrows)} rows")
