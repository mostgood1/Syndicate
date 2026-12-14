"""Read-only: NHL LIVE period totals -- a simple sim-lambda remaining-period price vs the in-play books.

For each in-play period-totals quote (book_quotes, captured while the game is live), the game state comes from
the live game-line ledger (state_period, state_clock_seconds = seconds LEFT in the period, score, live_state_as_of
<= captured_at and <= 90 s old). Model P(over L) = P(goals so far in that period + Poisson(lam_rem) > L), with
lam_rem = the frozen pregame period lambda (both clubs, `predictions_<date>.period_freeze.csv`) x clock/1200 for
the current period, or the full period lambda for a later period. Arm "scaled" multiplies by the pre-registered
period-level factors (1.060, 1.050, 1.000). Market = per-book de-vig over the two sides of the same snapshot,
median over books. Outcome = that period's goals from the landing file. One observation per (game, period, line,
state minute, score). Brier vs market, game bootstrap. Betting change: no.
"""
import collections, csv, glob, gzip, json, math, os, random, sys, datetime as dt
FLEET = "//wsl.localhost/Ubuntu-24.04/home/amyn/syndicate-prod/data/nhl_source"
LOCALQ = "C:/tmp/nhl_period_grade/root/nhl_source/tracking/book_quotes"
DATES = sys.argv[1:] or ["2026-12-08", "2026-12-09", "2026-12-10"]
SCALE = (1.060, 1.050, 1.000)
STRICT = os.environ.get("STRICT") == "1"
P = lambda s: dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
norm = lambda s: "".join(c for c in str(s or "").lower() if c.isalnum())


def quotes(d):
    for path in (f"{LOCALQ}/{d}.jsonl", f"{LOCALQ}/{d}.jsonl.gz", f"{FLEET}/tracking/book_quotes/{d}.jsonl", f"{FLEET}/tracking/book_quotes/{d}.jsonl.gz"):
        if os.path.exists(path):
            fh = gzip.open(path, "rt", encoding="utf-8") if path.endswith(".gz") else open(path, encoding="utf-8")
            for line in fh:
                if '"totals"' not in line or '"p' not in line: continue
                r = json.loads(line)
                if r.get("kind") == "game" and r.get("market") == "totals" and r.get("segment") in ("p1", "p2", "p3"):
                    yield r
            return


def amer(o):
    o = float(o); return 100 / (o + 100) if o > 0 else -o / (-o + 100)


landing = {}
for p in glob.glob(FLEET + "/data/ingestion_cache/landing_2026020[3-6]*.json"):
    try: d = json.load(open(p, encoding="utf-8"))
    except Exception: continue
    if d.get("gameState") not in ("OFF", "FINAL"): continue
    sc = (d.get("summary") or {}).get("scoring") or []
    if len(sc) < 3: continue
    h = d["homeTeam"]; name = ((h.get("placeName") or {}).get("default", "") + " " + (h.get("commonName") or {}).get("default", "")).strip()
    landing[(d["gameDate"], norm(name))] = [len(x.get("goals") or []) for x in sc[:3]]

obs = {}
skipped = collections.Counter()
for d in DATES:
    freeze = {}
    fz = f"{FLEET}/data/processed/predictions_{d}.period_freeze.csv"
    for r in csv.DictReader(open(fz, encoding="utf-8")):
        freeze[norm(r["home"])] = [float(r[f"period{i}_home_proj"]) + float(r[f"period{i}_away_proj"]) for i in (1, 2, 3)]
    states = collections.defaultdict(list)
    for d2 in (d, (dt.date.fromisoformat(d) + dt.timedelta(days=1)).isoformat()):
        lp = f"{FLEET}/data/live_gameline_ledger/live_gameline_ledger_{d2}.jsonl"
        if not os.path.exists(lp): continue
        for line in open(lp, encoding="utf-8"):
            r = json.loads(line)
            if r.get("segment") != "full" or r.get("state_period") is None or not r.get("live_state_as_of"): continue
            states[r["event_id"]].append((P(r["live_state_as_of"]), int(r["state_period"]), int(r["state_clock_seconds"]), int(r["state_home_score"]) + int(r["state_away_score"])))
    for v in states.values(): v.sort()
    snaps = collections.defaultdict(dict)
    for q in quotes(d):
        if P(q["captured_at"]) < P(q["commence_time"]): continue
        snaps[(q["event_id"], q["segment"], float(q["line"]), q["bookmaker"], q["captured_at"])][q["selection"]] = q
    fair = collections.defaultdict(list)
    for (ev, seg, line, bk, ts), sides in snaps.items():
        if "over" not in sides or "under" not in sides: continue
        o, u = amer(sides["over"]["price"]), amer(sides["under"]["price"])
        fair[(ev, seg, line, ts[:16])].append((o / (o + u), sides["over"]))
    for (ev, seg, line, minute), lst in fair.items():
        q = lst[0][1]; fp = sorted(x[0] for x in lst)[len(lst) // 2]
        cap = P(q["captured_at"])
        st = [s for s in states.get(ev, []) if s[0] <= cap and (cap - s[0]).total_seconds() <= 90]
        if not st: skipped["no_state"] += 1; continue
        _, per, clock, tot = st[-1]
        if STRICT:
            changed = [s0 for s0 in states[ev] if s0[0] <= cap and s0[3] != tot]
            first_at_tot = min((s0[0] for s0 in states[ev] if s0[3] == tot and s0[0] <= cap), default=cap)
            if (cap - first_at_tot).total_seconds() < 180: skipped["strict_recent_goal"] += 1; continue
        p = int(seg[1])
        if per > 3 or p < per: skipped["period_over"] += 1; continue
        hk = norm(q["home_team"])
        lam = freeze.get(hk)
        if lam is None: skipped["no_freeze"] += 1; continue
        gd = (P(q["commence_time"]) - dt.timedelta(hours=8)).date().isoformat()
        act = landing.get((gd, hk)) or landing.get(((P(q["commence_time"]) - dt.timedelta(hours=4)).date().isoformat(), hk))
        if act is None: skipped["no_final"] += 1; continue
        before = sum(act[: per - 1])
        so_far = (tot - before) if p == per else 0
        if so_far < 0: skipped["score_mismatch"] += 1; continue
        frac = clock / 1200 if p == per else 1.0
        y = act[p - 1]
        if y == line: continue
        key = (ev, seg, line, per, clock // 60, tot)
        if key in obs: continue
        def pov(lr):
            need = math.floor(line) - so_far
            if need < 0: return 1.0
            return 1 - sum(math.exp(-lr) * lr ** i / math.factorial(i) for i in range(need + 1))
        obs[key] = {"ev": ev, "d": d, "seg": seg, "cur": p == per, "line": line, "fp": fp, "mp": pov(lam[p - 1] * frac),
                    "ms": pov(lam[p - 1] * SCALE[p - 1] * frac), "y": 1 if y > line else 0, "so_far": so_far, "frac": frac}

v = list(obs.values())
print("obs", len(v), "games", len({x["ev"] for x in v}), "skipped", dict(skipped))


def boot(S, a, b):
    by = collections.defaultdict(list)
    for x in S: by[x["ev"]].append(x)
    gs = list(by); rng = random.Random(7)
    f = lambda T: sum((x[a] - x["y"]) ** 2 - (x[b] - x["y"]) ** 2 for x in T) / len(T)
    vals = sorted(f([x for g in rng.choices(gs, k=len(gs)) for x in by[g]]) for _ in range(2000))
    return f(S), vals[50], vals[1949], len(gs)


for nm, sel in (("all", lambda x: True), ("current period", lambda x: x["cur"]), ("later period", lambda x: not x["cur"]),
                ("current, >half left", lambda x: x["cur"] and x["frac"] > 0.5), ("current, <=half left", lambda x: x["cur"] and x["frac"] <= 0.5),
                ("p1", lambda x: x["seg"] == "p1"), ("p2", lambda x: x["seg"] == "p2"), ("p3", lambda x: x["seg"] == "p3")):
    S = [x for x in v if sel(x)]
    if len(S) < 20: print(nm, "n<20"); continue
    a = boot(S, "mp", "fp"); b = boot(S, "ms", "fp")
    lean = sum(x["mp"] - x["fp"] for x in S) / len(S)
    print(f"{nm:22s} n {len(S):4d} games {a[3]:3d} sim-mkt {a[0]:+.5f} [{a[1]:+.5f},{a[2]:+.5f}]  scaled-mkt {b[0]:+.5f} [{b[1]:+.5f},{b[2]:+.5f}]  lean {lean:+.3f} hit {sum(x['y'] for x in S)/len(S):.3f} fair {sum(x['fp'] for x in S)/len(S):.3f}")
