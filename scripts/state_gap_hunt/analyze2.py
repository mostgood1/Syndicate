"""Batch 2 (prereg addendum D): R1 garbage-time spread, R2 first-half pace, R3 variants. python analyze2.py SPORT [--holdout]
Shares loading/state code with analyze.py (exec of everything before its quote loader)."""
import sys, os
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('# ---- quotes')[0]
exec(compile(_src, 'analyze_head', 'exec'))
def loadq(fn, want):
    Qx = collections.defaultdict(list)
    if not os.path.exists(fn): return Qx
    for l in open(fn):
        c, bu, e, bk, sel, line, price, d = l.rstrip('\n').split('\t')
        if e not in final or line in ('', 'nan') or sel not in want: continue
        Qx[(e, bk, sel)].append((float(c), float(bu) if bu else float(c), float(line), int(float(price))))
    for v in Qx.values(): v.sort()
    return Qx
HB = collections.defaultdict(list)
for l in open(f'{H}/{sport}/hb.tsv'):
    c, evs, bks, d = l.rstrip('\n').split('\t'); bs = set(bks.split(','))
    for e in evs.split(','): HB[e].append((float(c), bs))
for v in HB.values(): v.sort(key=lambda x: x[0])
HBT = {e: [x[0] for x in v] for e, v in HB.items()}
def profit(p): return p / 100 if p > 0 else 100 / -p
ENTRY = os.environ.get('ENTRY', 'late45')
class Q2(tuple):
    entry = None
def E(q): return q.entry if getattr(q, 'entry', None) else tuple(q)
def fresh(Qx, e, bk, sel, t):
    v = Qx.get((e, bk, sel))
    if not v: return None
    i = bisect.bisect_right(v, (t, 1e18, 0, 0)) - 1
    if i < 0: return None
    c, bu, line, price = v[i]
    if t - bu > 60 or t - bu < -5: return None
    if ENTRY == 'late45':
        h = HB.get(e, []); j = bisect.bisect_left(HBT.get(e, []), t + 45)
        if j >= len(h) or h[j][0] > t + 105 or bk not in h[j][1]: return None
        i2 = bisect.bisect_right(v, (t + 45, 1e18, 0, 0)) - 1
        q = Q2((line, price)); q.entry = (v[i2][2], v[i2][3]); return q
    if i + 1 < len(v) and v[i + 1][0] < t + 30: return None
    j = bisect.bisect_left(HBT.get(e, []), t + 30); h = HB.get(e, [])
    if j >= len(h) or h[j][0] > t + 90 or bk not in h[j][1]: return None
    return line, price
_EB = {}
def ebooks(Qx, e):
    k = id(Qx)
    if k not in _EB:
        m = collections.defaultdict(set)
        for (ee, bk, sel) in Qx: m[ee].add(bk)
        _EB[k] = m
    return _EB[k].get(e, set())
def pick(c): return 'fanatics' if 'fanatics' in c else max(c, key=lambda b: profit(c[b][1]))
random.seed(1)
def boot(rs, n=1000):
    if len(rs) < 5: return float('nan'), float('nan')
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
out = []
def rec(fam, key, mode, e, d, bk, line, price, ret): out.append(dict(fam=fam, key=key, mode=mode, e=e, d=d, book=bk, line=line, price=price, ret=ret))
def ret_of(win, push, price): return 0.0 if push else (profit(price) if win else -1.0)
allrows = [(e, meta[e][0], state(r)) for e, rows in ev.items() if e in final for r in rows]
allrows = [(e, d, s) for e, d, s in allrows if s and s['age'] <= 75 and ((d < SPLIT) != HOLD) and not (HOLD and sport == 'ncaab' and d >= '2026-12-28')]
allrows.sort(key=lambda x: x[2]['t'])
done = set()
FB = sport in ('nfl', 'ncaaf'); BB = sport in ('nba', 'ncaab', 'wncaab')
# ---- R1 garbage-time spread
if sport in ('nba', 'ncaab', 'wncaab', 'nfl', 'ncaaf'):
    QS = loadq(f'{H}/{sport}/quotes_spreads_full.tsv', ('home', 'away'))
    W1 = {'ncaab': (20, 3, 6), 'wncaab': (20, 2, 6), 'nba': (20, 3, 8), 'nfl': (17, 2, 12), 'ncaaf': (17, 2, 12)}[sport]; BIG = 24 if FB else 30
    for e, d, s in allrows:
        if (e, 'R1') in done or s['lead'] < W1[0] or not (W1[1] <= s['left'] <= W1[2]) or (FB and s['per'] != 4): continue
        trail = 'home' if s['hs'] < s['as_'] else 'away'
        if s['hs'] == s['as_']: continue
        c = {}
        for bk in ebooks(QS, e):
            if bk not in US: continue
            q = fresh(QS, e, bk, trail, s['t'])
            if q and q[0] >= s['lead']: c[bk] = q
        if not c: continue
        done.add((e, 'R1')); bk = pick(c); X, price = E(c[bk]); fh, fa = finalhs[e]; mt = (fh - fa) if trail == 'home' else (fa - fh)
        rec('R1', 'lead30+' if s['lead'] >= BIG else 'lead<%d' % BIG, 'any', e, d, bk, X, price, ret_of(mt + X > 0, mt + X == 0, price))
        if 'fanatics' in c: rec('R1', 'lead30+' if s['lead'] >= BIG else 'lead<%d' % BIG, 'fanatics', e, d, 'fanatics', E(c['fanatics'])[0], E(c['fanatics'])[1], ret_of(mt + E(c['fanatics'])[0] > 0, mt + E(c['fanatics'])[0] == 0, E(c['fanatics'])[1]))
# ---- R2 first-half pace
if sport in ('nba', 'ncaab'):
    QH = loadq(f'{H}/{sport}/quotes_totals_h1.tsv', ('over', 'under'))
    HL = 1440 if sport == 'nba' else 1200
    for e, d, s in allrows:
        if finalh1.get(e) is None: continue
        if sport == 'nba' and s['per'] not in (1, 2): continue
        if sport == 'ncaab' and s['per'] != 1: continue
        hl_left = (s['clk'] + (720 if (sport == 'nba' and s['per'] == 1) else 0))
        if not (360 <= hl_left <= 720): continue
        el = HL - hl_left
        for sel in ('over', 'under'):
            cands = {bk: fresh(QH, e, bk, sel, s['t']) for bk in ebooks(QH, e)}
            cands = {bk: q for bk, q in cands.items() if q and bk in US}
            if not cands: continue
            for bk0 in [pick(cands)]:
                L0 = cands[bk0][0]; L, price = E(cands[bk0]); ratio = (s['cur'] / el) / (L0 / HL)
                cls = 'fast' if ratio >= 1.2 else 'slow' if ratio <= 0.8 else None
                if not cls: continue
                reg = (cls == 'fast' and sel == 'over') or (cls == 'slow' and sel == 'under')
                if (e, 'R2', sel) in done: continue
                done.add((e, 'R2', sel)); fv = finalh1[e]
                rec('R2', f"{cls}_{sel}{'_REGISTERED' if reg else '_reverse'}", 'any', e, d, bk0, L, price, ret_of((fv > L) if sel == 'over' else (fv < L), fv == L, price))
                if 'fanatics' in cands: rec('R2', f"{cls}_{sel}{'_REGISTERED' if reg else '_reverse'}", 'fanatics', e, d, 'fanatics', E(cands['fanatics'])[0], E(cands['fanatics'])[1], ret_of((fv > E(cands['fanatics'])[0]) if sel == 'over' else (fv < E(cands['fanatics'])[0]), fv == E(cands['fanatics'])[0], E(cands['fanatics'])[1]))
# ---- R3 variants: football totals under lead>=17 Q4 2-12; NHL P3 lead>=2 3-15
if sport in ('nfl', 'ncaaf', 'nhl'):
    QT = loadq(f'{H}/{sport}/quotes.tsv', ('under',))
    for e, d, s in allrows:
        if (e, 'R3') in done: continue
        if FB and not (s['per'] == 4 and s['lead'] >= 17 and 2 <= s['left'] <= 12): continue
        if sport == 'nhl' and not (s['per'] == 3 and s['lead'] >= 2 and 3 <= s['left'] <= 15): continue
        c = {bk: q for bk in ebooks(QT, e) if bk in US for q in [fresh(QT, e, bk, 'under', s['t'])] if q and q[1] >= -125}
        if not c: continue
        done.add((e, 'R3')); bk = pick(c); L, price = E(c[bk]); fv = final[e]
        rec('R3', 'all', 'any', e, d, bk, L, price, ret_of(fv < L, fv == L, price))
        if 'fanatics' in c: rec('R3', 'all', 'fanatics', e, d, 'fanatics', E(c['fanatics'])[0], E(c['fanatics'])[1], ret_of(fv < E(c['fanatics'])[0], fv == E(c['fanatics'])[0], E(c['fanatics'])[1]))
print(f'--- batch 2 {sport} {"HELD-OUT" if HOLD else "TRAIN"}')
for fam in ('R1', 'R2', 'R3'):
    for key in sorted({b['key'] for b in out if b['fam'] == fam}):
        for mode in ('any', 'fanatics'):
            g = [b['ret'] for b in out if b['fam'] == fam and b['key'] == key and b['mode'] == mode]
            if len(g) < 3: continue
            lo, hi = boot(g); print(f'{fam} {key:<26} {mode:<9} games {len(g):4d} win {np.mean([r > 0 for r in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]')
json.dump(out, open(f'{H}/b2_{sport}_{"holdout" if HOLD else "train"}.json', 'w'))
