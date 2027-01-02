"""Reconcile the men's blowout under at Fanatics vs the best other book, on the SAME games, SAME trigger moment and SAME 45 s delay.
usage: blowout_reconcile.py MENS_WORKDIR LAG OUT_TXT
Trigger (same as blowout_records.json): lead 20+, 3:00-6:00 left in the game, a book's fresh line gives (line - score)/(minutes left) >= 4.2 and under price -125 or better.
Sample: the first poll where FANATICS itself qualifies (this is the published Fanatics row). At that poll and at the entry 45 s later, every other book is read too."""
import sys, os, io, contextlib, importlib.util, json, collections, statistics as S
import numpy as np
W, LAG, OUT = sys.argv[1:4]
here = os.path.dirname(os.path.abspath(__file__))
sys.argv = ["x", "ncaab", W, "--lag", LAG]
spec = importlib.util.spec_from_file_location("lra", os.path.join(here, "late_rebuild_analyze.py")); m = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()): spec.loader.exec_module(m)
dec = m.dec; out = []; P_ = out.append
BOOKS = ("fanatics", "draftkings", "fanduel", "betmgm", "betrivers", "caesars")
bks_at = lambda ev, P: dict(m.POLL[ev]).get(P, frozenset())
rows = []
for ev in m.POLL:
    def pick(P, s, bks):
        if not (180 <= s[0] <= 360) or abs(s[1] - s[2]) < 20: return None
        f = m.fresh(ev, P, bks & {"fanatics"})
        v = f.get("fanatics")
        if v and (v[0] - (s[1] + s[2])) / (s[0] / 60) >= 4.2 and v[2] >= -125: return dict(c=v)
        return None
    t = m.first_trigger(ev, pick)
    if not t: continue
    P, s, r = t
    fr = m.fresh(ev, P, bks_at(ev, P))   # every fresh book at the trigger poll
    d = dict(ev=ev, day=m.MATCH[ev]["d"], lead=abs(s[1] - s[2]), P=P, entries={})
    for b, c0 in fr.items():
        ex = m.execute(ev, b, P)
        d["entries"][b] = dict(line0=c0[0], px0=c0[2], ex=ex is not None, line1=ex[0] if ex else None, px1=ex[2] if ex else None,
                                win0=m.grade(ev, c0[0], c0[2]), win1=m.grade(ev, ex[0], ex[2]) if ex else None)
    rows.append(d)
def ret(e, k): return (dec(e["px" + k]) - 1) if e["win" + k] else -1.0
def boot(v):
    a = np.array(v); idx = np.random.default_rng(20270102).integers(0, len(a), (2000, len(a))); mm = a[idx].mean(1); return 100 * np.percentile(mm, 5), 100 * np.percentile(mm, 95)
def rep(lab, v):
    if len(v) < 10: P_(f"  {lab:58s} {len(v):4d} games, too few"); return
    lo, hi = boot(v); P_(f"  {lab:58s} {len(v):4d} games  return {100*np.mean(v):+6.1f}% [{lo:+.1f},{hi:+.1f}]")
def usable(d, b, k): 
    e = d["entries"].get(b); return e if e and e["win" + k] is not None and (k == "0" or e["ex"]) else None
P_(f"Men's blowout under, lag {LAG} s, sample = first poll where Fanatics qualifies: {len(rows)} games. Entry = first poll 45 s or more later at the line and price then standing.")
P_("\nA. Fanatics at its own line (this is the published Fanatics row)")
for k, lab in (("1", "45 s entry"), ("0", "trigger moment (no delay, not executable)")):
    for lo, hi, nm in ((20, 999, "lead 20+"), (20, 30, "lead 20-29"), (30, 999, "lead 30+")):
        rep(f"Fanatics, {lab}, {nm}", [ret(usable(d, "fanatics", k), k) for d in rows if lo <= d["lead"] < hi and usable(d, "fanatics", k)])
P_("\nB. The SAME games at the other books (each book's own line, 45 s entry); a game counts for a book only if that book's line was fresh at the trigger poll and it was listed 45 s later")
same = [d for d in rows if usable(d, "fanatics", "1")]
for b in BOOKS[1:]:
    v = [(d, usable(d, b, "1")) for d in same]; v = [(d, e) for d, e in v if e]
    rep(f"{b}, same games", [ret(e, "1") for d, e in v])
    P_(f"      mean line minus Fanatics' line {np.mean([e['line1'] - d['entries']['fanatics']['line1'] for d, e in v]):+.2f}" if v else "")
P_("\nC. Best line across the other books on the SAME games (highest fresh non-Fanatics line at the trigger poll, entered there 45 s later)")
best = []
for d in same:
    c = [(e["line0"], b) for b, e in d["entries"].items() if b != "fanatics"]
    if not c: continue
    c.sort(reverse=True)
    for _, b in c:   # highest line that is still executable 45 s later
        e = usable(d, b, "1")
        if e: best.append((d, b, e)); break
rep("best other line, same games", [ret(e, "1") for d, b, e in best])
gaps = [e["line1"] - d["entries"]["fanatics"]["line1"] for d, b, e in best]
P_(f"      how far the best other line sits above Fanatics' line: mean {np.mean(gaps):+.2f}, median {np.median(gaps):+.1f}; share at least 1 point above {100*np.mean([g >= 1 for g in gaps]):.0f}%, 2 points {100*np.mean([g >= 2 for g in gaps]):.0f}%, 3+ {100*np.mean([g >= 3 for g in gaps]):.0f}%")
for lo, hi, nm in ((-99, 0.5, "best other line within half a point of Fanatics or lower"), (0.5, 2, "best other 0.5 to under 2 above"), (2, 99, "best other 2 or more above")):
    sel = [(d, b, e) for (d, b, e), g in zip(best, gaps) if lo <= g < hi]
    rep(f"{nm}: at the best line", [ret(e, "1") for d, b, e in sel]); rep(f"{nm}: same games at Fanatics", [ret(usable(d, 'fanatics', '1'), '1') for d, b, e in sel])
P_("\nD. Same games, Fanatics vs best other, paired difference in return per bet")
dif = [ret(e, "1") - ret(usable(d, "fanatics", "1"), "1") for d, b, e in best]
lo, hi = boot(dif); P_(f"  best other minus Fanatics: {100*np.mean(dif):+.1f} points per bet [{lo:+.1f},{hi:+.1f}] on {len(dif)} games")
P_("\nE. Which book was the highest line, and the win rate at that book")
cnt = collections.Counter(b for d, b, e in best)
for b, n in cnt.most_common(): rep(f"highest was {b}", [ret(e, "1") for d, bb, e in best if bb == b])

P_("\nF. Why another count can differ: Fanatics at its own line under looser trigger rules (45 s entry, lead 20+)")
def variant(lo_s, pace, label, maxage=60):
    v = []
    for ev in m.POLL:
        def pk(P, s, bks):
            if not (lo_s <= s[0] <= 360) or abs(s[1] - s[2]) < 20: return None
            f = m.fresh(ev, P, bks & {"fanatics"}, maxage); c = f.get("fanatics")
            if c and (pace is None or (c[0] - (s[1] + s[2])) / (s[0] / 60) >= pace) and c[2] >= -125: return dict(c=c)
        t = m.first_trigger(ev, pk)
        if not t: continue
        P, s, r = t; ex = m.execute(ev, "fanatics", P)
        if ex and m.grade(ev, ex[0], ex[2]) is not None: v.append((dec(ex[2]) - 1) if m.grade(ev, ex[0], ex[2]) else -1.0)
    rep(label, v)
variant(180, 4.2, "3:00-6:00 left, pace 4.2/min (published rule)")
variant(120, 4.2, "2:00-6:00 left, pace 4.2/min")
variant(180, None, "3:00-6:00 left, no pace rule")
variant(120, None, "2:00-6:00 left, no pace rule")
variant(120, 3.8, "2:00-6:00 left, pace 3.8/min")
variant(180, 4.2, "published rule but a Fanatics line up to 10 minutes old counts", 600)
variant(120, None, "2:00-6:00 left, no pace rule, line up to 10 minutes old", 600)

P_("\nG. Trigger taken from the OTHER books (first poll where any non-Fanatics book qualifies: the 'other books' sample), then a Fanatics bettor entering 45 s later at Fanatics' own line")
og = []; other_best = []; fan_lines = []
for ev in m.POLL:
    def pk(P, s, bks):
        if not (180 <= s[0] <= 360) or abs(s[1] - s[2]) < 20: return None
        f = m.fresh(ev, P, bks - {"fanatics"}); c = [(-v[0], -v[2], b, v) for b, v in f.items() if (v[0] - (s[1] + s[2])) / (s[0] / 60) >= 4.2 and v[2] >= -125]
        if not c: return None
        c.sort(key=lambda x: x[:3]); return dict(book=c[0][2], c=c[0][3])
    t = m.first_trigger(ev, pk)
    if not t: continue
    P, s, r = t; ex_o = m.execute(ev, r["book"], P); ex_f = m.execute(ev, "fanatics", P)
    if ex_o and m.grade(ev, ex_o[0], ex_o[2]) is not None: other_best.append((dec(ex_o[2]) - 1) if m.grade(ev, ex_o[0], ex_o[2]) else -1.0)
    if ex_f and m.grade(ev, ex_f[0], ex_f[2]) is not None:
        og.append((dec(ex_f[2]) - 1) if m.grade(ev, ex_f[0], ex_f[2]) else -1.0)
        if ex_o: fan_lines.append(ex_o[0] - ex_f[0])
rep("highest-line book (published 'other books' row)", other_best)
rep("same triggers, bet at Fanatics' own line at 45 s", og)
if fan_lines: P_(f"      on games where both could be entered, the highest book's line minus Fanatics' line: mean {np.mean(fan_lines):+.2f}, median {np.median(fan_lines):+.1f}, 2+ points above in {100*np.mean([g >= 2 for g in fan_lines]):.0f}%")
json.dump([dict(ev=d["ev"], day=d["day"], lead=d["lead"], entries=d["entries"]) for d in rows], open(OUT.replace(".txt", ".rows.json"), "w"))
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
