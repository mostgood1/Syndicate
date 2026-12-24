"""Re-grade the NHL live moneyline >= 10 pp cell (the live rail's green candidate) by era and by row kind.

Same row rules as `nhl_live_cell_grade.py lines --strict`: full-game live h2h ledger rows, model and fair present, STRICT
(live_state_as_of <= quote_updated_at), one row per (game, line, score), quote age <= 120 s, |model - fair| >= 10 pp, every
sighting. Brier(model) - Brier(market), game bootstrap CI95 (2000). Finals from api-web (finals.json: date,home,away,hs,as_).
Splits: before/after the 12-08 load; INTERMISSION rows (state_period >= 2 and state_clock_seconds >= 1199: the lane resumed
at the start of the next period, with a number frozen by the intermission memo); period; model-lean side.
Usage: python scripts/nhl_live_ml_cell_regrade.py --ledger-dir DIR --finals finals.json
"""
import argparse, collections, datetime as dt, glob, json, random, re

nick = lambda s: re.sub(r"[^a-z]", "", str(s).lower().split()[-1]) if s else ""
U = lambda v: (dt.datetime.fromisoformat(str(v).strip().replace("Z", "+00:00")) if v else None)


def utc(v):
    try:
        t = U(v)
    except ValueError:
        return None
    return t if t is None or t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def boot(rows, key, n=2000):
    by = collections.defaultdict(list)
    for r in rows: by[r["ev"]].append(r)
    gs = list(by); rng = random.Random(7)
    f = lambda T: sum((r["p"] - r["y"]) ** 2 - (r["f"] - r["y"]) ** 2 for r in T) / len(T)
    vals = sorted(f([r for g in rng.choices(gs, k=len(gs)) for r in by[g]]) for _ in range(n))
    dates = sorted({r["d"] for r in rows})
    lodo = max(f([r for r in rows if r["d"] != d]) for d in dates) if len(dates) > 1 else float("nan")
    return f(rows), vals[int(n * .025)], vals[int(n * .975) - 1], len(gs), len(dates), lodo


def show(label, rows):
    if len(rows) < 15:
        print(f"{label:44s} n={len(rows)} (<15)"); return
    m, lo, hi, g, nd, lodo = boot(rows, "p")
    print(f"{label:44s} rows {len(rows):4d} games {g:3d} dates {nd:2d}  dBrier {m:+.4f} [{lo:+.4f},{hi:+.4f}]  LODO {lodo:+.4f}")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--ledger-dir", required=True); ap.add_argument("--finals", required=True)
    ap.add_argument("--split", default="2026-12-08"); a = ap.parse_args()
    fin = {}
    for r in json.load(open(a.finals)):
        if r["hs"] is not None: fin[(r["date"], nick(r["home"]), nick(r["away"]))] = (r["hs"], r["as_"])
    rows, seen = [], set()
    for f in sorted(glob.glob(a.ledger_dir + "/live_gameline_ledger_*.jsonl")):
        d = f[-16:-6]
        for line in open(f):
            if '"full"' not in line or '"live"' not in line: continue
            r = json.loads(line)
            if r.get("segment") != "full" or r.get("game_state") != "live" or r.get("market") != "h2h": continue
            p, fq = r.get("model_home_win_prob"), r.get("market_fair_prob")
            if p is None or fq is None: continue
            sa, qu = utc(r.get("live_state_as_of")), utc(r.get("quote_updated_at"))
            if sa is None or qu is None or sa > qu: continue
            qa = r.get("quote_age_seconds")
            if qa is None or qa > 120: continue
            key = (r["event_id"], r.get("line"), r.get("home_score"), r.get("away_score"))
            if key in seen: continue
            seen.add(key)
            hn, an = nick(r["home_team"]), nick(r["away_team"])
            res = None
            for off in (0, -1, 1):
                dd = (dt.date.fromisoformat(d) + dt.timedelta(off)).isoformat()
                if (dd, hn, an) in fin: res = fin[(dd, hn, an)]; break
            if res is None or res[0] == res[1]: continue
            per, clk = r.get("state_period") or 0, r.get("state_clock_seconds")
            rows.append(dict(ev=r["event_id"], d=d, p=p, f=fq, y=1.0 if res[0] > res[1] else 0.0, per=per,
                             inter=bool(per >= 2 and clk is not None and clk >= 1199), gap=abs(p - fq) * 100,
                             side="home" if p > fq else "away", carried=bool(r.get("carried_forward"))))
    cell = [r for r in rows if r["gap"] >= 10]
    print(f"strict qa<=120 rows {len(rows)}; >=10pp cell rows {len(cell)}")
    pre = [r for r in cell if r["d"] < a.split]; post = [r for r in cell if r["d"] >= a.split]
    show("cell, all", cell); show(f"cell, before {a.split}", pre); show(f"cell, {a.split} on", post)
    show("cell, 11-24..12-07", [r for r in cell if "2026-11-24" <= r["d"] <= "2026-12-07"])
    for lab, S in (("before", pre), ("after", post)):
        show(f"  {lab}: intermission-resume rows", [r for r in S if r["inter"]])
        show(f"  {lab}: in-play rows (not intermission)", [r for r in S if not r["inter"]])
        for p in (1, 2, 3): show(f"  {lab}: in-play period {p}", [r for r in S if not r["inter"] and r["per"] == p])
        for sd in ("home", "away"): show(f"  {lab}: in-play, model leans {sd}", [r for r in S if not r["inter"] and r["side"] == sd])
    inter_share = lambda S: (sum(r["inter"] for r in S) / len(S)) if S else float("nan")
    print(f"intermission-resume share of the cell: before {inter_share(pre):.2f}  after {inter_share(post):.2f}")
    print("rows per game: before %.1f after %.1f" % (len(pre) / max(1, len({r['ev'] for r in pre})), len(post) / max(1, len({r['ev'] for r in post}))))

main()
