"""Round 5 addendum F1/F2: college football Q4 over/under at the median book, and trailing team down 9-16. python analyze4.py ncaaf [--holdout] (ENTRY=late45p default)."""
import sys, os
os.environ.setdefault('ENTRY', 'late45p')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} & US
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1); out = []; done = set()
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD or s['per'] != 4: continue
    fq = {sel: {} for sel in ('over', 'under')}
    for sel in fq:
        for bk in books:
            q = fresh(e, bk, sel, s['t'])
            if q: fq[sel][bk] = q
    if len(fq['over']) < 4: continue
    fv = final[e]
    for dirn in ('over', 'under'):
        qs = fq[dirn]
        meds = float(np.median([x[0] for x in qs.values()]))
        bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1])))
        line, price = E(qs[bk]); r = 0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0)
        fid = ['F1']; 
        if 9 <= s['lead'] <= 16: fid.append('F2')
        for f in fid:
            if (e, f, dirn) in done: continue
            done.add((e, f, dirn)); out.append(dict(fam=f, dirn=dirn, e=e, d=d, book=bk, ret=r, fan=False))
            if 'fanatics' in qs:
                l2, p2 = E(qs['fanatics']); r2 = 0.0 if fv == l2 else (profit(p2) if ((fv < l2) == (dirn == 'under')) else -1.0)
                out.append(dict(fam=f + 'fan', dirn=dirn, e=e, d=d, book='fanatics', ret=r2, fan=True))
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} entry={ENTRY}')
for fam in ('F1', 'F1fan', 'F2', 'F2fan'):
    for dirn in ('over', 'under'):
        g = [b['ret'] for b in out if b['fam'] == fam and b['dirn'] == dirn]
        if len(g) < 3: print(fam, dirn, 'n', len(g)); continue
        lo, hi = boot(g); print(f'{fam} {dirn:<6} games {len(g):4d}  win {np.mean([r > 0 for r in g]):.3f}  return {np.mean(g):+.3f}  [{lo:+.3f}, {hi:+.3f}]')
print('funnel', dict(FN))
