import json, glob, gzip, sys, statistics
from datetime import datetime
root = sys.argv[1]
def t(v):
    try: return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except Exception: return None
for day in ["2026-11-27","2026-11-29","2026-11-30","2026-12-01","2026-12-02","2026-12-03","2026-12-04","2026-12-05","2026-12-06","2026-12-07"]:
    q = glob.glob(f"{root}/nba_source/tracking/book_quotes/{day}.jsonl*"); p = [x for x in q if not x.endswith('.gz')] or q
    op = gzip.open if p[0].endswith('.gz') else open
    age = {"bovada": [], "draftkings": []}; caps = {"bovada": set(), "draftkings": set()}
    with op(p[0], 'rt') as fh:
        for line in fh:
            if '"prop"' not in line: continue
            for b in age:
                if f'"{b}"' in line:
                    r = json.loads(line); c, u = t(r.get("captured_at")), t(r.get("book_updated_at"))
                    caps[b].add(r.get("captured_at", "")[:16])
                    if c and u: age[b].append((c - u).total_seconds() / 60)
    print(day, " ".join(f"{b}: capture-minutes {len(caps[b])} med age {statistics.median(v):.0f}m p90 {sorted(v)[int(.9*len(v))]:.0f}m" for b, v in age.items() if v))
