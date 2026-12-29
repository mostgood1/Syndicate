"""Batch 2 test A: does the live college model add to the book's own price?  python college_price_anchor.py WORKDIR"""
import sys, os, collections, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import college_exec as C, numpy as np
lg = lambda p: np.log(p / (1 - p)); ex = lambda z: 1 / (1 + np.exp(-z))


def snaps(sp):
    led, meta = C.load(sp); fin, _ = C.join(sp, led, meta); out = []
    for e, rows in led.items():
        if e not in fin or rows[0][0] < '2026-11-08': continue
        for mk in ('spreads', 'totals'):
            seen = set()
            for p in sorted((p for p in rows if p[5] == mk), key=lambda p: float(p[1])):
                mean, st, clk, per = C.F(p[19] if mk == 'spreads' else p[20]), C.F(p[12]), C.F(p[14]), C.F(p[13])
                if None in (mean, st, clk, per) or float(p[1]) - st > 120: continue
                left = ((2 - per) * 20 if sp == 'ncaab' else (4 - per) * 10) + clk / 60
                if left <= 0.5 or left > 40: continue
                k = int(left // 4)
                if k in seen: continue
                seen.add(k); out.append(dict(e=e, day=p[0], t=float(p[1]), mk=mk, up=True, L=0, mean=mean, left=left))
    return out, fin


def main():
    for sp in ('ncaab', 'wncaab'):
        S, fin = snaps(sp); Q = C.quotes(sp, {s['e'] for s in S})
        for mk in ('spreads', 'totals'):
            D = []
            for s in S:
                if s['mk'] != mk: continue
                for b in ('draftkings', 'fanatics'):
                    r = C.price(Q, s['e'], b, mk, s['t'] + 30)
                    if r: break
                else: continue
                _, h, a = r; H, A = fin[s['e']][:2]; w = C.settle(mk, True, h[0], H, A)
                if w is None: continue
                nv = (1 / C.dec(h[1])) / (1 / C.dec(h[1]) + 1 / C.dec(a[1])); sd = (11 if mk == 'spreads' else 13) * math.sqrt(s['left'] / 40)
                x = (s['mean'] - (-h[0] if mk == 'spreads' else h[0])) / sd
                D.append((s['e'], s['day'] >= '2026-12-08', nv, max(-3, min(3, x)), w, C.dec(h[1]), C.dec(a[1]), s['left']))
            g = np.array([d[0] for d in D]); te = np.array([d[1] for d in D]); nv, x, w, dh, da, left = (np.array([d[i] for d in D], float) for i in range(2, 8))
            def fit(m):
                b = 0.0
                for _ in range(30):
                    p = ex(lg(nv[m]) + b * x[m]); b += ((w[m] - p) * x[m]).sum() / (p * (1 - p) * x[m] ** 2).sum()
                sc = (w[m] - ex(lg(nv[m]) + b * x[m])) * x[m]; cl = collections.defaultdict(float)
                for k, v in zip(g[m], sc): cl[k] += v
                I = (p * (1 - p) * x[m] ** 2).sum(); return b, b / (math.sqrt(sum(v * v for v in cl.values())) / I)
            b, z = fit(~te); b2, z2 = fit(te); P = ex(lg(nv) + b * x)
            ll = lambda p: -(w * np.log(p) + (1 - w) * np.log(1 - p)); gain = ll(nv) - ll(P)
            lo, hi = C.boot(list(zip(g[te], gain[te])))
            print(f'{sp} {mk}: train {(~te).sum()} snaps/{len(set(g[~te]))} games b {b:+.3f} z {z:+.2f} | test {te.sum()}/{len(set(g[te]))} b {b2:+.3f} z {z2:+.2f}; log-loss gain x1000 {1000 * gain[te].mean():+.2f} [{1000 * lo:+.2f}, {1000 * hi:+.2f}]')
            for thr in (1.0, 1.02, 1.05):
                r = [(k, (o if ww else 0) - 1) for k, pp, o, ww, t in list(zip(g, P, dh, w, te)) + list(zip(g, 1 - P, da, 1 - w, te)) if t and pp * o > thr]
                if r: lo, hi = C.boot(r); print(f'    bets P x price > {thr}: {len(r)} / {len({k for k, _ in r})} games, return {100 * np.mean([v for _, v in r]):+.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]')


main()
