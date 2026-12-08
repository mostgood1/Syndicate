import json, glob, sys, gzip, collections, statistics
sys.path.insert(0, '/home/amyn/Syndicate')
from syndicate.features.shared import cheat_sheets as cs
root = sys.argv[1]
# value section share by book, NBA, and bovada quote counts/hold in the quote log
for f in sorted(glob.glob(f"{root}/cheatsheets/nba/2026-1[12]-*.json")):
    day = f.rsplit('/', 1)[1][:10]
    if f.count('.') != 1 or day < "2026-11-25": continue
    d = json.load(open(f)); rows = d["rows"]
    secs = cs.sections(rows, rules=cs.sheet_rules(d))
    vb = collections.Counter((rows[i].get("check") or {}).get("book") for i in secs.get("value") or [])
    quoting = sum(1 for r in rows if "bovada" in (r.get("book_prices") or {}))
    # bovada two-sided hold from the quote log
    q = glob.glob(f"{root}/nba_source/tracking/book_quotes/{day}.jsonl*")
    pairs = collections.defaultdict(dict); n = 0; last = ""
    if q:
        p = [x for x in q if not x.endswith('.gz')] or q
        op = gzip.open if p[0].endswith('.gz') else open
        with op(p[0], 'rt') as fh:
            for line in fh:
                if '"bovada"' not in line or '"prop"' not in line: continue
                r = json.loads(line); n += 1; last = max(last, r.get("captured_at", ""))
                pairs[(r["event_id"], r.get("player_name"), r["market"], r.get("line"))][r.get("selection")] = r["price"]
    holds = [100*(cs.implied_from_price(v["over"]) + cs.implied_from_price(v["under"]) - 1) for v in pairs.values() if "over" in v and "under" in v]
    print(day, "value by book", dict(vb.most_common(4)), "| rows quoting bovada", quoting, "of", len(rows),
          "| bovada prop quotes", n, "last", last[11:16], "| bovada hold med", f"{statistics.median(holds):.1f}%" if holds else "-", "n", len(holds))
