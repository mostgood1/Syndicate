"""Women's blowout under: price decay, recent pace at matched price, forward record vs promise.
Registered in .syndicate/prereg_2027-01-01_womens_blowout_under_overnight_three_questions.md before any result.
Usage: basketball_womens_blowout_three_questions.py WORKDIR OUT_TXT OUT_CSV
WORKDIR has le/wncaab, q/wncaab_*.jsonl.gz, espn_finals.json; FINISH_TABLE env = finish_table_v1.json
"""
from __future__ import annotations
import bisect, csv, datetime as dt, difflib, glob, gzip, importlib.util, json, math, os, random, statistics as st, sys
from collections import defaultdict

W, OUT_TXT, OUT_CSV = sys.argv[1], sys.argv[2], sys.argv[3]
_spec = importlib.util.spec_from_file_location("gapgrade", os.path.join(os.path.dirname(os.path.abspath(__file__)), "basketball_gap_alert_grade.py"))
sys.argv = ["x", W]
G = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(G)
FT = json.load(open(os.environ.get("FINISH_TABLE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../.syndicate/data_2027-01-01_finish_table_v1.json"))))
SP = os.environ.get("SPORT", "wncaab")
MEN = SP == "ncaab"          # men's: 2nd half, 3:00-6:00, 4.2 pts/min, records OTHER and FANATICS (prereg_2026-12-30_blowout_under_forward_test.md)
PLEN, NPER = (1200.0, 2) if MEN else (600.0, 4)
HIST_END, FWD_FROM = ("2026-12-30", "2026-12-30") if MEN else ("2026-12-22", "2026-12-30")       # women's 12-22..12-29 stay unread
NEED, XMIN, XMAX, PRICE_MIN = (4.2, 3.0, 6.0, -125) if MEN else (3.8, 2.0, 6.0, -125)
RECORDS = ["OTHER", "FANATICS"] if MEN else ["ALL"]
LEAD_MIN = float(os.environ.get("LEAD_MIN", "20"))   # registered 20; LEAD_MIN=15 is the widened extra try
TIMING = os.environ.get("TIMING", "captured")
FRESH = float(os.environ.get("FRESH", "60"))   # registered: line under 60 s old; FRESH=300 is the change-only-log sensitivity (labelled extra)
SPORTSBOOKS = {"draftkings", "fanduel", "betmgm", "caesars", "betrivers", "bovada", "espnbet", "hardrockbet", "fanatics"}
DELAYS = [0, 15, 30, 45, 60]
out = []; P = out.append


def load():
    data = defaultdict(lambda: defaultdict(list)); meta = {}
    for f in sorted(glob.glob(f"{W}/q/{SP}_*.jsonl.gz")):
        for l in gzip.open(f, "rt"):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("market") != "totals" or r.get("segment") != "full" or r.get("line") is None or r.get("price") is None:
                continue
            ev = r["event_id"]
            if ev not in meta:
                meta[ev] = (r["home_team"], r["away_team"], G.ep(r["commence_time"]))
            bua = G.ep(r["book_updated_at"]) if r.get("book_updated_at") else G.ep(r["captured_at"])
            cap = G.ep(r["captured_at"])
            data[ev][r["bookmaker"]].append((cap, float(r["line"]), r["selection"], int(r["price"]), min(bua, cap)))
    for ev in data:
        for b in data[ev]:
            data[ev][b].sort()
    # a second view of the same tuples, ordered by the time the book showed the quote (for ENTRY prices)
    data_b = {ev: {b: sorted(v, key=lambda e: e[4]) for b, v in d2.items()} for ev, d2 in data.items()}
    return data, data_b, meta


def state(entries, T, k=0):
    """Standing quote per (line, side) at T, using time e[k]: k=0 captured by the recorder, k=4 shown by the book."""
    n = bisect.bisect_right(entries, T, key=lambda e: e[k])
    s = {}
    for e in entries[:n]:
        s[(e[1], e[2])] = (e[3], e[k], e[4])
    return s


def main(entries, T, k=0):
    """(line, {sel: price}, newest capture, newest book_updated_at) of the book's main line at T."""
    s = state(entries, T, k)
    if not s:
        return None
    newest = max(ts for _p, ts, _b in s.values())
    lines = {}
    for (line, sel), (price, ts, bua) in s.items():
        if newest - ts <= 90:
            lines.setdefault(line, {})[sel] = (price, ts, bua)
    best = None
    for line, d in lines.items():
        if "over" not in d or "under" not in d:
            continue
        cost = abs(abs(d["over"][0]) - 110) + abs(abs(d["under"][0]) - 110)
        if best is None or cost < best[0]:
            best = (cost, line, d)
    if best is None:
        return None
    d = best[2]
    return best[1], {k: v[0] for k, v in d.items()}, max(v[1] for v in d.values()), max(v[2] for v in d.values())


def imp(p):
    return -p / (-p + 100.0) if p < 0 else 100.0 / (p + 100.0)


def ret_under(line, price, final):
    x = final - line
    return None if x == 0 else G.am_ret(price, x < 0)


def boot(v, n=2000, seed=20270101):
    if len(v) < 5:
        return None
    r = random.Random(seed); m = len(v); xs = sorted(sum(v[r.randrange(m)] for _ in range(m)) / m for _ in range(n))
    return xs[int(.025 * n)], xs[int(.975 * n)]


def fm(v, pct=True):
    if not v:
        return "no rows"
    ci = boot(v); s = f"{len(v):3d} g  {100*sum(v)/len(v):+6.1f}%"
    return s + (f" [{100*ci[0]:+.1f}, {100*ci[1]:+.1f}]" if ci else "")


# ---------- triggers
qdata, qdata_b, qmeta = load()
EK = 4 if TIMING == "bua" else 0     # entry prices on the book's own time; signals always on what the recorder had captured
by_day = defaultdict(list)
for ev, (h, a, ct) in qmeta.items():
    by_day[dt.datetime.fromtimestamp(ct, dt.timezone.utc).strftime("%Y-%m-%d")].append((ev, G.norm(h) + "|" + G.norm(a)))
ticks, names = defaultdict(list), {}
for f in sorted(glob.glob(f"{W}/le/{SP}/*.jsonl")):
    for l in open(f):
        try:
            r = json.loads(l)
        except ValueError:
            continue
        if r.get("source") != "live_resim" or not r.get("state") or r.get("carried"):
            continue
        d = r["date"]
        if not (d < HIST_END or d >= FWD_FROM):
            continue
        ticks[r["event_id"]].append(r); names[r["event_id"]] = (r["home_name"], r["away_name"], d)

rows = []; unmatched = 0
for eid, tk in ticks.items():
    hn, an, date = names[eid]
    key, skey = G.norm(hn) + "|" + G.norm(an), G.norm(an) + "|" + G.norm(hn)
    d0 = dt.datetime.strptime(date, "%Y-%m-%d"); cands = []
    for k in (-1, 0, 1):
        cands += by_day.get((d0 + dt.timedelta(days=k)).strftime("%Y-%m-%d"), [])
    sc = lambda c: max(difflib.SequenceMatcher(None, key, c[1]).ratio(), difflib.SequenceMatcher(None, skey, c[1]).ratio())
    best = max(cands, key=sc, default=None)
    res = G.seg_result(SP, eid, "full")
    f = G.FIN.get(f"{SP}|{eid}")
    if not best or sc(best) < 0.82 or res is None:
        unmatched += 1
        continue
    per_book = {b: e for b, e in qdata[best[0]].items() if b in SPORTSBOOKS}
    per_book_e = {b: e for b, e in qdata_b[best[0]].items() if b in SPORTSBOOKS} if EK else per_book
    final = res[0] + res[1]
    try:
        reg = sum(f["home"]["ls"][:4]) + sum(f["away"]["ls"][:4])
    except Exception:
        reg = final
    tk.sort(key=lambda r: r["observed_at"])
    hist = []
    for r in tk:
        s = r["state"]
        p, c = s["period"], float(s["clockSeconds"])
        if p <= NPER:
            hist.append(((NPER - p) * PLEN / 60 + c / 60, s["homeScore"] + s["awayScore"]))
    hist.sort(key=lambda t: -t[0])
    done = set()
    for r in tk:
        s = r["state"]
        if s.get("scoreSource") == "pbp_lagging_header":
            continue
        T = G.ep(r["observed_at"])
        if T - G.ep(r["as_of"]) > 90:
            continue
        p, c = s["period"], float(s["clockSeconds"])
        if p != NPER:
            continue
        x = c / 60.0
        lead = abs(s["homeScore"] - s["awayScore"]); pts = s["homeScore"] + s["awayScore"]
        if not (XMIN <= x <= XMAX) or lead < LEAD_MIN:
            continue
        for rec in RECORDS:
            if rec in done:
                continue
            qual = []
            for b, ent in per_book.items():
                if rec == "FANATICS" and b != "fanatics" or rec == "OTHER" and b == "fanatics":
                    continue
                m = main(ent, T)
                if not m or T - m[3] > FRESH:
                    continue
                line, pr = m[0], m[1]
                if (line - pts) / x >= NEED and pr["under"] >= PRICE_MIN:
                    qual.append((-line, -pr["under"], b, line))
            if not qual:
                continue
            qual.sort(); line0, _, bk, _l = qual[0]; line0 = -line0
            a = min(hist, key=lambda t: abs(t[0] - (x + 4)))
            pace = None
            if abs(a[0] - (x + 4)) <= 1.0 and a[0] > x:
                pace = ((pts - a[1]) / (a[0] - x)) / ((line0 - pts) / x)
            row = dict(T=T, qev=best[0], game=eid, date=date, set="forward" if date >= FWD_FROM else "history", book=bk, lead=lead, x=round(x, 2), pts=pts,
                       line0=line0, need=round((line0 - pts) / x, 2), pace_ratio=None if pace is None else round(pace, 3), final=final, reg=reg,
                       nq=len(qual))
            for dl in DELAYS:
                m = main(per_book_e[bk], T + dl, EK)
                if m and (T + dl - m[3]) <= 300:
                    row[f"line_{dl}"], row[f"under_{dl}"], row[f"over_{dl}"] = m[0], m[1]["under"], m[1]["over"]
                    row[f"ret_{dl}"] = ret_under(m[0], m[1]["under"], final)
                else:
                    row[f"line_{dl}"] = row[f"under_{dl}"] = row[f"over_{dl}"] = row[f"ret_{dl}"] = None
            # every sportsbook's own under at +45 (for the by-book table)
            allb = {}
            for b, ent in per_book_e.items():
                for dl in DELAYS:
                    m = main(ent, T + dl, EK)
                    if m and (T + dl - m[3]) <= 300:
                        allb[(b, dl)] = (m[0], m[1]["under"], ret_under(m[0], m[1]["under"], final))
            row["_allb"] = allb
            row["rec"] = rec
            rows.append(row)
            done.add(rec)

P(f"Rebuilt triggers: {len(rows)} games ({sum(r['set']=='history' for r in rows)} history before 12-22, {sum(r['set']=='forward' for r in rows)} forward 12-30/31). Games with no quote/final match: {unmatched}.")
fw = [r for r in rows if r["set"] == "forward"]
P("\n=== Rebuild check against the coordinator's cited forward count (8 rows: 3-5 at the alert line, 1-6 at +45 s) ===")
for r in fw:
    P(f"  {r['date']} {r['game']} {r['book']:10s} lead {r['lead']:.0f} x {r['x']:.2f} pts {r['pts']} line0 {r['line0']} under0 {r['under_0']} | +45: line {r['line_45']} under {r['under_45']} | final {r['final']} ret0 {r['ret_0']} ret45 {r['ret_45']} pace {r['pace_ratio']}")
w0 = sum(1 for r in fw if r["ret_0"] is not None and r["ret_0"] > 0); l0 = sum(1 for r in fw if r["ret_0"] is not None and r["ret_0"] < 0)
w45 = sum(1 for r in fw if r["ret_45"] is not None and r["ret_45"] > 0); l45 = sum(1 for r in fw if r["ret_45"] is not None and r["ret_45"] < 0)
P(f"  alert line: {w0}-{l0}; +45 s: {w45}-{l45}")

# ---------- Q1
P("\n=== Q1: the return of the under if bet N seconds after the alert (chosen book = highest total) ===")
for sname in ("history", "forward"):
    sub = [r for r in rows if r["set"] == sname]
    P(f"\n-- {sname}: {len(sub)} games")
    for dl in DELAYS:
        v = [r[f"ret_{dl}"] for r in sub if r[f"ret_{dl}"] is not None]
        unch = [r for r in sub if r[f"line_{dl}"] is not None]
        same = sum(1 for r in unch if r[f"line_{dl}"] == r["line_0"]); drop = sum(1 for r in unch if r[f"line_{dl}"] < r["line_0"])
        pdrop = st.mean([r[f"under_{dl}"] - r["under_0"] if (r[f"under_{dl}"] is not None) else 0 for r in unch]) if unch else 0
        P(f"  +{dl:2d} s: {fm(v)}   line unchanged {same}/{len(unch)}, dropped {drop}/{len(unch)}")
P("\n-- by chosen book, +0 and +45 s (books with >=15 history rows listed; rest pooled 'other books')")
cnt = defaultdict(int)
for r in rows:
    cnt[r["book"]] += 1
for sname in ("history", "forward"):
    sub = [r for r in rows if r["set"] == sname]
    groups = defaultdict(list)
    for r in sub:
        b = r["book"] if sum(1 for q in rows if q["book"] == r["book"] and q["set"] == "history") >= 15 else "other books"
        groups[b].append(r)
    for b, g in sorted(groups.items()):
        P(f"  {sname:8s} {b:12s} +0: {fm([r['ret_0'] for r in g if r['ret_0'] is not None])} | +45: {fm([r['ret_45'] for r in g if r['ret_45'] is not None])}")
P("\n-- every sportsbook's own under at each delay (whichever book quoted the game; not only the chosen book); history then forward; books with >=15 history rows")
bk_list = sorted({b for r in rows for (b, _d) in r["_allb"]})
for sname in ("history", "forward"):
    for b in bk_list:
        lines = []
        for dl in DELAYS:
            v = [r["_allb"][(b, dl)][2] for r in rows if r["set"] == sname and (b, dl) in r["_allb"] and r["_allb"][(b, dl)][2] is not None]
            lines.append(f"+{dl}: {fm(v)}")
        nh = sum(1 for r in rows if r["set"] == "history" and (b, 45) in r["_allb"])
        if nh >= 15:
            P(f"  {sname:8s} {b:12s} " + " | ".join(lines))
# skip rule
P("\n-- skip rule: skip rows where the chosen book's line had dropped 1.0+ by the +45 s entry (history, then forward)")
for sname in ("history", "forward"):
    sub = [r for r in rows if r["set"] == sname and r["ret_45"] is not None]
    skipped = [r for r in sub if r["line_45"] < r["line0"] - 0.99]; kept = [r for r in sub if r not in skipped]
    P(f"  {sname:8s} all {fm([r['ret_45'] for r in sub])} | kept {fm([r['ret_45'] for r in kept])} | skipped ({len(skipped)}) {fm([r['ret_45'] for r in skipped])} | improvement {100*(st.mean([r['ret_45'] for r in kept]) - st.mean([r['ret_45'] for r in sub])) if kept and sub else float('nan'):+.1f} pts")

# ---------- Q2
P("\n=== Q2: recent pace (last 4 min / pace the line needs), price matched (residual = win - price-implied no-vig probability at +45 s) ===")
pr = []
for r in rows:
    if r["pace_ratio"] is None or r["ret_45"] is None:
        continue
    pi = imp(r["under_45"]) / (imp(r["under_45"]) + imp(r["over_45"]))
    r["resid"] = (1.0 if r["ret_45"] > 0 else 0.0) - pi
    r["pi"] = pi
    pr.append(r)
P(f"games with pace and a +45 s quote: {len(pr)} (history {sum(r['set']=='history' for r in pr)}, forward {sum(r['set']=='forward' for r in pr)})")
srt = sorted(pr, key=lambda r: r["pace_ratio"]); n = len(srt)
parts = [srt[:n // 3], srt[n // 3:2 * n // 3], srt[2 * n // 3:]]
for nm, p in zip(("cold", "middle", "hot"), parts):
    rs = [r["resid"] for r in p]; ci = boot(rs)
    P(f"  {nm:6s} pace {min(r['pace_ratio'] for r in p):.2f}-{max(r['pace_ratio'] for r in p):.2f}  n {len(p):2d}  win {sum(r['ret_45']>0 for r in p)}-{sum(r['ret_45']<0 for r in p)}  mean implied {st.mean(r['pi'] for r in p):.3f}  residual {st.mean(rs):+.3f}" + (f" [{ci[0]:+.3f}, {ci[1]:+.3f}]" if ci else "") + f"   return {fm([r['ret_45'] for r in p])}")
hot = parts[2]; hr = [r["resid"] for r in hot]; hci = boot(hr)
P(f"  PASS MARK (hot third residual <= -0.10, upper 95% < 0, >= 60 games): games {n}, hot residual {st.mean(hr):+.3f}, upper {hci[1]:+.3f}" + ("  -> TOO THIN (<60 games)" if n < 60 else ("  -> PASS" if st.mean(hr) <= -0.10 and hci[1] < 0 else "  -> not passed")))
P("  forward rows' pace ratio thirds: " + ", ".join(f"{r['game'][-4:]}:{r['pace_ratio']}:{'W' if r['ret_45']>0 else 'L'}" for r in pr if r["set"] == "forward"))
# accuracy
P("\n=== Accuracy (separate from edge): remaining points in REGULATION after the trigger; similar-games average (finish table, women's, by clock mark and lead band) vs the line's implied remaining vs actual ===")
marks = [int(k) for k in FT["marks_minutes_left"]]; bands = [("0-4", 0, 5), ("5-9", 5, 10), ("10-14", 10, 15), ("15-19", 15, 20), ("20-24", 20, 25), ("25-29", 25, 30), ("30+", 30, 999)]
tab = FT["sports"][SP]["by_mark"]
for sname in ("history", "forward"):
    e1, e2 = [], []
    for r in rows:
        if r["set"] != sname:
            continue
        m = min(marks, key=lambda k: abs(k - r["x"]))
        band = next(b for b, lo, hi in bands if lo <= r["lead"] < hi)
        cell = (tab.get(str(m)) or {}).get(band)
        if not cell or "mean" not in cell:
            continue
        actual = r["reg"] - r["pts"]
        scale = r["x"] / m                                # mark -> the actual minutes left
        e1.append(cell["mean"] * scale - actual); e2.append((r["line0"] - r["pts"]) - actual)
    if e1:
        P(f"  {sname:8s} n {len(e1):3d}  similar-games average: mean error {st.mean(e1):+.2f}, RMSE {math.sqrt(st.mean([e*e for e in e1])):.2f}   |  line-implied: mean error {st.mean(e2):+.2f}, RMSE {math.sqrt(st.mean([e*e for e in e2])):.2f}" + ("   (history games are inside the table's own fit = in-sample)" if sname == "history" else "   (out of sample)"))
# widened
P("\n=== Q2 widened (extra, one try): lead 15+ rule window, thirds by pace, residual — see script; not run if the same window cannot be rebuilt ===")

# ---------- try 8: re-confirmed (heartbeat) versus carried forward -- Amendments 2 and 3
hbs = []
for f in sorted(glob.glob(f"{W}/hb/*.jsonl.gz")):
    for l in gzip.open(f, "rt"):
        try:
            r = json.loads(l)
        except ValueError:
            continue
        hbs.append((G.ep(r["captured_at"]), set(r.get("events") or []), set(r.get("books") or [])))
hbs.sort(key=lambda t: t[0]); hbt = [t[0] for t in hbs]
P("\n=== Try 8: quote re-confirmed at the first heartbeat poll at or after the +45 s entry (within 240 s), against withdrawn/unseen and no poll ===")
P(f"heartbeat polls loaded: {len(hbs)}")
for r in rows:
    if r["set"] != "history":
        continue
    i = bisect.bisect_left(hbt, r["T"] + 45)
    if i >= len(hbs) or hbt[i] - (r["T"] + 45) > 240:
        r["hb"] = "nopoll"
    else:
        r["hb"] = "confirmed" if (r["qev"] in hbs[i][1] and r["book"] in hbs[i][2]) else "unseen"
hist_rows = [r for r in rows if r["set"] == "history"]
for lab, sel in (("all history triggers", lambda r: True),):
    c = defaultdict(list)
    for r in hist_rows:
        c[r["hb"]].append(r)
    P(f"{lab} ({len(hist_rows)}): confirmed {len(c['confirmed'])}, unseen {len(c['unseen'])}, no poll {len(c['nopoll'])}")
    for k in ("confirmed", "unseen"):
        v = [r["ret_45"] for r in c[k] if r["ret_45"] is not None]
        P(f"   {k:10s} +45 s entry: {fm(v)}   | at alert line: {fm([r['ret_0'] for r in c[k] if r['ret_0'] is not None])}")
    a = [r["ret_45"] for r in c["confirmed"] if r["ret_45"] is not None]; b = [r["ret_45"] for r in c["unseen"] if r["ret_45"] is not None]
    if a and b:
        P(f"   unseen minus confirmed: {100*(st.mean(b)-st.mean(a)):+.1f} pts (bar: inflation if >= +15); confirmed bar: >= 30 rows, >= +15%, lower bound > 0")

# ---------- Q3
P("\n=== Q3: forward record against the promise ===")
hist_r = [r["ret_45"] for r in rows if r["set"] == "history" and r["ret_45"] is not None]
fwd_r = [r["ret_45"] for r in fw if r["ret_45"] is not None]
fwd_0 = [r["ret_0"] for r in fw if r["ret_0"] is not None]
P(f"  history (rebuilt, +45 s): {fm(hist_r)}   [registered 193-game history +32.8% at 45 s; the rebuild on my own readings is above]")
P(f"  forward: alert line {fm(fwd_0)} ({w0}-{l0}); +45 s {fm(fwd_r)} ({w45}-{l45})")
if fwd_r and hist_r:
    rng = random.Random(20270101); k = len(fwd_r)
    draws = sorted(sum(hist_r[rng.randrange(len(hist_r))] for _ in range(k)) / k for _ in range(2000))
    obs = st.mean(fwd_r); rank = bisect.bisect_left(draws, obs) / 2000
    P(f"  resampling history to {k} games: 10th percentile {100*draws[200]:+.1f}%, median {100*draws[1000]:+.1f}%, 90th {100*draws[1800]:+.1f}%; forward +45 s {100*obs:+.1f}% sits at the {100*rank:.1f}th percentile")
    obs0 = st.mean(fwd_0) if fwd_0 else float("nan")
    P(f"  alert-line forward {100*obs0:+.1f}% sits at the {100*bisect.bisect_left(draws, obs0)/2000:.1f}th percentile of the same distribution (history at +45 s; for a fair comparison the alert-line figure belongs beside history at +0 s)")
    h0 = [r["ret_0"] for r in rows if r["set"] == "history" and r["ret_0"] is not None]
    if h0 and fwd_0:
        d0 = sorted(sum(h0[rng.randrange(len(h0))] for _ in range(len(fwd_0))) / len(fwd_0) for _ in range(2000))
        P(f"  history at +0 s: {fm(h0)}; resampled to {len(fwd_0)} games: 10th {100*d0[200]:+.1f}%, median {100*d0[1000]:+.1f}%; forward alert line {100*st.mean(fwd_0):+.1f}% at the {100*bisect.bisect_left(d0, st.mean(fwd_0))/2000:.1f}th percentile")
    stop = "reached" if (len(fwd_r) >= 30 and obs <= -0.20) else f"not reached (only {len(fwd_r)} forward rows; the stop needs 30)"
    P(f"  registered stop (<= -20% over the first 30 rows): {stop}")
    advice = "STAY" if rank > 0.10 else "PAUSE (below the 10th percentile; stop not reached)"
    P(f"  advice bar: {advice}")
# ---------- by record and lead band (men's records OTHER/FANATICS; women's one record)
P("\n=== By record and lead band: return at the alert line, +30, +45, +60 (history, then forward) ===")
for rec in RECORDS:
    for band, lo, hi in (("20-29", 20, 30), ("30+", 30, 999), ("all 20+", 20, 999)):
        for sname in ("history", "forward"):
            sub = [r for r in rows if r["rec"] == rec and r["set"] == sname and lo <= r["lead"] < hi]
            if not sub:
                continue
            cells = []
            for dl in (0, 30, 45, 60):
                v = [r[f"ret_{dl}"] for r in sub if r[f"ret_{dl}"] is not None]
                w = sum(1 for x in v if x > 0); l = sum(1 for x in v if x < 0)
                cells.append(f"+{dl}: {w}-{l} {100*sum(v)/len(v):+.1f}%" if v else f"+{dl}: none")
            P(f"  {rec:8s} {band:8s} {sname:8s} n={len(sub):3d}  " + " | ".join(cells))

open(OUT_TXT, "w").write("\n".join(out) + "\n")
print("\n".join(out))
with open(OUT_CSV, "w", newline="") as fh:
    cols = [k for k in rows[0] if k != "_allb"] if rows else []
    w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore"); w.writeheader()
    for r in rows:
        w.writerow(r)
