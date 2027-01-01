"""Does our projection add anything once the line is known? slope of (actual - line) on (ours - line), from a frames file.
usage: pregame_info_slope.py FRAMES_JSON [GROUP]   (regular games, price when we published)"""
import sys, json, random, statistics as S, importlib.util, os
here = os.path.dirname(os.path.abspath(__file__)); FR = sys.argv[1]; GRP = sys.argv[2] if len(sys.argv) > 2 else "regular"
sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); _a = sys.argv; sys.argv = [_a[0]]
G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G); sys.argv = _a
d = json.load(open(FR)); fr = d["frames"] if isinstance(d, dict) else d
def slope(x, y):
    mx, my = S.mean(x), S.mean(y); sxx = sum((a - mx) ** 2 for a in x); return sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx
for mk, a, b, sg in (("margin", "model_margin", "margin", "spread"), ("total", "model_total", "total", "total")):
    xs, ys = [], []
    for f in fr:
        if f.get("group") != GRP: continue
        c = G.consensus(f["snap"].get("pub") or {}, sg)
        if c is None or f.get(a) is None: continue
        line = -c if mk == "margin" else c; xs.append(f[a] - line); ys.append(f[b] - line)
    r = random.Random(5); n = len(xs); bs = sorted(slope(*zip(*[(xs[i], ys[i]) for i in (r.randrange(n) for _ in range(n))])) for _ in range(1000))
    print(f"{mk}: {n} games slope {slope(xs, ys):+.2f} [90% {bs[50]:+.2f}, {bs[950]:+.2f}]")
