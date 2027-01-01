"""Round 5 F3: college basketball second half, both teams in the bonus (>=7 team fouls in the half), >=10 min left -> over at the median book.
python analyze5.py ncaab|wncaab [--holdout]; needs foul_join.py output. Entry late45p."""
import sys, os
os.environ.setdefault('ENTRY', 'late45p')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} & US
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
fl = collections.defaultdict(list)
for f in json.load(open(f'{H}/finals_{sport}.json')):
    if f['done']: fl[(norm(f['h']), norm(f['a']))].append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f['id']))
def espn_id(e):
    d, h, a = meta[e]; t0 = ev[e][0][0]
    c = list(fl.get((norm(h), norm(a)), []))
    if not c:
        for (fh, fa), lst in fl.items():
            if difflib.SequenceMatcher(None, fh, norm(h)).ratio() >= .8 and difflib.SequenceMatcher(None, fa, norm(a)).ratio() >= .8: c += lst
    c = [x for x in c if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else None
FP = {}
def fouls_at(e, t, per):
    """(home_fouls, away_fouls) in the current half (halves for men; quarters 1-2 / 3-4 for women) using plays with wallclock <= t-30"""
    if e not in FP:
        i = espn_id(e); fn = f'{H}/pbp_foul/{sport}/{i}.json'
        FP[e] = json.load(open(fn)) if i and os.path.exists(fn) else None
    pl = FP[e]
    if not pl: return None
    home = None
    for p in pl:
        pass
    # home team id: team of the first play where homeScore rose
    hid = None; prev = 0
    for p in pl:
        if p[5] is not None and p[5] > prev and p[3]: hid = p[3]; break
    if not hid: return None
    pers = (1,) if per == 1 else (2,)
    if sport == 'wncaab': pers = (1, 2) if per <= 2 else (3, 4)
    hf = af = 0
    for p in pl:
        if p[0] > t - 30: break
        if p[4] and p[1] in pers and p[3]:
            if p[3] == hid: hf += 1
            else: af += 1
    return hf, af
random.seed(1); out = []; done = set(); nofoul = 0
HALF_PER = (2,) if sport == 'ncaab' else (3, 4)
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD or s['per'] not in HALF_PER: continue
    if HOLD and sport == 'ncaab' and d >= '2026-12-28': continue
    if sport == 'ncaab' and not (10 <= s['left'] <= 20): continue
    if sport == 'wncaab' and not (10 <= s['left'] <= 20): continue
    if (e, 'x') in done: continue
    fo = fouls_at(e, s['t'], s['per'])
    if fo is None: nofoul += 1; continue
    if min(fo) < 7: continue
    fq = {}
    for bk in books:
        q = fresh(e, bk, 'over', s['t'])
        if q: fq[bk] = q
    if len(fq) < 4: continue
    done.add((e, 'x')); fv = final[e]
    meds = float(np.median([x[0] for x in fq.values()]))
    bk = min(fq, key=lambda b: (abs(E(fq[b])[0] - meds), -profit(E(fq[b])[1])))
    line, price = E(fq[bk]); r = 0.0 if fv == line else (profit(price) if fv > line else -1.0)
    out.append(dict(e=e, d=d, book=bk, ret=r, fan=False))
    if 'fanatics' in fq:
        l2, p2 = E(fq['fanatics']); out.append(dict(e=e, d=d, book='fanatics', ret=0.0 if fv == l2 else (profit(p2) if fv > l2 else -1.0), fan=True))
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} F3 bonus over, entry={ENTRY}; polls without foul file {nofoul}')
for nm, g in (('median book', [b['ret'] for b in out if not b['fan']]), ('Fanatics own', [b['ret'] for b in out if b['fan']])):
    if len(g) < 3: print(nm, 'n', len(g)); continue
    lo, hi = boot(g); print(f'F3 over {nm:<12} games {len(g):4d}  win {np.mean([r > 0 for r in g]):.3f}  return {np.mean(g):+.3f}  [{lo:+.3f}, {hi:+.3f}]')
