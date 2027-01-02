"""Grade the NFL Q4 paper log per the forward prereg (prereg_2027-01-01_nfl_24plus_forward.md). python grade_nfl_paper.py [jsonl]
Forward games only (trigger_ts >= START). Returns at the DELAYED price, one bet per game; bands by lead at the trigger."""
import sys, os, json, time, random, statistics, datetime as dt, urllib.request, numpy as np
START = dt.datetime(2027, 1, 1, 22, 30, tzinfo=dt.timezone.utc).timestamp()
F = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/hunt_1230/paper/nfl_q4_under.jsonl')
recs = [json.loads(l) for l in open(F)] if os.path.exists(F) else []
recs = [r for r in recs if r['trigger_ts'] >= START]
fin = {}
def final(i):
    if i in fin: return fin[i]
    try:
        j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={i}', timeout=40)); c = j['header']['competitions'][0]
        fin[i] = sum(int(float(x['score'])) for x in c['competitors']) if c['status']['type'].get('completed') else None
    except Exception: fin[i] = None
    return fin[i]
def ret(tot, line, price): return 0.0 if tot == line else ((price / 100 if price > 0 else 100 / -price) if tot < line else -1.0)
random.seed(1)
def boot(x, n=2000):
    m = [np.mean(random.choices(x, k=len(x))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
def show(l, v):
    if len(v) < 3: print(f'  {l:<34} games {len(v)}'); return
    lo, hi = boot(v) if len(v) >= 5 else (float('nan'),) * 2; print(f'  {l:<34} games {len(v):3d} win {np.mean([x > 0 for x in v]):.3f} return {np.mean(v):+.3f} [{lo:+.3f}, {hi:+.3f}]')
print(f'forward records {len(recs)}')
for kind in ('Q4', 'E4'):
    for band, lo_, hi_ in (('24+', 24, 99), ('17-23', 17, 23)):
        R = {k: [] for k in ('fanatics delayed', 'fanatics trigger', 'median-line book delayed', 'best other delayed', 'median-line book trigger')}; n = 0
        for r in recs:
            if r['kind'] != kind or not (lo_ <= r['lead'] <= hi_): continue
            tot = final(r['espn_id']);
            if tot is None: continue
            n += 1; res = r['result']; b = res['books']
            if res.get('fanatics') and res['fanatics'].get('delayed'): R['fanatics delayed'].append(ret(tot, *res['fanatics']['delayed']))
            if res.get('fanatics') and res['fanatics'].get('trigger'): R['fanatics trigger'].append(ret(tot, *res['fanatics']['trigger']))
            mb = res.get('median_book')
            if mb and b[mb].get('delayed'): R['median-line book delayed'].append(ret(tot, *b[mb]['delayed']))
            if mb and b[mb].get('trigger'): R['median-line book trigger'].append(ret(tot, *b[mb]['trigger']))
            oth = [(v['delayed'][0], v['delayed'][1]) for k, v in b.items() if k != 'fanatics' and v.get('delayed')]
            if oth: l, p = max(oth, key=lambda x: (x[0], x[1])); R['best other delayed'].append(ret(tot, l, p))
        print(f'{kind} band {band}: graded games {n}')
        for k in ('fanatics delayed', 'median-line book delayed', 'best other delayed', 'fanatics trigger', 'median-line book trigger'): show(k, R[k])
