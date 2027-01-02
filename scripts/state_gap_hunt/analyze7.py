"""Round 5 F4 (red card before minute 70 -> over) and F5 (goal before minute 15 -> over at minute 15), soccer, full-game totals at the median book.
python analyze7.py [--holdout]; entry late45p; uses cached keyEvents in ~/hunt_1230/pbp/soccer."""
import sys, os
sys.argv = [sys.argv[0], 'soccer'] + sys.argv[1:]
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} if os.environ.get('ALLBOOKS') else {bk for (e, bk, s) in Q} & US
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
fl = collections.defaultdict(list)
for f in json.load(open(f'{H}/finals_soccer.json')): fl[(norm(f['h']), norm(f['a']))].append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f['id']))
def eid(e):
    d, h, a = meta[e]; t0 = ev[e][0][0]
    c = list(fl.get((norm(h), norm(a)), []))
    if not c:
        for (fh, fa), lst in fl.items():
            if difflib.SequenceMatcher(None, fh, norm(h)).ratio() >= .8 and difflib.SequenceMatcher(None, fa, norm(a)).ratio() >= .8: c += lst
    c = [x for x in c if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else None
TS = lambda w: dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp()
random.seed(1); out = []; cnt = collections.Counter()
for e in sorted(final):
    d = meta[e][0]
    if (d < SPLIT) == HOLD: continue
    i = eid(e); fn = f'{H}/pbp/soccer/{i}.json'
    if not i or not os.path.exists(fn): cnt['nokey'] += 1; continue
    ke = json.load(open(fn)); ko = [TS(k[0]) for k in ke if k[2] == 'kickoff' and k[0]]; s2 = [TS(k[0]) for k in ke if k[2] == 'start-2nd-half' and k[0]]
    if not ko: continue
    def minute(w):
        w = TS(w); return (w - ko[0]) / 60 if w < (s2[0] if s2 else 1e18) else 45 + (w - s2[0]) / 60
    trig = {}
    reds = [k for k in ke if 'red' in k[2] and k[0] and minute(k[0]) < 70]
    if reds: trig['F4'] = TS(reds[0][0]) + 30
    gl = [k for k in ke if k[3] and k[0] and k[1] == 1 and minute(k[0]) < 15]
    if gl: trig['F5'] = ko[0] + 15 * 60
    for f, t in trig.items():
        qs = {}
        for bk in books:
            q = fresh(e, bk, 'over', t)
            if q: qs[bk] = q
        if len(qs) < 4: cnt[f + '_lt4books'] += 1; continue
        meds = float(np.median([x[0] for x in qs.values()]))
        bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1]))); line, price = E(qs[bk]); fv = final[e]
        out.append(dict(fam=f, e=e, d=d, ret=0.0 if fv == line else (profit(price) if fv > line else -1.0), fan=False))
        if 'fanatics' in qs:
            l2, p2 = E(qs['fanatics']); out.append(dict(fam=f + 'fan', e=e, d=d, ret=0.0 if fv == l2 else (profit(p2) if fv > l2 else -1.0), fan=True))
print(f'--- soccer {"HELD-OUT" if HOLD else "TRAIN"} entry={ENTRY}', dict(cnt), 'events with finals', len(final))
for f in ('F4', 'F4fan', 'F5', 'F5fan'):
    g = [b['ret'] for b in out if b['fam'] == f]
    if len(g) < 3: print(f, 'games', len(g)); continue
    lo, hi = boot(g); print(f'{f} over games {len(g):4d} win {np.mean([r > 0 for r in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]')
