"""Re-grade the cheat sheets' BetMGM value cross-game tickets using only legs BetMGM verifiably offered.
Read-only. Run on the fleet: nice -n 19 python3 cs_mgm_verify.py ~/syndicate-prod/data"""
import collections, glob, gzip, json, os, re, sys
from datetime import datetime, timedelta, timezone

root = sys.argv[1]
def ts(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except Exception:
        return None
pk = lambda s: re.sub(r"[^a-z0-9]", "", str(s or "").lower())
def rd(p):
    op = gzip.open if p.endswith(".gz") else open
    with op(p, "rt", encoding="utf-8") as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                pass
qcache = {}
def quotes(sport, day):
    """betmgm prop quotes keyed (event, player, market, side) -> sorted [(captured, book_updated, line, price)]"""
    key = (sport, day)
    if key in qcache:
        return qcache[key]
    d0 = datetime.fromisoformat(day)
    out = collections.defaultdict(list)
    for k in range(-2, 2):
        stem = (d0 + timedelta(days=k)).date().isoformat()
        paths = glob.glob(f"{root}/{sport}_source/tracking/book_quotes/{stem}.jsonl*")
        if not paths:
            continue
        best = max(paths, key=os.path.getsize)  # plain vs gz: take the larger file (gz is smaller; prefer plain if both)
        if len(paths) > 1:
            best = [p for p in paths if not p.endswith(".gz")][0]
        for q in rd(best):
            if q.get("bookmaker") != "betmgm" or q.get("kind") != "prop":
                continue
            c = ts(q.get("captured_at"))
            if c is None:
                continue
            out[(str(q.get("event_id")), pk(q.get("player_name")), str(q.get("market")), str(q.get("selection") or "").lower())].append(
                (c, ts(q.get("book_updated_at")), q.get("line"), q.get("price")))
    for v in out.values():
        v.sort(key=lambda r: r[0])
    qcache[key] = out
    return out

tickets = {}
for p in sorted(glob.glob(f"{root}/cheatsheets_cross/*.json")):
    if p.endswith(".graded.json"):
        continue
    d = json.load(open(p))
    T = ts(d.get("generated_at"))
    g = {}
    gp = p[:-5] + ".graded.json"
    if os.path.exists(gp):
        g = json.load(open(gp)).get("tickets") or {}
    lists = list((d.get("kinds") or {}).get("value") or [])
    for kinds in (d.get("by_sport") or {}).values():
        lists += kinds.get("value") or []
    for t in lists:
        if t.get("book") != "betmgm" or t["xg_id"] in tickets:
            continue
        r = g.get(t["xg_id"]) or {}
        if r.get("status") not in ("won", "lost"):
            continue
        tickets[t["xg_id"]] = (d["date"], T, t, r)


def dec(a):
    a=float(a); return 1+a/100 if a>0 else 1+100/-a
res=collections.Counter(); out=[]
for xid,(day,T,t,r) in tickets.items():
    legs=t["legs"]; series=[]; ok=True
    for leg in legs:
        if leg.get("kind")!="prop": ok=False; break
        qs=quotes(leg["sport"],day).get((str(leg["event_id"]),pk(leg.get("player")),str(leg.get("market")),str(leg.get("side")).lower()),[])
        start=ts(leg.get("commence_time"))
        series.append([q for q in qs if start is None or q[0]<=start])
    if not ok: res["has_game_leg"]+=1; continue
    # (a) one moment <= T at which every leg's latest BetMGM quote is the ticket's line and price
    times=sorted({q[0] for s_ in series for q in s_ if q[0]<=T})
    def at(s_,tt):
        b=[q for q in s_ if q[0]<=tt]; return b[-1] if b else None
    co=None
    for tt in times:
        ls=[at(s_,tt) for s_ in series]
        if all(l and l[2]==leg.get("line") and l[3]==leg.get("price") and (tt-l[0]).total_seconds()<=7200 for l,leg in zip(ls,legs)):
            co=tt
    # (b) BetMGM's LAST pregame quote per leg at the same line
    last=[s_[-1] if s_ else None for s_ in series]
    same=all(l and l[2]==leg.get("line") for l,leg in zip(last,legs))
    units=float(r.get("units") or 0); won=r["status"]=="won"
    lu=None
    if same and r.get("legs") and len(r["legs"])==len(legs):
        # re-price at BetMGM's last pregame price; voided/push legs drop out
        d=1.0; lost=False
        for l,lg in zip(last,r["legs"]):
            if lg.get("result") in ("loss","lost","L"): lost=True
            elif lg.get("result") in ("win","won","W"): d*=dec(l[3])
        lu=-1.0 if lost else d-1
    out.append((co is not None,same,won,units,lu,t["p_joint"],day))
print("tickets",len(out),dict(res))
def summ(sel,name,key=3):
    n=len(sel)
    if not n: print(name,"n=0"); return
    u=sum(x[key] for x in sel); w=sum(x[2] for x in sel)
    print(f"{name:55s} n={n:4d} days={len({x[6] for x in sel}):3d} won {100*w/n:5.1f}% ROI {100*u/n:+6.1f}%")
summ(out,"ALL prop-only tickets at ticket price")
summ([x for x in out if x[0]],"all legs on offer together at one moment (quotes<=2h old)")
summ([x for x in out if not x[0]],"never all on offer together")
sel=[x for x in out if x[1] and x[4] is not None]
summ(sel,"same line still offered at BetMGM's last pregame quote: ticket price")
summ(sel,"  ... re-priced at BetMGM's LAST pregame price",key=4)
summ([x for x in out if not x[1]],"a leg's BetMGM line moved by game time")
import collections as C
print("leg results seen:",C.Counter(lg.get("result") for _,(_,_,_,r) in tickets.items() for lg in r.get("legs") or []))
