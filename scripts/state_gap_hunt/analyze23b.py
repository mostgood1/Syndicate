"""Addendum Y: cold and hot early three-point shooting (first ten minutes, 12+ attempts combined) vs the live total. SPORT=ncaab|wncaab python analyze23b.py [--holdout]. Entry late45p."""
import sys, os
SP = os.environ.get('SPORT', 'ncaab'); sys.argv = [sys.argv[0], SP] + sys.argv[1:]
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv'); os.environ.setdefault('NOS', '1')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} & US
meta_b = json.load(open(f'{H}/cbb_meta_{sport}.json'))
fl = collections.defaultdict(list)
for f in json.load(open(f'{H}/finals_{sport}.json')): fl[(norm(f['h']), norm(f['a']))].append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f['id']))
def eid(e):
    d, h, a = meta[e]; t0 = ev[e][0][0]; c = [x for x in fl.get((norm(h), norm(a)), []) if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else None
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1); res = collections.defaultdict(list); done = set()
def cls(i, left):
    try: d = json.load(open(f'{H}/cshots/{sport}/{i}.json'))
    except Exception: return None
    att = mk = 0
    for per, clk, tid, pa, made in d['shots']:
        if per == 1 and clk >= left * 60 and pa == 3: att += 1; mk += 1 if made else 0
    if att < 12: return 'lt12'
    p = mk / att
    return 'cold<=20' if p <= .20 else 'hot>=45' if p >= .45 else 'mid'
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD or s['per'] != 1 or s['left'] - 20 > 10 or e in done: continue
    done.add(e); i = eid(e)
    if not i: continue
    c = cls(i, s['left'] - 20)
    if c is None: continue
    fq = {}
    for dirn in ('over', 'under'):
        for bk in books:
            q = fresh(e, bk, dirn, s['t'])
            if q: fq.setdefault(dirn, {})[bk] = q
    if len(fq.get('over', {})) < 4 or len(fq.get('under', {})) < 4: continue
    fv = final[e]
    for dirn in ('over', 'under'):
        qs = fq[dirn]; meds = float(np.median([E(x)[0] for x in qs.values()]))
        bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1]))); line, price = E(qs[bk])
        res[(c, dirn)].append(0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0))
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} three-point shooting first 10 min vs live total')
for k, v in sorted(res.items()):
    lo, hi = boot(v); print(f'{k[0]:<9} {k[1]:<6} games {len(v):4d} return {np.mean(v):+.3f} [{lo:+.3f}, {hi:+.3f}]')
