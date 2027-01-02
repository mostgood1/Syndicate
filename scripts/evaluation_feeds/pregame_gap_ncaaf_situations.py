"""Situational splits for NCAAF pregame: (A) our number vs the line, (B) the market's own miss at the close, every FBS game with a closing line.
Usage: pregame_gap_ncaaf_situations.py WORKDIR FRAMES_JSON OUT_TXT   Preregistration: amendment 1 of prereg_2027-01-01_pregame_gap_record_all_sports.md"""
import sys, os, json, gzip, glob, bisect, statistics, collections, random, datetime as dt, importlib.util
W, FR, OUT = sys.argv[1:4]
here = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
ep = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
raw = json.load(gzip.open(f"{W}/games_2026.json.gz")) + json.load(gzip.open(f"{W}/games_post.json.gz"))
allg = sorted([g for g in raw if g.get("homePoints") is not None], key=lambda g: ep(g["startDate"]))
games = {}
for g in allg:
    if g.get("homeClassification") == "fbs" and g.get("awayClassification") == "fbs": games[str(g["id"])] = dict(g, t=ep(g["startDate"]))
# latest Elo per team before each game (postgame Elo of last game, else game's own pregame)
last_elo = {}; last_date = collections.defaultdict(list)
tags = {}
POWER = {"SEC", "Big Ten", "Big 12", "ACC", "FBS Independents"}
order = sorted(games.values(), key=lambda g: g["t"])
elo_hist = []   # (t, team, elo) for all FBS teams
for g in order:
    for side in ("home", "away"):
        e = g.get(side + "PregameElo")
        if e: elo_hist.append((g["t"], g[side + "Team"], e))
def rank_at(T):
    cur = {}
    for t, team, e in elo_hist:
        if t < T - 3600 * 6: cur[team] = e
    srt = sorted(cur.items(), key=lambda x: -x[1]); return {team: i + 1 for i, (team, _) in enumerate(srt)}
played = collections.defaultdict(list)
for g in allg:
    for side in ("home", "away"): played[g[side + "Team"]].append(ep(g["startDate"]))
for g in order:
    rk = rank_at(g["t"]); rh, ra = rk.get(g["homeTeam"], 999), rk.get(g["awayTeam"], 999)
    th, ta = rh <= 25, ra <= 25
    rank = "both top-25" if th and ta else ("home top-25 vs unranked" if th else ("away top-25 vs unranked" if ta else "neither top-25"))
    ph, pa = g.get("homeConference") in POWER, g.get("awayConference") in POWER
    pw = "power vs power" if ph and pa else ("power vs other" if ph or pa else "neither power")
    def rest(team):
        prev = [t for t in played[team] if t < g["t"] - 3600 * 6]
        return (g["t"] - max(prev)) / 86400 if prev else None
    rr = [x for x in (rest(g["homeTeam"]), rest(g["awayTeam"])) if x is not None]
    rs = "either team 6 days or fewer" if rr and min(rr) <= 6.5 else ("either team 10+ days" if rr and max(rr) >= 10 else "normal rest")
    wk = g["week"]; stage = "postseason" if g["seasonType"] == "postseason" else ("weeks 1-4" if wk <= 4 else ("weeks 5-9" if wk <= 9 else "weeks 10+"))
    tags[str(g["id"])] = {"rank (top-25 by Elo)": rank, "conference game": "conference" if g.get("conferenceGame") else "non-conference", "power conferences": pw, "site": "neutral" if g.get("neutralSite") else "home team's field", "rest": rs, "stage": stage}
# closing quotes for ALL FBS games
def team_ok(q, name): return q == name.lower() or q.startswith(name.lower() + " ")
byday = collections.defaultdict(list)
for gid, g in games.items(): byday[int(g["t"] // 86400)].append(gid)
EVQ = collections.defaultdict(lambda: collections.defaultdict(list)); EVI = {}
for f in sorted(glob.glob(f"{W}/q/*.tsv")):
    for l in open(f):
        c, bua, ev, cm, h, a, bk, mk, sel, line, px = l.rstrip("\n").split("\t")
        if bk not in G.US: continue
        t = min(ep(c), ep(bua)) if bua else ep(c)
        EVQ[ev][(bk, mk, sel)].append((t, float(line) if line else None, float(px))); EVI[ev] = (ep(cm), h.lower(), a.lower())
for ev in EVQ:
    for v in EVQ[ev].values(): v.sort()
evmap = {}
for ev, (cm, h, a) in EVI.items():
    best = None
    for d in (int(cm // 86400) - 1, int(cm // 86400), int(cm // 86400) + 1):
        for gid in byday.get(d, ()):
            g = games[gid]
            if abs(g["t"] - cm) > 43200: continue
            if team_ok(h, g["homeTeam"]) and team_ok(a, g["awayTeam"]):
                sc = len(g["homeTeam"]) + len(g["awayTeam"])
                if best is None or sc > best[0]: best = (sc, gid)
    if best: evmap.setdefault(best[1], ev)
def snap(ev, T):
    out = {}
    for bk in G.US:
        d = {}
        def get(mk, sel):
            L = EVQ[ev].get((bk, mk, sel))
            if not L: return None
            i = bisect.bisect_right([x[0] for x in L], T) - 1
            return L[i] if i >= 0 else None
        sh, sa = get("spreads", "home"), get("spreads", "away")
        if sh and sa and sh[1] is not None and sa[1] is not None and abs(sh[1] + sa[1]) < 1e-9: d["spread"] = (sh[1], sh[2], sa[2])
        to, tu = get("totals", "over"), get("totals", "under")
        if to and tu and to[1] == tu[1] and to[1] is not None: d["total"] = (to[1], to[2], tu[2])
        if d: out[bk] = d
    return out
def boot(v, n=2000):
    if len(v) < 5: return None
    r = random.Random(20270101); m = len(v); xs = sorted(sum(v[r.randrange(m)] for _ in range(m)) / m for _ in range(n)); return xs[int(.05 * n)], xs[int(.95 * n)]
dec = G.dec
mk = {}   # market-miss bets at Fanatics close (else DraftKings): fav, home, over
for gid, ev in evmap.items():
    g = games[gid]; s = snap(ev, g["t"] - 60)
    cl = G.consensus(s, "spread"); ct = G.consensus(s, "total")
    b = s.get("fanatics") or s.get("draftkings")
    if not b: continue
    m = g["homePoints"] - g["awayPoints"]; t = g["homePoints"] + g["awayPoints"]; rec = dict(tags=tags[gid], close_spread=cl, rets={})
    if b.get("spread") and cl is not None and cl != 0:
        line, ph, pa = b["spread"]; fav_home = cl < 0
        for nm, home in (("favorite", fav_home), ("home team", True)):
            px = ph if home else pa; ln = line if home else -line; res = (m + ln) if home else (-m + ln)
            rec["rets"]["spread: bet " + nm] = None if res == 0 else ((dec(px) - 1) if res > 0 else -1.0)
    if b.get("total"):
        line, po, pu = b["total"]; res = t - line; rec["rets"]["total: bet over"] = None if res == 0 else ((dec(po) - 1) if res > 0 else -1.0)
    sz = abs(cl) if cl is not None else None
    if sz is not None: rec["tags"] = dict(rec["tags"], **{"closing spread size": "under 7" if sz < 7 else ("7 to 14" if sz < 14 else "14 or more")})
    mk[gid] = rec
frames = {f["game"]: f for f in json.load(open(FR))["frames"]}
out = []; P = out.append; reads = 0; cand = []
P(f"NCAAF 2026 situational splits. Games with closing lines (market-miss test): {len(mk)}; our-number test games: {len(frames)}. Ranked = top 25 by pregame Elo (no AP poll on disk). Closing lines for earlier seasons are not on the readable disk.")
names = sorted({k for r in mk.values() for k in r["tags"]})
P("\n=== B. The market's own miss: bet one fixed side at the closing line (Fanatics price, else DraftKings) ===")
for tg in names:
    vals = sorted({r["tags"][tg] for r in mk.values() if tg in r["tags"]})
    for v in vals:
        for test in ("spread: bet favorite", "spread: bet home team", "total: bet over"):
            rets = [r["rets"][test] for r in mk.values() if r["tags"].get(tg) == v and r["rets"].get(test) is not None]
            if len(rets) < 15: continue
            reads += 1; ci = boot(rets); w = sum(1 for x in rets if x > 0); ret = sum(rets) / len(rets)
            flag = "  <-- 90% range clear of zero" if ci and len(rets) >= 30 and (ci[0] > 0 or ci[1] < 0) else ""
            if flag: cand.append((tg, v, test, len(rets), ret))
            P(f"  {tg:26s} {v:30s} {test:22s} {len(rets):3d}g {w:3d}w {100*ret:+6.1f}% [{100*ci[0]:+5.1f},{100*ci[1]:+5.1f}]{flag}")
P("\n=== A. Our number vs the line, same splits (games where our number was published before kickoff) ===")
for tg in names:
    vals = sorted({r["tags"][tg] for r in mk.values() if tg in r["tags"]})
    for v in vals:
        fs = [frames[g] for g in frames if g in mk and mk[g]["tags"].get(tg) == v and frames[g]["group"] == "regular" or (g in mk and mk[g]["tags"].get(tg) == v and frames[g]["group"] == "postseason")]
        am, mm, at, mt, rets = [], [], [], [], []
        for f in fs:
            s = f["snap"].get("pub") or {}; cl = G.consensus(s, "spread"); ct = G.consensus(s, "total")
            if cl is not None and f.get("model_margin") is not None: am.append(abs(f["model_margin"] - f["margin"])); mm.append(abs(-cl - f["margin"]))
            if ct is not None and f.get("model_total") is not None: at.append(abs(f["model_total"] - f["total"])); mt.append(abs(ct - f["total"]))
            for (mkt, sd, bd, ret, gap) in G.bets(f, "pub", "fanatics"):
                if ret is not None and mkt in ("spread", "total"): rets.append(ret)
        if len(am) < 15: continue
        reads += 1; d = [x - y for x, y in zip(am, mm)]; ci = boot(d); dt_ = [x - y for x, y in zip(at, mt)]; ci2 = boot(dt_) if len(dt_) >= 5 else None
        r = sum(rets) / len(rets) if rets else float("nan"); cr = boot(rets) if len(rets) >= 5 else None
        P(f"  {tg:26s} {v:30s} {len(am):3d}g margin miss ours-minus-line {statistics.mean(d):+5.2f} [{ci[0]:+.2f},{ci[1]:+.2f}] | total {statistics.mean(dt_):+5.2f}" + (f" [{ci2[0]:+.2f},{ci2[1]:+.2f}]" if ci2 else "") + f" | our-side bets {len(rets):3d} {100*r:+5.1f}%" + (f" [{100*cr[0]:+.0f},{100*cr[1]:+.0f}]" if cr else ""))
P(f"\nSplits read: {reads}. Candidates (n >= 30, 90% range clear of zero) in test B: {len(cand)}. With {reads} reads about {reads*0.1:.0f} would show that by luck alone.")
for c in cand: P("  candidate: " + str(c))
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
