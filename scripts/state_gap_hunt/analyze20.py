"""Addendum T: college basketball blowout under (lead 20+, 2:00-6:00 left) by conference flag and ranking. SPORT=ncaab|wncaab python analyze20.py [--holdout]. Entry late45p."""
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
random.seed(1); res = collections.defaultdict(list); resF = collections.defaultdict(list); done = set()
LASTP = NP
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD or s['per'] != LASTP or s['lead'] < 20 or not (2 <= s['left'] <= 6): continue
    i = eid(e); m = meta_b.get(i) if i else None
    if not m: continue
    lb_ = '20-24' if s['lead'] < 25 else '25-29' if s['lead'] < 30 else '30+'
    keys = [('all', 'all'), ('lead', lb_), ('conf', 'conference' if m['conf'] else 'non-conference'), ('rank', 'ranked' if min(m['ranks']) <= 25 else 'unranked')]
    keys = [k for k in keys if (e, k) not in done]
    if not keys: continue
    fq = {}
    for dirn in ('over', 'under'):
        for bk in books:
            q = fresh(e, bk, dirn, s['t'])
            if q: fq.setdefault(dirn, {})[bk] = q
    if len(fq.get('over', {})) < 4 or len(fq.get('under', {})) < 4: continue
    fv = final[e]
    for k in keys:
        done.add((e, k))
        for dirn in ('over', 'under'):
            qs = fq[dirn]; meds = float(np.median([E(x)[0] for x in qs.values()]))
            bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1]))); line, price = E(qs[bk])
            res[(k, dirn)].append(0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0))
            if 'fanatics' in qs:
                l2, p2 = E(qs['fanatics']); resF[(k, dirn)].append(0.0 if fv == l2 else (profit(p2) if ((fv < l2) == (dirn == 'under')) else -1.0))
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} blowout (lead 20+, 2:00-6:00 left) entry={ENTRY}')
for (k, dirn), v in sorted(res.items()):
    lo, hi = boot(v); fa = resF.get((k, dirn), []); print(f'{k[1]:<15} {dirn:<5} games {len(v):3d} return {np.mean(v):+.3f} [{lo:+.3f}, {hi:+.3f}]' + (f' | Fanatics {len(fa)} games {np.mean(fa):+.3f}' if len(fa) >= 5 else ''))
