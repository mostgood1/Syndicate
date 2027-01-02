"""Table A of .syndicate/prereg_2026-12-28_halftime_shape_tables.md: after halftime, by halftime lead, per season, three leagues. ESPN public scoreboards only; no credits.
python halftime_shape_table_a.py fetch WORKDIR     # caches line scores to WORKDIR/<league>_<season>.csv  (3 req/s, polite)
python halftime_shape_table_a.py table WORKDIR     # prints the registered table"""
import sys, os, csv, json, time, datetime as dt, urllib.request, collections
import numpy as np
LG = {'wncaab': ('womens-college-basketball', 4, '&groups=50'), 'ncaab': ('mens-college-basketball', 2, '&groups=50'), 'nba': ('nba', 4, '')}
SEASONS = {'2023-24': ('2023-11-06', '2024-03-17'), '2024-25': ('2024-11-04', '2025-03-16'), '2025-26': ('2025-11-03', '2026-03-15'), '2026-27': ('2026-11-02', '2026-12-27')}
NBA_START = {'2023-24': '2023-10-24', '2024-25': '2024-10-22', '2025-26': '2025-10-21', '2026-27': '2026-10-20'}
NBA_END = {'2023-24': '2024-04-14', '2024-25': '2025-04-13', '2025-26': '2026-04-12', '2026-27': '2026-12-27'}
BINS = [(0, 4), (5, 9), (10, 14), (15, 19), (20, 999)]


def fetch(W):
    os.makedirs(W, exist_ok=True)
    for lg, (path, per, extra) in LG.items():
        for sea, (a, b) in SEASONS.items():
            fn = f'{W}/{lg}_{sea}.csv'
            if os.path.exists(fn) and sea != '2026-27': continue
            if lg == 'nba': a, b = NBA_START[sea], NBA_END[sea]
            d, end = dt.date.fromisoformat(a), dt.date.fromisoformat(b); rows = []; dropped = 0
            while d <= end:
                u = f'https://site.api.espn.com/apis/site/v2/sports/basketball/{path}/scoreboard?dates={d:%Y%m%d}&limit=500{extra}'
                try: j = json.load(urllib.request.urlopen(u, timeout=30))
                except Exception as e: print('err', lg, d, e); d += dt.timedelta(days=1); continue
                for e in j.get('events', []):
                    if (e.get('season') or {}).get('type') != 2: continue
                    c = e['competitions'][0]
                    if not c['status']['type'].get('completed'): continue
                    t = {x['homeAway']: x for x in c['competitors']}
                    h = [x.get('value') for x in t['home'].get('linescores', [])]; aw = [x.get('value') for x in t['away'].get('linescores', [])]
                    if len(h) != per or len(aw) != per or None in h + aw: dropped += 1; continue
                    half = per // 2
                    rows.append([d, e['id'], sum(h[:half]), sum(aw[:half]), sum(h[half:]), sum(aw[half:])])
                d += dt.timedelta(days=1); time.sleep(0.3)
            with open(fn, 'w', newline='') as f:
                w = csv.writer(f); w.writerow(['date', 'id', 'h1h', 'h1a', 'h2h', 'h2a']); w.writerows(rows)
            print(lg, sea, len(rows), 'games, dropped (OT or no line score)', dropped, flush=True)


def boot(v, n=2000):
    rng = np.random.default_rng(20261229); v = np.array(v, float)
    m = v[rng.integers(0, len(v), (n, len(v)))].mean(1); return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def table(W):
    steady = collections.defaultdict(dict)
    for lg in LG:
        print(f'\n## {lg}  (bins of halftime lead; H2-H1 = second-half total minus first-half total; trail = trailing team H2 pts minus its H1 pts)')
        for sea in SEASONS:
            fn = f'{W}/{lg}_{sea}.csv'
            if not os.path.exists(fn): continue
            R = [(float(r['h1h']), float(r['h1a']), float(r['h2h']), float(r['h2a'])) for r in csv.DictReader(open(fn))]
            for lo, hi in BINS:
                sel = [r for r in R if lo <= abs(r[0] - r[1]) <= hi]
                if not sel: continue
                d = [(r[2] + r[3]) - (r[0] + r[1]) for r in sel]
                tr = [((r[3] - r[1]) if r[0] > r[1] else (r[2] - r[0])) for r in sel if r[0] != r[1]]
                l, h = boot(d)
                print(f'{sea} lead {lo:>2}-{hi if hi < 999 else "+":<3} games {len(sel):5d}  H1 {np.mean([r[0]+r[1] for r in sel]):6.1f}  H2 {np.mean([r[2]+r[3] for r in sel]):6.1f}  H2-H1 {np.mean(d):+5.2f} [{l:+.2f}, {h:+.2f}]  trail {np.mean(tr) if tr else float("nan"):+5.2f}')
                steady[(lg, lo)][sea] = (len(sel), float(np.mean(d)), l, h)
    print('\n## registered "large and steady" (complete seasons 2023-24, 2024-25, 2025-26: same sign, |mean| >= 2.0, CI excludes 0, >= 30 games each)')
    for (lg, lo), s in steady.items():
        ss = [s.get(k) for k in ('2023-24', '2024-25', '2025-26')]
        if None in ss: continue
        ok = all(n >= 30 and abs(m) >= 2.0 and (l > 0 or h < 0) for n, m, l, h in ss) and len({m > 0 for _, m, _, _ in ss}) == 1
        print(f'{lg:7s} lead {lo:>2}+ : {"STEADY " + ("+" if ss[0][1] > 0 else "-") if ok else "not steady"}   ' + ' '.join(f'{m:+.2f}' for _, m, _, _ in ss))


if __name__ == '__main__':
    {'fetch': fetch, 'table': table}[sys.argv[1]](sys.argv[2])
