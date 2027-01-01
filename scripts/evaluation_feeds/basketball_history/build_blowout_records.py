"""Build blowout_records.json: one row per group for the blowout under, all on the same delay basis
(ESPN play-by-play read LAG seconds late, entry at the first recorder poll >= 45 s after the trigger, at the line and price then standing).
Poll-based rebuild (late_rebuild_analyze.py rules). Usage: build_blowout_records.py MENS_WORKDIR WOMENS_WORKDIR LAG OUT_JSON
Each sport is loaded in its own subprocess to keep memory low."""
import sys, json, subprocess, os, datetime as dt
if len(sys.argv) > 1 and sys.argv[1] == "part":
    _, _, SPORT, W, LAG, OUT = sys.argv
    import importlib.util, io, contextlib
    here = os.path.dirname(os.path.abspath(__file__))
    sys.argv = ["x", "ncaab" if SPORT == "men" else "wncaab", W, "--lag", LAG]
    spec = importlib.util.spec_from_file_location("lra", os.path.join(here, "late_rebuild_analyze.py")); m = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()):
        spec.loader.exec_module(m)
    rows = {}
    if SPORT == "men":
        with contextlib.redirect_stdout(io.StringIO()):
            B, FB = m.run_ncaab()
        rows["fanatics"] = FB
        OT = []
        for ev in m.POLL:
            def pick(P, s, bks):
                if not (180 <= s[0] <= 360) or abs(s[1] - s[2]) < 20: return None
                f = m.fresh(ev, P, bks - {"fanatics"}); c = []
                for b, v in f.items():
                    if (v[0] - (s[1] + s[2])) / (s[0] / 60) >= 4.2 and v[2] >= -125: c.append((-v[0], -v[2], b, v))
                if not c: return None
                c.sort(key=lambda x: x[:3]); return dict(book=c[0][2], c=c[0][3])
            t = m.first_trigger(ev, pick)
            if t:
                P, s, r = t; OT.append(m.row(ev, P, s, r["book"], r["c"], dict(lead=abs(s[1] - s[2]))))
        rows["other"] = OT
    else:
        with contextlib.redirect_stdout(io.StringIO()):
            B, M, N, A = m.run_wncaab()
        rows["other"] = B
    def clean(r): return {k: (None if v is None else (bool(v) if isinstance(v, bool) else (float(v) if hasattr(v, "dtype") or isinstance(v, (int, float)) else v))) for k, v in r.items()}
    json.dump({k: [clean(r) for r in v] for k, v in rows.items()}, open(OUT, "w")); sys.exit(0)
import numpy as np
MW, WW, LAG, OUT = sys.argv[1:5]
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
parts = {}
for sport, W in (("men", MW), ("women", WW)):
    tmp = f"{OUT}.{sport}.tmp"
    subprocess.run([sys.executable, __file__, "part", sport, W, LAG, tmp], check=True)
    parts[sport] = json.load(open(tmp)); os.remove(tmp)
def grade(rows):
    v = [r for r in rows if r["ex"] and r["win1"] is not None]
    if not v: return None
    rets = np.array([(dec(r["px1"]) - 1) if r["win1"] else -1.0 for r in v])
    idx = np.random.default_rng(20261230).integers(0, len(rets), (2000, len(rets))); mm = rets[idx].mean(1)
    lo, hi = np.percentile(mm, [5, 95]); days = sorted(r["day"] for r in v)
    return dict(games=len(v), hits=int(sum(1 for r in v if r["win1"])), return_pct=round(100 * rets.mean(), 1), range90=[round(100 * lo, 1), round(100 * hi, 1)], first_game=days[0], last_game=days[-1], missed_entries=sum(1 for r in rows if not r["ex"]))
def status(g):
    if g["games"] < 30: return "too few games to judge"
    lo, hi, r = g["range90"][0], g["range90"][1], g["return_pct"]
    if lo >= 5: return "holds up: return 5% or more and the 90% range stays above zero"
    if hi < 0: return "losing: the whole 90% range is below zero"
    if lo > 0: return "positive but small: the 90% range is above zero and the return is under 5%"
    if abs(r) < 3: return "about break-even"
    if r > 0: return "not proven: the return is positive but the 90% range includes zero"
    return "leaning negative, not proven: the return is below zero and the range includes zero"
out = []
def add(sport, book, band, rows, lo, hi, note=None):
    g = grade([r for r in rows if lo <= r["lead"] < hi]); d = dict(sport=sport, book=book, lead_band=band, season="2026-27", delay=f"ESPN state read {LAG} s late; entry at the first poll 45 s or more after the trigger", plan_size=None)
    if g is None: d.update(games=None, status="cannot be graded with this delay: no executable rows", note=note)
    else: d.update(games=g["games"], hits=g["hits"], return_pct=g["return_pct"], range90_pct=g["range90"], window=f"{g['first_game']} to {g['last_game']}", entries_missed=g["missed_entries"], status=status(g), note=note)
    out.append(d)
for band, lo, hi in (("20-29", 20, 30), ("30+", 30, 999)):
    add("men's college", "Fanatics", band, parts["men"]["fanatics"], lo, hi)
for band, lo, hi in (("20-29", 20, 30), ("30+", 30, 999)):
    add("men's college", "other books (highest non-Fanatics line)", band, parts["men"]["other"], lo, hi)
for band, lo, hi in (("20-29", 20, 30), ("30+", 30, 999)):
    add("women's college", "other books (highest line)", band, parts["women"]["other"], lo, hi, "Women's uses the 3.8 points per minute rule and the 2:00 to 6:00 window in the fourth quarter; the men's rule is 4.2 and 3:00 to 6:00 in the second half. In-sample: the women's rule was chosen on this same season. The recorder's 8 forward women's games with follow-ups went 1-7 at the delayed entry (too few to grade), so the women's page advice stays paused.")
for band in ("20-29", "30+"):
    out.append(dict(sport="women's college", book="Fanatics", lead_band=band, season="2026-27", games=None, status="cannot be graded: Fanatics' women's totals aren't in our data", plan_size=None))
for sport in ("men's college", "women's college"):
    out.append(dict(sport=sport, book="all", lead_band="all", season="2025-26", games=None, status="not graded: no recorder quotes exist for last season" + ("; the frozen history pull is not in yet" if sport.startswith("w") else ""), plan_size=None))
doc = dict(schema="blowout_records_v1", built=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), lag_seconds=int(LAG), basis="Poll-based rebuild on the recorder's own polls: a line counts only if the book updated it within 60 s before the poll; first qualifying poll per game; flat 1 unit; push void; ESPN finals including overtime; 90% range from a game-by-game bootstrap of 2,000 draws.",
           status_words={"holds up": "return >= 5% and 90% range above 0", "positive but small": "range above 0, return under 5%", "about break-even": "return within 3 points of 0 and range includes 0", "not proven": "return positive, range includes 0", "losing": "whole range below 0"},
           old_figures_not_used=True, rows=out)
json.dump(doc, open(OUT, "w"), indent=1); print(json.dumps(out, indent=1))
# post-build wording override (2027-01-01, coordinator check): women's 30+ can not read "holds up" while the alert is paused
doc = json.load(open(OUT))
for r in doc["rows"]:
    if r["sport"] == "women's college" and r["book"].startswith("other") and r["lead_band"] == "30+":
        r["status"] = "good on the games the rule was built on, losing so far since (the 3 forward games with a 30+ lead all lost at the 45-second line); paused"
json.dump(doc, open(OUT, "w"), indent=1)
