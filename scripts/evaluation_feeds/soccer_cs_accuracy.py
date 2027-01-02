"""Soccer (and any cheat-sheet sport with only a spread row): how far our stamped goal-margin is from the result, against the sheet's own handicap line.
usage: soccer_cs_accuracy.py CS_JSON OUT_TXT [LAST_DATE]   (fetches ESPN all-soccer scoreboards per day; cache soccer_finals.json in cwd)
Market margin = minus the home handicap line on the last sheet built before kickoff (one book's line, not a consensus; quarter lines are an average of two half steps).
Guard: only sheets stamped before kickoff. No betting return is computed (no de-vigged price here)."""
import sys, json, os, re, datetime as dt, difflib, unicodedata, random, statistics as S, collections, urllib.request
CS, OUT = sys.argv[1:3]; LAST = sys.argv[3] if len(sys.argv) > 3 else "9999-99-99"
ep = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
cs = json.load(open(CS)); days = sorted(k for k, v in cs.items() if v and k <= LAST)
cache = json.load(open("soccer_finals.json")) if os.path.exists("soccer_finals.json") else {}
def board(day):
    if day in cache: return cache[day]
    try: ev = json.load(urllib.request.urlopen(f"https://site.api.espn.com/apis/site/v2/sports/soccer/all/scoreboard?dates={day}&limit=400", timeout=40))["events"]
    except Exception: return None
    out = []
    for e in ev:
        c = e["competitions"][0]["competitors"]; h = [x for x in c if x["homeAway"] == "home"][0]; a = [x for x in c if x["homeAway"] == "away"][0]
        out.append(dict(h=h["team"]["displayName"], a=a["team"]["displayName"], hs=int(h["score"]) if h.get("score") not in (None, "") else None, as_=int(a["score"]) if a.get("score") not in (None, "") else None, done=e["status"]["type"]["completed"], t=e["date"]))
    cache[day] = out; return out
def norm(n):
    n = unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r"\b(fc|cf|afc|sc|ac|as|ssc|us|1\.|club|de|calcio)\b", " ", n); return re.sub(r"[^a-z0-9 ]", " ", n).split()
def sim(a, b):
    A, B = " ".join(sorted(norm(a))), " ".join(sorted(norm(b))); return max(difflib.SequenceMatcher(None, A, B).ratio(), 1.0 if (set(norm(a)) <= set(norm(b)) or set(norm(b)) <= set(norm(a))) and norm(a) and norm(b) else 0)
ev = {}
for d in days:
    v = cs[d]; ga = ep(v["generated_at"])
    for r in v["rows"]:
        if r["market"] != "spreads" or r.get("side") != "home" or not r.get("commence") or ep(r["commence"]) <= ga + 300: continue
        e = ev.get(r["ev"])
        if e is None or ga >= e["ga"]: ev[r["ev"]] = dict(ga=ga, mm=r["proj"] if r.get("proj_side") in (None, "home") else -r["proj"], L=r["line"], kick=ep(r["commence"]), home=r["home"], away=r["away"], day=r["commence"][:10])
fr = []; unm = 0
for k, e in ev.items():
    best = None
    for off in (0, -1, 1):
        day = (dt.date.fromisoformat(e["day"]) + dt.timedelta(days=off)).strftime("%Y%m%d"); b = board(day)
        for x in b or []:
            if not x["done"] or x["hs"] is None: continue
            s = min(sim(e["home"], x["h"]), sim(e["away"], x["a"]))
            if best is None or s > best[0]: best = (s, x)
    if not best or best[0] < .6: unm += 1; continue
    x = best[1]; fr.append(dict(id=k, day=e["day"], home=e["home"], away=e["away"], mm=e["mm"], L=e["L"], margin=x["hs"] - x["as_"], lead=(e["kick"] - e["ga"]) / 3600))
json.dump(cache, open("soccer_finals.json", "w"))
random.seed(1)
def boot(v, f):
    m = sorted(f([random.choice(v) for _ in v]) for _ in range(1000)); return m[50], m[950]
out = []; P = out.append
P(f"Soccer, sheet-stamped goal margin vs the sheet's handicap line. {len(ev)} events stamped before kickoff, {len(fr)} matched to a final, {unm} unmatched. Dates {days[0]}..{days[-1]}.")
P(f"Hours between the sheet and kickoff: min {min(f['lead'] for f in fr):.1f}, median {S.median(f['lead'] for f in fr):.1f}, max {max(f['lead'] for f in fr):.1f}")
def slope(v):
    x = [f["mm"] + f["L"] for f in v]; y = [f["margin"] + f["L"] for f in v]; mx, my = S.mean(x), S.mean(y)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / sum((a - mx) ** 2 for a in x)
def rep(lab, v):
    if len(v) < 15: P(f"  {lab:32s} {len(v):4d} too few"); return
    d = [abs(f["margin"] - f["mm"]) - abs(f["margin"] + f["L"]) for f in v]; lo, hi = boot(d, S.mean)
    s = slope(v); sl, sh = boot(v, slope)
    P(f"  {lab:32s} {len(v):4d} g  our miss {S.mean(abs(f['margin']-f['mm']) for f in v):.2f} line miss {S.mean(abs(f['margin']+f['L']) for f in v):.2f} ours worse by {S.mean(d):+.3f} [{lo:+.3f},{hi:+.3f}]  slope {s:+.2f} [{sl:+.2f},{sh:+.2f}]  signed ours-final {S.mean(f['mm']-f['margin'] for f in v):+.2f} line-final {S.mean(-f['L']-f['margin'] for f in v):+.2f}")
P("\nAll, then by month, our lean, and gap size (splits looked at are counted at the bottom).")
n = 0
rep("all", fr); n += 1
for m in sorted({f["day"][:7] for f in fr}): rep("month " + m, [f for f in fr if f["day"][:7] == m]); n += 1
for lab, sel in (("we lean home (ours > line)", lambda f: f["mm"] + f["L"] > 0), ("we lean away", lambda f: f["mm"] + f["L"] <= 0), ("gap under 0.25 goals", lambda f: abs(f["mm"] + f["L"]) < .25), ("gap 0.25 to 0.5", lambda f: .25 <= abs(f["mm"] + f["L"]) < .5), ("gap 0.5+", lambda f: abs(f["mm"] + f["L"]) >= .5), ("line home favorite (L<0)", lambda f: f["L"] < 0), ("line home underdog (L>0)", lambda f: f["L"] > 0), ("line level (L=0)", lambda f: f["L"] == 0)):
    rep(lab, [f for f in fr if sel(f)]); n += 1
P(f"\nSplits looked at: {n}. A cell whose range crosses zero is not a finding.")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
