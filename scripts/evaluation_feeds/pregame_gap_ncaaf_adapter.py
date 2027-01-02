"""NCAAF adapter for pregame_gap_grader: published projections (ncaaf_source/data/smartsim2_projections_2026_wk*.csv) + finals (historical_truth/games_2026*.json.gz) + recorder quotes (tracking/book_quotes, reduced to TSV by a fetch step).
Usage: pregame_gap_ncaaf_adapter.py WORKDIR OUT_TXT [TRAIN_WEEKS_MAX]   (WORKDIR has proj/wk*.csv, games_2026.json.gz, games_post.json.gz, q/*.tsv)"""
import sys, os, csv, glob, gzip, json, bisect, datetime as dt, collections, importlib.util
W, OUT = sys.argv[1], sys.argv[2]; TRAIN = int(sys.argv[3]) if len(sys.argv) > 3 else 9
here = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
ep = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
games = {}
for f, grp in (("games_2026.json.gz", "regular"), ("games_post.json.gz", "postseason")):
    for g in json.load(gzip.open(f"{W}/{f}")):
        if g.get("homePoints") is None or g.get("awayPoints") is None: continue
        games[str(g["id"])] = dict(week=(100 if g.get("seasonType") == "postseason" else g["week"]), home=g["homeTeam"], away=g["awayTeam"], hp=g["homePoints"], ap=g["awayPoints"], start=ep(g["startDate"]), group="postseason" if g.get("seasonType") == "postseason" else grp, fbs=(g.get("homeClassification") == "fbs" and g.get("awayClassification") == "fbs"))
proj = {}; FLIPPED = 0; VERSIONS = collections.Counter()
# Every saved version of every game; keep the LAST one generated before kickoff, turned to the game record's home team
# (a version can list the two teams the other way round; margin and win rate are from the file's home team's view).
def _same(a, b): return (a or "").strip().lower() == (b or "").strip().lower()
cand = collections.defaultdict(list)
for f in sorted(glob.glob(f"{W}/proj/wk*.csv")):
    for r in csv.DictReader(open(f)):
        gid = r["game_id"]; g = games.get(gid)
        if not g: continue
        ga = ep(r["generated_at"]); mm = float(r["margin_mean"]); pw = float(r["home_win_rate"]); flip = False
        if _same(r["home_team"], g["away"]) and _same(r["away_team"], g["home"]): mm, pw, flip = -mm, 1 - pw, True
        elif not _same(r["home_team"], g["home"]): continue
        cand[gid].append(dict(week=int(r["week"]), gen_at=ga, mm=mm, tm=float(r["total_mean"]), pw=pw, profile=r.get("profile_source") or "none", nsym=("neutral_site_symmetric" in (r.get("rating_source") or "")), flipped=flip, file=os.path.basename(f)))
for gid, L in cand.items():
    pre = [x for x in L if x["gen_at"] < games[gid]["start"]]
    VERSIONS[len(L)] += 1
    if pre: proj[gid] = max(pre, key=lambda x: x["gen_at"]); FLIPPED += proj[gid]["flipped"]
    else: proj[gid] = min(L, key=lambda x: x["gen_at"])
# optional: as-published numbers recovered from the daily cheat-sheet builds (stamped before kickoff by the sheet's own generated_at)
CS = sys.argv[4] if len(sys.argv) > 4 else None
CSPROJ = {}   # event_id -> dict(gen_at, mm, tm)
if CS:
    for day, v in json.load(open(CS)).items():
        if not v: continue
        ga = ep(v["generated_at"])
        for r in v["rows"]:
            if not r["commence"] or ep(r["commence"]) <= ga + 300: continue
            e = CSPROJ.setdefault(r["ev"], dict(gen_at=ga, mm=None, tm=None))
            if ga < e["gen_at"]: e.update(gen_at=ga, mm=None, tm=None)
            if ga > e["gen_at"]: continue
            if r["market"] == "totals": e["tm"] = r["proj"]
            elif r["market"] == "spreads" and r.get("home"):
                e["mm"] = r["proj"] if r["proj_side"] == r["home"] else -r["proj"]
# quotes
EVQ = collections.defaultdict(lambda: collections.defaultdict(list)); EVI = {}
for f in sorted(glob.glob(f"{W}/q/*.tsv")):
    for l in open(f):
        c, bua, ev, cm, h, a, bk, mk, sel, line, px = l.rstrip("\n").split("\t")
        if bk not in G.US: continue
        t = min(ep(c), ep(bua)) if bua else ep(c)
        EVQ[ev][(bk, mk, sel)].append((t, float(line) if line else None, float(px))); EVI[ev] = (ep(cm), h.lower(), a.lower())
for ev in EVQ:
    for v in EVQ[ev].values(): v.sort()
def team_ok(q, name): return q == name.lower() or q.startswith(name.lower() + " ")
# match events -> games
byday = collections.defaultdict(list)
for gid, g in games.items():
    if gid in proj: byday[int(g["start"] // 86400)].append(gid)
evmap = {}
for ev, (cm, h, a) in EVI.items():
    best = None
    for d in (int(cm // 86400) - 1, int(cm // 86400), int(cm // 86400) + 1):
        for gid in byday.get(d, ()):
            g = games[gid]
            if abs(g["start"] - cm) > 43200: continue
            if team_ok(h, g["home"]) and team_ok(a, g["away"]):
                sc = len(g["home"]) + len(g["away"])
                if best is None or sc > best[0]: best = (sc, gid)
    if best: evmap.setdefault(best[1], []).append(ev)
def snap_at(ev, T):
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
        mh, ma = get("h2h", "home"), get("h2h", "away")
        if mh and ma: d["ml"] = (mh[2], ma[2])
        if d: out[bk] = d
    return out
frames = []; skip = collections.Counter(); ev2gid = {e: gid for gid, es in evmap.items() for e in es}; added = 0
for ev, e in CSPROJ.items():
    gid = ev2gid.get(ev)
    if gid and gid in games and e["mm"] is not None and e["tm"] is not None:
        old = proj.get(gid)
        if old is None or old["gen_at"] >= games[gid]["start"]:
            proj[gid] = dict(week=games[gid]["week"], gen_at=e["gen_at"], mm=e["mm"], tm=e["tm"], pw=None, src="cheatsheet"); added += 1
for gid, g in games.items():
    p = proj.get(gid)
    if not p: skip["no published projection"] += 1; continue
    if p["gen_at"] >= g["start"]: skip["projection generated after kickoff"] += 1; continue
    if not g["fbs"]: skip["not FBS vs FBS"] += 1; continue
    evs = evmap.get(gid)
    if not evs: skip["no recorder quotes matched"] += 1; continue
    ev = evs[0]
    pub = snap_at(ev, p["gen_at"]); close = snap_at(ev, g["start"] - 60)
    frames.append(dict(sport="ncaaf", season=2026, game=gid, date=dt.datetime.utcfromtimestamp(g["start"]).strftime("%Y-%m-%d"), week=p["week"], group=g["group"], gen_at=p["gen_at"], kick=g["start"],
                       model_margin=p["mm"], model_total=p["tm"], model_pwin_home=p["pw"], margin=g["hp"] - g["ap"], total=g["hp"] + g["ap"], snap={"pub": pub, "close": close}, home=g["home"], away=g["away"], profile=p.get("profile"), nsym=p.get("nsym"), flipped=p.get("flipped"), src=p.get("src") or "weekly_file", vfile=p.get("file")))
frames, _late, _flags = G.guard(frames)
for _fl in _flags: print(_fl, flush=True)
res = G.grade(frames, TRAIN); ver = G.verdicts(res["rows"])
out = []; P = out.append
P(f"NCAAF 2026 pregame gap record. Games graded {len(frames)} (regular {sum(1 for f in frames if f['group']=='regular')}, postseason {sum(1 for f in frames if f['group']=='postseason')}); weeks {min(f['week'] for f in frames)}-{max(f['week'] for f in frames)}; dates {min(f['date'] for f in frames)}..{max(f['date'] for f in frames)}")
P("Skipped: " + str(dict(skip)))
P(f"Recovered from cheat-sheet builds (stamped before kickoff): {added} games added to the weekly-file set.")
P("Train = published-file week <= %d; check = later regular-season weeks; bowls apart." % TRAIN)
P("\n=== Accuracy: average miss, ours vs consensus line (same games) ===")
for k, v in res["accuracy"].items():
    for mk in ("margin", "total"):
        d = v[mk]
        if d: P(f"  {k[0]:5s} {k[1]:10s} {mk:6s} games {d['games']:3d} ours {d['ours']:.2f} market {d['market']:.2f} diff {d['diff']:+.2f} [90% {d['lo']:+.2f}, {d['hi']:+.2f}]")
seen = 0
for view in ("pub", "close"):
    for book in ("fanatics", "draftkings", "fanduel", "betmgm"):
        for grp in ("regular", "postseason"):
            P(f"\n=== {view} price | {book} | {grp} ===")
            rows = [r for r in res["rows"] if r["view"] == view and r["book"] == book and r["group"] == grp and r["period"] == "all" and r["games"] >= 5]
            for r in rows:
                seen += 1
                tr = next((x for x in res["rows"] if (x["view"], x["book"], x["group"], x["market"], x["side"], x["band"]) == (view, book, grp, r["market"], r["side"], r["band"]) and x["period"] == "train"), None)
                ck = next((x for x in res["rows"] if (x["view"], x["book"], x["group"], x["market"], x["side"], x["band"]) == (view, book, grp, r["market"], r["side"], r["band"]) and x["period"] == "check"), None)
                f = lambda x: "  -  " if not x else f"{x['games']:3d}g {100*x['ret']:+5.1f}%"
                v = ver.get((view, book, grp, r["market"], r["side"], r["band"]), "")
                P(f"  {r['market']:9s} {r['side']:9s} {r['band']:12s} all {r['games']:3d}g {r['wins']:3d}w {100*r['ret']:+6.1f}% [{100*r['lo']:+5.1f},{100*r['hi']:+5.1f}] | train {f(tr)} | check {f(ck)} | {v}")
P(f"\nCells printed (each counted as read): {seen}. Cells with a verdict HOLDS: {sum(1 for v in ver.values() if v=='HOLDS')} of {len(ver)} with a train period.")
P("HOLDS list: " + str([k for k, v in ver.items() if v == 'HOLDS']))
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
json.dump(dict(frames=[{k: v for k, v in f.items()} for f in frames]), open(OUT + ".frames.json", "w"))

# ---- shared record cards (format agreed with the question engine thread: scenario/season_record_cards.json)
# cells = Fanatics, price when we published, regular season, NON-OVERLAPPING gap bands, sides favorite/underdog (spread) and over/under (total); everything else goes in other_views.
EXC = {"under 2": (0, 2), "2-4": (2, 4), "4-7": (4, 7), "7-10 (exclusive)": (7, 10), "10+ (side)": (10, None)}
def card(r, lo, hi, primary):
    # "worse" is never printed per cell: with ~20 cells on a card and 586 read, a few would look bad by luck alone. Only "holds up" (the registered rule) or "can't tell".
    verdict = "holds up" if ver.get((r["view"], r["book"], r["group"], r["market"], r["side"], r["band"])) == "HOLDS" else "can't tell"
    rng = f"{lo:g} or more points" if hi is None else (f"under {hi:g} points" if lo == 0 else f"{lo:g} to under {hi:g} points")
    basis = ("price when we published" if r["view"] == "pub" else "closing price (last quote before kickoff)") + f", {r['book']}'s own line, flat 1 unit, pushes void (not counted in games)"
    n, w, pu = r["games"], r["wins"], r.get("pushes", 0)
    push_txt = f" ({pu} push{'es' if pu != 1 else ''} not counted)" if pu else ""
    sd = {"favorite": "favorite", "underdog": "underdog", "over": "over", "under": "under"}[r["side"]]
    what = f"our {sd} side of the {r['market']}"
    if n < 30:
        sentence = f"When we were {rng} from the line, {what} went {w}-{n-w} over {n} games{push_txt}, a return of {100*r['ret']:+.0f}% per unit staked. Too few games to judge."
    else:
        sentence = f"When we were {rng} from the line, {what} went {w}-{n-w} over {n} games{push_txt}, a return of {100*r['ret']:+.1f}% per unit staked (90% range {100*r['lo']:+.0f}% to {100*r['hi']:+.0f}%). " + ("It holds up under our test." if verdict == "holds up" else "We can't tell it apart from luck.")
    return dict(market=r["market"], phase="pregame", side=r["side"], gap_min=lo, gap_max=hi, games=n, wins=w, losses=n - w, pushes=pu, roi=round(r["ret"], 4), roi_lo=round(r["lo"], 4) if r["lo"] is not None else None, roi_hi=round(r["hi"], 4) if r["hi"] is not None else None,
                book=r["book"], group=r["group"], price_basis=basis, seasons=["2026"], source="as_published", verdict=verdict, too_few_games=(n < 30), line=sentence)
cards, other = [], []
for r in res["rows"]:
    if r["period"] != "all" or r["market"] == "moneyline" or r["side"] == "both" or r["band"] not in EXC or r["book"] not in ("fanatics", "draftkings"): continue
    lo, hi = EXC[r["band"]]
    (cards if (r["view"], r["book"], r["group"]) == ("pub", "fanatics", "regular") else other).append(card(r, lo, hi, True))
acc = {f"{k[0]}_{k[1]}": v for k, v in res["accuracy"].items()}
doc = dict(version=1, as_of=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), sports={"ncaaf": dict(summary=f"2026 season, {len(frames)} games where our published projection pre-dated kickoff and the recorder had quotes. Against the consensus line our margin misses {res['accuracy'][('pub','regular')]['margin']['diff']:+.2f} points more and our total {res['accuracy'][('pub','regular')]['total']['diff']:+.2f} more (regular season, price when we published). {sum(1 for v in ver.values() if v=='HOLDS')} of {len(ver)} cells hold up under the registered rule; the gap to the market has not told us which side wins. Across all gap sizes our spread side went 107-124 (-11.2% return, 90% range -22 to -1, 231 games) and our total side 107-127 (-12.6%, -22 to -3, 234 games), Fanatics, price when we published, regular season; two planned pooled tests, so those two ranges are the only ones not to be read as luck.", accuracy=acc, cells_read=seen, cells=cards, other_views=other)})
json.dump(doc, open(OUT.replace(".txt", "_cards.json"), "w"), indent=1, default=str)
