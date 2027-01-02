"""Addendum X: altitude home courts, live second-half spread, home side vs visitor. SPORT=nba|ncaab|wncaab python analyze23.py [--holdout]. Entry late45p."""
import sys, os
SP = os.environ.get('SPORT', 'nba'); sys.argv = [sys.argv[0], SP] + sys.argv[1:]
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('# ---- quotes')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
Qs = collections.defaultdict(list)
for l in open(f'{H}/{sport}/quotes_spreads_full.tsv'):
    c, bu, e, bk, sel, line, price, d = l.rstrip('\n').split('\t')
    if e not in final or line in ('', 'nan') or bk not in US: continue
    Qs[(e, bk, sel)].append((float(c), float(bu) if bu else float(c), float(line), int(float(price))))
for v in Qs.values(): v.sort()
HB = collections.defaultdict(list)
for l in open(f'{H}/{sport}/hb.tsv'):
    c, evs, bks, d = l.rstrip('\n').split('\t'); bs = set(bks.split(','))
    for e in evs.split(','): HB[e].append((float(c), bs))
for v in HB.values(): v.sort(key=lambda x: x[0])
HBT = {e: [x[0] for x in v] for e, v in HB.items()}
def profit(p): return p / 100 if p > 0 else 100 / -p
def entry(e, bk, sel, t):
    v = Qs.get((e, bk, sel))
    if not v: return None
    h = HB.get(e, []); j = bisect.bisect_left(HBT.get(e, []), t + 45)
    while j < len(h) and h[j][0] <= t + 300 and bk not in h[j][1]: j += 1
    if j >= len(h) or h[j][0] > t + 300: return None
    i = bisect.bisect_right(v, (h[j][0], 1e18, 0, 0)) - 1
    return (v[i][2], v[i][3]) if i >= 0 else None
ALT = {'denver', 'utah', 'wyoming', 'airforce', 'colorado', 'coloradost', 'newmexico', 'utahst', 'byu', 'weberst', 'northerncolorado'}
def altname(h):
    n = norm(h)
    for a in sorted(ALT, key=len, reverse=True):
        if n.startswith(a): return True
    return False
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1); done = set(); res = collections.defaultdict(list); HALF = NP // 2
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if (d < SPLIT) == HOLD: continue
    if not (s['per'] == HALF + 1 and s['clk'] >= PL - 300) or e in done: continue
    qh = {}; qa = {}
    for bk in {b for (ee, b, ss) in Qs if ee == e}:
        a_ = entry(e, bk, 'home', s['t']); b_ = entry(e, bk, 'away', s['t'])
        if a_ and b_: qh[bk] = a_; qa[bk] = b_
    if len(qh) < 3: continue
    done.add(e); fh, fa_ = finalhs[e]; alt = altname(meta[e][1])
    for who in ('home', 'away'):
        qs = qh if who == 'home' else qa; meds = float(np.median([x[0] for x in qs.values()]))
        bk = min(qs, key=lambda b: (abs(qs[b][0] - meds), -profit(qs[b][1]))); line, price = qs[bk]
        marg = (fh - fa_) if who == 'home' else (fa_ - fh); x = marg + line
        res[(('altitude' if alt else 'sea level'), who)].append(0.0 if x == 0 else (profit(price) if x > 0 else -1.0))
print(f'--- {sport} {"HELD-OUT" if HOLD else "TRAIN"} second-half live spread, first 5 minutes of the 2nd half')
for k, v in sorted(res.items()):
    lo, hi = boot(v); print(f'{k[0]:<10} bet {k[1]:<5} games {len(v):3d} return {np.mean(v):+.3f} [{lo:+.3f}, {hi:+.3f}]')
