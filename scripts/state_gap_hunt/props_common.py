"""Shared NBA pregame prop loader: one record per (event, player, market) with the median line and per-book (line, price) standing at T = start-3600+45 s,
plus spread, favourite side and box-score outcome. No result is read here."""
import os, re, json, bisect, collections, datetime as dt
import numpy as np
H = os.path.expanduser('~/hunt_1230')
US = {'fanatics', 'draftkings', 'fanduel', 'betmgm', 'betrivers', 'caesars', 'williamhill_us', 'espnbet', 'hardrockbet', 'bet365', 'bovada'}
def norm(s): return re.sub(r'[^a-z0-9]', '', (s or '').lower())
fin = [f for f in json.load(open(f'{H}/finals_nba.json')) if f['done'] and f.get('cat', 'regular-season') == 'regular-season']
FIN = {}
for f in fin: FIN[(norm(f['h']), norm(f['a']), dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp())] = f
def find_final(h, a, cm):
    best = None
    for (fh, fa, t), f in FIN.items():
        if fh == h and fa == a and abs(t - cm) < 6 * 3600: best = f
    return best
def load():
    sp = collections.defaultdict(lambda: collections.defaultdict(list)); meta = {}
    for l in open(f'{H}/nba/pre_spreads.tsv'):
        c, bu, e, h, a, cm, bk, sel, line, price = l.rstrip('\n').split('\t')
        if line in ('', 'nan') or bk not in US or sel != 'home': continue
        sp[e][bk].append((float(c), float(line), int(float(price)))); meta[e] = (norm(h), norm(a), float(cm))
    pr = collections.defaultdict(lambda: collections.defaultdict(list))
    for l in open(f'{H}/nba/pre_props.tsv'):
        c, bu, e, h, a, cm, bk, mk, pl, sel, line, price = l.rstrip('\n').split('\t')
        if line in ('', 'nan', 'None') or bk not in US: continue
        pr[(e, mk, norm(pl))][(bk, sel)].append((float(c), float(line), int(float(price)))); meta.setdefault(e, (norm(h), norm(a), float(cm)))
    return sp, pr, meta
def stand(v, T):
    i = bisect.bisect_right(v, (T, 1e18, 0)) - 1
    return v[i][1:] if i >= 0 else None
HBP = collections.defaultdict(list)
for l in open(f'{H}/nba/hb_pre.tsv'):
    t, evs, bks = l.rstrip('\n').split('\t'); bs = set(bks.split(','))
    for e in evs.split(','): HBP[e].append((float(t), bs))
for v in HBP.values(): v.sort(key=lambda x: x[0])
def confirmed(e, bk, v, T, maxwait=2700):
    """Entry = the quote standing at the first poll that lists this book on this event at least 45 s after the trigger (<= maxwait later). None if the book was not listed (pulled)."""
    h = HBP.get(e, []); j = bisect.bisect_left([x[0] for x in h], T)
    while j < len(h) and h[j][0] <= T + maxwait and bk not in h[j][1]: j += 1
    if j >= len(h) or h[j][0] > T + maxwait: return None
    x = stand(v, h[j][0]); return x
def build():
    sp, pr, meta = load(); recs = []; box = {}
    for (e, mk, pl), books in pr.items():
        h, a, cm = meta[e]; T = cm - 3600 + 45
        f = find_final(h, a, cm)
        if not f: continue
        sl = [stand(sorted(v), cm) for v in sp[e].values()]; sl = [x[0] for x in sl if x]
        if len(sl) < 3: continue
        hs = float(np.median(sl))   # home spread line: negative = home favourite
        if f['id'] not in box:
            fn = f"{H}/box/nba/{f['id']}.json"; box[f['id']] = json.load(open(fn)) if os.path.exists(fn) else None
        bx = box[f['id']]
        if not bx: continue
        p = [x for x in bx['players'] if norm(x['name']) == pl]
        if not p: continue
        p = p[0]; side = 'home' if p['team'] == bx['home'] else 'away'
        fav = (hs < 0) == (side == 'home'); size = abs(hs)
        ov = {bk: confirmed(e, bk, sorted(v), T) for (bk, s), v in books.items() if s == 'over'}; un = {bk: confirmed(e, bk, sorted(v), T) for (bk, s), v in books.items() if s == 'under'}
        ov = {k: v for k, v in ov.items() if v}; un = {k: v for k, v in un.items() if v}
        if len(un) < 4: continue
        d = dt.datetime.fromtimestamp(cm, dt.timezone.utc).strftime('%Y-%m-%d')
        val = {'player_points': p['pts'], 'player_rebounds': p['reb'], 'player_assists': p['ast']}[mk]
        recs.append(dict(e=e, d=d, mk=mk, pl=pl, side=side, fav=fav, size=size, med=float(np.median([v[0] for v in un.values()])), under=un, over=ov,
                         dnp=bool(p['dnp']) or val in ('', None), val=None if val in ('', None) else float(val), start=bool(p['starter']), mins=p['min']))
    return recs
