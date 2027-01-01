"""Addendum L: college football live situations vs the market total (ncaaf; also nfl with SPORT=nfl). python analyze10.py [--holdout]. Entry late45p."""
import sys, os
SP = os.environ.get('SPORT', 'ncaaf'); sys.argv = [sys.argv[0], SP] + sys.argv[1:]
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} & US
meta_cfb = json.load(open(f'{H}/cfb_meta.json')) if sport == 'ncaaf' else {}
fl = collections.defaultdict(list)
for f in json.load(open(f'{H}/finals_{sport}.json')): fl[(norm(f['h']), norm(f['a']))].append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f['id']))
def eid(e):
    d, h, a = meta[e]; t0 = ev[e][0][0]
    c = list(fl.get((norm(h), norm(a)), []))
    if not c:
        for (fh, fa), lst in fl.items():
            if difflib.SequenceMatcher(None, fh, norm(h)).ratio() >= .8 and difflib.SequenceMatcher(None, fa, norm(a)).ratio() >= .8: c += lst
    c = [x for x in c if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else None
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
def lead_b(x): return '0-3' if x <= 3 else '4-8' if x <= 8 else '9-16' if x <= 16 else '17+'
def slot(s):
    p, c = s['per'], s['clk']
    out = []
    if p == 1 and c <= 900 - 180: out.append('Q1')
    if p == 2: out.append('Q2')
    if p == 3: out.append('Q3')
    if p == 4: out.append('Q4')
    if p == 2 and c <= 300: out.append('E2')
    if p == 4 and c <= 300: out.append('E4')
    return out
random.seed(1); done = set(); res = collections.defaultdict(list); cells_read = set()
open_total = {}
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD: continue
    sl = slot(s)
    if not sl: continue
    fq = {}
    for dirn in ('over', 'under'):
        for bk in books:
            q = fresh(e, bk, dirn, s['t'])
            if q: fq.setdefault(dirn, {})[bk] = q
    if 'over' not in fq or len(fq['over']) < 4 or 'under' not in fq or len(fq['under']) < 4: continue
    fv = final[e]; i = eid(e); mt = meta_cfb.get(i, {}) if i else {}
    grp = []
    if mt:
        grp += ['ranked' if min(mt['ranks']) <= 25 else 'unranked', 'conf' if mt['conf'] else 'nonconf']
    for slt in sl:
        if slt == 'Q2' and e not in open_total:
            open_total[e] = float(np.median([x[0] for x in fq['over'].values()]))
        keys = [('state', lead_b(s['lead']), slt)]
        keys += [('group', g, slt) for g in grp]
        if slt == 'Q2' and s['clk'] >= 850:
            ot = float(np.median([x[0] for x in fq['over'].values()]))
            if s['cur'] >= 1.3 * ot / 4 and s['cur'] > 0: keys.append(('start', 'fast', 'Q2'))
            if s['cur'] <= .7 * ot / 4: keys.append(('start', 'slow', 'Q2'))
        for k in keys:
            for dirn in ('over', 'under'):
                if (e, k, dirn) in done: continue
                done.add((e, k, dirn)); qs = fq[dirn]; meds = float(np.median([E(x)[0] for x in qs.values()]))
                bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1]))); line, price = E(qs[bk])
                r = 0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0)
                rf = None
                if 'fanatics' in qs:
                    l2, p2 = E(qs['fanatics']); rf = 0.0 if fv == l2 else (profit(p2) if ((fv < l2) == (dirn == 'under')) else -1.0)
                res[(k, dirn)].append((r, rf))
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} entry={ENTRY}; cells with any game: {len(res)}')
for (k, dirn), v in sorted(res.items(), key=lambda kv: (kv[0][0], kv[0][1])):
    g = [x[0] for x in v]
    if len(g) < 8: continue
    lo, hi = boot(g); fa = [x[1] for x in v if x[1] is not None]
    t = f'{k[0]:<6} {k[1]:<9} {k[2]:<3} {dirn:<5} games {len(g):3d} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]'
    if len(fa) >= 8: t += f' | Fanatics {len(fa)} {np.mean(fa):+.3f}'
    print(t)
