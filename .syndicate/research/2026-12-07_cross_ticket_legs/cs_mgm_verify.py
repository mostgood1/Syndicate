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

leg_stat = collections.Counter()
ages = []
rows = []
for xid, (day, T, t, r) in tickets.items():
    worst = "fresh30"
    for leg in t["legs"]:
        if leg.get("kind") != "prop":
            leg_stat["not_prop_unchecked"] += 1
            worst = "unchecked" if worst in ("fresh30", "fresh120") else worst
            continue
        qs = quotes(leg["sport"], day).get((str(leg["event_id"]), pk(leg.get("player")), str(leg.get("market")), str(leg.get("side")).lower()), [])
        start = ts(leg.get("commence_time"))
        exact = [q for q in qs if q[2] == leg.get("line") and q[3] == leg.get("price") and (start is None or q[0] <= start)]
        if not qs:
            st = "no_betmgm_quote"
        elif not exact:
            st = "price_never_quoted"
        else:
            before = [q for q in qs if q[0] <= T]
            last = before[-1] if before else None
            if last is None:
                st = "quoted_only_after_build"
            elif last[2] != leg.get("line") or last[3] != leg.get("price"):
                st = "moved_by_build"
            else:
                age = (T - last[0]).total_seconds() / 60
                ages.append(age)
                st = "fresh30" if age <= 30 else "fresh120" if age <= 120 else "old"
        leg_stat[st] += 1
        order = ["fresh30", "fresh120", "unchecked", "old", "moved_by_build", "quoted_only_after_build", "price_never_quoted", "no_betmgm_quote"]
        if order.index(st) > order.index(worst):
            worst = st
    rows.append((worst, r["status"], float(r.get("units") or 0), t["p_joint"], t["decimal"], day))

def summ(sel, name):
    n = len(sel)
    if not n:
        print(f"{name:40s} n=0"); return
    w = sum(1 for s in sel if s[1] == "won"); u = sum(s[2] for s in sel)
    pj = sum(s[3] for s in sel) / n
    print(f"{name:40s} n={n:4d} days={len({s[5] for s in sel}):3d} won {100*w/n:5.1f}% vs p_joint {100*pj:5.1f}%  ROI {100*u/n:+6.1f}%")

print("graded BetMGM value tickets:", len(rows))
print("legs by status:", dict(leg_stat))
if ages:
    ages.sort(); print("fresh-leg quote age at build (min): p50 %.1f p90 %.1f max %.1f" % (ages[len(ages)//2], ages[int(len(ages)*.9)], ages[-1]))
summ(rows, "ALL")
summ([r for r in rows if r[0] == "fresh30"], "every leg on offer, quoted <=30 min")
summ([r for r in rows if r[0] in ("fresh30", "fresh120")], "every leg on offer, quoted <=120 min")
summ([r for r in rows if r[0] in ("fresh30", "fresh120", "unchecked")], "<=120 min or game-line leg unchecked")
summ([r for r in rows if r[0] not in ("fresh30", "fresh120", "unchecked")], "any leg NOT verified")
for k in ("old", "moved_by_build", "quoted_only_after_build", "price_never_quoted", "no_betmgm_quote"):
    summ([r for r in rows if r[0] == k], f"  worst leg = {k}")
