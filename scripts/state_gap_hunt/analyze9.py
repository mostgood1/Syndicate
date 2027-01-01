"""Addendum I: NBA live foul-trouble unders. python analyze9.py [--holdout]"""
"""COUNTS ONLY: NBA foul-trouble triggers (starter's 3rd foul in Q1-Q2, or 4th foul in Q3, first time) with confirmed live points-under quotes 45 s later on the book's own time."""
import os, sys, json, re, bisect, collections, datetime as dt
import numpy as np
H = os.path.expanduser('~/hunt_1230'); SPL = '2026-12-08'
def norm(s): return re.sub(r'[^a-z0-9]', '', (s or '').lower())
US = {'fanatics', 'draftkings', 'fanduel', 'betmgm', 'betrivers', 'caesars', 'williamhill_us', 'espnbet', 'hardrockbet', 'bet365', 'bovada'}
fin = [f for f in json.load(open(f'{H}/finals_nba.json')) if f['done']]
FT = {(norm(f['h']), norm(f['a']), dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp()): f for f in fin}
ev = {}
for l in open(f'{H}/nba/ledger.tsv'):
    p = l.split('\t'); ev.setdefault(p[2], (p[0], norm(p[3]), norm(p[4]), float(p[1])))
emap = {}
for e, (d, h, a, t0) in ev.items():
    c = [f for (fh, fa, t), f in FT.items() if fh == h and fa == a and abs(t - t0) < 86400]
    if c: emap[e] = c[0]
Q = collections.defaultdict(list)   # (event, norm player) -> [(book, own_time, line, price)]
for l in open(f'{H}/nba/props.tsv'):
    c, bu, e, bk, pl, sel, line, price, d = l.rstrip('\n').split('\t')
    if sel != 'under' or bk not in US or e not in emap or line in ('', 'nan') or not bu: continue
    Q[(e, norm(pl))].append((bk, min(float(c), float(bu)), float(c), float(line), int(float(price))))
HB = collections.defaultdict(list)
for l in open(f'{H}/nba/hb.tsv'):
    c, evs, bks, d = l.rstrip('\n').split('\t'); bs = set(bks.split(','))
    for e in evs.split(','): HB[e].append((float(c), bs))
for v in HB.values(): v.sort(key=lambda x: x[0])
trig = []
for e, f in emap.items():
    fn = f"{H}/foulplay/nba/{f['id']}.json"; bn = f"{H}/box/nba/{f['id']}.json"
    if not (os.path.exists(fn) and os.path.exists(bn)): continue
    box = json.load(open(bn)); ath = {p['id']: p for p in box['players']}
    cnt = collections.Counter(); seen = set()
    for w, per, clk, aid, tid, tx in sorted(json.load(open(fn))):
        if 'technical' in tx.lower() or 'flagrant' in tx.lower() or aid not in ath: continue
        cnt[aid] += 1; p = ath[aid]
        if aid in seen or not p['starter']: continue
        if (cnt[aid] == 3 and per <= 2) or (cnt[aid] == 4 and per == 3):
            seen.add(aid); trig.append((e, aid, norm(p['name']), w + 30, per, cnt[aid], ev[e][0], f['id']))

import random
HOLD = '--holdout' in sys.argv
def profit(p): return p / 100 if p > 0 else 100 / -p
def entry(e, nm, t):
    hb = HB.get(e, []); j = bisect.bisect_left([x[0] for x in hb], t + 45)
    if j >= len(hb) or hb[j][0] > t + 105: return None
    listed = hb[j][1]; cur = {}
    for bk, ot, c, line, price in sorted(Q.get((e, nm), []), key=lambda x: x[1]):
        if ot <= t + 45 and bk in listed: cur[bk] = (line, price)
    if not cur: return None
    med = float(np.median([v[0] for v in cur.values()]))
    bk = min(cur, key=lambda b: (abs(cur[b][0] - med), -profit(cur[b][1])))
    return cur, bk
res = collections.defaultdict(list); seen_game = {}
for e, aid, nm, t, per, n, d, gid in sorted(trig, key=lambda x: x[3]):
    if (d >= SPL) != HOLD or e in seen_game: continue
    en = entry(e, nm, t)
    if not en: continue
    cur, bk = en; seen_game[e] = 1
    pts = {p['id']: p for p in json.load(open(f"{H}/box/nba/{gid}.json"))['players']}[aid]
    if pts.get('dnp') or pts['pts'] in ('', None): continue
    v = float(pts['pts']); line, price = cur[bk]
    r = 0.0 if v == line else (profit(price) if v < line else -1.0)
    kind = 'J2' if n == 3 else 'J3'
    rf = None
    if 'fanatics' in cur:
        l2, p2 = cur['fanatics']; rf = 0.0 if v == l2 else (profit(p2) if v < l2 else -1.0)
    for k in ('J1', kind): res[k].append((e, r, rf))
    # control: other starter in the same game with the fewest fouls at t and a quote
    box = json.load(open(f"{H}/box/nba/{gid}.json")); fl = json.load(open(f"{H}/foulplay/nba/{gid}.json"))
    fc = collections.Counter(x[3] for x in fl if x[0] <= t and 'technical' not in x[5].lower())
    cands = [p for p in box['players'] if p['starter'] and p['id'] != aid and fc[p['id']] <= 1 and not p.get('dnp') and p['pts'] not in ('', None)]
    for p in sorted(cands, key=lambda p: fc[p['id']]):
        en2 = entry(e, norm(p['name']), t)
        if en2:
            cur2, bk2 = en2; l3, p3 = cur2[bk2]; v2 = float(p['pts']); res['control'].append((e, 0.0 if v2 == l3 else (profit(p3) if v2 < l3 else -1.0), None)); break
random.seed(1)
def boot(rs, n=1000):
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
print('HELD-OUT' if HOLD else 'EARLIER')
for k in ('J1', 'J2', 'J3', 'control'):
    g = [x[1] for x in res[k]]
    if len(g) < 5: print(k, len(g)); continue
    lo, hi = boot(g); s = f'{k:<8} games {len(g):3d} win {np.mean([x > 0 for x in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]'
    fa = [x[2] for x in res[k] if x[2] is not None]
    if len(fa) >= 5: lo2, hi2 = boot(fa); s += f' | Fanatics {len(fa)} {np.mean(fa):+.3f} [{lo2:+.3f}, {hi2:+.3f}]'
    print(s)
