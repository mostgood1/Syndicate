"""Batch 4: other live markets tested the way women's totals were.  python soft_markets.py WORKDIR"""
import sys, os, math, collections
D0 = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, D0)
exec(open(D0 + '/college_anchor_checks.py').read().split('for sp, mk in ((')[0])
W = sys.argv[1]; MAJOR = {'2', '8', '7', '23', '4'}


def at(Q, e, b, mk, T):
    r = C.price(Q, e, b, mk, T)
    if not r: return None
    t = Q[0][(e, b, mk, C.SEL[mk][0])][0]
    return r if r[0] - t[C.bisect.bisect_right(t, r[0] + 1) - 1] <= 20 else None


def row(e, day, mk, r, ours, sd, H, A, tag=None):
    _, h, a = r; w = C.settle(mk, True, h[0], H, A)
    if w is None: return None
    nv = (1 / C.dec(h[1])) / (1 / C.dec(h[1]) + 1 / C.dec(a[1])); return (e, day, nv, max(-3, min(3, (ours - (-h[0] if mk == 'spreads' else h[0])) / sd)), w, C.dec(h[1]), C.dec(a[1]), tag)


def show(name, D, cut='2026-12-08'):
    D = [d for d in D if d]
    for n, v in (('train', [d for d in D if d[1] < cut]), ('test', [d for d in D if d[1] >= cut]), ('both', D)):
        if len({d[0] for d in v}) < 25: print(f'{name:34s}{n:6s} {len(v)} too few'); continue
        b, z = lin(v, False); q = [(d[0], ((d[5] if d[4] else 0) if d[3] > 0 else (0 if d[4] else d[6])) - 1, d[4] if d[3] > 0 else 1 - d[4]) for d in v if abs(d[3]) >= .5]
        s = f'{name:34s}{n:6s} {len(v):5d}/{len({d[0] for d in v}):4d}g b {b[0]:+.3f} (z {z[0]:+.1f})'
        if len(q) >= 20: lo, hi = C.boot([x[:2] for x in q]); s += f' | |x|>=.5: {len(q)} bets, win {np.mean([x[2] for x in q]):.3f}, {100 * np.mean([x[1] for x in q]):+.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]'
        print(s)


S, fin = snaps('ncaab'); evs = {s['e'] for s in S}; Q = C.quotes('ncaab', evs); halves = {}
for sg in ('h1', 'h2'):
    q = collections.defaultdict(lambda: ([], [], [])); an = collections.defaultdict(list)
    for l in open(W + '/dkh_ncaab.tsv'):
        p = l.rstrip('\n').split('\t')
        if p[8] != sg or p[2] not in evs: continue
        h = q[(p[2], p[6], p[7], p[9])]; h[0].append(float(p[0])); h[1].append(C.F(p[10])); h[2].append(float(p[11])); an[(p[2], p[6])].append(float(p[0]))
    for v in an.values(): v.sort()
    halves[sg] = (q, an, Q[2])
led = collections.defaultdict(dict)
for l in open(W + '/led_ncaab.tsv'):
    p = l.split('\t')
    if p[15] and p[16]: led[p[2]][p[1]] = (float(p[15]), float(p[16]))
out = collections.defaultdict(list); swapped = {}
for s in S:
    e, f = s['e'], fin[s['e']][2]; H, A = fin[e][:2]; mk = s['mk']; tot = mk == 'totals'
    if len(f['hl']) < 2 or len(f['al']) < 2: continue
    h1, a1 = f['hl'][0], f['al'][0]
    if (float(f['hs']), float(f['as'])) != (H, A): h1, a1 = a1, h1
    p2 = s['left'] <= 20; now = led[e].get(f"{s['t']:.1f}"); base = 13 if tot else 11; first = h1 + a1 if tot else h1 - a1
    full = at(Q, e, 'draftkings', mk, s['t'] + 30)
    if full and f['hc'] not in MAJOR and f['ac'] not in MAJOR: out['small conf full ' + mk].append(row(e, s['day'], mk, full, s['mean'], base * math.sqrt(s['left'] / 40), H, A))
    if p2:
        r = at(halves['h2'], e, 'draftkings', mk, s['t'] + 30); sd = base * math.sqrt(s['left'] / 40)
        if r:
            out['men second half ' + mk].append(row(e, s['day'], mk, r, s['mean'] - first, sd, H - h1, A - a1))
            if full: out['no model: full vs 2nd half ' + mk].append(row(e, s['day'], mk, r, (-full[1][0] if not tot else full[1][0]) - first, sd, H - h1, A - a1))
    elif now and s['left'] > 20.5:
        r = at(halves['h1'], e, 'draftkings', mk, s['t'] + 30); lh = s['left'] - 20; cur = now[0] + now[1] if tot else now[0] - now[1]
        if r: out['men first half ' + mk].append(row(e, s['day'], mk, r, cur + (s['mean'] - cur) * lh / s['left'], base * math.sqrt(lh / 40), h1, a1))
for k in sorted(out): show(k, out[k])
L, meta = C.load('nhl'); fn, bad = C.join('nhl', L, meta); QN = C.quotes('nhl', set(fn)); o = []
for e in fn:
    seen = set()
    for p in sorted((p for p in L[e] if p[5] == 'totals'), key=lambda p: float(p[1])):
        m, st, clk, per = C.F(p[20]), C.F(p[12]), C.F(p[14]), C.F(p[13])
        if None in (m, st, clk, per) or per > 3 or float(p[1]) - st > 120: continue
        left = (3 - per) * 20 + clk / 60; k = int(left // 4)
        if left < .5 or k in seen: continue
        r = at(QN, e, 'draftkings', 'totals', float(p[1]) + 30) or at(QN, e, 'fanatics', 'totals', float(p[1]) + 30); seen.add(k)
        if r: o.append(row(e, p[0], 'totals', r, m, 2.3 * math.sqrt(left / 60), *fn[e][:2]))
print('nhl games', len(meta), 'joined', len(fn), dict(bad)); show('NHL live total', o, '2026-11-22')
