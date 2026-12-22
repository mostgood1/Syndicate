"""INDEPENDENT regrade of the 12-08 NCAAB live full-game main-spread rules S1-S4 (slates 12-08..12-21).
Own code from the raw ledgers + ESPN finals; does not import scripts/live_edge_accuracy.py or live_edge_prereg_1208_college.py."""
import json, os, re, glob, random, datetime as dt, collections, math
import numpy as np

LED = r"\\wsl.localhost\Ubuntu-24.04\home\amyn\syndicate-prod\data\ncaab_source\data\live_gameline_ledger"
ESPN = r"C:\SyndicateProd\research\college_regrade\espn"
W0, W1 = "2026-12-08", "2026-12-21"
BOOT, SEED = 2000, 20261222

def norm(s):
    s = str(s or "").lower().replace("&", "and").replace("'", "").replace(".", "")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\bst\b", "state", s)
    return " ".join(s.split())

# ---- ESPN finals: team-pair -> list of (start, home_name, away_name, home_score, away_score)
finals = collections.defaultdict(list)
for fp in sorted(glob.glob(os.path.join(ESPN, "*.json"))):
    j = json.load(open(fp, encoding="utf-8"))
    for e in j.get("events") or []:
        st = (e.get("status") or {}).get("type") or {}
        if not st.get("completed"):
            continue
        comp = (e.get("competitions") or [{}])[0]
        cs = comp.get("competitors") or []
        if len(cs) != 2:
            continue
        try:
            sc = {norm(c["team"]["displayName"]): float(c["score"]) for c in cs}
        except (KeyError, TypeError, ValueError):
            continue
        names = list(sc)
        if len(names) != 2:
            continue
        key = frozenset(names)
        start = dt.datetime.fromisoformat(str(e.get("date")).replace("Z", "+00:00"))
        finals[key].append((start, sc))

# ---- ledger rows
rows = []   # compact tuples per quote
games = {}  # event_id -> dict(home, away, first_ts)
n_all = 0
for fp in sorted(glob.glob(os.path.join(LED, "live_gameline_ledger_2026-12-*.jsonl"))):
    day = fp[-16:-6]
    if not (W0 <= day <= W1):
        continue
    with open(fp, encoding="utf-8") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("sport") != "ncaab" or r.get("market") != "spreads" or r.get("segment") != "full":
                continue
            if (r.get("v") or 0) < 7:
                continue
            m, f, L = r.get("model_home_win_prob"), r.get("market_fair_prob"), r.get("line")
            if m is None or f is None or L is None:
                continue
            try:
                ts = dt.datetime.fromisoformat(str(r["recorded_at"]).replace("Z", "+00:00"))
            except Exception:
                continue
            n_all += 1
            qa = r.get("quote_age_seconds")
            st_as = None
            try:
                st_as = dt.datetime.fromisoformat(str(r["live_state_as_of"]).replace("Z", "+00:00"))
            except Exception:
                pass
            rows.append((r["event_id"], day, ts, float(L), float(m), float(f), None if qa is None else float(qa),
                         r.get("state_period"), st_as, bool(r.get("carried_forward")), r.get("edge_pp"), r.get("state_home_score"), r.get("state_away_score"), r.get("state_clock_seconds"), r.get("withheld_reason"), r.get("priceable")))
            g = games.setdefault(r["event_id"], {"home": r["home_team"], "away": r["away_team"], "day": day, "ts": ts})
            if ts < g["ts"]:
                g["ts"] = ts
print("ledger rows (ncaab full spreads, window):", n_all, "games:", len(games))

# ---- join games to ESPN finals
final = {}   # event_id -> (home_score, away_score)
unmatched = []
for ev, g in games.items():
    key = frozenset([norm(g["home"]), norm(g["away"])])
    cands = finals.get(key) or []
    if not cands:
        unmatched.append((ev, g["home"], g["away"], g["day"])); continue
    best = min(cands, key=lambda c: abs((c[0] - g["ts"]).total_seconds()))
    if abs((best[0] - g["ts"]).total_seconds()) > 36 * 3600:
        unmatched.append((ev, g["home"], g["away"], g["day"])); continue
    sc = best[1]
    final[ev] = (sc[norm(g["home"])], sc[norm(g["away"])])
print("games matched to a completed ESPN final:", len(final), "unmatched:", len(unmatched))
for u in unmatched[:40]: print("   unmatched", u)

# ---- outcomes per quote, both frames
def hc(ev, L, frame):
    h, a = final[ev]; d = h - a
    x = d - L if frame == "A" else d + L    # A: home covers if H-A > L ; B: H-A+L > 0
    return None if x == 0 else (1.0 if x > 0 else 0.0)

R = [r for r in rows if r[0] in final]
print("quotes with a final:", len(R))
# edge column check
bad = sum(1 for r in R if r[10] is not None and abs((r[4] - r[5]) * 100 - float(r[10])) > 0.02)
print("edge_pp column vs (model-fair)*100 mismatches >0.02:", bad)

# ---- (1) calibration of the book's own fair over ALL quotes, both frames
def calib(frame):
    ys, fs, gs = [], [], []
    for r in R:
        y = hc(r[0], r[3], frame)
        if y is None: continue
        ys.append(y); fs.append(r[5]); gs.append(r[0])
    ys, fs = np.array(ys), np.array(fs)
    brier = float(np.mean((fs - ys) ** 2))
    base = float(np.mean((0.5 - ys) ** 2))
    bins = np.linspace(0, 1, 11); out = []
    for i in range(10):
        msk = (fs >= bins[i]) & (fs < bins[i + 1] if i < 9 else fs <= 1)
        if msk.sum(): out.append((round(bins[i], 1), int(msk.sum()), round(float(fs[msk].mean()), 4), round(float(ys[msk].mean()), 4)))
    # game-clustered CI on mean(y - fair)
    gl = collections.defaultdict(lambda: [0.0, 0])
    for y, f, g in zip(ys, fs, gs):
        gl[g][0] += y - f; gl[g][1] += 1
    arr = np.array(list(gl.values())); rng = np.random.default_rng(SEED)
    bs = []
    for _ in range(BOOT):
        idx = rng.integers(0, len(arr), len(arr)); s = arr[idx]
        bs.append(s[:, 0].sum() / s[:, 1].sum())
    return {"quotes": len(ys), "games": len(gl), "brier_fair": round(brier, 5), "brier_coinflip": round(base, 5),
            "mean_hit_minus_fair_pp": round(100 * float(np.mean(ys - fs)), 3),
            "ci95_pp": [round(100 * float(np.percentile(bs, 2.5)), 3), round(100 * float(np.percentile(bs, 97.5)), 3)],
            "bins(lo,n,mean_fair,hit_rate)": out}
cal = {fr: calib(fr) for fr in ("A", "B")}
for fr in cal: print("FRAME", fr, json.dumps(cal[fr]))

# ---- flags
by_line = collections.defaultdict(list)       # (event, line) -> quotes sorted by time
for r in sorted(R, key=lambda r: r[2]):
    by_line[(r[0], r[3])].append(r)

def side_of(r):
    e = (r[4] - r[5]) * 100
    return e, ("home" if e > 0 else "away")

def first_sightings(pred):
    seen, out = set(), []
    for r in sorted(R, key=lambda r: r[2]):
        e, side = side_of(r)
        if not pred(r, e): continue
        k = (r[0], r[3], side)
        if k in seen: continue
        seen.add(k); out.append((r, e, side))
    return out

def strict(r):
    return r[8] is not None and r[6] is not None and r[8].replace(microsecond=0) <= (r[2] - dt.timedelta(seconds=r[6])).replace(microsecond=0)

def rule_ok(rule, r, e):
    if abs(e) < 10 or r[6] is None or r[6] > 30: return False
    if rule in ("S1", "S3") and not (r[7] is not None and float(r[7]) >= 2): return False
    if rule in ("S3", "S4") and not strict(r): return False
    return True

def graded(flags, nextq=False):
    recs = []
    for r, e, side in flags:
        y = hc(r[0], r[3], "A")
        if y is None: continue
        hit = y if side == "home" else 1 - y
        fair = r[5] if side == "home" else 1 - r[5]
        model = r[4] if side == "home" else 1 - r[4]
        rec = {"g": r[0], "hit": hit, "fair": fair, "model": model}
        if nextq:
            qs = by_line[(r[0], r[3])]
            nxt = next((q for q in qs if q[2] > r[2]), None)
            if nxt is None: rec["nf"] = None
            else:
                nf = nxt[5] if side == "home" else 1 - nxt[5]
                ne = (nxt[4] - nxt[5]) * 100
                rec["nf"] = nf; rec["gap_s"] = (nxt[2] - r[2]).total_seconds()
                rec["still"] = abs(ne) >= 10 and ((ne > 0) == (side == "home"))
        recs.append(rec)
    return recs

def boot(recs, key):
    if not recs: return None
    gl = collections.defaultdict(lambda: [0.0, 0])
    for x in recs:
        gl[x["g"]][0] += key(x); gl[x["g"]][1] += 1
    arr = np.array(list(gl.values())); rng = np.random.default_rng(SEED)
    bs = []
    for _ in range(BOOT):
        s = arr[rng.integers(0, len(arr), len(arr))]
        bs.append(s[:, 0].sum() / s[:, 1].sum())
    pt = arr[:, 0].sum() / arr[:, 1].sum()
    return [round(100 * float(pt), 2), round(100 * float(np.percentile(bs, 2.5)), 2), round(100 * float(np.percentile(bs, 97.5)), 2)]

def verdict(ci, n_games):
    if ci is None or n_games < 60: return "THIN"
    pt, lo, hi = ci
    if lo > 0 and pt >= 2.4: return "PASS"
    if hi < 2.4: return "FAIL"
    return "OPEN"

out = {"frame_calibration": cal, "unmatched_games": len(unmatched), "games_with_final": len(final)}
for label, pre in (("A_registered_literal(first sighting among rail flags edge>=3, age<=120, then rule)",
                     lambda r, e: abs(e) >= 3 and r[6] is not None and r[6] <= 120),
                    ("B_first_sighting_of_the_rule_itself", None)):
    out[label] = {}
    for rule in ("S1", "S2", "S3", "S4"):
        if pre is not None:
            fl = [(r, e, s) for (r, e, s) in first_sightings(pre) if rule_ok(rule, r, e)]
        else:
            fl = first_sightings(lambda r, e, rule=rule: rule_ok(rule, r, e))
        recs = graded(fl, nextq=True)
        gs = {x["g"] for x in recs}
        res = {"flags": len(recs), "games": len(gs)}
        if recs:
            res["hit_rate"] = round(100 * float(np.mean([x["hit"] for x in recs])), 2)
            res["mean_fair"] = round(100 * float(np.mean([x["fair"] for x in recs])), 2)
            res["mean_model"] = round(100 * float(np.mean([x["model"] for x in recs])), 2)
            res["hit_minus_fair_pp[pt,lo,hi]"] = boot(recs, lambda x: x["hit"] - x["fair"])
            res["hit_minus_model_pp[pt,lo,hi]"] = boot(recs, lambda x: x["hit"] - x["model"])
            res["verdict"] = verdict(res["hit_minus_fair_pp[pt,lo,hi]"], len(gs))
            nx = [x for x in recs if x.get("nf") is not None]
            res["next_quote"] = {"flags_with_next": len(nx), "games": len({x['g'] for x in nx}),
                                 "median_gap_s": round(float(np.median([x['gap_s'] for x in nx])), 1) if nx else None,
                                 "mean_fair_flag": round(100 * float(np.mean([x['fair'] for x in nx])), 2) if nx else None,
                                 "mean_fair_next": round(100 * float(np.mean([x['nf'] for x in nx])), 2) if nx else None,
                                 "hit_minus_fair_at_flag_same_subset": boot(nx, lambda x: x['hit'] - x['fair']),
                                 "hit_minus_fair_at_next_quote": boot(nx, lambda x: x['hit'] - x['nf'])}
            st = [x for x in nx if x.get("still")]
            res["next_quote"]["still_flagged_at_next"] = {"flags": len(st), "games": len({x['g'] for x in st}),
                                 "hit_minus_fair_at_next_quote": boot(st, lambda x: x['hit'] - x['nf'])}
        out[label][rule] = res
        print(label[:2], rule, json.dumps(res))
json.dump(out, open(r"C:\SyndicateProd\research\college_regrade\regrade_out.json", "w"), indent=1)
