"""Addendum R pregame leads: L1 rest (either team 7+ days since its last game) and L2 second meeting within 35 days. SPORT=ncaab|wncaab python analyze15.py [--holdout]. Pregame entry = the standing quote 10 minutes before the first live poll, median-line US book, 4+ books."""
import sys, os
SP = os.environ.get('SPORT', 'ncaab'); sys.argv = [sys.argv[0], SP] + sys.argv[1:]
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv'); os.environ.setdefault('NOS', '1')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} & US
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1)
# all finals (not only ledger games) for rest days and first meetings
G = []
for f in json.load(open(f'{H}/finals_{sport}.json')):
    if f.get('done') and f['hs'] not in (None, '') and f['as'] not in (None, ''):
        G.append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), norm(f['h']), norm(f['a']), int(float(f['hs'])), int(float(f['as']))))
G.sort(); last = {}; prev_gap = {}; prev_meet = {}; lastmeet = {}
for i, (t, h, a, hs, as_) in enumerate(G):
    prev_gap[i] = (t - last[h][0]) / 86400 if h in last else None, (t - last[a][0]) / 86400 if a in last else None
    k = frozenset((h, a)); prev_meet[i] = lastmeet.get(k)
    last[h] = (t, i); last[a] = (t, i); lastmeet[k] = (t, hs + as_, hs - as_ if True else 0, h, i)
GI = {}
for i, (t, h, a, hs, as_) in enumerate(G): GI.setdefault((h, a), []).append((t, i))
def gidx(e):
    d, h, a = meta[e]; t0 = ev[e][0][0]; c = GI.get((norm(h), norm(a)), [])
    c = [x for x in c if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else None
def pre(e, t):
    out = {}
    for sel in ('over', 'under'):
        for bk in books:
            v = Q.get((e, bk, sel))
            if not v: continue
            i = bisect.bisect_right(v, (t, 1e18, 0, 0)) - 1
            if i >= 0: out.setdefault(sel, {})[bk] = (v[i][2], v[i][3])
    return out if len(out.get('over', {})) >= 4 and len(out.get('under', {})) >= 4 else None
res = collections.defaultdict(list); pairs = []; lines = {}
for e, rows in ev.items():
    if e not in final: continue
    t0 = sorted(rows)[0][0]; fq = pre(e, t0 - 600)
    if not fq: continue
    i = gidx(e)
    if i is None: continue
    meds = float(np.median([x[0] for x in fq['over'].values()])); lines[i] = meds
    fv = final[e]; d = meta[e][0]
    if (d < SPLIT) == HOLD: continue
    g1, g2 = prev_gap[i]; gaps = [x for x in (g1, g2) if x is not None]
    cell = None
    if len(gaps) == 2: cell = 'rest7+' if max(gaps) >= 7 else 'rest<7'
    if cell:
        for dirn in ('over', 'under'):
            qs = fq[dirn]; mm = float(np.median([x[0] for x in qs.values()]))
            bk = min(qs, key=lambda b: (abs(qs[b][0] - mm), -profit(qs[b][1]))); line, price = qs[bk]
            res[(cell, dirn)].append(0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0))
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} L1 rest (pregame total at the standing price 10 min before tip)')
for (k, dirn), v in sorted(res.items()):
    lo, hi = boot(v); print(f'L1 {k:<7} {dirn:<5} games {len(v):4d} return {np.mean(v):+.3f} [{lo:+.3f}, {hi:+.3f}]')
# L2 second meetings (all dates together: descriptive count first)
n_any = n_line = 0; X = []; Y = []; MX = []; MY = []
for i, (t, h, a, hs, as_) in enumerate(G):
    pm = prev_meet[i]
    if not pm or (t - pm[0]) / 86400 > 35: continue
    n_any += 1
    j = pm[4]
    if i in lines and j in lines:
        n_line += 1; X.append(pm[1] - lines[j]); Y.append((hs + as_) - lines[i])
print(f'L2 {sport}: second meetings within 35 days {n_any}; both meetings have a pregame line {n_line}', end='')
if n_line >= 30: print(f'; corr(first-meeting total minus line, second-meeting total minus line) {np.corrcoef(X, Y)[0, 1]:+.3f}')
else: print(' : too few')
