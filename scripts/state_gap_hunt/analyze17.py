"""Addendum R L4 (close late games by free-throw rate and fouling) and O5 (foul-heavy first half). SPORT=ncaab|wncaab python analyze17.py [--holdout]. Needs ~/hunt_1230/cbox/SPORT. Entry late45p; tertile cut points come from TRAIN games only."""
import sys, os
SP = os.environ.get('SPORT', 'ncaab'); sys.argv = [sys.argv[0], SP] + sys.argv[1:]
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv'); os.environ.setdefault('NOS', '1')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} & US
CB = f'{H}/cbox/{sport}'
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1)
# ---- finals list with ESPN ids, box files
FL = []
for f in json.load(open(f'{H}/finals_{sport}.json')):
    if f.get('done') and os.path.exists(f"{CB}/{f['id']}.json"):
        b = json.load(open(f"{CB}/{f['id']}.json"))
        if 'error' in b or not b.get('box'): continue
        FL.append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f['id'], norm(f['h']), norm(f['a']), b))
FL.sort(key=lambda x: x[0]); print('games with box files', len(FL), flush=True)
byid = {x[1]: x for x in FL}
# team season-to-date free-throw rate before each game
hist = collections.defaultdict(list)      # team -> [(t, fta, fga)]
for t, i, h, a, b in FL:
    for tid, side in b['teams'].items():
        nm = h if side == 'home' else a
        if tid in b['box']: hist[nm].append((t, b['box'][tid]['fta'], b['box'][tid]['fga']))
def ftr_before(nm, t):
    xs = [x for x in hist[nm] if x[0] < t - 3600]
    return (sum(x[1] for x in xs) / max(sum(x[2] for x in xs), 1), len(xs)) if len(xs) >= 5 else (None, len(xs))
fl = collections.defaultdict(list)
for t, i, h, a, b in FL: fl[(h, a)].append((t, i))
def eid(e):
    d, h, a = meta[e]; t0 = ev[e][0][0]; c = [x for x in fl.get((norm(h), norm(a)), []) if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else None
info = {}
for e in ev:
    if e not in final: continue
    i = eid(e)
    if not i: continue
    t, _, h, a, b = byid[i]; fh, _n1 = ftr_before(h, t); fa, _n2 = ftr_before(a, t)
    fo1 = sum(1 for p, c, tid in b['fouls'] if p <= NP // 2)
    info[e] = dict(id=i, ftr=(fh + fa) / 2 if fh is not None and fa is not None else None, fo1=fo1, b=b, teams=b['teams'])
tr_ftr = [v['ftr'] for e, v in info.items() if v['ftr'] is not None and meta[e][0] < SPLIT]; tr_fo = [v['fo1'] for e, v in info.items() if meta[e][0] < SPLIT]
print('events with box', len(info), 'train with ftr', len(tr_ftr), flush=True)
c1, c2 = np.percentile(tr_ftr, [33.3, 66.7]); f1, f2 = np.percentile(tr_fo, [33.3, 66.7]); print(f'ftr cuts {c1:.3f} {c2:.3f}; first-half foul cuts {f1:.0f} {f2:.0f}')
res = collections.defaultdict(list); lineerr = collections.defaultdict(list); done = set()
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD or e not in info: continue
    I = info[e]; fv = final[e]; keys = []
    if s['lead'] <= 5 and 2 <= s['left'] <= 6:
        keys.append(('L4', 'close all'))
        if I['ftr'] is not None: keys.append(('L4', 'ftr high' if I['ftr'] >= c2 else 'ftr low' if I['ftr'] <= c1 else 'ftr mid'))
        trailing_home = s['hs'] < s['as_']; tid = next((k for k, v in I['teams'].items() if v == ('home' if trailing_home else 'away')), None)
        if s['hs'] != s['as_'] and tid:
            nf = sum(1 for p, c, t2 in I['b']['fouls'] if p == s['per'] and t2 == tid and c is not None and s['clk'] < c <= s['clk'] + 240)
            keys.append(('L4', 'trailing fouls 2+' if nf >= 2 else 'trailing fouls 0-1'))
    if s['per'] == NP // 2 + 1 and s['clk'] >= PL - 300:
        keys.append(('O5', 'hot fouls' if I['fo1'] >= f2 else 'cold fouls' if I['fo1'] <= f1 else 'mid fouls'))
    keys = [k for k in keys if (e, k) not in done]
    if not keys: continue
    fq = {}
    for dirn in ('over', 'under'):
        for bk in books:
            q = fresh(e, bk, dirn, s['t'])
            if q: fq.setdefault(dirn, {})[bk] = q
    if len(fq.get('over', {})) < 4 or len(fq.get('under', {})) < 4: continue
    for k in keys:
        done.add((e, k))
        for dirn in ('over', 'under'):
            qs = fq[dirn]; meds = float(np.median([E(x)[0] for x in qs.values()]))
            bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1]))); line, price = E(qs[bk])
            res[(k, dirn)].append(0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0))
        lineerr[k].append(meds - fv)
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} entry={ENTRY}')
for (k, dirn), v in sorted(res.items()):
    lo, hi = boot(v); print(f'{k[0]:<3} {k[1]:<20} {dirn:<5} games {len(v):3d} return {np.mean(v):+.3f} [{lo:+.3f}, {hi:+.3f}]' + (f' | book line minus final {np.mean(lineerr[k]):+.1f}' if dirn == 'over' else ''))
