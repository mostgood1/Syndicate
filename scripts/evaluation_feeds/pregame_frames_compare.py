"""Compare two frames files (old grade vs rebuilt) and split a frames file by the 2026-12-22 09:07Z profile change.
usage: pregame_frames_compare.py OLD_FRAMES NEW_FRAMES OUT_TXT   (either may be {"frames": [...]} or a list)"""
import sys, json, statistics as S, importlib.util, os, random, datetime as dt
OLD, NEW, OUT = sys.argv[1:4]
L = lambda p: (lambda d: d["frames"] if isinstance(d, dict) else d)(json.load(open(p)))
old = {f["game"]: f for f in L(OLD)}; new = {f["game"]: f for f in L(NEW)}
here = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); _a = sys.argv; sys.argv = [_a[0]]
G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G); sys.argv = _a
out = []; P = out.append
P(f"old frames {len(old)}, new frames {len(new)}, in both {len(set(old)&set(new))}, only old {len(set(old)-set(new))}, only new {len(set(new)-set(old))}")
ch = [(g, new[g], old[g]) for g in set(old) & set(new)]
dm = [abs(n["model_margin"] - o["model_margin"]) for g, n, o in ch if n["model_margin"] is not None and o["model_margin"] is not None]
dtt = [abs(n["model_total"] - o["model_total"]) for g, n, o in ch if n["model_total"] is not None and o["model_total"] is not None]
P(f"games whose margin changed by 0.01+: {sum(x>=0.01 for x in dm)} of {len(dm)}; by 1+: {sum(x>=1 for x in dm)}; by 5+: {sum(x>=5 for x in dm)}; sign changed: {sum((n['model_margin']>0)!=(o['model_margin']>0) for g,n,o in ch if n['model_margin'] is not None and o['model_margin'] is not None and abs(o['model_margin'])>0.5 and abs(n['model_margin'])>0.5)}")
P(f"games whose total changed by 0.01+: {sum(x>=0.01 for x in dtt)} of {len(dtt)}; by 1+: {sum(x>=1 for x in dtt)}; by 5+: {sum(x>=5 for x in dtt)}")
P(f"games turned to match the game record (listed the other way round): {sum(1 for f in new.values() if f.get('flipped'))}")
P(f"games whose source changed (weekly file vs cheat sheet): {sum(1 for g,n,o in ch if n.get('src')!=o.get('src'))}")
P(f"changed generated_at (later version picked): {sum(1 for g,n,o in ch if abs(n['gen_at']-o['gen_at'])>1)}")
for g, n, o in sorted(ch, key=lambda x: -abs((x[1]['model_margin'] or 0) - (x[2]['model_margin'] or 0)))[:6]:
    P(f"  biggest margin move: {n['home']} v {n['away']} {n['date']} old {o['model_margin']:+.1f} new {n['model_margin']:+.1f}")
CUT = dt.datetime(2026, 12, 22, 9, 7, tzinfo=dt.timezone.utc).timestamp()
P("\n== before vs after the 2026-12-22 09:07Z change to the default profile (by when the version was generated) ==")
def ci(v):
    r = random.Random(3); m = len(v); xs = sorted(S.mean(v[r.randrange(m)] for _ in range(m)) for _ in range(1000)); return xs[50], xs[950]
for nm, sel in (("before (fitted profile)", lambda f: f["gen_at"] < CUT), ("after (default profile)", lambda f: f["gen_at"] >= CUT)):
    fs = [f for f in new.values() if sel(f)]
    P(f"  {nm}: {len(fs)} games; profile source {dict(__import__('collections').Counter(f.get('profile') for f in fs))}")
    for mk, a, b, sg in (("margin", "model_margin", "margin", "spread"), ("total", "model_total", "total", "total")):
        d = []
        for f in fs:
            c = G.consensus(f["snap"].get("pub") or {}, sg)
            if c is None or f.get(a) is None: continue
            line = -c if mk == "margin" else c
            d.append(abs(f[b] - f[a]) - abs(f[b] - line))
        if len(d) >= 10:
            lo, hi = ci(d); P(f"    {mk}: {len(d)} games, ours minus line miss {S.mean(d):+.2f} [{lo:+.2f},{hi:+.2f}]")
        else: P(f"    {mk}: {len(d)} games, too few")
P("\n== rating source: neutral-site symmetric orientation (tag carried by the version's rating_source) ==")
for nm, sel in (("neutral_site_symmetric", lambda f: f.get("nsym")), ("not symmetric / recovered", lambda f: not f.get("nsym"))):
    fs = [f for f in new.values() if sel(f)]
    P(f"  {nm}: {len(fs)} games")
    for mk, a, b, sg in (("margin", "model_margin", "margin", "spread"), ("total", "model_total", "total", "total")):
        d = []
        for f in fs:
            c = G.consensus(f["snap"].get("pub") or {}, sg)
            if c is None or f.get(a) is None: continue
            line = -c if mk == "margin" else c
            d.append(abs(f[b] - f[a]) - abs(f[b] - line))
        if len(d) >= 10:
            lo, hi = ci(d); P(f"    {mk}: {len(d)} games, ours minus line miss {S.mean(d):+.2f} [{lo:+.2f},{hi:+.2f}]")
        else: P(f"    {mk}: {len(d)} games, too few")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
