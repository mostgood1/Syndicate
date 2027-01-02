"""NBA: raw sim vs anchored (served) sim vs the line, from the daily cards_sim_detail fields.
usage: nba_raw_vs_anchored.py SIMDIR FRAMES_JSON OUT_TXT
SIMDIR holds <date>.txt extracts (home_tri, away_tri, market_total, market_spread, model_*_raw, anchored_*, total_w, margin_w).
The frames file supplies finals and the consensus line when we published. Raw fields of 0.0 margin are treated as missing (not fed)."""
import sys, os, re, json, glob, random, statistics, importlib.util
SIMDIR, FRAMES, OUT = sys.argv[1:4]
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); G = importlib.util.module_from_spec(spec)
_a = sys.argv; sys.argv = [_a[0]]; spec.loader.exec_module(G); sys.argv = _a
TRI = {"ATL":"Atlanta Hawks","BOS":"Boston Celtics","BKN":"Brooklyn Nets","CHA":"Charlotte Hornets","CHI":"Chicago Bulls","CLE":"Cleveland Cavaliers","DAL":"Dallas Mavericks","DEN":"Denver Nuggets","DET":"Detroit Pistons","GSW":"Golden State Warriors","HOU":"Houston Rockets","IND":"Indiana Pacers","LAC":"Los Angeles Clippers","LAL":"Los Angeles Lakers","MEM":"Memphis Grizzlies","MIA":"Miami Heat","MIL":"Milwaukee Bucks","MIN":"Minnesota Timberwolves","NOP":"New Orleans Pelicans","NYK":"New York Knicks","OKC":"Oklahoma City Thunder","ORL":"Orlando Magic","PHI":"Philadelphia 76ers","PHX":"Phoenix Suns","POR":"Portland Trail Blazers","SAC":"Sacramento Kings","SAS":"San Antonio Spurs","TOR":"Toronto Raptors","UTA":"Utah Jazz","WAS":"Washington Wizards"}
frames = {(f["date"], f["home"].lower(), f["away"].lower()): f for f in json.load(open(FRAMES))}
sims = []
for p in sorted(glob.glob(os.path.join(SIMDIR, "20*.txt"))):
    d = os.path.basename(p)[:-4]; cur = None
    for l in open(p):
        m = re.search(r'"(\w+)": "?([^",]+)"?,?\s*$', l)
        if not m: continue
        k, v = m.groups()
        if k == "home_tri": cur = {"date": d, "home": v}; sims.append(cur)
        elif cur is not None:
            try: cur[k] = float(v)
            except ValueError: cur[k] = v
rows = []
for s in sims:
    if "anchored_total" not in s: continue
    h = TRI.get(s["home"]); a = TRI.get(s.get("away_tri"))
    # sim date is the slate date; game is the same local date as our frame date (frames use date minus 6 h) or the next
    for dd in (s["date"],):
        f = frames.get((dd, (h or "").lower(), (a or "").lower()))
    if not f: continue
    sn = f["snap"].get("pub") or {}; cl = f["snap"].get("close") or {}
    sp = G.consensus(sn, "spread"); tl = G.consensus(sn, "total"); spc = G.consensus(cl, "spread"); tlc = G.consensus(cl, "total")
    rows.append(dict(date=f["date"], home=h, away=a, gen_at=f["gen_at"], month=f["date"][:7], t_raw=s.get("model_total_raw"), t_anc=s["anchored_total"], t_mkt=s.get("market_total"), t_cs=f.get("model_total"), t_line=tl, t_close=tlc, at=f["total"],
                     m_raw=s.get("model_margin_raw") if s.get("model_margin_raw") not in (0.0, None) else None, m_anc=s["anchored_margin"], m_mkt=(-s["market_spread"] if s.get("market_spread") is not None else None), m_cs=f.get("model_margin"), m_line=(-sp if sp is not None else None), m_close=(-spc if spc is not None else None), am=f["margin"], tw=s.get("total_w"), mw=s.get("margin_w")))
out = []; P = out.append
P(f"sim-detail games {len(sims)}; matched to graded frames {len(rows)}. Served/anchored = the daily file's final value; raw = model before the blend.")
def mae(v): return statistics.mean(abs(x) for x in v)
def block(mk):
    a, r_, an, mk_, cs, ln, cl, act = (("m_raw","m_anc","m_mkt","m_cs","m_line","m_close","am") if False else None) or (None,)*8
for nm, raw, anc, mkt, cs, line, close, act in (("total", "t_raw", "t_anc", "t_mkt", "t_cs", "t_line", "t_close", "at"), ("margin", "m_raw", "m_anc", "m_mkt", "m_cs", "m_line", "m_close", "am")):
    P(f"\n== {nm}: mean absolute miss against the final (points) ==")
    sub = [r for r in rows if all(r.get(k) is not None for k in (raw, anc, mkt, line, act))]
    P(f"  games with raw, anchored, anchor line and our published line: {len(sub)}")
    if len(sub) < 15: continue
    for label, key in (("raw model (no market)", raw), ("anchored (served)", anc), ("line the sim anchored to", mkt), ("consensus when we published", line), ("consensus near close", close)):
        v = [r[act] - r[key] for r in sub if r.get(key) is not None]; sg = [r[key] - r[act] for r in sub if r.get(key) is not None]
        P(f"  {label:32s} {len(v):3d}g  abs miss {mae(v):6.2f}  signed (number-final) {statistics.mean(sg):+6.2f}")
    st = [r[mkt] - r[close] for r in sub if r.get(close) is not None]
    P(f"  anchor line minus near-close consensus: mean {statistics.mean(st):+.2f}, abs {mae(st):.2f}, off by 1+ pt in {sum(abs(x)>=1 for x in st)} of {len(st)} games")
    stp = [r[mkt] - r[line] for r in sub]
    P(f"  anchor line minus consensus when we published: mean {statistics.mean(stp):+.2f}, abs {mae(stp):.2f}")
    for m in sorted({r['month'] for r in sub}):
        s2 = [r for r in sub if r['month'] == m]
        P(f"    {m} {len(s2):3d}g  raw {mae([r[act]-r[raw] for r in s2]):5.2f}  anchored {mae([r[act]-r[anc] for r in s2]):5.2f}  anchor line {mae([r[act]-r[mkt] for r in s2]):5.2f}  consensus {mae([r[act]-r[line] for r in s2]):5.2f}")
P("\nweights seen: total_w " + str(sorted({r['tw'] for r in rows})) + ", margin_w " + str(sorted({r['mw'] for r in rows})))
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
# same-games comparison: cheat-sheet stamped number vs the sim-detail served number
P("\n== same games only: cheat-sheet number vs sim-detail anchored number vs line ==")
for nm, cs, anc, line, act in (("total", "t_cs", "t_anc", "t_line", "at"), ("margin", "m_cs", "m_anc", "m_line", "am")):
    sub = [r for r in rows if all(r.get(k) is not None for k in (cs, anc, line))]
    if len(sub) < 15: continue
    P(f"  {nm}: {len(sub)} games")
    for label, key in (("cheat-sheet number", cs), ("sim-detail anchored", anc), ("consensus when we published", line)):
        P(f"    {label:30s} abs miss {mae([r[act]-r[key] for r in sub]):6.2f}  signed (number-final) {statistics.mean(r[key]-r[act] for r in sub):+6.2f}")
    d = [r[cs] - r[anc] for r in sub]
    P(f"    cheat sheet minus sim-detail anchored: mean {statistics.mean(d):+.2f}, abs {mae(d):.2f}, differ by 1+ in {sum(abs(x)>=1 for x in d)} games, by 3+ in {sum(abs(x)>=3 for x in d)}")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out[-12:]))

json.dump(rows, open(OUT.replace(".txt", ".rows.json"), "w"))
