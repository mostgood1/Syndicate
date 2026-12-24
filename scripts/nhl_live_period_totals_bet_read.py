"""EXPLORATORY: could the strict live period-totals cell actually be BET? (second look at the 12-11..12-22 games.)

Same observations as `scripts/nhl_live_period_totals_read.py` (STRICT, one obs per game/period/line/state minute/score) with the
bet side = the side the sim prefers (sim P(over) above the books' median de-vigged fair => over, else under). For each obs:
the BEST price shown across books at that minute, and the DraftKings / Fanatics price where they quoted that line; ROI per
$1 flat; only bets whose book still quotes the SAME line (both sides) at its next snapshot ("line still there"). Hit rate
is reported against the side's fair probability. Splits: period, gap (|sim - fair|), side. Game bootstrap CI95 (2000).
Usage: python scripts/nhl_live_period_totals_bet_read.py --root <dir with nhl_source mirror> DATE [DATE ...]
Exploratory: the cell was registered on these same games; the forward rule for 12-27 on is in the findings file.
"""
import argparse, collections, csv, glob, gzip, json, math, os, random, datetime as dt

P = lambda s: dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
norm = lambda s: "".join(c for c in str(s or "").lower() if c.isalnum())


def imp(o):
    o = float(o); return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def win(o):  # profit on a $1 win
    o = float(o); return o / 100 if o > 0 else 100 / -o


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--root", required=True); ap.add_argument("dates", nargs="+")
    ap.add_argument("--all-cells", action="store_true", help="also every strict current-period obs, not just <= half left")
    a = ap.parse_args(); FLEET = a.root
    landing = {}
    for p in glob.glob(FLEET + "/data/ingestion_cache/landing_*.json"):
        try: d = json.load(open(p, encoding="utf-8"))
        except Exception: continue
        if d.get("gameState") not in ("OFF", "FINAL"): continue
        sc = (d.get("summary") or {}).get("scoring") or []
        if len(sc) < 3: continue
        h = d["homeTeam"]; nm = ((h.get("placeName") or {}).get("default", "") + " " + (h.get("commonName") or {}).get("default", "")).strip()
        landing[(d["gameDate"], norm(nm))] = [len(x.get("goals") or []) for x in sc[:3]]
    obs = {}
    for d in a.dates:
        freeze = {}
        for r in csv.DictReader(open(f"{FLEET}/data/processed/predictions_{d}.period_freeze.csv", encoding="utf-8")):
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
        path = f"{FLEET}/tracking/book_quotes/{d}.jsonl.gz"
        if not os.path.exists(path): continue
        snaps = collections.defaultdict(dict)       # (ev, seg, line, book, ts) -> sides
        times = collections.defaultdict(list)       # (ev, seg, book) -> [(ts, line)] to find the next snapshot
        for line in gzip.open(path, "rt", encoding="utf-8"):
            if '"totals"' not in line or '"p' not in line: continue
            q = json.loads(line)
            if q.get("kind") != "game" or q.get("market") != "totals" or q.get("segment") not in ("p1", "p2", "p3"): continue
            if P(q["captured_at"]) < P(q["commence_time"]): continue
            snaps[(q["event_id"], q["segment"], float(q["line"]), q["bookmaker"], q["captured_at"])][q["selection"]] = q
        both = {k: s for k, s in snaps.items() if "over" in s and "under" in s}
        nxt = collections.defaultdict(list)          # (ev, seg, book) -> sorted [(ts, line)]
        for (ev, seg, ln, bk, ts) in both: nxt[(ev, seg, bk)].append((ts, ln))
        for v in nxt.values(): v.sort()
        groups = collections.defaultdict(list)
        for (ev, seg, ln, bk, ts), s in both.items(): groups[(ev, seg, ln, ts[:16])].append((bk, ts, s))
        for (ev, seg, ln, minute), lst in groups.items():
            fps = []
            for bk, ts, s in lst:
                o, u = imp(s["over"]["price"]), imp(s["under"]["price"]); fps.append(o / (o + u))
            fp = sorted(fps)[len(fps) // 2]
            q0 = lst[0][2]["over"]; cap = P(q0["captured_at"])
            st = [s for s in states.get(ev, []) if s[0] <= cap and (cap - s[0]).total_seconds() <= 90]
            if not st: continue
            _, per, clock, tot = st[-1]
            first_at_tot = min((s0[0] for s0 in states[ev] if s0[3] == tot and s0[0] <= cap), default=cap)
            if (cap - first_at_tot).total_seconds() < 180: continue
            p = int(seg[1])
            if per > 3 or p < per: continue
            hk = norm(q0["home_team"]); lam = freeze.get(hk)
            if lam is None: continue
            gd = (P(q0["commence_time"]) - dt.timedelta(hours=8)).date().isoformat()
            act = landing.get((gd, hk)) or landing.get(((P(q0["commence_time"]) - dt.timedelta(hours=4)).date().isoformat(), hk))
            if act is None: continue
            so_far = (tot - sum(act[: per - 1])) if p == per else 0
            if so_far < 0: continue
            frac = clock / 1200 if p == per else 1.0
            y = act[p - 1]
            if y == ln: continue
            key = (ev, seg, ln, per, clock // 60, tot)
            if key in obs: continue
            need = math.floor(ln) - so_far
            lr = lam[p - 1] * frac
            mp = 1.0 if need < 0 else 1 - sum(math.exp(-lr) * lr ** i / math.factorial(i) for i in range(need + 1))
            side = "over" if mp > fp else "under"
            won = (y > ln) if side == "over" else (y < ln)
            fair_side = fp if side == "over" else 1 - fp
            def still(bk, ts):  # does this book quote the SAME line (both sides) at its next snapshot?
                seq = nxt[(ev, seg, bk)]; later = [x for x in seq if x[0] > ts]
                return bool(later) and later[0][1] == ln
            quotes = {bk: (float(s[side]["price"]), ts) for bk, ts, s in lst}
            bestbk = max(quotes, key=lambda b: win(quotes[b][0]))
            def leg(bk):
                if bk not in quotes: return None
                pr, ts = quotes[bk]; return {"price": pr, "still": still(bk, ts)}
            obs[key] = {"ev": ev, "seg": seg, "cur": p == per, "frac": frac, "gap": abs(mp - fp), "side": side, "won": won,
                        "fair": fair_side, "best": leg(bestbk), "dk": leg("draftkings"), "fan": leg("fanatics")}
    S0 = [x for x in obs.values() if x["cur"] and (a.all_cells or x["frac"] <= 0.5)]
    def roi(T, leg, need_still):
        R = [(x["won"], x[leg]["price"]) for x in T if x[leg] and (x[leg]["still"] or not need_still)]
        return R
    def rep(label, T):
        if not T: print(f"{label:38s} n=0"); return
        out = []
        for leg, nm in (("best", "BEST"), ("dk", "DK"), ("fan", "FAN")):
            for ns in (False, True):
                T2 = [x for x in T if x[leg] and (x[leg]["still"] or not ns)]
                if len(T2) < 10: out.append(f"{nm}{'*' if ns else ' '} n<10"); continue
                pr = lambda x: (win(x[leg]["price"]) if x["won"] else -1.0)
                by = collections.defaultdict(list)
                for x in T2: by[x["ev"]].append(pr(x))
                gs = list(by); rng = random.Random(5)
                vals = sorted(sum(sum(by[g]) for g in rng.choices(gs, k=len(gs))) / sum(len(by[g]) for g in gs) for _ in range(2000))
                m = sum(pr(x) for x in T2) / len(T2)
                out.append(f"{nm}{'*' if ns else ' '} n{len(T2):4d} ROI {m:+.3f} [{vals[50]:+.3f},{vals[1949]:+.3f}]")
        hit = sum(x["won"] for x in T) / len(T); fair = sum(x["fair"] for x in T) / len(T)
        print(f"{label:30s} n{len(T):4d} g{len({x['ev'] for x in T}):3d} hit {hit:.3f} fair {fair:.3f} | " + " | ".join(out))
    print("(* = the book still quotes the same line at its next snapshot)")
    rep("REGISTERED CELL", S0)
    for per in ("p1", "p2", "p3"): rep(f"  period {per}", [x for x in S0 if x["seg"] == per])
    for lo, hi in ((0, .03), (.03, .06), (.06, 1)): rep(f"  gap {lo:.2f}-{hi:.2f}", [x for x in S0 if lo <= x["gap"] < hi])
    for sd in ("over", "under"): rep(f"  side {sd}", [x for x in S0 if x["side"] == sd])
main()
