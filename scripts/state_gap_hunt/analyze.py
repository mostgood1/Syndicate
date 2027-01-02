"""State-gap hunt, per sport (prereg_2026-12-30_blowout_like_hunt.md). python analyze.py SPORT [--holdout]
Reads ~/hunt_1230/SPORT/*.tsv and ~/hunt_1230/finals_SPORT.json. Fit on TRAIN dates (< 2026-12-15). Without --holdout prints TRAIN only."""
import sys, os, json, re, bisect, collections, datetime as dt, random
import numpy as np
sport = sys.argv[1]; HOLD = '--holdout' in sys.argv
H = os.path.expanduser('~/hunt_1230'); SPLIT = '2026-12-15'
CFG = {'nba': (4, 720), 'ncaab': (2, 1200), 'wncaab': (4, 600), 'nhl': (3, 1200), 'nfl': (4, 900), 'ncaaf': (4, 900), 'soccer': (2, 2700)}
LEADB = {'nba': [0, 5, 10, 15, 20, 30, 99], 'ncaab': [0, 5, 10, 15, 20, 30, 99], 'wncaab': [0, 5, 10, 15, 20, 30, 99], 'nhl': [0, 1, 2, 3, 99], 'nfl': [0, 7, 14, 21, 99], 'ncaaf': [0, 7, 14, 21, 99], 'soccer': [0, 1, 2, 3, 99]}[sport]
REG = bool(os.environ.get('REG'))   # evaluation's registered women's rule: 3.8/min, highest qualifying line, bovada included
US = {'fanatics', 'draftkings', 'fanduel', 'betmgm', 'betrivers', 'caesars', 'williamhill_us', 'espnbet', 'hardrockbet', 'bet365'} | ({'bovada'} if REG else set())
STILL = float(os.environ.get('STILL', 30))
FR = .56 if sport in ('nfl', 'ncaaf') else .40
NP, PL = CFG[sport]; GAME = NP * PL
import difflib
def norm(s):
    s = (s or '').lower().replace('&', ' and ').replace('-', ' ').replace('.', ' ').replace("'", '')
    s = re.sub(r'\bstate\b', 'st', s); s = re.sub(r'\bsaint\b', 'st', s); s = re.sub(r'\bmount\b', 'mt', s); s = re.sub(r'\buniversity\b|\bthe\b', '', s)
    return re.sub(r'[^a-z0-9]', '', s)
# ---- finals
fin = collections.defaultdict(list)
for f in json.load(open(f'{H}/finals_{sport}.json')):
    if f['done'] and f['hs'] not in (None, '') and f['as'] not in (None, ''):
        K1 = {'nba': 2, 'ncaab': 1, 'wncaab': 2}.get(sport, 0)
        fin[(norm(f['h']), norm(f['a']))].append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), int(float(f['hs'])), int(float(f['as'])), f['ot'], (sum(f.get('hl') or [])*0 + sum((f.get('hl') or [])[:K1]) + sum((f.get('al') or [])[:K1])) if K1 and f.get('hl') else None))
# ---- ledger -> per event series
LF = os.environ.get('LEDGER', 'ledger.tsv')
ev = collections.defaultdict(list); meta = {}
seen = set()
for l in open(f'{H}/{sport}/{LF}'):
    d, t, e, h, a, gs, per, clk, shs, sas, hs, as_, lsa = l.rstrip('\n').split('\t')
    if not per or not clk or shs == '' or sas == '': continue
    t = float(t); k = (e, t)
    if k in seen: continue
    seen.add(k)
    ev[e].append((t, int(float(per)), float(clk), int(float(shs)), int(float(sas)), float(lsa) if lsa else 0.0)); meta[e] = (d, h, a)
final = {}; finalhs = {}; finalh1 = {}
for e, rows in ev.items():
    rows.sort(); d, h, a = meta[e]; t0 = rows[0][0]
    c = fin.get((norm(h), norm(a)), [])
    if not c:
        for (fh_, fa_), lst in fin.items():
            if difflib.SequenceMatcher(None, fh_, norm(h)).ratio() >= .8 and difflib.SequenceMatcher(None, fa_, norm(a)).ratio() >= .8:
                c = c + lst
    if not c: continue
    s, fh, fa, ot, h1 = min(c, key=lambda x: abs(x[0] - t0))
    if abs(s - t0) > 86400: continue
    cur_max = max(r[3] + r[4] for r in rows)
    if fh + fa < cur_max: continue           # running score contradicts the final
    if sport in ('nhl',) and ot and ot > 3: continue   # shootout / OT scoring not comparable
    final[e] = fh + fa; finalhs[e] = (fh, fa); finalh1[e] = h1
def state(r):
    t, per, clk, hs, as_, lsa = r
    if per > NP: return None
    left = (NP - per) * PL + clk
    cur = hs + as_; el = (GAME - left) / 60.0
    return dict(hs=hs, as_=as_, per=per, clk=clk, t=t, left=left / 60.0, frac=left / GAME, cur=cur, lead=abs(hs - as_), pace=cur / max(el, 1.0), age=t - lsa)
def lb(x): return max(i for i, b in enumerate(LEADB) if x >= b and i < len(LEADB) - 1)
def cell(s): return lb(s['lead']) * 3 + (0 if s['frac'] <= .13 else 1 if s['frac'] <= .27 else 2)
# ---- polls
polls = []   # (event, date, state)
for e, rows in ev.items():
    if e not in final: continue
    for r in rows:
        s = state(r)
        if not s or s['frac'] > FR or s['left'] < 1.5 or s['age'] > 75: continue
        polls.append((e, meta[e][0], s))
NC = (len(LEADB) - 1) * 3
def X(s):
    v = np.zeros(NC + 1); v[cell(s)] = s['left']; v[NC] = s['left'] * s['pace']; return v
tr = [(e, d, s) for e, d, s in polls if d < SPLIT]
A = np.array([X(s) for e, d, s in tr]); y = np.array([final[e] - s['cur'] for e, d, s in tr])
ok = A.sum(0) != 0
beta = np.linalg.lstsq(A[:, ok], y, rcond=None)[0]; bf = np.zeros(NC + 1); bf[ok] = beta
Erem = lambda s: float(X(s) @ bf)
sd = float(np.std(y - A @ bf))
print(f'{sport}: events with finals {len(final)}/{len(ev)}, polls {len(polls)}, train polls {len(tr)}, sd {sd:.2f}, pace coef {bf[NC]:.3f}', flush=True)
# ---- quotes
Q = collections.defaultdict(list)
for l in open(f'{H}/{sport}/quotes.tsv'):
    c, bu, e, bk, sel, line, price, d = l.rstrip('\n').split('\t')
    if e not in final or line in ('', 'nan'): continue
    Q[(e, bk, sel)].append((float(c), float(bu) if bu else float(c), float(line), int(float(price))))
for v in Q.values(): v.sort()
HB = collections.defaultdict(list)
for l in open(f'{H}/{sport}/hb.tsv'):
    c, evs, bks, d = l.rstrip('\n').split('\t'); bs = set(bks.split(','))
    for e in evs.split(','): HB[e].append((float(c), bs))
for v in HB.values(): v.sort(key=lambda x: x[0])
def profit(p): return p / 100 if p > 0 else 100 / -p
ENTRY = os.environ.get('ENTRY', 'still')   # still = old rule (line must stay put 30 s: picks a favourable group); late45 = enter at the line standing 45 s after the trigger, moved or not; trigger = enter at the trigger quote
class Q2(tuple):
    entry = None
def E(q): return q.entry if getattr(q, 'entry', None) else tuple(q)
FN = collections.Counter()
def fresh(e, bk, sel, t):
    FN['calls'] += 1
    v = Q.get((e, bk, sel))
    if not v: FN['noquote'] += 1; return None
    i = bisect.bisect_right(v, (t, 1e18, 0, 0)) - 1
    if i < 0: FN['before'] += 1; return None
    c, bu, line, price = v[i]
    if t - bu > 60 or t - bu < -5: FN['stale60'] += 1; return None
    if ENTRY != 'still':
        q = Q2((line, price)); q.entry = (line, price)
        if ENTRY == 'late45p':   # evaluation's definition: the book's first listed recorder poll at least 45 s later (within 5 min), at the quote then standing
            h = HB.get(e, []); j = bisect.bisect_left([x[0] for x in h], t + 45)
            while j < len(h) and h[j][0] <= t + 300 and bk not in h[j][1]: j += 1
            if j >= len(h) or h[j][0] > t + 300: FN['closed45'] += 1; return None
            i2 = bisect.bisect_right(v, (h[j][0], 1e18, 0, 0)) - 1; q.entry = (v[i2][2], v[i2][3]); FN['ok'] += 1; FN['delay_sum'] += h[j][0] - t; return q
        if ENTRY == 'late45':
            i2 = bisect.bisect_right(v, (t + 45, 1e18, 0, 0)) - 1
            h = HB.get(e, []); j = bisect.bisect_left([x[0] for x in h], t + 45)
            if j >= len(h) or h[j][0] > t + 105 or bk not in h[j][1]: FN['closed45'] += 1; return None
            q.entry = (v[i2][2], v[i2][3])
            if v[i2][2] != line: FN['line_moved'] += 1
        FN['ok'] += 1; return q
    if i + 1 < len(v) and v[i + 1][0] < t + STILL: FN['moved30'] += 1; return None       # moved inside 30 s
    h = HB.get(e, []); j = bisect.bisect_left(h, (t + 30,), key=lambda x: (x[0],)) if False else bisect.bisect_left([x[0] for x in h], t + STILL)
    if j >= len(h) or h[j][0] > t + STILL + 60 or bk not in h[j][1]: FN['hb'] += 1; return None
    FN['ok'] += 1
    return line, price
books = {bk for (e, bk, s) in Q} & US
bets = []   # one per (event, direction, G multiple) first qualifying poll; also fanatics-only
for gm in (() if os.environ.get('NOS') else (0.5, 0.75, 1.0, 1.5)):
    G = gm * sd; done = set()
    for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
        if (d < SPLIT) == HOLD: continue
        if HOLD and sport == 'ncaab' and d >= '2026-12-28': continue   # the forward watcher already used these
        er = Erem(s)
        for dirn, sel in (('under', 'under'), ('over', 'over')):
            cands = {}
            for bk in books:
                q = fresh(e, bk, sel, s['t'])
                if not q: continue
                gap = (q[0] - s['cur']) - er
                if (dirn == 'under' and gap >= G) or (dirn == 'over' and gap <= -G): cands[bk] = q
            if not cands: continue
            for mode in ('any', 'fanatics'):
                if (e, dirn, mode) in done: continue
                if mode == 'fanatics':
                    if 'fanatics' not in cands: continue
                    bk = 'fanatics'
                else:
                    bk = 'fanatics' if 'fanatics' in cands else max(cands, key=lambda b: profit(cands[b][1]))
                line, price = E(cands[bk]); fv = final[e]
                res = 0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0)
                done.add((e, dirn, mode)); bets.append(dict(gm=gm, mode=mode, dirn=dirn, lead=lb(s['lead']), e=e, d=d, book=bk, line=line, price=price, ret=res, push=int(fv == line), left=s['left']))
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1)
print(f'--- {"HELD-OUT" if HOLD else "TRAIN"} bets; flat 1 unit; one per game per direction; 90% by game bootstrap')
print('G*sd  mode      dir    lead      n   win%   return   [90% range]')
for gm in (0.75, 0.5, 1.0, 1.5):
    for mode in ('any', 'fanatics'):
        for dirn in ('under', 'over'):
            sel = [b for b in bets if b['gm'] == gm and b['mode'] == mode and b['dirn'] == dirn]
            groups = [('all', sel)] + [(f'{LEADB[i]}-{LEADB[i+1]-1 if LEADB[i+1] < 99 else "+"}', [b for b in sel if b['lead'] == i]) for i in range(len(LEADB) - 1)]
            for name, g in groups:
                if len(g) < 5: continue
                rs = [b['ret'] for b in g]; lo, hi = boot(rs)
                print(f'{gm:<5} {mode:<9} {dirn:<6} {name:<7} {len(g):4d}  {np.mean([r > 0 for r in rs]):.3f}  {np.mean(rs):+.3f}  [{lo:+.3f}, {hi:+.3f}]')
print('funnel', dict(FN))

# ---- families B (blowout under) and O (outlier book); prereg addendum A
ppm = np.mean([final[e] for e, d in {(e, d) for e, d, _ in tr}]) / (GAME / 60.0)
BW = {'ncaab': (20, 3, 6), 'wncaab': (20, 2, 6), 'nba': (20, 3, 8), 'nfl': (21, 2, 10), 'ncaaf': (21, 2, 10), 'nhl': (3, 3, 15), 'soccer': (2, 5, 20)}[sport]
OD = {'nba': 2.0, 'ncaab': 2.0, 'wncaab': 2.0, 'nfl': 3.0, 'ncaaf': 3.0, 'nhl': 0.5, 'soccer': 0.5}[sport]
fb = []; done2 = set()
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD: continue
    if HOLD and sport == 'ncaab' and d >= '2026-12-28': continue
    inB = s['lead'] >= BW[0] and BW[1] <= s['left'] <= BW[2]
    fq = {sel: {} for sel in ('under', 'over')}
    late = s['frac'] <= .40
    for sel in ('under', 'over'):
        for bk in books:
            q = fresh(e, bk, sel, s['t'])
            if q: fq[sel][bk] = q
    fv = final[e]
    def settle(dirn, line, price):
        return 0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0)

    # ---- families G (NHL pulled goalie), H (football)
    def first_bet(fam, dirn, key):
        if (e, fam, dirn) in done2 or not fq[dirn]: return
        qs = fq[dirn]; bk = 'fanatics' if 'fanatics' in qs else max(qs, key=lambda b: profit(qs[b][1]))
        done2.add((e, fam, dirn))
        fb.append(dict(fam=fam, mode='any', dirn=dirn, lead=s['lead'], e=e, d=d, book=bk, line=qs[bk][0], price=qs[bk][1], ret=settle(dirn, *E(qs[bk])), left=s['left'], fan=bk == 'fanatics', key=key(qs[bk])))
    if sport == 'soccer' and s['per'] == 2 and 5 <= s['left'] <= 20:
        for dirn in ('under', 'over'):
            ok_ = {bk: q for bk, q in fq[dirn].items() if ((q[0] - s['cur']) >= 1.0 if dirn == 'under' else (q[0] - s['cur']) <= 0.5)}
            if ok_ and (e, 'L', dirn) not in done2:
                bk = 'fanatics' if 'fanatics' in ok_ else max(ok_, key=lambda b: profit(ok_[b][1])); done2.add((e, 'L', dirn))
                fb.append(dict(fam='L', mode='any', dirn=dirn, lead=s['lead'], e=e, d=d, book=bk, line=ok_[bk][0], price=ok_[bk][1], ret=settle(dirn, *E(ok_[bk])), left=s['left'], fan=bk == 'fanatics', key='all'))
    if sport == 'nhl' and s['per'] == 3 and 1.0 <= s['left'] <= 4.0 and s['lead'] in (1, 2):
        for dirn in ('over', 'under'): first_bet('G', dirn, lambda q: f"m{s['lead']}_{'gap<=1' if q[0] - s['cur'] <= 1.0 else 'gap>1'}")
    if sport in ('nfl', 'ncaaf'):
        if s['per'] == 2 and s['clk'] <= 120:
            for dirn in ('over', 'under'): first_bet('H1', dirn, lambda q: 'lead<8' if s['lead'] < 8 else 'lead>=8')
        if s['per'] == 4 and s['left'] <= 5 and s['lead'] <= 8: first_bet('H2', 'under', lambda q: 'all')
    if inB and (e, 'B') not in done2:
        c = {bk: q for bk, q in fq['under'].items() if (q[0] - s['cur']) / s['left'] >= (3.8 if REG else 1.15 * ppm) and q[1] >= -125}
        if c:
            done2.add((e, 'B')); bk = (max(c, key=lambda b: (c[b][0], profit(c[b][1]))) if REG else ('fanatics' if 'fanatics' in c else max(c, key=lambda b: profit(c[b][1]))))
            fb.append(dict(fam='B', mode='any', dirn='under', lead=s['lead'], e=e, d=d, book=bk, line=c[bk][0], price=c[bk][1], ret=settle('under', *E(c[bk])), left=s['left'], fan='fanatics' in c))
            if 'fanatics' in c: fb.append(dict(fam='B', mode='fanatics', dirn='under', lead=s['lead'], e=e, d=d, book='fanatics', line=c['fanatics'][0], price=c['fanatics'][1], ret=settle('under', *E(c['fanatics'])), left=s['left'], fan=True))
    for dirn in ('under', 'over'):
        qs = fq[dirn]
        if len(qs) < 4 or not late: continue
        meds = float(np.median([x[0] for x in qs.values()]))
        if (e, 'C', dirn) not in done2:
            done2.add((e, 'C', dirn)); bkc = min(qs, key=lambda b: (abs(qs[b][0] - meds), -profit(qs[b][1])))
            fb.append(dict(fam='C', mode='any', dirn=dirn, lead=s['lead'], e=e, d=d, book=bkc, line=qs[bkc][0], price=qs[bkc][1], ret=settle(dirn, *E(qs[bkc])), left=s['left'], fan=False))
        for bk, q in qs.items():
            others = [x[0] for b2, x in qs.items() if b2 != bk]
            m = float(np.median(others))
            hit = (q[0] >= m + OD) if dirn == 'under' else (q[0] <= m - OD)
            if not hit: continue
            for mode in ('any', 'fanatics'):
                if mode == 'fanatics' and bk != 'fanatics': continue
                if (e, 'O', dirn, mode) in done2: continue
                done2.add((e, 'O', dirn, mode))
                fb.append(dict(fam='O', mode=mode, dirn=dirn, lead=s['lead'], e=e, d=d, book=bk, line=q[0], price=q[1], ret=settle(dirn, *E(q)), left=s['left'], fan=bk == 'fanatics'))
print(f'--- families B / O, {"HELD-OUT" if HOLD else "TRAIN"}; B window lead>={BW[0]} left {BW[1]}-{BW[2]} need>={1.15*ppm:.2f}/min; O d={OD}')
def lbl(x): return f'{LEADB[lb(x)]}+'
for fam in ('B', 'O', 'C', 'G', 'H1', 'H2', 'L'):
    for dirn in ('under', 'over'):
        for mode in ('any', 'fanatics'):
            g = [b for b in fb if b['fam'] == fam and b['dirn'] == dirn and b['mode'] == mode]
            subs = [('all', g)]
            if fam == 'B': subs.append(('lead30+', [b for b in g if b['lead'] >= 30]))
            if fam in ('G', 'H1', 'H2', 'L'):
                for k in sorted({b.get('key') for b in g}): subs.append((k, [b for b in g if b.get('key') == k]))
            if fam in ('O', 'C'): subs += [(f'lead{LEADB[i]}+', [b for b in g if lb(b['lead']) >= i]) for i in (2, 4) if i < len(LEADB) - 1]
            for name, gg in subs:
                if len(gg) < 3: continue
                rs = [b['ret'] for b in gg]; lo, hi = boot(rs)
                print(f'{fam} {dirn:<6} {mode:<9} {name:<9} games {len(gg):4d}  win {np.mean([r > 0 for r in rs]):.3f}  return {np.mean(rs):+.3f}  [{lo:+.3f}, {hi:+.3f}]')
json.dump(fb, open(f'{H}/fb_{sport}_{"holdout" if HOLD else "train"}.json', 'w'))
json.dump(bets, open(f'{H}/bets_{sport}_{"holdout" if HOLD else "train"}.json', 'w'))
