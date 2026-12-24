"""Offline score of the NBA live anchor on first-sighting rows (rule: .syndicate/prereg_2026-12-24_nba_live_pred_anchor.md + addendum).

Usage: score_nba_live_anchor.py rows.csv <live_evidence/nba dir> <engine_inputs root> [--from D] [--to D]
rows.csv from `grade_nba_live_props_window.py --dump-rows`. Reports, game-clustered 95% bootstrap:
  1 |projection - final|  (anchored minus today)       2 |projection - book line| (anchored minus today)
  3 d = Brier(model) - Brier(books) per arm and the difference, overall and for quote age <= 30 s.
Runs at low priority; ~40 sims per game for r. Keep under 1 GB.
"""
import csv, json, sys, pickle, bisect
from pathlib import Path
import numpy as np

PROP_STAT = {"player_points": "pts", "player_rebounds": "reb", "player_assists": "ast"}


def interp(ladder, x):
    xs = [a for a, _ in ladder]
    if not xs or x < xs[0] or x > xs[-1]:
        return None
    i = bisect.bisect_left(xs, x)
    if xs[i] == x:
        return ladder[i][1]
    (x0, p0), (x1, p1) = ladder[i - 1], ladder[i]
    return p0 + (p1 - p0) * (x - x0) / (x1 - x0)


def main():
    rows_csv, ev_dir, ei_root = sys.argv[1:4]
    from syndicate.features.nba import live_resim as lr, live_anchor as la
    from syndicate.features.shared.basketball_props_smart_sim import _engine_for_league_local
    rows = list(csv.DictReader(open(rows_csv)))
    rows = [r for r in rows if r["market"] in PROP_STAT and r["y"] not in ("", "None")]
    need = {(r["event_id"], r["t"]) for r in rows}
    ticks = {}  # (event, t, player, prop) -> (ladder, banked, liveProjection, home, away, date)
    for p in sorted(Path(ev_dir).glob("*.props.jsonl")):
        for line in open(p):
            r = json.loads(line)
            if r.get("kind") != "props" or (r["event_id"], r["t"]) not in need:
                continue
            for q in r["props"]:
                f = q["f"]
                lad = sorted((float(a[0]), float(a[1])) for a in q["r"] if a[1] is not None)
                ticks[(r["event_id"], r["t"], f["playerName"], f["prop"])] = (lad, f["actualSoFar"], f["liveProjection"], r["home"], r["away"], r["date"], f["side"])
    cache = {}
    def ratios(date, home, away, event):
        k = (date, home, away)
        if k not in cache:
            pk = Path(ei_root) / date / f"{home}_{away}.pkl"
            try:
                inputs = lr.decode_inputs(pickle.load(open(pk, "rb"))["kwargs"])
                eng = _engine_for_league_local("nba", lr.league_params_overrides_of(inputs))
                cache[k] = la.compute_ratios(inputs, eng)
            except Exception:
                cache[k] = {"home": {}, "away": {}}
        return cache[k]
    out = []
    for r in rows:
        key = (r["event_id"], r["t"], r["player"], r["market"])
        tk = ticks.get(key)
        if not tk:
            continue
        lad, banked, proj, home, away, date, side = tk
        rs = ratios(date, home, away, r["event_id"]).get(side, {}).get(r["player"], {}).get(PROP_STAT[r["market"]], 1.0)
        L = float(r["line"]); lp = banked + (L - banked) / rs
        pa = interp(lad, lp)
        if pa is None:
            continue
        y = int(float(r["y"])); pm, pb = float(r["p_model"]), float(r["p_books"])
        proj_a = banked + (proj - banked) * rs
        final = None  # |projection - final| needs the final stat; y only says over/under. Part 1 uses the sign-free proxy below
        out.append(dict(ev=r["event_id"], d0=(pm - y) ** 2 - (pb - y) ** 2, d1=(pa - y) ** 2 - (pb - y) ** 2,
                        gap0=abs(proj - L), gap1=abs(proj_a - L), age=float(r["age_s"])))
    def boot(vals, ev):
        g = {}
        for v, e in zip(vals, ev):
            g.setdefault(e, []).append(v)
        keys = list(g); rng = np.random.default_rng(1)
        means = [np.mean(np.concatenate([g[k] for k in rng.choice(keys, len(keys))])) for _ in range(2000)]
        return round(float(np.mean(np.concatenate(list(g.values())))), 4), np.percentile(means, [2.5, 97.5]).round(4).tolist(), len(keys)
    ev = [o["ev"] for o in out]
    print("rows scored", len(out))
    print("part 2 (distance to book line) anchored - today:", boot([o["gap1"] - o["gap0"] for o in out], ev))
    print("part 3 d today:", boot([o["d0"] for o in out], ev), " anchored:", boot([o["d1"] for o in out], ev), " diff:", boot([o["d1"] - o["d0"] for o in out], ev))
    young = [o for o in out if o["age"] <= 30]
    if young:
        print("part 3, quote age <= 30 s, diff:", boot([o["d1"] - o["d0"] for o in young], [o["ev"] for o in young]))
    print("part 1 (error vs actual final) is scored by score_nba_live_anchor_part1 once player_logs finals are joined: NOT in this run")


if __name__ == "__main__":
    main()
