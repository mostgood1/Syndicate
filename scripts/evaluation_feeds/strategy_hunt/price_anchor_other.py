"""Batch 2 test A2: does the live NBA / college-football model add to the DraftKings/Fanatics price?  python ... WORKDIR"""
import sys, os, math, contextlib, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'college_anchor_checks.py')).read().split('for sp, mk in ((')[0]; exec(src)
CFG = {'nba': (48, 12, 12, 18), 'ncaaf': (60, 15, 16, 16)}


def snaps2(sp):
    N, per_len, *_ = CFG[sp]; led, meta = C.load(sp); fin, bad = C.join(sp, led, meta); print(sp, 'games', len(meta), 'joined', len(fin), dict(bad)); out = []
    for e, rows in led.items():
        if e not in fin: continue
        for mk in ('spreads', 'totals'):
            seen = set()
            for p in sorted((p for p in rows if p[5] == mk), key=lambda p: float(p[1])):
                mean, st, clk, per = C.F(p[19] if mk == 'spreads' else p[20]), C.F(p[12]), C.F(p[14]), C.F(p[13])
                if None in (mean, st, clk, per) or float(p[1]) - st > 120 or per > 4: continue
                left = (4 - per) * per_len + clk / 60
                if left <= 0.5: continue
                k = int(left // 4)
                if k in seen: continue
                seen.add(k); out.append(dict(e=e, day=p[0], t=float(p[1]), mk=mk, mean=mean, left=left))
    return out, fin


for sp in CFG:
    N, _, sm, st = CFG[sp]; S, fin = snaps2(sp); Q = C.quotes(sp, {s['e'] for s in S})
    for mk, sd0 in (('spreads', sm), ('totals', st)):
        D = []
        for s in S:
            if s['mk'] != mk: continue
            for b in ('draftkings', 'fanatics'):
                r = C.price(Q, s['e'], b, mk, s['t'] + 30)
                if not r: continue
                t = Q[0][(s['e'], b, mk, C.SEL[mk][0])][0]
                if r[0] - t[C.bisect.bisect_right(t, r[0] + 1) - 1] <= 20: break
            else: continue
            _, h, a = r; H, A = fin[s['e']][:2]; w = C.settle(mk, True, h[0], H, A)
            if w is None: continue
            nv = (1 / C.dec(h[1])) / (1 / C.dec(h[1]) + 1 / C.dec(a[1])); x = max(-3, min(3, (s['mean'] - (-h[0] if mk == 'spreads' else h[0])) / (sd0 * math.sqrt(s['left'] / N))))
            D.append((s['e'], s['day'], nv, x, w, C.dec(h[1]), C.dec(a[1]), s['left']))
        def show(n, D):
            if len({d[0] for d in D}) < 20: print(' ', n, 'too few'); return None
            b, z = lin(D, False); v = [((d[0], (d[5] if d[4] else 0) - 1) if d[3] > 0 else (d[0], (0 if d[4] else d[6]) - 1), d[4] if d[3] > 0 else 1 - d[4]) for d in D if abs(d[3]) >= .5]; r = [q[0] for q in v]; lo, hi = C.boot(r)
            print(f"  {sp} {mk:8s}{n:20s} {len(D):5d}/{len({d[0] for d in D}):4d}g b {b[0]:+.3f} (z {z[0]:+.1f}) | |x|>=.5: {len(r)} bets, win {np.mean([q[1] for q in v]):.3f}, {100 * np.mean([q[1] for q in r]):+.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]"); return b[0]
        tr, te = [d for d in D if d[1] < '2026-11-22'], [d for d in D if d[1] >= '2026-11-22']; b = show('train <11-22', tr); show('test 11-22..12-21', te)
        g = []
        for d in te:
            p = float(ex(lg(d[2]) + b * d[3])); g.append((d[0], (math.log(p / d[2]) if d[4] else math.log((1 - p) / (1 - d[2])))))
        lo, hi = C.boot(g); print(f'      test log-loss gain x1000 {1000 * np.mean([q for _, q in g]):+.2f} [{1000 * lo:+.2f}, {1000 * hi:+.2f}]')
