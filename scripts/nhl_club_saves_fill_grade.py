#!/usr/bin/env python3
"""NHL club saves: could the Polymarket price have been BET, and at what ROI? (read-only)

Lane `nhl-period-lines`, 2026-12-22 (coordinator: a 0.022 Brier gap at the last price is large enough to suspect stale or empty
books). What the venue history on disk holds (`venue_daily_odds`): per slug, points `{ts, yes, no}` where `yes` / `no` are the YES
ask and the NO ask (a buyer's price on each side). NO bid, NO size, NO last trade for Polymarket (`polymarket_daily_rows` fills none of
the depth fields). A point is appended only when the price MOVED, so the age of the last pregame point is a floor on how long the
price sat unchanged (capped by `last_seen`). So fillable SIZE cannot be checked from disk; the ask itself can.

Bets (flat 1 contract each, buying at the ask, taker fee = theta p (1-p), theta 0.0695, `venue_fees.polymarket_fee_dollars`):
  take YES if p_model - yes_ask - fee > T, take NO if (1 - p_model) - no_ask - fee > T (the larger edge wins; no bet otherwise).
Price = the LAST point at or before puck drop; `no` carried forward from the last earlier non-null point when the last point's is null.
ROI = total profit / total cost, game-clustered bootstrap CI95. Model, outcomes, matching: as in nhl_club_saves_venue_grade.py.
Split by price age at puck drop (time since the last point, capped at last_seen): <30 min, 30 min-2 h, 2-6 h, >= 6 h.

    nice -n 19 python scripts/nhl_club_saves_fill_grade.py --data-root ~/syndicate-prod/data --start 2026-12-07 --end 2026-12-21
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import nhl_club_saves_relief_grade as G  # noqa: E402
import nhl_club_saves_mean_fit as F  # noqa: E402
import nhl_club_saves_venue_grade as V  # noqa: E402
from syndicate.features.nhl.prop_projections import nb_p_over  # noqa: E402

THETA = 0.0695
AGE_BUCKETS = (("<30m", 0, 1800), ("30m-2h", 1800, 7200), ("2h-6h", 7200, 21600), (">=6h", 21600, 10**9))


def fee(p: float) -> float:
    return THETA * p * (1.0 - p)


def boot_roi(bets, rng, boot=2000):
    by = defaultdict(lambda: [0.0, 0.0])
    for g, profit, cost in bets:
        by[g][0] += profit
        by[g][1] += cost
    games = list(by.values())
    tot_c = sum(c for _, c in games)
    roi = sum(p for p, _ in games) / tot_c if tot_c else 0.0

    def one():
        pick = [rng.choice(games) for _ in games]
        c = sum(x[1] for x in pick)
        return sum(x[0] for x in pick) / c if c else 0.0

    v = sorted(one() for _ in range(boot))
    return roi, v[int(0.025 * boot)], v[int(0.975 * boot) - 1], len(games)


def grade(root: Path, start: str, end: str, dump_path: str | None = None) -> dict:
    cache = root / "nhl_source" / "data" / "ingestion_cache"
    fin, names, st = G.finals(cache), G.team_names(cache), V.starts(cache)
    rng = random.Random(7)
    anchored: dict[tuple[str, str], float] = {}
    days = sorted({os.path.basename(p).split("__")[0] for p in glob.glob(str(root / "reports/intelligence/opportunity_population/*__nhl__part*.jsonl"))})
    for d in days:
        if start <= d <= end:
            for club, (_s, anc) in F.means(root, d).items():
                abbr = names.get(club)
                if abbr and anc:
                    anchored[(d, abbr.lower())] = anc
    dump: list[dict] = []
    quotes = []  # (game, date, p_model, yes_ask, no_ask|None, age_s, y)
    for path in sorted(glob.glob(str(root / "reports/intelligence/venue_odds/polymarket__nhl__*.json"))):
        try:
            data = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for slug, m in (data.get("markets") or {}).items():
            g = V.SLUG.match(slug)
            if not g:
                continue
            d, club, n = g["date"], g["club"], int(g["n"])
            key, fkey = (d, club), (d, club.upper())
            if not (start <= d <= end) or key not in anchored or fkey not in fin or key not in st:
                continue
            drop = datetime.fromisoformat(st[key].replace("Z", "+00:00"))
            pts = sorted((datetime.fromisoformat(p["ts"].replace("Z", "+00:00")), p.get("yes"), p.get("no"))
                         for p in m.get("points") or [] if p.get("ts") and p.get("yes") is not None)
            pre = [x for x in pts if x[0] <= drop]
            if not pre:
                continue
            ts, yes, no = pre[-1]
            if no is None:
                no = next((x[2] for x in reversed(pre) if x[2] is not None), None)
            seen = m.get("last_seen")
            end_t = min(drop, datetime.fromisoformat(seen.replace("Z", "+00:00"))) if seen else drop
            age = max(0.0, (end_t - ts).total_seconds())
            p = nb_p_over(n - 0.5, anchored[key] + G.RELIEF, G.K_ON)
            quotes.append((fin[fkey][1], d, p, float(yes), None if no is None else float(no), age, 1.0 if fin[fkey][0] >= n else 0.0))
            dump.append({'slug': slug, 'game_date': d, 'club': club, 'gte_n': n, 'game_id': fin[fkey][1], 'realised_club_saves': fin[fkey][0],
                         'anchored_starter_mean': round(anchored[key], 4), 'model_p_yes': round(p, 4), 'yes_ask': yes, 'no_ask': no,
                         'last_point_ts': ts.isoformat(), 'puck_drop': drop.isoformat(), 'price_age_s': int(age), 'yes_won': int(fin[fkey][0] >= n)})
    if dump_path:
        import csv
        with open(dump_path, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(dump[0]))
            w.writeheader()
            w.writerows(sorted(dump, key=lambda r: (r['game_date'], r['slug'])))
    out = {"window": [start, end], "priced_rungs": len(quotes), "rungs_without_no_ask": sum(1 for q in quotes if q[4] is None), "by_threshold": {}}
    for thr in (0.0, 0.03, 0.05):
        bets = []  # (game, profit, cost, age)
        for g, d, p, yes, no, age, y in quotes:
            ey = p - yes - fee(yes)
            en = (1 - p) - no - fee(no) if no is not None else -9
            if max(ey, en) <= thr:
                continue
            if ey >= en:
                bets.append((g, (y - yes - fee(yes)), yes + fee(yes), age, "YES"))
            else:
                bets.append((g, ((1 - y) - no - fee(no)), no + fee(no), age, "NO"))
        res = {"bets": len(bets), "yes_bets": sum(1 for b in bets if b[4] == "YES"), "no_bets": sum(1 for b in bets if b[4] == "NO")}
        if bets:
            roi, lo, hi, games = boot_roi([(b[0], b[1], b[2]) for b in bets], rng)
            res.update({"games": games, "roi": round(roi, 4), "ci95": [round(lo, 4), round(hi, 4)],
                        "mean_price": round(sum(b[2] for b in bets) / len(bets), 3)})
            res["by_age"] = {}
            for name, lo_s, hi_s in AGE_BUCKETS:
                sub = [b for b in bets if lo_s <= b[3] < hi_s]
                if len(sub) >= 20:
                    r, l, h, gm = boot_roi([(b[0], b[1], b[2]) for b in sub], rng)
                    res["by_age"][name] = {"bets": len(sub), "games": gm, "roi": round(r, 4), "ci95": [round(l, 4), round(h, 4)]}
                else:
                    res["by_age"][name] = {"bets": len(sub)}
        out["by_threshold"][f"edge>{thr:g}"] = res
    out["age_share_of_priced_rungs"] = {name: round(sum(1 for q in quotes if lo_s <= q[5] < hi_s) / max(1, len(quotes)), 3) for name, lo_s, hi_s in AGE_BUCKETS}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--start", default="2026-12-07")
    ap.add_argument("--end", required=True)
    ap.add_argument("--dump", help="write every graded rung (slug, model p, asks, outcome) to this csv")
    a = ap.parse_args(argv)
    print(json.dumps(grade(Path(os.path.expanduser(a.data_root)), a.start, a.end, a.dump), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
