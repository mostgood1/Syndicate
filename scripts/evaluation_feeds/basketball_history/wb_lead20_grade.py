"""Grader for the women's lead-20 history test (prereg_2026-12-31_womens_lead20_history_test.md). Run ONCE on the pulled snapshots; free, read-only.
  python wb_lead20_grade.py SNAPDIR TIMELINES.json SLOTS.json   (SLOTS = the frozen wb_slots_2025-26.json)
SNAPDIR holds snap_<UTC>.json.gz written by wncaab_lead20_history.sh. TIMELINES = ESPN 4th-quarter timelines (id, d, h, a, hs, as_, tl=[ts, clockSeconds, home, away]).
Tests the STAND-IN for our number (the rest-of-game pace the line implies), not our own re-sim number."""
import sys, os, json, gzip, bisect, glob, difflib, collections, datetime as dt
import numpy as np
SNAP, TLF, SLF = sys.argv[1:4]
VERDICT = {'betrivers', 'betmgm'}; FANATICS = 'fanatics'
PACE_MIN, MAX_AGE, PX_MIN, MAXLEFT, MINLEFT, LEAD = 3.6, 120, -125, 360, 120, 20
CUTOFF = dt.datetime(2026, 3, 5, 19, 40, tzinfo=dt.timezone.utc).timestamp()   # the frozen slot list leaves out 20-29-only slots from here on
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
G = {g['id']: g for g in json.load(open(TLF)) if g['tl']}
SL = json.load(open(SLF))
tparse = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
norm = lambda s: ''.join(c for c in s.lower() if c.isalnum() or c == ' ')
def names(g): return norm(g['h']), norm(g['a'])
def match(ev, ids):
    """ESPN id for an Odds API event among the slot's game ids (team names >=0.82, home/away swap allowed)."""
    best = (0.0, None); eh, ea = norm(ev['home_team']), norm(ev['away_team'])
    for i in ids:
        h, a = names(G[i]); s = min(difflib.SequenceMatcher(None, eh, h).ratio(), difflib.SequenceMatcher(None, ea, a).ratio())
        s2 = min(difflib.SequenceMatcher(None, eh, a).ratio(), difflib.SequenceMatcher(None, ea, h).ratio())
        if max(s, s2) > best[0]: best = (max(s, s2), i)
    return best[1] if best[0] >= 0.82 else None
def state(g, S):
    tl = g['tl']; ts = [x[0] for x in tl]; i = bisect.bisect_right(ts, S) - 1
    if i < 0 or S - ts[i] > 120 or tl[i][1] <= 0: return None
    left = max(0.0, tl[i][1] - (S - ts[i])); return left, tl[i][2], tl[i][3]
rows = {}; seen = 0
for f in sorted(glob.glob(f'{SNAP}/snap_*.json.gz')):
    body = json.load(gzip.open(f, 'rt')); S = tparse(body['timestamp']).timestamp(); ids = SL.get(str(int(S)), [])
    for ev in body.get('data', []):
        gid = match(ev, ids) if ids else None
        if not gid: continue
        g = G[gid]; st = state(g, S)
        if not st or not (MINLEFT <= st[0] <= MAXLEFT): continue
        lead = abs(st[1] - st[2])
        if lead < LEAD: continue
        seen += 1; tot = st[1] + st[2]; fin = g['hs'] + g['as_']; cands = []
        for bk in ev.get('bookmakers', []):
            for m in bk.get('markets', []):
                if m.get('key') != 'totals': continue
                o = {x['name']: x for x in m.get('outcomes', [])}
                if 'Over' not in o or 'Under' not in o or o['Over'].get('point') != o['Under'].get('point'): continue
                lu = m.get('last_update') or bk.get('last_update')
                if not lu or S - tparse(lu).timestamp() > MAX_AGE or tparse(lu) <= tparse(ev['commence_time']): continue
                line, px = o['Under']['point'], o['Under']['price']
                if px < PX_MIN: continue
                if (line - tot) / (st[0] / 60) < PACE_MIN: continue
                cands.append((bk['key'], line, px))
        for kind, books in (('verdict', VERDICT), ('fanatics', {FANATICS})):
            c = sorted([x for x in cands if x[0] in books], key=lambda x: (-x[1], -x[2], x[0]))
            if c and (gid, kind) not in rows:   # snapshots are visited in time order: first qualifying snapshot per game
                b, line, px = c[0]; rows[(gid, kind)] = dict(game=gid, kind=kind, S=S, book=b, lead=lead, left=st[0], line=line, px=px, win=None if fin == line else fin < line)
def boot(rs, name):
    rs = [r for r in rs if r['win'] is not None]
    if not rs: print(f'{name:34s} games    0'); return
    r = np.array([(dec(x['px']) - 1) if x['win'] else -1.0 for x in rs]); ret = r.mean()
    idx = np.random.default_rng(20261231).integers(0, len(r), (2000, len(r))); m = r[idx].mean(1); lo, hi = np.percentile(m, [2.5, 97.5])
    print(f'{name:34s} games {len(r):4d} win {np.mean([x["win"] for x in rs]):.3f} return {100*ret:+6.1f}% 95% [{100*lo:+.1f}, {100*hi:+.1f}]')
    return len(r), ret, lo
V = [r for r in rows.values() if r['kind'] == 'verdict']; F = [r for r in rows.values() if r['kind'] == 'fanatics']
print('lead-20 marks seen', seen, '| qualifying verdict games', len(V), '| Fanatics games', len(F))
V20 = [r for r in V if r['lead'] >= 30 or r['S'] < CUTOFF]   # 20-29 leads are only covered before the cutoff
main = boot(V20, 'MAIN lead 20+ to 03-05 (+30+ after)')
big = boot([r for r in V if r['lead'] >= 30], 'lead 30+'); mid = boot([r for r in V20 if r['lead'] < 30], 'lead 20-29 (to 03-05)')
boot(F, 'Fanatics (own line)')
for b in sorted({r['book'] for r in V}): boot([r for r in V if r['book'] == b], f'  verdict book {b}')
if main:
    n, ret, lo = main
    print('VERDICT main claim:', 'UNDERPOWERED (<60 games)' if n < 60 else ('PASS' if lo > 0 and ret >= 0.10 else 'FAIL'))
