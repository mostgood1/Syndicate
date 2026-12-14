"""READ-ONLY: what are the NBA prop book lines whose de-vigged consensus is < 0.1 or > 0.9? (basketball owner 2026-12-08)"""
import json, os, sys, collections, statistics as st
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta
import unanch_grade_lib as U
from syndicate.features.shared.odds_book_quotes import iter_book_quotes
from syndicate.features.shared.prop_projections import _norm_name

out = []; per_book = collections.Counter(); all_book = collections.Counter()
d = date(2026, 11, 21)
while d <= date(2026, 12, 7):
    ds = d.isoformat(); d += timedelta(days=1)
    box = U.boxes(ds)
    last = {}
    for q in iter_book_quotes("nba", ds):
        if q.get("kind") != "prop" or q.get("market") not in U.STAT or str(q.get("segment") or "full") != "full":
            continue
        ts, ct = str(q.get("snapshot_ts") or ""), str(q.get("commence_time") or "")
        if not ts or not ct or ts.replace("Z", "+00:00") >= ct.replace("Z", "+00:00"):
            continue
        k = (q["event_id"], q["market"], q["player_name"], float(q["line"]), q["bookmaker"], q["selection"])
        if k not in last or ts > last[k][0]:
            last[k] = (ts, q)
    pairs = collections.defaultdict(dict)
    for (ev, m, pl, line, bk, sel), (ts, q) in last.items():
        pairs[(ev, m, pl, line, bk)][sel] = q
    for (ev, m, pl, line, bk), s in pairs.items():
        if "over" not in s or "under" not in s:
            continue
        po, pu = U.amer(s["over"]["price"]), U.amer(s["under"]["price"])
        pb = po / (po + pu)
        all_book[bk] += 1
        rec = box.get(_norm_name(pl))
        if rec is None:
            continue
        v = rec[U.STAT[m]]
        if pb < 0.1 or pb > 0.9:
            per_book[bk] += 1
            # the same player/market's other lines at this book, for context
            sib = sorted(l for (e2, m2, p2, l, b2) in pairs if e2 == ev and m2 == m and p2 == pl and b2 == bk)
            out.append({"d": ds, "bk": bk, "m": m, "pl": pl, "line": line, "over": s["over"]["price"], "under": s["under"]["price"],
                        "pb": round(pb, 3), "actual": v, "ts": s["over"]["snapshot_ts"], "ct": s["over"]["commence_time"],
                        "lines_at_book": sib[:12], "keys": sorted(k for k in s["over"].keys())})
    print(ds, "bad so far", len(out), flush=True)
json.dump(out, open("/home/amyn/tmp_kot/bad_quotes.json", "w"))
print("bad rows", len(out))
print("by book (bad / all pairs):", {b: f"{per_book[b]}/{all_book[b]}" for b in all_book})
hit = [1.0 if (o["actual"] > o["line"]) == (o["pb"] > 0.5) else 0.0 for o in out]
print("book's favoured side won", round(st.mean(hit), 3) if hit else None)
for o in out[:12]:
    print({k: o[k] for k in ("d", "bk", "m", "pl", "line", "over", "under", "pb", "actual", "ts", "ct", "lines_at_book")})
print("quote keys:", out[0]["keys"] if out else None)
