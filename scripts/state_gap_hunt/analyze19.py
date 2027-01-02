"""Addendum S1: soccer late game live total, by goal difference. python analyze19.py [--holdout]. Entry late45p."""
import sys, os
sys.argv = [sys.argv[0], 'soccer'] + sys.argv[1:]
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv'); os.environ.setdefault('NOS', '1')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q}   # soccer: every book (the US list has almost none)
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1); res = collections.defaultdict(list); done = set(); le = collections.defaultdict(list)
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD or s['per'] != 2 or s['clk'] > 900: continue
    k = ('S1', '0' if s['lead'] == 0 else '1' if s['lead'] == 1 else '2+')
    if (e, k) in done: continue
    fq = {}
    for dirn in ('over', 'under'):
        for bk in books:
            q = fresh(e, bk, dirn, s['t'])
            if q: fq.setdefault(dirn, {})[bk] = q
    if len(fq.get('over', {})) < 4 or len(fq.get('under', {})) < 4: continue
    done.add((e, k)); fv = final[e]
    for dirn in ('over', 'under'):
        qs = fq[dirn]; meds = float(np.median([E(x)[0] for x in qs.values()]))
        bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1]))); line, price = E(qs[bk])
        res[(k, dirn)].append(0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0))
    le[k].append(meds - fv)
print(f'--- soccer {"HELD-OUT" if HOLD else "TRAIN"} entry={ENTRY}')
for (k, dirn), v in sorted(res.items()):
    lo, hi = boot(v); print(f'{k[0]} goal diff {k[1]:<3} {dirn:<5} games {len(v):3d} return {np.mean(v):+.3f} [{lo:+.3f}, {hi:+.3f}]' + (f' | book line minus final {np.mean(le[k]):+.2f}' if dirn == 'over' else ''))
