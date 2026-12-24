"""WNCAAB live full-game totals: model_total_mean minus the book line, by quarter (college-basketball owner, 2026-12-24).
Population: first live row per game x quarter whose no-vig fair is 0.45..0.55 (a near-even line), regulation games only (OT games dropped);
also line minus final and model minus final. Read-only. Pass flags from `live_edge_accuracy.py --flags-out ... --min-edge-pp 0 --max-quote-age 100000`
(only for the ESPN finals it carries) and the per-day ledger files (full/totals rows).
Usage: python scripts/wncaab_total_quarter_bias_read.py --flags f.jsonl --ledger-dir DIR --start 2026-12-08 --end 2026-12-21
NOTE: after 12-22 09:39Z the served model carries the Q2/Q3 offset (SYNDICATE_WNCAAB_LIVE_TOTAL_QUARTER_OFFSET); a post-12-22 read measures the RESIDUAL."""
import argparse, glob, json, statistics as st

ap = argparse.ArgumentParser()
ap.add_argument("--flags", required=True); ap.add_argument("--ledger-dir", required=True)
ap.add_argument("--periods", type=int, default=4, help="regulation periods: 4 women, 2 men"); ap.add_argument("--start", required=True); ap.add_argument("--end", required=True)
a = ap.parse_args()
fin = {}
for l in open(a.flags):
    f = json.loads(l)
    if f.get("final_home") is not None:
        fin[f["event_id"]] = f["final_home"] + f["final_away"]
first, ot = {}, set()
for fn in sorted(glob.glob(a.ledger_dir + "/*.jsonl")):
    for l in open(fn):
        r = json.loads(l)
        d = r["recorded_at"][:10]
        if not a.start <= d <= a.end or r.get("game_state") != "live" or r["event_id"] not in fin or r.get("model_total_mean") is None:
            continue
        p, fair = r.get("state_period"), r.get("market_fair_prob")
        if p is None or fair is None:
            continue
        if p > a.periods:
            ot.add(r["event_id"]); continue
        if .45 <= fair <= .55:
            first.setdefault((r["event_id"], int(p)), (r["model_total_mean"], r["line"], fin[r["event_id"]]))
se = lambda x: st.pstdev(x) / len(x) ** .5
for q in range(1, a.periods + 1):
    v = [x for (e, p), x in first.items() if p == q and e not in ot]
    if len(v) < 5:
        print(f"Q{q}: n {len(v)}"); continue
    ml = [m - li for m, li, f in v]; lf = [li - f for m, li, f in v]; mf = [m - f for m, li, f in v]
    print(f"Q{q} n{len(v)}: model-line {st.mean(ml):+.2f} se {se(ml):.2f} | line-final {st.mean(lf):+.2f} se {se(lf):.2f} | model-final {st.mean(mf):+.2f} se {se(mf):.2f}")
