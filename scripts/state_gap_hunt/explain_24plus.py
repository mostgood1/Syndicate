"""EXPLANATION only (no new test): why 24+ differs by season. Uses per-game rows dumped by grade_nfl_past.py and free ESPN linescores. python explain_24plus.py"""
import os, json, time, statistics as st, urllib.request, numpy as np
H = os.path.expanduser('~/hunt_1230/past')
def get(u):
    for k in range(3):
        try: return json.load(urllib.request.urlopen(u, timeout=40))
        except Exception: time.sleep(2)
def q3(y):
    out = {}
    for s, wk in ((2, range(1, 19)), (3, range(1, 5))):
        for w in wk:
            j = get(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={y}&seasontype={s}&week={w}&limit=100') or {}
            for e in j.get('events', []):
                c = e['competitions'][0]['competitors']; ls = [[x['value'] for x in t.get('linescores', [])] for t in c]
                if all(len(l) >= 4 for l in ls): out[e['id']] = (sum(sum(l[:3]) for l in ls), sum(l[3] for l in ls), sum(sum(l[:4]) for l in ls))
            time.sleep(0.1)
    return out
print('season band n | books(med) delay(med s) | line final Q3-end implied-left actualQ4 (line-Q3end)-Q4 | under win | return')
for y in (2021, 2022, 2023, 2024, 2025):
    R = json.load(open(f'{H}/rows_{y}.json')).get('Q4|median', []); L = q3(y)
    for band in ('24+', '17-23'):
        v = [x for x in R if x[3] == band and x[0] in L and len(x) >= 7]
        if not v: continue
        line = [x[4] for x in v]; fin = [x[6] for x in v]; q3t = [L[x[0]][0] for x in v]; q4 = [L[x[0]][1] for x in v]
        impl = [a - b for a, b in zip(line, q3t)]
        print(f'{y} {band:>5} {len(v):3d} | {st.median(x[5] for x in v):4.1f} {st.median(x[2] for x in v):5.0f} | {np.mean(line):5.1f} {np.mean(fin):5.1f} {np.mean(q3t):5.1f} {np.mean(impl):5.1f} {np.mean(q4):5.1f} {np.mean([a - b for a, b in zip(impl, q4)]):+5.1f} | {np.mean([x[1] > 0 for x in v]):.2f} | {np.mean([x[1] for x in v]):+.2f}')
