"""Addendum N: favourite trailing, live spreads. SPORT=ncaaf|nfl python analyze11.py [--holdout]. Entry late45p."""
import sys, os
SP = os.environ.get('SPORT', 'ncaaf'); sys.argv = [sys.argv[0], SP] + sys.argv[1:]
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('# ---- quotes')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
Qs = collections.defaultdict(list)
for l in open(f'{H}/{sport}/quotes_spreads_full.tsv'):
    c, bu, e, bk, sel, line, price, d = l.rstrip('\n').split('\t')
    if e not in final or line in ('', 'nan') or bk not in US: continue
    Qs[(e, bk, sel)].append((float(c), float(bu) if bu else float(c), float(line), int(float(price))))
for v in Qs.values(): v.sort()
HB = collections.defaultdict(list)
for l in open(f'{H}/{sport}/hb.tsv'):
    c, evs, bks, d = l.rstrip('\n').split('\t'); bs = set(bks.split(','))
    for e in evs.split(','): HB[e].append((float(c), bs))
for v in HB.values(): v.sort(key=lambda x: x[0])
HBT = {e: [x[0] for x in v] for e, v in HB.items()}
def profit(p): return p / 100 if p > 0 else 100 / -p
def entry(e, bk, sel, t):
    v = Qs.get((e, bk, sel))
    if not v: return None
    h = HB.get(e, []); j = bisect.bisect_left(HBT.get(e, []), t + 45)
    while j < len(h) and h[j][0] <= t + 300 and bk not in h[j][1]: j += 1
    if j >= len(h) or h[j][0] > t + 300: return None
    i = bisect.bisect_right(v, (h[j][0], 1e18, 0, 0)) - 1
    return (v[i][2], v[i][3]) if i >= 0 else None
# favourite per event: median home line of US books in the first live spread quotes (<= 600 s after the first quote)
fav = {}
first = {}
for (e, bk, sel), v in Qs.items():
    if sel == 'home': first[e] = min(first.get(e, 1e18), v[0][0])
hl = collections.defaultdict(list)
for (e, bk, sel), v in Qs.items():
    if sel != 'home' or e not in first: continue
    for c, bu, line, price in v:
        if c <= first[e] + 600: hl[e].append(line); break
for e, ls in hl.items():
    if len(ls) >= 3:
        m = float(np.median(ls))
        if m != 0: fav[e] = ('home' if m < 0 else 'away', abs(m))
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1); done = set(); res = collections.defaultdict(list)
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD or e not in fav: continue
    side, size = fav[e]; fh, fa_ = finalhs[e]
    trailing = (s['hs'] < s['as_']) if side == 'home' else (s['as_'] < s['hs'])
    if not trailing: continue
    cells = []
    if s['per'] == 3: cells += ['N1'] + (['N2'] if size >= 7 else [])
    if s['per'] == 4:
        cells.append('N4')
        if s['lead'] <= 8: cells.append('N3')
        if s['clk'] <= 300: cells.append('N5')
    if not cells: continue
    qh = {}; qa = {}
    for bk in {b for (ee, b, ss) in Qs if ee == e}:
        a = entry(e, bk, 'home', s['t']); b = entry(e, bk, 'away', s['t'])
        if a and b: qh[bk] = a; qa[bk] = b
    if len(qh) < 4: continue
    for c in cells:
        if (e, c) in done: continue
        done.add((e, c))
        for who in ('fav', 'dog'):
            tgt = side if who == 'fav' else ('away' if side == 'home' else 'home'); qs = qh if tgt == 'home' else qa
            meds = float(np.median([x[0] for x in qs.values()]))
            bk = min(qs, key=lambda b: (abs(qs[b][0] - meds), -profit(qs[b][1]))); line, price = qs[bk]
            marg = (fh - fa_) if tgt == 'home' else (fa_ - fh)
            x = marg + line; r = 0.0 if x == 0 else (profit(price) if x > 0 else -1.0)
            rf = None
            if 'fanatics' in qs:
                l2, p2 = qs['fanatics']; x2 = marg + l2; rf = 0.0 if x2 == 0 else (profit(p2) if x2 > 0 else -1.0)
            res[(c, who)].append((r, rf))
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} favourites found {len(fav)}')
for k, v in sorted(res.items()):
    g = [x[0] for x in v]
    if len(g) < 5: print(k, 'games', len(g)); continue
    lo, hi = boot(g); fa = [x[1] for x in v if x[1] is not None]
    t = f'{k[0]} {k[1]:<4} games {len(g):3d} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]'
    if len(fa) >= 5: t += f' | Fanatics {len(fa)} {np.mean(fa):+.3f}'
    print(t)
