"""Reconcile the men's Fanatics blowout under: poll-based rebuild (275 triggers) against my reading-grid rebuild (52 games), game by game.
Usage: mens_fanatics_reconcile.py POLLROWS_JSON MYROWS_CSV OUT_TXT [WORKDIR_GAP]
POLLROWS_JSON from mens_fanatics_poll_rows.py; MYROWS_CSV from basketball_womens_blowout_three_questions.py (SPORT=ncaab)."""
import sys, json, csv, glob, os, random, statistics as st, datetime as dt, importlib.util
from collections import defaultdict, Counter
POLL, MINE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
WG = sys.argv[4] if len(sys.argv) > 4 else os.path.expanduser("~/w6work/gap")
out = []; P = out.append
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
def ret(px, win):
    if win is None or px is None: return None
    return (dec(px) - 1) if win else -1.0
def boot(v, n=2000, seed=20270101):
    if len(v) < 5: return None
    r = random.Random(seed); m = len(v); xs = sorted(sum(v[r.randrange(m)] for _ in range(m)) / m for _ in range(n)); return xs[int(.05 * n)], xs[int(.95 * n)]
def fm(v):
    if not v: return "no games"
    ci = boot(v); w = sum(1 for x in v if x > 0); l = sum(1 for x in v if x < 0)
    return f"{len(v):3d} g {w}-{l} {100*sum(v)/len(v):+6.1f}%" + (f" [90% {100*ci[0]:+.1f}, {100*ci[1]:+.1f}]" if ci else "")
poll = {r["espn"]: r for r in json.load(open(POLL))}
for r in poll.values():
    r["ret0"] = ret(r["px0"], r["win0"]); r["ret1"] = ret(r.get("px1"), r.get("win1")) if r["ex"] else None
mine = {}
for r in csv.DictReader(open(MINE)):
    if r.get("rec") == "FANATICS" and r["set"] == "history":
        mine[r["game"]] = r
for r in mine.values():
    for k in ("ret_0", "ret_45", "ret_30", "ret_60"):
        r[k] = float(r[k]) if r[k] not in ("", None) else None
    r["T"] = float(r["T"])
DAYS = lambda d: "2026-11-09" <= d <= "2026-12-29"
MISSING_Q = lambda d: "2026-12-24" <= d <= "2026-12-27"      # my local men's quote log lacks these days
P(f"poll-based Fanatics triggers: {len(poll)} games (dates {min(r['day'] for r in poll.values())}..{max(r['day'] for r in poll.values())}); mine: {len(mine)} games")
both = [g for g in mine if g in poll]; only_m = [g for g in mine if g not in poll]; only_p = [g for g in poll if g not in mine]
P(f"overlap {len(both)}; only in mine {len(only_m)}; only in the poll-based set {len(only_p)}")
# ---- 1. same game, two methods
P("\n=== 1. The games BOTH methods trigger: same prices? ===")
rows = []
for g in both:
    a, b = mine[g], poll[g]
    rows.append(dict(g=g, day=b["day"], dT=float(a["T"]) - b["P"], lead_m=float(a["lead"]), lead_p=b["lead"], line_m=float(a["line0"]), line_p=b["line0"],
                     px_m=a["under_0"], px_p=b["px0"], e_line_m=a["line_45"], e_px_m=a["under_45"], e_line_p=b.get("line1"), e_px_p=b.get("px1"), r45_m=a["ret_45"], r1_p=b["ret1"], r0_m=a["ret_0"], r0_p=b["ret0"]))
def med(x): return st.median(x) if x else float("nan")
P(f"  trigger time, mine minus poll-based: median {med([r['dT'] for r in rows]):+.0f} s, share within 60 s {sum(abs(r['dT'])<=60 for r in rows)}/{len(rows)}")
P(f"  same Fanatics line at the trigger: {sum(r['line_m']==r['line_p'] for r in rows)}/{len(rows)}; same entry line: {sum(str(r['e_line_m'])!='' and r['e_line_p'] is not None and r['e_line_m'] not in ('',None) and float(r['e_line_m'])==r['e_line_p'] for r in rows)}/{len(rows)}")
both_ok = [r for r in rows if r["r45_m"] is not None and r["r1_p"] is not None]
P(f"  returns on the {len(both_ok)} overlap games with an entry in both: mine at +45 s {fm([r['r45_m'] for r in both_ok])} | poll-based executable {fm([r['r1_p'] for r in both_ok])}")
flips = sum(1 for r in both_ok if (r['r45_m'] > 0) != (r['r1_p'] > 0))
P(f"  same game, different outcome (one wins, one loses): {flips}/{len(both_ok)} (a different line or a different trigger time)")
P(f"  at the trigger line: mine {fm([r['r0_m'] for r in rows if r['r0_m'] is not None])} | poll-based {fm([r['r0_p'] for r in rows if r['r0_p'] is not None])}")
# ---- 2. mine only
P("\n=== 2. Games only my rebuild triggers ===")
om = [mine[g] for g in only_m if mine[g]["ret_45"] is not None]
P(f"  {len(only_m)} games; mine at +45 s {fm([r['ret_45'] for r in om])}")
# ---- 3. poll-only: why dropped
P("\n=== 3. The poll-based games my rebuild does not trigger: where do they drop? ===")
spec = importlib.util.spec_from_file_location("gg", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "basketball_gap_alert_grade.py"))
sys.argv = ["x", WG]
G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
# readings by ESPN id
le = defaultdict(list)
for f in sorted(glob.glob(f"{WG}/le/ncaab/*.jsonl")):
    for l in open(f):
        try: r = json.loads(l)
        except ValueError: continue
        if r.get("source") != "live_resim" or not r.get("state"): continue
        le[r["event_id"]].append(r)
qev_dates = set(os.path.basename(f)[6:16] for f in glob.glob(f"{WG}/q/ncaab_*.jsonl.gz"))
reasons = {}
for g in only_p:
    b = poll[g]; d = b["day"]
    if not DAYS(d) or d < "2026-11-09":
        reasons[g] = "A: before 11-09 (no live readings exist)"; continue
    if MISSING_Q(d):
        reasons[g] = "B: 12-24..12-27 (my local men's quote log lacks these days)"; continue
    rs = le.get(g)
    if not rs:
        reasons[g] = "C: game has no live readings at all"; continue
    win = [r for r in rs if r["state"]["period"] == 2 and 180 <= float(r["state"]["clockSeconds"]) <= 360 and abs(r["state"]["homeScore"] - r["state"]["awayScore"]) >= 20]
    if not win:
        reasons[g] = "D: no reading in the 3-6 min window with a 20+ lead"; continue
    ok = [r for r in win if r["state"].get("scoreSource") != "pbp_lagging_header" and not r.get("carried") and G.ep(r["observed_at"]) - G.ep(r["as_of"]) <= 90]
    if not ok:
        reasons[g] = "E: every window reading is lagging/carried/stale (filtered)"; continue
    reasons[g] = "F: readings pass; dropped by the Fanatics quote test (fresh line, 4.2/min need, -125 or better)"
json.dump(reasons, open(os.path.expanduser("~/w6work/mn/reconcile_reasons.json"), "w"))
cnt = Counter(reasons.values())
for k in sorted(cnt):
    sub = [poll[g] for g in only_p if reasons[g] == k]
    P(f"  {k}: {cnt[k]} games; poll-based executable {fm([r['ret1'] for r in sub if r['ret1'] is not None])}")
P(f"  all poll-only: {fm([poll[g]['ret1'] for g in only_p if poll[g]['ret1'] is not None])}")
# ---- 4. apples to apples
P("\n=== 4. Like for like ===")
win_dates = [g for g in poll if DAYS(poll[g]["day"]) and not MISSING_Q(poll[g]["day"])]
P(f"  poll-based games on my usable dates (11-09..12-29 minus 12-24..12-27): {fm([poll[g]['ret1'] for g in win_dates if poll[g]['ret1'] is not None])}")
for lo, hi, nm in ((20, 29.9, "lead 20-29"), (30, 999, "lead 30+")):
    P(f"  {nm}: poll-based (all dates) {fm([poll[g]['ret1'] for g in poll if lo <= poll[g]['lead'] <= hi and poll[g]['ret1'] is not None])} | poll-based on my usable dates {fm([poll[g]['ret1'] for g in win_dates if lo <= poll[g]['lead'] <= hi and poll[g]['ret1'] is not None])} | mine {fm([mine[g]['ret_45'] for g in mine if lo <= float(mine[g]['lead']) <= hi and mine[g]['ret_45'] is not None])}")
    P(f"       overlap games only: poll-based {fm([poll[g]['ret1'] for g in both if lo <= poll[g]['lead'] <= hi and poll[g]['ret1'] is not None])} | mine {fm([mine[g]['ret_45'] for g in both if lo <= poll[g]['lead'] <= hi and mine[g]['ret_45'] is not None])}")
# ---- 5. entry delay sensitivity in the poll-based set (lag files given separately)
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
