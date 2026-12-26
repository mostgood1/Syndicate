"""Grade college live flags S2 / B1 at DraftKings and Fanatics prices (prereg_2026-12-25_college_live_at_book_prices.md).
python college_exec.py WORKDIR   (WORKDIR from pull_college.py, plus dkfa_<sport>.tsv = in-play full-game rows of the two books)"""
import sys, json, bisect, collections, difflib, re, pickle, datetime as dt
import numpy as np
W = sys.argv[1]
F = lambda x: float(x) if x not in ('', 'None', None) else None
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p


def norm(s):
    s = re.sub(r"[^a-z0-9 ]+", ' ', s.lower().replace("'", '').replace('.', '').replace('&', 'and'))
    return ' '.join({'st': 'state', 'saint': 'state', 'univ': '', 'university': ''}.get(w, w) for w in s.split())


def load(sp):
    led = collections.defaultdict(list); meta = {}
    for l in open(f'{W}/led_{sp}.tsv'):
        p = l.rstrip('\n').split('\t')
        assert p[0] <= '2026-12-21'
        meta.setdefault(p[2], (p[3], p[4], float(p[1]), p[0]))
        led[p[2]].append(p)
    return led, meta


def join(sp, led, meta):
    fin = [f for f in json.load(open(f'{W}/finals.json'))[sp] if f['done']]
    for f in fin: f['t'] = float(f['t']); f['nh'], f['na'] = norm(f['h']), norm(f['a']); f['hs'], f['as'] = float(f['hs']), float(f['as'])
    fin.sort(key=lambda f: f['t']); ts = [f['t'] for f in fin]
    sim = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio()
    out = {}; bad = collections.Counter()
    for e, (h, a, t0, _) in meta.items():
        nh, na = norm(h), norm(a); best = (0, None, False)
        for f in fin[bisect.bisect_left(ts, t0 - 6 * 3600):bisect.bisect_right(ts, t0 + 2 * 3600)]:
            s1 = min(sim(nh, f['nh']), sim(na, f['na'])); s2 = min(sim(nh, f['na']), sim(na, f['nh']))
            if max(s1, s2) > best[0]: best = (max(s1, s2), f, s2 > s1)
        if best[0] < 0.72: bad['no_name_match'] += 1; continue
        f, sw = best[1], best[2]; H, A = (f['as'], f['hs']) if sw else (f['hs'], f['as'])
        n = v = 0
        for p in led[e][::7]:
            if p[15] and p[16]:
                n += 1; v += float(p[15]) > H or float(p[16]) > A
        if n and v / n > 0.02: bad['running_score_conflict'] += 1; continue
        out[e] = (H, A, f)
    return out, bad


def flags(sp, led, meta):
    mk, gap = ('spreads', 10) if sp == 'ncaab' else ('totals', 12)
    res = []
    for e, rows in led.items():
        seen = set()
        for p in sorted((p for p in rows if p[5] == mk), key=lambda p: float(p[1])):
            ed, qa, L = F(p[9]), F(p[11]), F(p[6])
            if ed is None or qa is None or L is None or p[10] != '1' or abs(ed) < gap or qa > 30: continue
            up = ed > 0     # home covers margin > L, or over L
            key = ((p[3] if up else p[4]), L if up else -L) if mk == 'spreads' else (up, L)
            if key in seen: continue
            seen.add(key)
            pm, pf = F(p[7]), F(p[8])
            res.append(dict(sp=sp, e=e, day=p[0], t=float(p[1]), mk=mk, up=up, L=L, team=p[3] if up else p[4], home=p[3], away=p[4], pm=pm if up else 1 - pm, pf=pf if up else 1 - pf,
                            gap=abs(ed), st=F(p[12]), per=p[13], clk=F(p[14]), sh=F(p[15]), sa=F(p[16]), lh=F(p[17]), la=F(p[18]), mm=F(p[19]), mt=F(p[20])))
    return res


def quotes(sp, evs):
    q = collections.defaultdict(lambda: ([], [], []))    # (e, book, mk, sel) -> times, lines, prices
    anyrow = collections.defaultdict(list)
    names = {}
    for l in open(f'{W}/dkfa_{sp}.tsv'):
        p = l.rstrip('\n').split('\t')
        if p[2] not in evs: continue
        t = float(p[0]); anyrow[(p[2], p[6])].append(t)
        names.setdefault(p[2], (p[4], p[5]))
        h = q[(p[2], p[6], p[7], p[9])]; h[0].append(t); h[1].append(F(p[10])); h[2].append(float(p[11]))
    for h in q.values():
        o = np.argsort(np.array(h[0]), kind='stable'); h[0][:], h[1][:], h[2][:] = [[c[i] for i in o] for c in h]
    for v in anyrow.values(): v.sort()
    polls = collections.defaultdict(list)
    for l in open(f'{W}/hb_{sp}.tsv'):
        t, ev, bk = l.rstrip('\n').split('\t'); bs = set(bk.split(',')) & {'draftkings', 'fanatics'}
        if bs:
            for e in ev.split(','):
                if e in evs:
                    for b in bs: polls[(e, b)].append(float(t))
    for v in polls.values(): v.sort()
    return q, anyrow, polls


SEL = {'spreads': ('home', 'away'), 'totals': ('over', 'under')}


def price(Q, e, b, mk, T, live=180):
    q, anyrow, polls = Q
    P = polls.get((e, b), []); i = bisect.bisect_left(P, T)
    if i == len(P) or P[i] - T > 300: return None
    c = P[i]; A = anyrow[(e, b)]; j = bisect.bisect_right(A, c + 1) - 1
    if j < 0 or A[j] < c - live: return None
    r = []
    for s in SEL[mk]:
        h = q.get((e, b, mk, s))
        if not h: return None
        k = bisect.bisect_right(h[0], c + 1) - 1
        if k < 0: return None
        r.append((h[1][k], h[2][k]))
    if abs(r[0][0] + (r[1][0] if mk == 'spreads' else -r[1][0])) > 0.01: return None     # sides not the same line
    return c, r[0], r[1]


def settle(mk, up, line, H, A):     # line = as the book states it for this side
    x = ((H - A) if up else (A - H)) + line if mk == 'spreads' else ((H + A) - line) * (1 if up else -1)
    return 1 if x > 0 else 0 if x < 0 else None


def bet(Q, f, books, delay, opp=False, fin=None, noworse=False):
    best = None; up = f['up'] ^ opp
    for b in books:
        r = price(Q, f['e'], b, f['mk'], f['t'] + delay)
        if not r: continue
        c, h, a = r; me, ot = (h, a) if up else (a, h)
        good = me[0] if f['mk'] == 'spreads' else (-me[0] if up else me[0])     # larger is better for the bettor
        if noworse:
            orig = (-f['L'] if up else f['L']) if f['mk'] == 'spreads' else (-f['L'] if up else f['L'])
            if good < orig: continue
        nv = (1 / dec(me[1])) / (1 / dec(me[1]) + 1 / dec(ot[1]))
        k = (good, dec(me[1]))
        if best is None or k > best[0]: best = (k, b, c, me, nv)
    if not best: return None
    _, b, c, me, nv = best; w = settle(f['mk'], up, me[0], *fin[:2])
    return dict(b=b, c=c, line=me[0], px=me[1], nv=nv, w=w, ret=0.0 if w is None else (dec(me[1]) - 1 if w else -1.0))


def boot(items, a=2.5, n=2000):
    g = collections.defaultdict(lambda: [0.0, 0])
    for e, x in items: g[e][0] += x; g[e][1] += 1
    v = np.array(list(g.values())); rng = np.random.default_rng(20261225)
    if len(v) < 5: return (float('nan'),) * 2
    ix = rng.integers(0, len(v), (n, len(v))); s = v[ix].sum(1); m = s[:, 0] / s[:, 1]
    return float(np.percentile(m, a / 2)) if a == 2.5 and False else float(np.percentile(m, 1.25)), float(np.percentile(m, 98.75))


def report(name, bs):
    d = [(f, b) for f, b in bs if b and b['w'] is not None]
    if not d: print(f'{name:58s} none'); return
    r = [(f['e'], b['ret']) for f, b in d]; lo, hi = boot(r)
    print(f"{name:58s} bets {len(d):5d} games {len({f['e'] for f, _ in d}):4d}  win {np.mean([b['w'] for _, b in d]):.3f}  price {np.mean([b['nv'] for _, b in d]):.3f}  model {np.mean([f['pm'] for f, _ in d]):.3f}  return {100 * np.mean([x for _, x in r]):+6.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]")


def main():
    keep = {}
    for sp in ('ncaab', 'wncaab'):
        led, meta = load(sp); fin, bad = join(sp, led, meta); fl = flags(sp, led, meta)
        print(f'\n#### {sp}: ledger games {len(meta)}, joined {len(fin)}, {dict(bad)}; flags {len(fl)} in {len({f["e"] for f in fl})} games')
        fl = [f for f in fl if f['e'] in fin and f['day'] >= '2026-11-08']; Q = quotes(sp, {f['e'] for f in fl}); keep[sp] = (fl, fin)
        for wn, lo, hi in (('MAIN 12-08..12-21', '2026-12-08', '2026-12-21'), ('EARLIER 11-08..12-07', '2026-11-08', '2026-12-07')):
            G = sorted((f for f in fl if lo <= f['day'] <= hi), key=lambda f: f['t']); B2 = ('draftkings', 'fanatics'); print(f'-- {wn}: joined flags {len(G)} / {len({f["e"] for f in G})} games')
            hf = [(f['e'], (lambda w: None if w is None else w - f['pf'])(settle(f['mk'], f['up'], (-f['L'] if f['up'] else f['L']) if f['mk'] == 'spreads' else f['L'], *fin[f['e']][:2]))) for f in G]
            hf = [(e, x) for e, x in hf if x is not None]
            if hf: print(f'   published measure (hit - consensus fair at flag line): {100 * np.mean([x for _, x in hf]):+.1f} pts')
            R = lambda **k: [(f, bet(Q, f, k.get('books', B2), k.get('delay', 30), k.get('opp', False), fin[f['e']], k.get('noworse', False))) for f in G]
            prim = R(); report('PRIMARY better of DK/Fanatics, first poll >= 30 s', prim)
            seen = set(); one = []
            for f, b in prim:
                if b and f['e'] not in seen: seen.add(f['e']); one.append((f, b))
            report('one bet per game (first)', one)
            report('control: the OTHER side of the same quotes', R(opp=True))
            for b in B2: report(b + ' alone', R(books=(b,)))
            for d in (0, 60, 120): report(f'delay {d} s', R(delay=d))
            report('line no worse than at the flag', R(noworse=True))
            for f, b in prim: f.setdefault('bet', b)
    pickle.dump({k: v[0] for k, v in keep.items()}, open(f'{W}/graded.pkl', 'wb'))


if __name__ == '__main__': main()
