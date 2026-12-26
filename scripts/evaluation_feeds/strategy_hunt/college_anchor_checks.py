"""Try to break batch-2 test A (exploratory, after its result): market bias, direction, quote refresh, delay, time left, game size, reversed fit.  python ... WORKDIR"""
import sys, os, math, collections, contextlib, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import college_exec as C, numpy as np
with contextlib.redirect_stdout(io.StringIO()): 
    _m = C.main; src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'college_price_anchor.py')).read().replace('\nmain()\n', '\n'); exec(src)


def build(sp, mk, S, fin, Q, delay=30, fresh=None):
    D = []
    for s in S:
        if s['mk'] != mk: continue
        for b in ('draftkings', 'fanatics'):
            r = C.price(Q, s['e'], b, mk, s['t'] + delay)
            if r: break
        else: continue
        c, h, a = r
        if fresh is not None:
            t = Q[0][(s['e'], b, mk, C.SEL[mk][0])][0]; k = C.bisect.bisect_right(t, c + 1) - 1
            if c - t[k] > fresh: continue
        H, A = fin[s['e']][:2]; w = C.settle(mk, True, h[0], H, A)
        if w is None: continue
        nv = (1 / C.dec(h[1])) / (1 / C.dec(h[1]) + 1 / C.dec(a[1])); sd = (11 if mk == 'spreads' else 13) * math.sqrt(s['left'] / 40)
        x = max(-3, min(3, (s['mean'] - (-h[0] if mk == 'spreads' else h[0])) / sd))
        D.append((s['e'], s['day'], nv, x, w, C.dec(h[1]), C.dec(a[1]), s['left'], (H - A if mk == 'spreads' else H + A) - (-h[0] if mk == 'spreads' else h[0])))
    return D


def lin(D, inter=True):     # cluster-robust logit with intercept
    g = [d[0] for d in D]; X = np.array([[1.0 if inter else 0.0, d[3]] for d in D]); o = np.array([lg(d[2]) for d in D]); w = np.array([d[4] for d in D], float)
    if not inter: X = X[:, 1:]
    b = np.zeros(X.shape[1])
    for _ in range(30):
        p = ex(o + X @ b); Hn = (X * (p * (1 - p))[:, None]).T @ X; b = b + np.linalg.solve(Hn, X.T @ (w - p))
    p = ex(o + X @ b); s = collections.defaultdict(lambda: np.zeros(X.shape[1]))
    for k, v in zip(g, X * (w - p)[:, None]): s[k] = s[k] + v
    M = sum(np.outer(v, v) for v in s.values()); I = np.linalg.inv((X * (p * (1 - p))[:, None]).T @ X); V = I @ M @ I
    return b, b / np.sqrt(np.diag(V))


for sp, mk in (('ncaab', 'spreads'), ('wncaab', 'totals')):
    S, fin = snaps(sp); Q = C.quotes(sp, {s['e'] for s in S}); base = build(sp, mk, S, fin, Q)
    def show(n, D):
        if len({d[0] for d in D}) < 20: print(f'  {n:44s} too few'); return
        b, z = lin(D); r = [(d[0], (d[5] if d[4] else 0) - 1) if d[3] > 0 else (d[0], (0 if d[4] else d[6]) - 1) for d in D if abs(d[3]) >= 0.5]; lo, hi = C.boot(r)
        wr = np.mean([(d[4] if d[3] > 0 else 1 - d[4]) for d in D if abs(d[3]) >= 0.5]); print(f"  {n:44s} {len(D):5d}/{len({d[0] for d in D}):4d}g  intercept {b[0]:+.2f} (z {z[0]:+.1f})  b {b[1]:+.3f} (z {z[1]:+.1f}) | model side when |x|>=.5: {len(r)} bets, win {wr:.3f}, {100 * np.mean([v for _, v in r]):+.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]")
    print(sp, mk, ' mean x %.2f' % np.mean([d[3] for d in base]), 'mean result minus line %.2f' % np.mean([d[8] for d in base]))
    show('all', base); show('11-08..12-07', [d for d in base if d[1] < '2026-12-08']); show('12-08..12-21', [d for d in base if d[1] >= '2026-12-08'])
    show('model side home/over', [d for d in base if d[3] > 0]); show('model side away/under', [d for d in base if d[3] < 0])
    show('quote re-recorded within 20 s of the poll', build(sp, mk, S, fin, Q, 30, 20)); show('delay 90 s', build(sp, mk, S, fin, Q, 90)); show('delay 0 s', build(sp, mk, S, fin, Q, 0))
    show('more than 20 min left', [d for d in base if d[7] > 20]); show('8-20 min left', [d for d in base if 8 < d[7] <= 20]); show('under 8 min left', [d for d in base if d[7] <= 8])
    f1 = {}; [f1.setdefault(d[0], d) for d in base if abs(d[3]) >= 0.5]; show('one bet per game (first |x|>=.5)', list(f1.values()))
