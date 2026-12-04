import json, math, collections
from statistics import NormalDist
N = NormalDist(); O = "/mnt/c/tmp/oversight_nba_live/"
S = [json.loads(l) for l in open(O + "states.jsonl")]
def ph(p): return "early" if p < .35 else "mid" if p < .70 else "late" if p < .90 else "close"
def y_(s):
    h, a, m, L = s["fh"], s["fa"], s["m"], s["line"]
    if m == "h2h" or L is None: return None
    v = h + a if m.startswith("totals") else h - a
    return None if v == L else (1.0 if v > L else 0.0)
c = lambda p: min(max(p, 1e-4), 1 - 1e-4)
ll = lambda p, y: -(y * math.log(c(p)) + (1 - y) * math.log(1 - c(p)))
R = []
for s in S:
    y = y_(s)
    if y is None: continue
    s["y"], s["ph"] = y, ph(s["prog"]); R.append(s)
print("== (1) alts: does tempering toward 50% create the edge? fair bands, served vs unscaled vs fair ==")
for m in ("spreads_alt", "totals_alt", "spreads", "totals"):
    for band in ((0, .2), (.2, .35), (.35, .65), (.65, .8), (.8, 1)):
        r = [s for s in R if s["m"] == m and band[0] <= s["pf"] < band[1] and s.get("raw") is not None]
        if len(r) < 200: continue
        n = len(r); hit = sum(s["y"] for s in r) / n
        print(f"{m:12} fair {band[0]:.2f}-{band[1]:.2f} n={n:6} hit={hit:.3f} fair={sum(s['pf'] for s in r)/n:.3f} "
              f"served={sum(s['pm'] for s in r)/n:.3f} unscaled={sum(s['raw'] for s in r)/n:.3f} | LL served-fair={sum(ll(s['pm'],s['y'])-ll(s['pf'],s['y']) for s in r)/n:+.4f} unscaled-fair={sum(ll(s['raw'],s['y'])-ll(s['pf'],s['y']) for s in r)/n:+.4f}")
print("\n== (2) remaining-points projection (totals main), by phase and by quarter ==")
for p in ("early", "mid", "late", "close"):
    r = [s for s in R if s["m"] == "totals" and s["ph"] == p and s.get("tm") is not None and s.get("hs") is not None]
    rem_m = [s["tm"] - s["hs"] - s["as"] for s in r]; rem_a = [s["fh"] + s["fa"] - s["hs"] - s["as"] for s in r]
    rem_l = [s["line"] - s["hs"] - s["as"] for s in r]
    n = len(r)
    print(f"{p:6} n={n:5} remaining: model={sum(rem_m)/n:6.1f} line={sum(rem_l)/n:6.1f} actual={sum(rem_a)/n:6.1f}  model/actual={sum(rem_m)/sum(rem_a):.3f} line/actual={sum(rem_l)/sum(rem_a):.3f}")
print("\n== (3) total bias by date (early+mid main totals): model-final ==")
by = collections.defaultdict(list)
for s in R:
    if s["m"] == "totals" and s["ph"] in ("early", "mid") and s.get("tm") is not None: by[s["date"]].append(s["tm"] - s["fh"] - s["fa"])
for d in sorted(by): print(d, len(by[d]), f"{sum(by[d])/len(by[d]):+.1f}")
print("\n== (4) margin bias: model margin - final margin, early+mid, home side ==")
r = [s for s in R if s["m"] == "spreads" and s["ph"] in ("early", "mid") and s.get("mm") is not None]
print(len(r), f"{sum(s['mm'] - (s['fh'] - s['fa']) for s in r)/len(r):+.2f}", "line-implied:", f"{sum(s['line'] - (s['fh'] - s['fa']) for s in r)/len(r):+.2f}")
print("\n== (5) state lag in seconds (recorded_at - live_state_as_of) ==")
import datetime as dt
t = lambda x: dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
lags = sorted((t(s["rec"]) - t(s["asof"])).total_seconds() for s in R if s.get("asof") and s["m"] in ("spreads", "totals"))
q = lambda f: lags[int(f * (len(lags) - 1))]
print("n", len(lags), "p10/50/90/99:", q(.1), q(.5), q(.9), q(.99))
