"""Batch 5 rule H2L: a book's second-half line against its own full-game line.  python h2_lag.py ROWS.tsv LEDGER_SPORT WORKDIR BOOK [last_date]"""
import sys, os, bisect, collections, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import college_exec as C, numpy as np
ROWS, sp, W, BOOK = sys.argv[1:5]; LAST = sys.argv[5] if len(sys.argv) > 5 else '2026-12-21'
C.W = W; half = 1 if sp == 'ncaab' else 2; CACHE = f'{W}/h2prep_{sp}.pkl'
if os.path.exists(CACHE): meta, fin, over = pickle.load(open(CACHE, 'rb'))
else:       # stream the ledger: holding it whole costs about 1.4 GB
    led, meta, over, n = collections.defaultdict(list), {}, {}, 0
    for l in open(f'{W}/led_{sp}.tsv'):
        p = l.split('	', 18); e, t = p[2], float(p[1]); n += 1
        if e not in meta: meta[e] = (p[3], p[4], t, p[0])
        if n % 3 == 0: led[e].append((None,) * 15 + (p[15], p[16]))
        per = C.F(p[13])
        if per and (per > half or (per == half and C.F(p[14]) == 0)): over[e] = min(t, over.get(e, t))
    fin, _ = C.join(sp, led, meta); del led; pickle.dump((meta, fin, over), open(CACHE, 'wb'))
q = collections.defaultdict(lambda: ([], [], []))
for l in open(ROWS):
    p = l.rstrip('\n').split('\t')
    if p[6] != BOOK or p[2] not in fin or p[2] not in over or p[7] not in C.SEL or meta[p[2]][3] > LAST: continue
    h = q[(p[2], p[8], p[7], p[9])]; h[0].append(float(p[0])); h[1].append(C.F(p[10])); h[2].append(float(p[11]))
for k, h in q.items():
    o = np.argsort(np.array(h[0]), kind='stable'); h[0][:], h[1][:], h[2][:] = [[c[i] for i in o] for c in h]
def two(e, sg, mk, t):
    r = []
    for s in C.SEL[mk]:
        h = q.get((e, sg, mk, s))
        if not h: return None
        k = bisect.bisect_right(h[0], t + 1) - 1
        if k < 0: return None
        r.append((h[1][k], h[2][k], h[0][k]))
    if max(x[2] for x in r) < t - 20 or abs(r[0][0] + (r[1][0] if mk == 'spreads' else -r[1][0])) > .01: return None
    return r
bets = []; gaps = collections.defaultdict(list)
for e in {k[0] for k in q}:
    H, A, f = fin[e]
    if len(f.get('hl') or []) < 2 * half or len(f.get('al') or []) < 2 * half: continue
    h1, a1 = sum(f['hl'][:half]), sum(f['al'][:half])
    if (float(f['hs']), float(f['as'])) != (H, A): h1, a1 = a1, h1
    ot = len(f['hl']) > 2 * half
    for mk in ('spreads', 'totals'):
        T = sorted({t for sg in ('h2', 'full') for s in C.SEL[mk] for t in q.get((e, sg, mk, s), ([],))[0] if t >= over[e]}); done = set(); first = h1 + a1 if mk == 'totals' else h1 - a1
        for i, t in enumerate(T):
            a, b = two(e, 'full', mk, t), two(e, 'h2', mk, t)
            if not a or not b: continue
            g = (a[0][0] - first - b[0][0]) if mk == 'totals' else (-a[0][0] - first + b[0][0]); gaps[mk].append(g)
            for th in (1.0, 1.5, 2.0, 3.0):
                if abs(g) < th or (th, g > 0) in done: continue
                done.add((th, g > 0)); up = g > 0
                j = bisect.bisect_left(T, t + 30)
                while j < len(T) and T[j] < t + 300 and not two(e, 'h2', mk, T[j]): j += 1
                if j >= len(T) or T[j] >= t + 300: continue
                r = two(e, 'h2', mk, T[j]); me, op = (r[0], r[1]) if up else (r[1], r[0]); w = C.settle(mk, up, me[0], H - h1, A - a1)
                if w is None: continue
                fr = two(e, 'full', mk, T[j]); fw = None
                if fr: x = fr[1] if up else fr[0]; z = C.settle(mk, not up, x[0], H, A); fw = None if z is None else (C.dec(x[1]) if z else 0) - 1
                bets.append((e, meta[e][3], mk, th, w, (C.dec(me[1]) if w else 0) - 1, (0 if w else C.dec(op[1])) - 1, fw, ot))
print(f'\n== {sp} {BOOK}: games {len({k[0] for k in q})}; gap mean/sd/share>=1.5:', {k: (round(np.mean(v), 2), round(np.std(v), 2), round(np.mean(np.abs(v) >= 1.5), 3), len(v)) for k, v in gaps.items()})
days = sorted(b[1] for b in bets); mid = '2026-12-08' if sp == 'ncaab' else (days[len(days) // 2] if days else '')
def show(n, v, i=5):
    v = [b for b in v if b[i] is not None]
    if len(v) < 20: print(f'  {n:34s}{len(v)} too few'); return
    lo, hi = C.boot([(b[0], b[i]) for b in v]); print(f'  {n:34s}{len(v):5d}/{len({b[0] for b in v}):4d}g win {np.mean([b[4] for b in v]):.3f} {100 * np.mean([b[i] for b in v]):+6.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]')
M = [b for b in bets if b[3] == 1.5]
for mk in ('spreads', 'totals'): show(mk + ' gap>=1.5', [b for b in M if b[2] == mk])
show('both markets gap>=1.5', M); show('  earlier half', [b for b in M if b[1] < mid]); show('  later half', [b for b in M if b[1] >= mid]); show('  no overtime games', [b for b in M if not b[8]])
show('  control: opposite side', M, 6); show('  control: full line other way', M, 7)
for th in (1.0, 2.0, 3.0): show(f'  gap>={th}', [b for b in bets if b[3] == th])
