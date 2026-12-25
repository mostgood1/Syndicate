"""Batch 2 tests B (favourite bands, pregame) and C (first-half / full college lines off the consensus).  python ... WORKDIR"""
import sys, os, json, collections, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import college_exec as C, numpy as np
W = sys.argv[1]; TS = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp(); BK = ('draftkings', 'fanatics')
fin = json.load(open(W + '/finals.json')); oth = json.load(open(W + '/finals_other.json'))
for k in oth: fin[k] = [dict(f, done=True) for f in oth[k]]
IDX = {}
for sp, v in fin.items():
    IDX[sp] = sorted((dict(f, t=float(f['t']), nh=C.norm(f['h']), na=C.norm(f['a'])) for f in v if f['done']), key=lambda f: f['t'])
def match(sp, h, a, t):
    nh, na = C.norm(h), C.norm(a); sim = lambda x, y: C.difflib.SequenceMatcher(None, x, y).ratio(); best = (0, None, 0)
    for f in IDX[sp]:
        if abs(f['t'] - t) > 5 * 3600: continue
        s1 = min(sim(nh, f['nh']), sim(na, f['na'])); s2 = min(sim(nh, f['na']), sim(na, f['nh']))
        if max(s1, s2) > best[0]: best = (max(s1, s2), f, s2 > s1)
    return best[1:] if best[0] >= 0.72 else (None, 0)
G = collections.defaultdict(dict); info = {}; hist = collections.defaultdict(dict)
def add(sp, t, e, ct, h, a, b, mk, seg, sel, ln, px):
    if t >= ct: return
    info[e] = (sp, h, a, ct); k = (e, seg, mk, b); o = hist[k].get(sel)
    if o is None or t >= o[0]: hist[k][sel] = (t, ln, px)
for sp in ('nfl', 'ncaaf', 'nba'):
    for l in open(f'{W}/ml_{sp}.jsonl'):
        r = json.loads(l); add(sp, TS(r['captured_at']), r['event_id'], TS(r['commence_time']), r['home_team'], r['away_team'], r['bookmaker'], 'h2h', 'full', r['selection'], None, r['price'])
for sp in ('ncaab', 'wncaab'):
    for l in open(f'{W}/pre_{sp}.tsv'):
        p = l.rstrip('\n').split('\t'); add(sp, float(p[0]), p[2], float(p[3]), p[4], p[5], p[6], p[7], p[8], p[9], C.F(p[10]), float(p[11]))
M = {e: match(i[0], *i[1:]) for e, i in info.items() if i[3] < TS('2026-12-22T09:00:00Z')}
print('events', collections.Counter(info[e][0] for e in M), 'matched', collections.Counter(info[e][0] for e in M if M[e][0]))
print('\n## B. pregame moneyline favourites, better price of DraftKings/Fanatics (last quote before start)')
rows = []
for e, (f, sw) in M.items():
    if not f: continue
    o = [hist[(e, 'full', 'h2h', b)] for b in BK if {'home', 'away'} <= set(hist.get((e, 'full', 'h2h', b), {}))]
    if not o: continue
    ph = np.mean([(1 / C.dec(x['home'][2])) / (1 / C.dec(x['home'][2]) + 1 / C.dec(x['away'][2])) for x in o]); H, A = (f['as'], f['hs']) if sw else (f['hs'], f['as']); H, A = float(H), float(A)
    if H == A: continue
    fav = 'home' if ph >= .5 else 'away'; dog = 'away' if fav == 'home' else 'home'; w = (H > A) == (fav == 'home')
    rows.append((e, info[e][0], max(ph, 1 - ph), w, (max(C.dec(x[fav][2]) for x in o) if w else 0) - 1, (0 if w else max(C.dec(x[dog][2]) for x in o)) - 1))
for sp in ('ALL', 'nba', 'nfl', 'ncaaf', 'ncaab', 'wncaab'):
    for lo, hi in ((.5, .6), (.6, .7), (.7, .8), (.8, .9), (.9, 1.01)):
        v = [r for r in rows if lo <= r[2] < hi and sp in ('ALL', r[1])]
        if len(v) < 20: continue
        a = C.boot([(r[0], r[4]) for r in v]); print(f'{sp:7s}{lo:.0%}-{min(hi, 1):.0%} n {len(v):4d}  stated {np.mean([r[2] for r in v]):.3f} won {np.mean([r[3] for r in v]):.3f}  favourite {100 * np.mean([r[4] for r in v]):+5.1f}% [{100 * a[0]:+.1f}, {100 * a[1]:+.1f}]  underdog {100 * np.mean([r[5] for r in v]):+6.1f}%')
print('\n## C. college lines 1+ point better than the other books')
BOOKS = collections.defaultdict(list)
for k in hist: BOOKS[k[:3]].append(k[3])
major = {'2', '8', '7', '23', '4'}
for seg in ('h1', 'full'):
    for sp in ('ncaab', 'wncaab'):
        for mk in ('spreads', 'totals'):
            out = []
            for e, (f, sw) in M.items():
                if not f or info[e][0] != sp: continue
                out.append((e, f, sw))
            res = []
            for e, f, sw in out:
                s0, s1 = C.SEL[mk]; q = {b: hist[(e, seg, mk, b)] for b in BOOKS[(e, seg, mk)] if {s0, s1} <= set(hist[(e, seg, mk, b)])}
                n = 1 if sp == 'ncaab' else 2
                if seg == 'h1':
                    if len(f['hl']) < 2 * n or len(f['al']) < 2 * n: continue
                    h, a = sum(f['hl'][:n]), sum(f['al'][:n])
                else: h, a = float(f['hs']), float(f['as'])
                if sw: h, a = a, h
                for b in BK:
                    if b not in q: continue
                    ot = [v[s0][1] for x, v in q.items() if x != b and x not in ('kalshi', 'polymarket')]
                    if len(ot) < 3: continue
                    d = q[b][s0][1] - np.mean(ot)
                    if abs(d) < 1: continue
                    up = (d > 0) if mk == 'spreads' else (d < 0); s = s0 if up else s1; w = C.settle(mk, up, q[b][s][1], h, a)
                    if w is None: continue
                    res.append((e, w, (C.dec(q[b][s][2]) if w else 0) - 1, f.get('hc') not in major and f.get('ac') not in major))
            for nme, v in (('all', res), ('small conf', [r for r in res if r[3]])):
                if len(v) < 15: print(f'{seg:5s}{sp:7s}{mk:8s}{nme:11s} n {len(v)} too few'); continue
                a = C.boot([(r[0], r[2]) for r in v]); print(f'{seg:5s}{sp:7s}{mk:8s}{nme:11s} n {len(v):4d}/{len({r[0] for r in v})}g win {np.mean([r[1] for r in v]):.3f} return {100 * np.mean([r[2] for r in v]):+.1f}% [{100 * a[0]:+.1f}, {100 * a[1]:+.1f}]')
