"""Addendum R, college basketball: L3 halftime pace, O2 big halftime lead, O4 early pace, O1 overtime. SPORT=ncaab|wncaab python analyze14.py [--holdout]. Entry late45p, median-line book, >=4 fresh books each side, one bet per game per cell per direction."""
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
MINB = int(os.environ.get('MINB', 4))
HALF = NP // 2          # men: period 2 is the 2nd half (NP=2, HALF=1); women: NP=4, HALF=2
def first_poll(rows, cond):
    for r in rows:
        if cond(r): return r
    return None
res = collections.defaultdict(list); lineerr = collections.defaultdict(list); opened = {}
for e, rows in sorted(ev.items()):
    if e not in final: continue
    d = meta[e][0]
    if (d < SPLIT) == HOLD: continue
    rows = sorted(rows)
    # pregame-line proxy: first period-1 poll with at most ~40 s gone
    r0 = first_poll(rows, lambda r: r[1] == 1 and r[2] >= PL - 120)
    def fq_at(t):
        fq = {}
        for dirn in ('over', 'under'):
            for bk in books:
                q = fresh(e, bk, dirn, t)
                if q: fq.setdefault(dirn, {})[bk] = q
        return fq if len(fq.get('over', {})) >= MINB and len(fq.get('under', {})) >= MINB else None
    def pre_line(t):
        ls = []
        for bk in books:
            v = Q.get((e, bk, 'over'))
            if not v: continue
            i = bisect.bisect_right(v, (t, 1e18, 0, 0)) - 1
            if i >= 0: ls.append(v[i][2])
        return float(np.median(ls)) if len(ls) >= 4 else None
    ot = pre_line(r0[0]) if r0 else None
    if ot is None: continue
    fv = final[e]
    def settle(fq, keys):
        for k in keys:
            for dirn in ('over', 'under'):
                qs = fq[dirn]; meds = float(np.median([E(x)[0] for x in qs.values()]))
                bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1]))); line, price = E(qs[bk])
                r = 0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0)
                res[(k, dirn)].append(r)
            lineerr[k].append(meds - fv)
    # halftime: book lines stay frozen through the break, so the trigger is the first poll within the first 5 minutes of the 2nd half with >= 4 fresh books each side
    hrows = [r for r in rows if r[1] == HALF + 1 and r[2] >= PL - 300]
    h1 = first_poll(rows, lambda r: r[1] == HALF + 1 and r[2] >= PL - 60) or (hrows[0] if hrows else None)
    for h in hrows:
        fq = fq_at(h[0])
        if not fq: continue
        cur0 = h1[3] + h1[4]; lead = abs(h1[3] - h1[4]); rr = cur0 / (0.5 * ot); keys = [('L3 ht', 'slow' if rr <= .9 else 'fast' if rr >= 1.1 else 'mid')]
        if lead >= 15: keys.append(('O2 ht lead', '15+'))
        settle(fq, keys); break
    # early pace: first poll with 8 game minutes played
    el = lambda r: ((r[1] - 1) * PL + (PL - r[2])) / 60.0
    p8 = first_poll(rows, lambda r: r[1] <= NP and el(r) >= 8)
    if p8:
        fq = fq_at(p8[0])
        if fq:
            pace = (p8[3] + p8[4]) / el(p8); base = ot / (GAME / 60.0); rr = pace / base
            settle(fq, [('O4 start', 'fast' if rr >= 1.25 else 'slow' if rr <= .75 else 'mid')])
    # overtime
    o = first_poll(rows, lambda r: r[1] > NP)
    if o:
        fq = fq_at(o[0])
        if fq: settle(fq, [('O1 overtime', 'all')])
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} entry={ENTRY}')
for (k, dirn), v in sorted(res.items(), key=lambda kv: (kv[0][0], kv[0][1])):
    lo, hi = boot(v); le = lineerr[k]
    print(f'{k[0]:<11} {k[1]:<5} {dirn:<5} games {len(v):3d} return {np.mean(v):+.3f} [{lo:+.3f}, {hi:+.3f}]' + (f' | book line minus final {np.mean(le):+.1f}' if dirn == 'over' else ''))
