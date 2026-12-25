"""Batch 3 test A3: does the pregame college sim add to the DraftKings/Fanatics pregame price?  python ... WORKDIR"""
import sys, os, json, math, collections, contextlib, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'college_anchor_checks.py')).read().split('for sp, mk in ((')[0])
W0 = sys.argv[1]; sims = [json.loads(l) for l in open(W0 + "/sim.jsonl")]; fin = {sp: {f['id']: f for f in v if f['done']} for sp, v in json.load(open(W0 + '/finals.json')).items() if sp in ('ncaab', 'wncaab')}
for sp in ('ncaab', 'wncaab'):
    q = collections.defaultdict(list); ev = {}
    for l in open(f'{W0}/pre_{sp}.tsv'):
        if '\tdraftkings\t' not in l and '\tfanatics\t' not in l: continue
        p = l.rstrip('\n').split('\t')
        if p[7] == 'h2h': continue
        ev[p[2]] = (float(p[3]), C.norm(p[4]), C.norm(p[5])); q[(p[2], p[8], p[7], p[6], p[9])].append((float(p[0]), C.F(p[10]), float(p[11])))
    for v in q.values(): v.sort()
    by = collections.defaultdict(list)
    for e, (ct, h, a) in ev.items(): by[int(ct // 86400)].append((e, ct, h, a))
    D = collections.defaultdict(list); n = [0, 0]; sim_ = lambda x, y: C.difflib.SequenceMatcher(None, x, y).ratio()
    for s in {(x['espn']): x for x in sims if x['sp'] == sp}.values():
        f = fin[sp].get(s['espn']); n[0] += 1
        if not f: continue
        t = float(f['t']); nh, na = C.norm(s['home']), C.norm(s['away']); best = (0, None, 0)
        for dd in (-1, 0, 1):
            for e, ct, h, a in by[int(t // 86400) + dd]:
                if abs(ct - t) > 5 * 3600: continue
                for sw, z in ((0, min(sim_(nh, h), sim_(na, a))), (1, min(sim_(nh, a), sim_(na, h)))):
                    if z > best[0]: best = (z, e, sw)
        if best[0] < .72: continue
        _, e, sw = best; ct = ev[e][0]; n[1] += 1
        if s['at'] >= ct: continue
        for sg in ('full', 'h1'):
            k = 1 if sp == 'ncaab' else 2
            if sg == 'h1':
                if len(f['hl']) < 2 * k: continue
                H, A = sum(f['hl'][:k]), sum(f['al'][:k])
            else: H, A = float(f['hs']), float(f['as'])
            mm = s[sg + '_margin']
            if mm is None: continue
            if sw: H, A, mm = A, H, -mm
            for mk, mean, sd in (('spreads', mm, 11 if sg == 'full' else 8), ('totals', s[sg + '_total'], 15 if sg == 'full' else 10)):
                for b in ('draftkings', 'fanatics'):
                    r = [next((x for x in reversed(q.get((e, sg, mk, b, z), [])) if x[0] < ct), None) for z in C.SEL[mk]]
                    if None in r or min(r[0][0], r[1][0]) < s['at'] - 6 * 3600: continue
                    h, a = r[0][1:], r[1][1:]
                    if abs(h[0] + (a[0] if mk == 'spreads' else -a[0])) > .01: continue
                    w = C.settle(mk, True, h[0], H, A)
                    if w is None: break
                    nv = (1 / C.dec(h[1])) / (1 / C.dec(h[1]) + 1 / C.dec(a[1])); D[(sg, mk)].append((e, s['day'], nv, max(-3, min(3, (mean - (-h[0] if mk == 'spreads' else h[0])) / sd)), w, C.dec(h[1]), C.dec(a[1]))); break
    print(sp, 'sims', n[0], 'joined to odds', n[1])
    for key in sorted(D):
        for nm, d in (('train', [x for x in D[key] if x[1] < '2026-12-01']), ('test', [x for x in D[key] if x[1] >= '2026-12-01'])):
            if len(d) < 40: print('  ', *key, nm, len(d), 'too few'); continue
            b, z = lin(d, False); v = [(x[0], (x[5] if x[4] else 0) - 1 if x[3] > 0 else (0 if x[4] else x[6]) - 1, x[4] if x[3] > 0 else 1 - x[4]) for x in d if abs(x[3]) >= .25]; lo, hi = C.boot([y[:2] for y in v])
            print(f'   {key[0]:5s}{key[1]:8s}{nm:6s} {len(d):4d} games b {b[0]:+.3f} (z {z[0]:+.1f}) | |x|>=.25: {len(v)} win {np.mean([y[2] for y in v]):.3f} {100 * np.mean([y[1] for y in v]):+.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]')
