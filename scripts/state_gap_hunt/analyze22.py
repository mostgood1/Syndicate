"""Addendum W: tempo clash, college basketball pregame totals. SPORT=ncaab|wncaab python analyze22.py [--holdout]."""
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
FL = []
for f in json.load(open(f'{H}/finals_{sport}.json')):
    p = f"{CB}/{f['id']}.json"
    if f.get('done') and os.path.exists(p):
        b = json.load(open(p))
        if 'error' in b or not b.get('box'): continue
        FL.append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f['id'], norm(f['h']), norm(f['a']), b))
FL.sort(key=lambda x: x[0]); hist = collections.defaultdict(list); fl = collections.defaultdict(list)
for t, i, h, a, b in FL:
    fl[(h, a)].append((t, i))
    for tid, side in b['teams'].items():
        if tid in b['box']:
            x = b['box'][tid]; hist[h if side == 'home' else a].append((t, x['fga'] - x['orb'] + x['tov'] + 0.475 * x['fta']))
def tempo(nm, t):
    xs = [x[1] for x in hist[nm] if x[0] < t - 3600]; return float(np.mean(xs)) if len(xs) >= 5 else None
rows = []
for e, rr in ev.items():
    if e not in final: continue
    d, h, a = meta[e]; t0 = sorted(rr)[0][0]
    c = [x for x in fl.get((norm(h), norm(a)), []) if abs(x[0] - t0) < 86400]
    if not c: continue
    t = min(c, key=lambda x: abs(x[0] - t0))[0]; th, ta = tempo(norm(h), t), tempo(norm(a), t)
    if th is None or ta is None: continue
    out = {}
    for sel in ('over', 'under'):
        for bk in books:
            v = Q.get((e, bk, sel))
            if not v: continue
            i = bisect.bisect_right(v, (t0 - 600, 1e18, 0, 0)) - 1
            if i >= 0: out.setdefault(sel, {})[bk] = (v[i][2], v[i][3])
    if len(out.get('over', {})) < 4 or len(out.get('under', {})) < 4: continue
    rows.append((d, e, th, ta, out, final[e]))
tr = [(th + ta) / 2 for d, e, th, ta, o, f in rows if d < SPLIT]; c1, c2 = np.percentile(tr, [33.3, 66.7])
all_t = [th for d, e, th, ta, o, f in rows if d < SPLIT] + [ta for d, e, th, ta, o, f in rows if d < SPLIT]; q1, q2 = np.percentile(all_t, [33.3, 66.7])
print(f'{sport}: games with tempo and pregame lines {len(rows)} (train {len(tr)}); game-tempo cuts {c1:.1f} {c2:.1f}; team-tempo cuts {q1:.1f} {q2:.1f}')
res = collections.defaultdict(list)
for d, e, th, ta, out, fv in rows:
    if (d < SPLIT) == HOLD: continue
    g = (th + ta) / 2; k = [('tempo', 'slow third' if g <= c1 else 'fast third' if g >= c2 else 'middle third')]
    if (th <= q1 and ta >= q2) or (ta <= q1 and th >= q2): k.append(('tempo', 'mismatch'))
    for kk in k:
        for dirn in ('over', 'under'):
            qs = out[dirn]; mm = float(np.median([x[0] for x in qs.values()]))
            bk = min(qs, key=lambda b: (abs(qs[b][0] - mm), -profit(qs[b][1]))); line, price = qs[bk]
            res[(kk, dirn)].append(0.0 if fv == line else (profit(price) if ((fv < line) == (dirn == 'under')) else -1.0))
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"}')
for (k, dirn), v in sorted(res.items()):
    lo, hi = boot(v); print(f'{k[1]:<12} {dirn:<5} games {len(v):3d} return {np.mean(v):+.3f} [{lo:+.3f}, {hi:+.3f}]')
