"""Addendum O: NFL blowout Q4 under audit. python analyze12.py [--holdout]  (train by default). Per book, lead bands, median line move."""
import sys, os
sys.argv = [sys.argv[0], os.environ.get('SPORT', 'nfl')] + sys.argv[1:]
os.environ['ENTRY'] = 'late45p'; os.environ.setdefault('LEDGER', 'ledger_pbp.tsv')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} & US
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
def band(x): return '10-16' if 10 <= x <= 16 else '17-23' if 17 <= x <= 23 else '24+' if x >= 24 else None
random.seed(1); done = set(); res = collections.defaultdict(list); moves = collections.defaultdict(list)
def trig_quote(e, bk, t):
    v = Q.get((e, bk, 'under'))
    if not v: return None
    i = bisect.bisect_right(v, (t, 1e18, 0, 0)) - 1
    if i < 0 or t - v[i][1] > 60: return None
    return v[i][2], v[i][3]
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD or s['per'] != 4: continue
    b = band(s['lead'])
    if not b: continue
    slots = ['Q4'] + (['E4'] if s['clk'] <= 300 else [])
    fv = final[e]; qs = {}
    for bk in books:
        q = fresh(e, bk, 'under', s['t'])
        if q: qs[bk] = q
    if len(qs) < 4: continue
    meds = float(np.median([E(x)[0] for x in qs.values()]))
    for sl in slots:
        if (e, sl, b) in done: continue
        done.add((e, sl, b))
        bkm = min(qs, key=lambda b_: (abs(E(qs[b_])[0] - meds), -profit(E(qs[b_])[1])))
        for bk, q in list(qs.items()) + [('MEDIAN', qs[bkm])]:
            line, price = E(q); r = 0.0 if fv == line else (profit(price) if fv < line else -1.0)
            res[(sl, b, bk)].append(r)
            if bk != 'MEDIAN':
                tq = trig_quote(e, bk, s['t'])
                if tq: moves[(sl, b)].append(line - tq[0])
print(f'--- nfl {"HELD-OUT" if HOLD else "TRAIN"} blowout UNDER audit, entry late45p')
for sl in ('Q4', 'E4'):
    for b in ('10-16', '17-23', '24+'):
        g = res.get((sl, b, 'MEDIAN'), [])
        if len(g) < 5: print(sl, b, 'games', len(g)); continue
        lo, hi = boot(g); mv = moves.get((sl, b), [])
        print(f'{sl} {b:<6} median-book under games {len(g):3d} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]  median line move {np.median(mv) if mv else float("nan"):+.2f}, mean {np.mean(mv) if mv else float("nan"):+.2f}, share moved {np.mean([m != 0 for m in mv]) if mv else float("nan"):.2f} (n={len(mv)})')
print('per book (Q4 17+ pooled bands 17-23 and 24+, and E4):')
for sl in ('Q4', 'E4'):
    for bk in sorted({k[2] for k in res if k[2] != 'MEDIAN'}):
        g = res.get((sl, '17-23', bk), []) + res.get((sl, '24+', bk), [])
        if len(g) >= 8: lo, hi = boot(g); print(f'{sl} {bk:<14} games {len(g):3d} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]')
