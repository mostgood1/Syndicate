"""NHL pregame saves over for the underdog's goalie; control = favourite's goalie. python nhl_saves.py counts|earlier|later
Trigger 60 min before start; entry = quote standing at the first heartbeat poll listing the book at least 45 s later (<= 45 min). Goalie = the one with a SAVES prop; team via box score. Split: earlier < 2026-12-01."""
import os, sys, re, json, bisect, collections, random, datetime as dt
import numpy as np
H = os.path.expanduser('~/hunt_1230'); MODE = sys.argv[1]; SPL = '2026-12-01'
def norm(s): return re.sub(r'[^a-z0-9]', '', (s or '').lower())
US = {'fanatics', 'draftkings', 'fanduel', 'betmgm', 'betrivers', 'caesars', 'williamhill_us', 'espnbet', 'hardrockbet', 'bet365', 'bovada'}
def profit(p): return p / 100 if p > 0 else 100 / -p
def stand(v, T):
    i = bisect.bisect_right(v, (T, 1e18, 0)) - 1
    return v[i][1:] if i >= 0 else None
HB = collections.defaultdict(list)
for l in open(f'{H}/nhl/hb_pre.tsv'):
    t, evs, bks = l.rstrip('\n').split('\t'); bs = set(bks.split(','))
    for e in evs.split(','): HB[e].append((float(t), bs))
for v in HB.values(): v.sort(key=lambda x: x[0])
def confirmed(e, bk, v, T, maxwait=2700):
    h = HB.get(e, []); j = bisect.bisect_left([x[0] for x in h], T)
    while j < len(h) and h[j][0] <= T + maxwait and bk not in h[j][1]: j += 1
    if j >= len(h) or h[j][0] > T + maxwait: return None
    return stand(v, h[j][0])
ml = collections.defaultdict(lambda: collections.defaultdict(list)); meta = {}
for l in open(f'{H}/nhl/pre_spreads.tsv'):
    c, bu, e, h, a, cm, bk, sel, line, price = l.rstrip('\n').split('\t')
    if bk not in US: continue
    ml[e][(bk, sel)].append((float(c), 0.0, int(float(price)))); meta[e] = (norm(h), norm(a), float(cm))
pr = collections.defaultdict(lambda: collections.defaultdict(list))
for l in open(f'{H}/nhl/pre_props.tsv'):
    c, bu, e, h, a, cm, bk, mk, pl, sel, line, price = l.rstrip('\n').split('\t')
    if bk not in US or line in ('', 'nan'): continue
    pr[(e, norm(pl))][(bk, sel)].append((float(c), float(line), int(float(price)))); meta.setdefault(e, (norm(h), norm(a), float(cm)))
fin = [f for f in json.load(open(f'{H}/finals_nhl.json')) if f['done']]
def final_for(h, a, cm):
    for f in fin:
        t = dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp()
        if norm(f['h']) == h and norm(f['a']) == a and abs(t - cm) < 6 * 3600: return f
rows = []
for (e, pl), books in pr.items():
    h, a, cm = meta[e]; T = cm - 3600 + 45; f = final_for(h, a, cm)
    if not f: continue
    bn = f"{H}/box/nhl/{f['id']}.json"
    if not os.path.exists(bn): continue
    bx = json.load(open(bn)); g = [x for x in bx['goalies'] if norm(x['name']) == pl]
    if not g or g[0]['saves'] in ('', None): continue
    g = g[0]; side = 'home' if g['team'] == bx['home'] else 'away'
    # favourite from moneylines at the trigger (median of the books listing both sides)
    med = {}
    for s in ('home', 'away'):
        ps = [stand(sorted(v), cm)[1] for (bk, sl), v in ml[e].items() if sl == s and stand(sorted(v), cm)]
        if len(ps) < 3: break
        med[s] = float(np.median(ps))
    if len(med) < 2: continue
    pimp = lambda p: 100 / (p + 100) if p > 0 else -p / (-p + 100)
    ph = pimp(med['home']) / (pimp(med['home']) + pimp(med['away']))
    fav_side = 'home' if ph >= .5 else 'away'; pfav = max(ph, 1 - ph)
    ov = {bk: confirmed(e, bk, sorted(v), T) for (bk, s), v in books.items() if s == 'over'}; ov = {k: v for k, v in ov.items() if v}
    if len(ov) < 3: continue
    d = dt.datetime.fromtimestamp(cm, dt.timezone.utc).strftime('%Y-%m-%d')
    rows.append(dict(e=e, d=d, fav=(side == fav_side), pfav=pfav, ov=ov, saves=float(g['saves']), medline=float(np.median([v[0] for v in ov.values()]))))
def sub(f): return [r for r in rows if f(r)]
UD = lambda r: (not r['fav']) and r['pfav'] >= .55; FV = lambda r: r['fav'] and r['pfav'] >= .55
if MODE == 'counts':
    for lab, fn in (('earlier', lambda r: r['d'] < SPL), ('later', lambda r: r['d'] >= SPL)):
        for nm, f in (('underdog goalie', UD), ('favourite goalie (control)', FV)):
            s = sub(lambda r: fn(r) and f(r)); print(f'{lab:<8} {nm:<28} games {len({r["e"] for r in s}):3d} goalies {len({(r["e"]) for r in s})} priced over quotes {sum(len(r["ov"]) for r in s)}')
    sys.exit()
random.seed(1)
def boot(x, n=1000):
    m = [np.mean(random.choices(x, k=len(x))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
for nm, f in (('saves OVER underdog goalie (pfav>=.55)', UD), ('control: saves over favourite goalie', FV)):
    s = sub(lambda r: (r['d'] < SPL) == (MODE == 'earlier') and f(r)); g = []; fa = []
    for r in s:
        bk = min(r['ov'], key=lambda b: (abs(r['ov'][b][0] - r['medline']), -profit(r['ov'][b][1]))); line, price = r['ov'][bk]
        g.append(0.0 if r['saves'] == line else (profit(price) if r['saves'] > line else -1.0))
        if 'fanatics' in r['ov']: l2, p2 = r['ov']['fanatics']; fa.append(0.0 if r['saves'] == l2 else (profit(p2) if r['saves'] > l2 else -1.0))
    if len(g) < 5: print(nm, len(g)); continue
    lo, hi = boot(g); t = f'{nm:<42} games {len(g):3d} win {np.mean([x > 0 for x in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]'
    if len(fa) >= 5: lo2, hi2 = boot(fa); t += f' | Fanatics {len(fa)} {np.mean(fa):+.3f} [{lo2:+.3f}, {hi2:+.3f}]'
    print(MODE, t)
