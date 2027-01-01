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
            seen.add(aid); trig.append((e, aid, norm(p['name']), w + 30, per, cnt[aid], ev[e][0]))
rows = []
for e, aid, nm, t, per, n, d in trig:
    qs = Q.get((e, nm), []); hb = HB.get(e, []); j = bisect.bisect_left([x[0] for x in hb], t + 45)
    if j >= len(hb) or hb[j][0] > t + 105: rows.append((d, 0)); continue
    listed = hb[j][1]; ok = {}
    for bk, ot, c, line, price in sorted(qs, key=lambda x: x[1]):
        if ot <= t + 45 and bk in listed: ok[bk] = (line, price)
    rows.append((d, len(ok)))
print('foul-trouble triggers (starters, 3rd foul in Q1-2 or 4th in Q3):', len(trig), 'games', len({t[0] for t in trig}))
for lab, f in (('earlier', lambda d: d < SPL), ('later', lambda d: d >= SPL)):
    for mn in (1, 3):
        r = [x for x in rows if f(x[0]) and x[1] >= mn]
        print(f'{lab} >= {mn} confirmed book(s): player-games {len(r)}')
print('triggers', sum(1 for d, n in rows if d < SPL), 'earlier /', sum(1 for d, n in rows if d >= SPL), 'later')
