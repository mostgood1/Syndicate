"""Adapter for basketball (NBA, men's college) using as-published numbers recovered from the daily cheat-sheet builds (stamped before kickoff), the recorder quote log and ESPN finals.
Usage: pregame_gap_cs_adapter.py SPORT CS_JSON FINALS_JSON QUOTES_GLOB OUT_TXT TRAIN_LAST_MMDD [LAST_DATE]
FINALS_JSON: {espn_id: {d, h, a, hs, as_}} ; QUOTES_GLOB: recorder files (jsonl.gz) for the sport. Prereg: amendments 1 and 3."""
import sys, os, json, gzip, glob, bisect, datetime as dt, collections, importlib.util, statistics
SPORT, CS, FIN, QG, OUT, TRAIN_ARG = sys.argv[1:7]
TRAIN = int(TRAIN_ARG)
LAST = sys.argv[7] if len(sys.argv) > 7 else "2027-01-02"
here = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
G.NEED = int(os.environ.get("GAP_NEED", G.NEED))
G.SCALE_TOTAL = float(os.environ.get("GAP_SCALE_TOTAL", G.SCALE_TOTAL))   # thin markets (women's college): set GAP_NEED=1 and say so
ep = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
fin = json.load(open(FIN))
import re
_SPECIAL = {"grand canyon antelopes": "grand canyon lopes", "umkc kangaroos": "kansas city roos", "albany great danes": "ualbany great danes", "loyola (chi) ramblers": "loyola chicago ramblers", "loyola (md) greyhounds": "loyola maryland greyhounds", "st. thomas (mn) tommies": "st. thomas tommies", "sam houston state bearkats": "sam houston bearkats", "nicholls state colonels": "nicholls colonels", "boston univ. terriers": "boston university terriers", "gardner-webb bulldogs": "gardner-webb runnin bulldogs", "appalachian state mountaineers": "app state mountaineers", "long beach state 49ers": "long beach state beach", "florida int'l golden panthers": "florida international panthers", "n colorado bears": "northern colorado bears"}
def norm(n):
    n = (n or "").lower().strip(); n = re.sub(r"\bcsu\b", "cal state", n); n = re.sub(r"\but-", "ut ", n); n = re.sub(r"\bst\b(?!\.)", "state", n)
    return _SPECIAL.get(n, n)
fin_by = collections.defaultdict(list)
for k, v in fin.items():
    if v.get("hs") is None: continue
    fin_by[(norm(v["h"]), norm(v["a"]))].append(dict(v, id=k, t=ep(v["d"] if "T" in v["d"] else v["d"] + "T12:00:00Z")))
stamped = {}
for day, v in json.load(open(CS)).items():
    if not v: continue
    ga = ep(v["generated_at"])
    for r in v["rows"]:
        if not r["commence"] or ep(r["commence"]) <= ga + 300: continue
        e = stamped.setdefault(r["ev"], dict(gen_at=ga, mm=None, tm=None, commence=ep(r["commence"]), home=r["home"], away=r["away"]))
        if ga > e["gen_at"]: e.update(gen_at=ga, mm=None, tm=None)   # keep the LAST sheet built before kickoff (rule of 2027-01-01)
        if ga < e["gen_at"]: continue
        if r["market"] == "totals": e["tm"] = r["proj"]
        elif r["market"] == "spreads" and r.get("home") and not os.environ.get("NO_SPREAD"): e["mm"] = r["proj"] if r["proj_side"] == r["home"] else -r["proj"]   # NO_SPREAD=1 for hockey (puck line is +-1.5)
PWCS = {}   # event id -> (sheet time, home win probability) from the cheat sheet's own moneyline rows (stamped); last sheet built before kickoff
if os.environ.get("CS_H2H"):
    for _day, _v in json.load(open(os.environ["CS_H2H"])).items():
        if not _v: continue
        _ga = ep(_v["generated_at"])
        for _r in _v["rows"]:
            if not _r.get("commence") or ep(_r["commence"]) <= _ga + 300: continue
            _p = _r["p_model"] if _r["side"] == "home" else 1 - _r["p_model"]
            if _r["ev"] not in PWCS or _ga >= PWCS[_r["ev"]][0]: PWCS[_r["ev"]] = (_ga, _p)
PW = {}
if os.environ.get("PRED_DIR"):
    import csv
    _fld = os.environ.get("PWIN_FIELD", "p_home_ml")
    for _p in glob.glob(os.path.join(os.environ["PRED_DIR"], "20*.csv")):
        for _r in csv.DictReader(open(_p)):
            try: PW[(_r["date"], _r["home"], _r["away"])] = float(_r[_fld])
            except (KeyError, ValueError, TypeError): pass
EVQ = collections.defaultdict(lambda: collections.defaultdict(list))
want = set(stamped)
for f in sorted(glob.glob(QG)):
    op = gzip.open if f.endswith(".gz") else open
    for l in op(f, "rt"):
        try: r = json.loads(l)
        except ValueError: continue
        if r.get("event_id") not in want or r.get("segment") != "full" or r.get("market") not in ("h2h", "spreads", "totals") or r.get("bookmaker") not in G.US: continue
        c = r["captured_at"]; b = r.get("book_updated_at")
        t = min(ep(c), ep(b)) if b else ep(c)
        EVQ[r["event_id"]][(r["bookmaker"], r["market"], r["selection"])].append((t, r.get("line"), float(r["price"])))
for ev in EVQ:
    for v in EVQ[ev].values(): v.sort()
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
        mh, ma = get("h2h", "home"), get("h2h", "away")
        if mh and ma: d["ml"] = (mh[2], ma[2])
        if d: out[bk] = d
    return out
frames = []; skip = collections.Counter()
for ev, e in stamped.items():
    if e["mm"] is None and e["tm"] is None: skip["stamped but no projection row"] += 1; continue
    date = dt.datetime.fromtimestamp(e["commence"] - 6 * 3600, dt.timezone.utc).strftime("%Y-%m-%d")
    if date > LAST: skip["after the held-back date"] += 1; continue
    c = [x for x in fin_by.get((norm(e["home"]), norm(e["away"])), []) if abs(x["t"] - e["commence"]) < 2 * 86400]
    if not c: skip["no final matched"] += 1; continue
    x = c[0]
    if ev not in EVQ: skip["no recorder quotes"] += 1; continue
    md = int(date[5:7]) * 100 + int(date[8:10]) + (1200 if date[5:7] == "01" else 0)
    frames.append(dict(sport=SPORT, season=2026, game=ev, date=date, week=md, group="regular", gen_at=e["gen_at"], kick=e["commence"], model_margin=e["mm"], model_total=e["tm"], model_pwin_home=(PWCS.get(ev, (None, None))[1] if PWCS else PW.get((date, e["home"], e["away"]))), margin=x["hs"] - x["as_"], total=x["hs"] + x["as_"],
                       snap={"pub": snap(ev, e["gen_at"]), "close": snap(ev, e["commence"] - 60)}, home=e["home"], away=e["away"]))
# situation tags from the finals feed (rest days, favourite size, total size, month)
played = collections.defaultdict(list)
for v in fin.values():
    if v.get("hs") is None: continue
    t = ep(v["d"] if "T" in v["d"] else v["d"] + "T12:00:00Z")
    played[v["h"].lower()].append(t); played[v["a"].lower()].append(t)
def rest_days(team, kick):
    prev = [t for t in played.get((team or "").lower(), []) if t < kick - 6 * 3600]
    return (kick - max(prev)) / 86400 if prev else None
for f_ in frames:
    hr, ar = rest_days(f_["home"], f_["kick"]), rest_days(f_["away"], f_["kick"])
    def b2b(x): return x is not None and x <= 1.5
    cl = G.consensus(f_["snap"].get("pub") or {}, "spread"); ct = G.consensus(f_["snap"].get("pub") or {}, "total")
    f_["tags"] = {"rest": "both on a back-to-back" if b2b(hr) and b2b(ar) else ("home on a back-to-back" if b2b(hr) else ("road team on a back-to-back" if b2b(ar) else "neither on a back-to-back")),
                  "favorite size": None if cl is None else ("under 3" if abs(cl) < 3 else ("3 to under 7" if abs(cl) < 7 else ("7 to under 12" if abs(cl) < 12 else "12 or more"))),
                                    "month": f_["date"][:7]}
    f_["tags"] = {k: v for k, v in f_["tags"].items() if v}
json.dump(frames, open(OUT.replace(".txt", ".frames.json"), "w"))
frames, _late, _flags = G.guard(frames)
for _fl in _flags: print(_fl, flush=True)
res = G.grade(frames, TRAIN); ver = G.verdicts(res["rows"])
out = []; P = out.append
P(f"{SPORT} 2026-27 pregame gap record from as-published numbers stamped before kickoff. Games graded {len(frames)}; dates {min(f['date'] for f in frames)}..{max(f['date'] for f in frames)}; train = date up to {TRAIN//100}-{TRAIN%100:02d}, check = later (up to {LAST}).")
P("Skipped: " + str(dict(skip)))
def slope(x, y):
    mx, my = statistics.mean(x), statistics.mean(y); sxx = sum((a - mx) ** 2 for a in x); return sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx if sxx else 0.0
import random
def sci(x, y, n=1000):
    r = random.Random(20270101); m = len(x); xs = []
    for _ in range(n):
        ix = [r.randrange(m) for _ in range(m)]; xs.append(slope([x[i] for i in ix], [y[i] for i in ix]))
    xs.sort(); return xs[int(.05 * n)], xs[int(.95 * n)]
P("\n== Does our projection add anything once you know the line? slope of (actual - line) on (ours - line); 0 = nothing, 1 = we are right ==")
for nm, a, b in (("margin", "model_margin", "margin"), ("total", "model_total", "total")):
    xs, ys = [], []
    for f_ in frames:
        sn = f_["snap"].get("pub") or {}; cs_ = G.consensus(sn, "spread" if nm == "margin" else "total")
        if cs_ is None or f_.get(a) is None: continue
        line = -cs_ if nm == "margin" else cs_
        xs.append(f_[a] - line); ys.append(f_[b] - line)
    if len(xs) >= 20:
        lo, hi = sci(xs, ys); P(f"  {nm}: n {len(xs)} slope {slope(xs, ys):+.2f} [90% {lo:+.2f}, {hi:+.2f}]")
P("\n== Weakest spots: our miss minus the line's miss, by situation (points; n games; ranked by points x games) ==")
weak = []
for tg in ("rest", "favorite size", "month"):
    for v in sorted({f_["tags"].get(tg) for f_ in frames if f_["tags"].get(tg)}):
        for mk, a, b in (("margin", "model_margin", "margin"), ("total", "model_total", "total")):
            d = []
            for f_ in frames:
                if f_["tags"].get(tg) != v: continue
                sn = f_["snap"].get("pub") or {}; cs_ = G.consensus(sn, "spread" if mk == "margin" else "total")
                if cs_ is None or f_.get(a) is None: continue
                line = -cs_ if mk == "margin" else cs_
                d.append(abs(f_[a] - f_[b]) - abs(line - f_[b]))
            if len(d) >= 30: weak.append((statistics.mean(d) * len(d), tg, v, mk, len(d), statistics.mean(d), G.boot(d)))
for sc, tg, v, mk, n, m, ci in sorted(weak, reverse=True)[:12]:
    P(f"  {tg:14s} {v:28s} {mk:6s} {n:4d}g  {m:+.2f} points worse than the line [{ci[0]:+.2f}, {ci[1]:+.2f}]")
P(f"  (splits read for this list: {len(weak)})")
for k, v in res["accuracy"].items():
    for mk in ("margin", "total"):
        d = v[mk]
        if d and k[1] == "regular": P(f"  accuracy {k[0]:5s} {mk:6s} games {d['games']:4d} ours {d['ours']:.2f} line {d['market']:.2f} diff {d['diff']:+.2f} [90% {d['lo']:+.2f}, {d['hi']:+.2f}]")
seen = 0
for view in ("pub", "close"):
    for book in ("fanatics", "draftkings", "fanduel", "betmgm"):
        P(f"\n=== {view} price | {book} ===")
        for r in res["rows"]:
            if (r["view"], r["book"], r["group"], r["period"]) != (view, book, "regular", "all") or r["games"] < 10 or r["market"] == "moneyline": continue
            seen += 1
            tr = next((x for x in res["rows"] if (x["view"], x["book"], x["group"], x["market"], x["side"], x["band"], x["period"]) == (view, book, "regular", r["market"], r["side"], r["band"], "train")), None)
            ck = next((x for x in res["rows"] if (x["view"], x["book"], x["group"], x["market"], x["side"], x["band"], x["period"]) == (view, book, "regular", r["market"], r["side"], r["band"], "check")), None)
            fm = lambda x: "  -  " if not x else f"{x['games']:4d}g {100*x['ret']:+5.1f}%"
            P(f"  {r['market']:7s} {r['side']:9s} {r['band']:17s} all {r['games']:4d}g {r['wins']:4d}w {100*r['ret']:+6.1f}% [{100*r['lo']:+5.1f},{100*r['hi']:+5.1f}] | train {fm(tr)} | check {fm(ck)} | {ver.get((view, book, 'regular', r['market'], r['side'], r['band']), '')}")
P(f"\nCells printed: {seen}. HOLDS: {[k for k, v in ver.items() if v == 'HOLDS']} (of {len(ver)} with a train period).")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
cards = G.card_cells(res, ver, "pub", "fanatics", "regular", ["2026-27"], "as_published", "fanatics")
other = G.card_cells(res, ver, "close", "fanatics", "regular", ["2026-27"], "as_published", "fanatics") + G.card_cells(res, ver, "pub", "draftkings", "regular", ["2026-27"], "as_published", "draftkings") + G.card_cells(res, ver, "close", "draftkings", "regular", ["2026-27"], "as_published", "draftkings")
json.dump(dict(cells=cards, other_views=other, cells_read=seen, games=len(frames)), open(OUT.replace(".txt", "_cards.json"), "w"), indent=1)
