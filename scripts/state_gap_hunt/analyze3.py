"""Batch 3 (prereg addendum E), NBA only: E1 Q4 blowout under, E2 quarter pace, E3 star points under. python analyze3.py [--holdout]
Train < 2026-12-08; held out 2026-12-08..2026-12-24; 12-25+ never read."""
import sys, os, json, bisect, collections, random, re
import numpy as np
HOLD = '--holdout' in sys.argv; FWD = '--forward' in sys.argv; H = os.path.expanduser('~/hunt_1230'); S1, S2 = '2026-12-08', '2026-12-25'
US = {'fanatics', 'draftkings', 'fanduel', 'betmgm', 'betrivers', 'caesars', 'williamhill_us', 'espnbet', 'hardrockbet'}
LAG = float(os.environ.get('LAG', 30))
TL = json.load(open(f'{H}/nba3_tl.json'))
def inwin(d): return (d >= S2) if FWD else (S1 <= d < S2) if HOLD else d < S1   # --forward = the registered forward records (games from 2026-12-25)
TL = {e: g for e, g in TL.items() if inwin(g['d'])}
ts = {e: [p[0] for p in g['plays']] for e, g in TL.items()}
# cumulative helpers
for e, g in TL.items():
    cp = collections.defaultdict(int); cum = []; qstart = {}
    last_per = 0; last_score = (0, 0)
    for p in g['plays']:
        if p[1] != last_per: qstart[p[1]] = last_score; last_per = p[1]
        if p[5]: cp[p[5]] += p[6] or 0
        last_score = (p[3], p[4]); cum.append(dict(cp))
    g['cum'] = cum; g['qstart'] = qstart
def state(e, t):
    g = TL[e]; i = bisect.bisect_right(ts[e], t - LAG) - 1
    if i < 0: return None
    w, per, clk, hs, as_, _, _ = g['plays'][i]
    if per > 4: return None
    qs = g['qstart'].get(per, (0, 0)); return dict(i=i, per=per, left=clk / 60.0, hs=hs, as_=as_, lead=abs(hs - as_), qpts=(hs - qs[0]) + (as_ - qs[1]))
Q = collections.defaultdict(list)
for l in open(f'{H}/nba/q3.tsv'):
    c, bu, e, bk, seg, sel, line, price, d = l.rstrip('\n').split('\t')
    if e in TL and bk in US: Q[(e, bk, seg, sel)].append((float(c), float(bu) if bu else float(c), float(line), int(float(price))))
P = collections.defaultdict(list)
for l in open(f'{H}/nba/props.tsv'):
    c, bu, e, bk, pl, sel, line, price, d = l.rstrip('\n').split('\t')
    if e in TL and bk in US: P[(e, bk, pl, sel)].append((float(c), float(bu) if bu else float(c), float(line), int(float(price))))
for D in (Q, P):
    for v in D.values(): v.sort()
HB = collections.defaultdict(list)
for l in open(f'{H}/nba/hb.tsv'):
    c, evs, bks, d = l.rstrip('\n').split('\t'); bs = set(bks.split(','))
    for e in evs.split(','):
        if e in TL: HB[e].append((float(c), bs))
for v in HB.values(): v.sort(key=lambda x: x[0])
HBT = {e: [x[0] for x in v] for e, v in HB.items()}
def profit(p): return p / 100 if p > 0 else 100 / -p
def stand(rows, t):
    i = bisect.bisect_right(rows, (t, 1e18, 0, 0)) - 1; return rows[i] if i >= 0 else None
def fresh(rows, t):
    r = stand(rows, t)
    return r if r and 0 <= t - r[1] <= 60 else None
def entry(e, bk, rows, t, mode):
    """quote standing for the entry: 'p' = first listed poll >= t+45 within 5 min; 'x' = exactly t+45 (book listed at a poll within 60 s after)"""
    h = HB.get(e, []); j = bisect.bisect_left(HBT.get(e, []), t + 45)
    if mode == 'p':
        while j < len(h) and h[j][0] <= t + 300 and bk not in h[j][1]: j += 1
        if j >= len(h) or h[j][0] > t + 300: return None
        r = stand(rows, h[j][0])
    else:
        if j >= len(h) or h[j][0] > t + 105 or bk not in h[j][1]: return None
        r = stand(rows, t + 45)
    return (r[2], r[3]) if r else None
res = []
FR = collections.Counter()
def rec(rule, key, e, bk, side, t, rows, line0):
    for mode in ('p', 'x'):
        ent = entry(e, bk, rows, t, mode)
        res.append(dict(rule=rule, key=key, mode=mode, e=e, book=bk, side=side, ent=ent, line0=line0))
def final_total(e): return sum(TL[e]['final'])
def settle(side, line, fv): return 0.0 if fv == line else (1 if ((fv < line) == (side == 'under')) else -1)
# season mean pts per minute (train only, from timelines of train games)
if HOLD or FWD:
    _tl = {e: g for e, g in json.load(open(f'{H}/nba3_tl.json')).items() if g['d'] < S1}
else: _tl = TL
PPM = np.mean([sum(g['final']) for g in _tl.values()]) / 48.0
done = set()
# E1 / E2: iterate quarter-total quote capture times
for e in TL:
    times = sorted({r[0] for k, v in Q.items() if k[0] == e for r in v})
    for t in times:
        s = state(e, t)
        if not s: continue
        seg = f"q{s['per']}"
        # E1
        if s['per'] == 4 and s['lead'] >= 20 and 3 <= s['left'] <= 8 and (e, 'E1') not in done:
            c = {}
            for bk in US:
                ru = Q.get((e, bk, 'q4', 'under')); 
                if not ru: continue
                r = fresh(ru, t)
                if r and (r[2] - s['qpts']) / s['left'] >= 1.15 * PPM and r[3] >= -125: c[bk] = (r, ru)
            if c:
                bk = max(c, key=lambda b: (c[b][0][2], profit(c[b][0][3]))); done.add((e, 'E1'))
                rec('E1', 'lead30+' if s['lead'] >= 30 else 'lead20-29', e, bk, 'under', t, c[bk][1], c[bk][0][2])
        # E2
        if s['per'] in (1, 2, 3) and 3 <= s['left'] <= 6:
            el = 12 - s['left']
            for side in ('over', 'under'):
                c = {}
                for bk in US:
                    rows = Q.get((e, bk, seg, side))
                    if not rows: continue
                    r = fresh(rows, t)
                    if r: c[bk] = (r, rows, (s['qpts'] / el) / (r[2] / 12.0))
                for cls, cond in (('fast', lambda x: x >= 1.25), ('slow', lambda x: x <= 0.75)):
                    cc = {b: v for b, v in c.items() if cond(v[2])}
                    if not cc or (e, 'E2', seg, side, cls) in done: continue
                    done.add((e, 'E2', seg, side, cls))
                    bk = min(cc, key=lambda b: (cc[b][0][2], -profit(cc[b][0][3]))) if side == 'over' else max(cc, key=lambda b: (cc[b][0][2], profit(cc[b][0][3])))
                    reg = (cls == 'fast' and side == 'over') or (cls == 'slow' and side == 'under')
                    rec('E2', f"{cls}_{side}_{'REG' if reg else 'rev'}_{seg}", e, bk, side, t, cc[bk][1], cc[bk][0][2])
# E3: props
for e in TL:
    g = TL[e]; names = g['names']; inv = {}
    for aid, nm in names.items(): inv[re.sub(r'[^a-z]', '', nm.lower())] = aid
    times = sorted({r[0] for k, v in P.items() if k[0] == e and k[3] == 'under' for r in v})
    for t in times:
        s = state(e, t)
        if not s or s['per'] != 4 or s['lead'] < 20 or not (6 <= s['left'] <= 12) or (e, 'E3') in done: continue
        cum = g['cum'][s['i']]; best = None
        for (ee, bk, pl, sel), rows in P.items():
            if ee != e or sel != 'under': continue
            r = fresh(rows, t)
            if not r or r[2] < 15.5: continue
            aid = inv.get(re.sub(r'[^a-z]', '', pl.lower()))
            if aid is None: FR['unmatched_player'] += 1; continue
            if r[2] - cum.get(aid, 0) < 3.0: continue
            if r[3] < -150: continue
            if best is None or (r[2], profit(r[3])) > (best[0][2], profit(best[0][3])): best = (r, rows, pl, bk)
        if best:
            r, rows, pl, bk = best; done.add((e, 'E3'))
            fp = g['final_pts'].get(pl)
            if fp is None: FR['dnp_or_missing_final'] += 1; continue
            rec('E3', 'lead30+' if s['lead'] >= 30 else 'lead20-29', e, bk, 'under', t, rows, r[2]); res[-1]['fp'] = fp; res[-2]['fp'] = fp
random.seed(1)
def boot(v, n=1000):
    if len(v) < 5: return float('nan'), float('nan')
    m = [np.mean(random.choices(v, k=len(v))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
out = []
for r in res:
    if r['ent'] is None: out.append(dict(r, ret=None)); continue
    line, price = r['ent']; fv = r.get('fp') if r['rule'] == 'E3' else None
    if r['rule'] == 'E3': pass
    elif r['rule'] == 'E1': fv = None
    out.append(dict(r, ret=(lambda w: (0.0 if w == 0 else (profit(price) if w > 0 else -1.0)))(settle(r['side'], line, fv)) if fv is not None else None, line1=line, price1=price))
# E1/E2 need the quarter's final points: from timeline
def qfinal(e, per):
    g = TL[e]; pl = g['plays']; a = g['qstart'].get(per, (0, 0)); b = g['qstart'].get(per + 1, tuple(g['final']))
    return (b[0] - a[0]) + (b[1] - a[1])
for r in out:
    if r['rule'] in ('E1', 'E2') and r.get('line1') is not None:
        per = 4 if r['rule'] == 'E1' else int(r['key'][-1]); fv = qfinal(r['e'], per)
        w = settle(r['side'], r['line1'], fv); r['ret'] = 0.0 if w == 0 else (profit(r['price1']) if w > 0 else -1.0)
print(f"--- batch 3 NBA {'HELD-OUT 12-08..12-24' if HOLD else 'TRAIN <12-08'}; games {len(TL)}; PPM {PPM:.2f}; counters {dict(FR)}")
for rule in ('E1', 'E2', 'E3'):
    keys = sorted({r['key'] for r in out if r['rule'] == rule})
    if rule == 'E2': keys = [k for k in keys] + ['ALL_REG', 'ALL_rev']
    for key in keys:
        for mode in ('p', 'x'):
            if key == 'ALL_REG': g = [r for r in out if r['rule'] == 'E2' and '_REG_' in r['key'] and r['mode'] == mode]
            elif key == 'ALL_rev': g = [r for r in out if r['rule'] == 'E2' and '_rev_' in r['key'] and r['mode'] == mode]
            else: g = [r for r in out if r['rule'] == rule and r['key'] == key and r['mode'] == mode]
            allg = len(g); g = [r['ret'] for r in g if r['ret'] is not None]
            if len(g) < 3: 
                if allg: print(f"{rule} {key:<24} entry-{mode} games {len(g):3d} (of {allg} triggers)")
                continue
            lo, hi = boot(g); print(f"{rule} {key:<24} entry-{mode} games {len(g):3d} (of {allg}) win {np.mean([x > 0 for x in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]")
json.dump(out, open(f'{H}/b3_{"forward" if FWD else "holdout" if HOLD else "train"}.json', 'w'), default=str)
# freshness: of game-minutes in each rule's state window, how often was any US book's quote <= 60 s old?
tot = fr = 0; games_ok = set(); games_in = set()
for e in TL:
    g = TL[e]; t0 = g['plays'][0][0]; t1 = g['plays'][-1][0]; t = t0
    while t <= t1:
        s = state(e, t)
        if s and s['per'] == 4 and s['lead'] >= 20 and 3 <= s['left'] <= 8:
            tot += 1; games_in.add(e)
            if any(fresh(Q.get((e, bk, 'q4', 'under'), []), t) for bk in US): fr += 1; games_ok.add(e)
        t += 30
print(f"freshness E1 window: {fr}/{tot} 30-s ticks had a US q4-under quote <= 60 s old ({100*fr/max(tot,1):.0f}%); games with the state {len(games_in)}, with at least one fresh tick {len(games_ok)}")
