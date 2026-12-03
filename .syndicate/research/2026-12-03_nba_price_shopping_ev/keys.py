"""READ-ONLY survey of NBA orders' fields (oversight idle item, 2026-12-03)."""
import collections, json, sys
from syndicate.features.shared import execution_ledger as el

live = list(el._load().get("orders") or [])
if not live:
    print("REFUSE: live document empty (keyvalue read failed?)"); sys.exit(4)
orders = el.full_history_orders()
print("orders", len(orders), "live doc", len(live))
nba = [o for o in orders if str(o.get("sport", "")).lower() == "nba"]
print("nba", len(nba))
keys = collections.Counter()
for o in nba:
    keys.update(o.keys())
print(sorted(keys.items(), key=lambda kv: -kv[1]))
for f in ("mode", "paper", "venue", "market", "market_type", "segment", "phase", "status", "outcome", "side_picked_by", "source"):
    print(f, collections.Counter(str(o.get(f)) for o in nba).most_common(12))
o = [x for x in nba if x.get("model_probability") is not None][-1:] or nba[-1:]
for x in o:
    print(json.dumps({k: (v if not isinstance(v, (dict, list)) else (v if len(json.dumps(v, default=str)) < 400 else type(v).__name__)) for k, v in x.items()}, default=str)[:4000])
