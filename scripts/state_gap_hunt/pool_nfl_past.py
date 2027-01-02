"""Pool per-game rows dumped by grade_nfl_past.py (DUMP=...). python pool_nfl_past.py 2024 2023 2022 2021   (same bootstrap as the grader, seed 1)"""
import sys, os, json, random, numpy as np
H = os.path.expanduser('~/hunt_1230/past'); ys = sys.argv[1:]
R = {y: json.load(open(f'{H}/rows_{y}.json')) for y in ys}
random.seed(1)
def boot(x, n=2000):
    m = [np.mean(random.choices(x, k=len(x))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
def show(l, v):
    if len(v) < 5: print(f'  {l:<30} games {len(v)}'); return
    g = [x[1] for x in v]; lo, hi = boot(g); print(f'  {l:<30} games {len(g):3d} win {np.mean([x > 0 for x in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]')
for key, nm in (('Q4', 'Q4 17+ first trigger'), ('E4', 'last 5 min, 17+'), ('C', '10-16 comparison')):
    v = [x for y in ys for x in R[y].get(f'{key}|median', [])]; print(nm, 'pooled', ys)
    show('all', v); show('within 180 s', [x for x in v if x[2] <= 180])
    for b in ('17-23', '24+', '10-16'):
        vb = [x for x in v if x[3] == b]
        if vb: show('band ' + b, vb)
    print('  median delay', np.median([x[2] for x in v]) if v else None)
