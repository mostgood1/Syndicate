"""Addendum Q: NFL totals after a turnover / fourth-down stop / missed FG. python analyze13.py [--holdout]"""
import sys, os, gzip
sys.argv = [sys.argv[0], 'nfl'] + sys.argv[1:]
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} & US
drives = json.load(gzip.open('/home/syndicate-dev/scout/espn/drives_nfl_2026.json.gz', 'rt'))
DG = collections.defaultdict(list)
for x in drives: DG[str(x['gameId'])].append(x)
fl = {}
for f in json.load(open(f'{H}/finals_nfl.json')):
    fl[(norm(f['h']), norm(f['a']))] = fl.get((norm(f['h']), norm(f['a'])), []) + [(dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f['id'])]
def eid(e):
    d, h, a = meta[e]; t0 = ev[e][0][0]
    c = [x for x in fl.get((norm(h), norm(a)), []) if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else None
KIND = {'INT': 'T', 'FUMBLE': 'T', 'DOWNS': 'D', 'MISSED FG': 'M', 'BLOCKED FG': 'M'}
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1); res = collections.defaultdict(list); bypoll = collections.defaultdict(list)
for e, d, s in polls:
    if (d < SPLIT) == HOLD: continue
    bypoll[e].append((s['t'], s))
trig = []
for e, plist in bypoll.items():
    i = eid(e)
    if not i or i not in DG: continue
    plist.sort(key=lambda x: x[0]); used = set()
    for dr in sorted([x for x in DG[i] if x.get('endTime') and x.get('endPeriod')], key=lambda x: (x['endPeriod'], -(x['endTime']['minutes'] * 60 + x['endTime']['seconds']))):
        k = KIND.get(dr['driveResult'])
        if not k or k in used: continue
        ep, ec = dr['endPeriod'], dr['endTime']['minutes'] * 60 + dr['endTime']['seconds']
        for t, s in plist:
            if s['per'] > ep or (s['per'] == ep and s['clk'] <= ec):
                if s['per'] == ep and ec - s['clk'] <= 120:
                    used.add(k); trig.append((e, d, s, k, ep)); 
                break
done = set()
for e, d, s, k, ep in sorted(trig, key=lambda x: x[2]['t']):
    fq = {}
    for dirn in ('over', 'under'):
        for bk in books:
            q = fresh(e, bk, dirn, s['t'])
            if q: fq.setdefault(dirn, {})[bk] = q
    if 'over' not in fq or 'under' not in fq or len(fq['over']) < 4 or len(fq['under']) < 4: continue
    fv = final[e]
    for slot in ('any',) + (('Q4',) if s['per'] == 4 else ()):
        for dirn in ('over', 'under'):
            if (e, k, slot, dirn) in done: continue
            done.add((e, k, slot, dirn)); qs = fq[dirn]; meds = float(np.median([E(x)[0] for x in qs.values()]))
            bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1]))); line, price = E(qs[bk])
            r = 0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0)
            rf = None
            if 'fanatics' in qs: l2, p2 = E(qs['fanatics']); rf = 0.0 if fv == l2 else (profit(p2) if ((fv < l2) == (dirn == 'under')) else -1.0)
            res[(k, slot, dirn)].append((r, rf))
print(f'--- nfl {"HELD-OUT" if HOLD else "TRAIN"} events triggered {len(trig)}')
for k, v in sorted(res.items()):
    g = [x[0] for x in v]
    if len(g) < 5: print(k, 'games', len(g)); continue
    lo, hi = boot(g); fa = [x[1] for x in v if x[1] is not None]
    t = f'{k[0]} {k[1]:<4} {k[2]:<5} games {len(g):3d} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]'
    if len(fa) >= 5: t += f' | Fanatics {len(fa)} {np.mean(fa):+.3f}'
    print(t)
