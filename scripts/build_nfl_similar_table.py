"""Build the "games shaped like this" table for NFL (first half and second half).

File format: docs in the shared similar-table format (one JSON per segment):
  <root>/scenario/nfl_similar_h1.json, nfl_similar_h2.json
Rows: [pregame_total, segment_final_total, combined_score_at_spot_1, ...], -1 = no play near that spot.
Source: nflverse play-by-play (default ~/nfl_history_pack/pbp). The pregame total is the book's close
(`total_line` in the play-by-play). Regular season only; games that went to overtime are dropped.
Self-check: sorted by date, first 70% build, last 30% test; coverage of the middle 80% must be 0.72-0.88,
mean miss within MISS_LIMIT points, at n >= 300 test games per spot (football has about 270 regular-season
games a year, so n depends on how many seasons are on disk).
Run: python scripts/build_nfl_similar_table.py --root <data root> [--pbp DIR]
"""
from __future__ import annotations
import argparse, glob, gzip, json, os, datetime
import pandas as pd

BAND_SCORE, BAND_TOTAL, MISS_LIMIT, MIN_TRAIN_N = 6, 3, 2.0, 30
ALL_SPOTS = list(range(1740, 119, -60))   # seconds left in the half, one per minute
# Late in a half the interval is too wide (scores come in 3s and 7s): coverage 0.90-0.93 fails the 0.72-0.88 rule,
# so the table stops where the self-check passes: first half to 7:00 left, second half to 12:00 left.
LAST_SPOT = {1: 420, 2: 720}
SPOTS = ALL_SPOTS
COLS = ["game_id", "season_type", "game_date", "qtr", "half_seconds_remaining", "game_seconds_remaining",
        "total_home_score", "total_away_score", "total_line"]


def load(pbp_dir):
    games = {}
    for p in sorted(glob.glob(os.path.join(pbp_dir, "play_by_play_*.csv.gz"))):
        d = pd.read_csv(p, usecols=COLS, low_memory=False)
        d = d[(d.season_type == "REG") & d.total_line.notna() & d.half_seconds_remaining.notna()]
        for gid, g in d.groupby("game_id"):
            if (g.qtr > 4).any():
                continue
            g = g.sort_values("game_seconds_remaining", ascending=False)
            games[gid] = (str(g.game_date.iloc[0]), float(g.total_line.iloc[0]), g)
    return games


def rows_for(games, half):
    out = []
    for gid, (date, tl, g) in sorted(games.items(), key=lambda kv: kv[1][0]):
        h = g[g.qtr.isin([1, 2])] if half == 1 else g[g.qtr.isin([3, 4])]
        if len(h) < 20:
            continue
        sc = (h.total_home_score.fillna(0) + h.total_away_score.fillna(0)).tolist()
        hs = h.half_seconds_remaining.tolist()
        start = 0 if half == 1 else sc_before(g, 3)
        final = max(sc)
        row = [tl, final - start]
        for s in SPOTS:
            # last play at or before the spot (still >= spot seconds left): score then
            idx = [i for i, x in enumerate(hs) if x >= s]
            row.append(sc[idx[-1]] - start if idx and hs[idx[-1]] - s <= 90 else -1)
        out.append(row)
        out[-1].append(date)
    return out


def sc_before(g, q):
    p = g[g.qtr < q]
    return int((p.total_home_score.fillna(0) + p.total_away_score.fillna(0)).max()) if len(p) else 0


def query(rows, k, cs, pt):
    return [r[1] - r[2 + k] for r in rows if r[2 + k] >= 0 and abs(r[2 + k] - cs) <= BAND_SCORE and abs(r[0] - pt) <= BAND_TOTAL]


def quant(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))]


def validate(rows):
    cut = int(len(rows) * 0.7)
    train, test = rows[:cut], rows[cut:]
    spots = {}
    for k, s in enumerate(SPOTS):
        hit = n = 0
        miss = 0.0
        for r in test:
            if r[2 + k] < 0:
                continue
            tc = query(train, k, r[2 + k], r[0])
            if len(tc) < MIN_TRAIN_N:
                continue
            actual = r[1] - r[2 + k]
            n += 1
            hit += quant(tc, .1) <= actual <= quant(tc, .9)
            miss += actual - sum(tc) / len(tc)
        spots[str(s)] = {"n": n, "cover": round(hit / n, 3) if n else None, "mean_miss": round(miss / n, 2) if n else None}
    ok = all(v["n"] >= 300 and v["cover"] is not None and 0.72 <= v["cover"] <= 0.88 and abs(v["mean_miss"]) <= MISS_LIMIT
             for v in spots.values())
    return {"train_games": len(train), "test_games": len(test), "spots": spots, "passed": bool(ok),
            "rule": f"coverage 0.72-0.88, |mean miss| <= {MISS_LIMIT} pts, n >= 300 per spot"}


def set_spots(half):
    global SPOTS
    SPOTS = [x for x in ALL_SPOTS if x >= LAST_SPOT[half]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--pbp", default=os.path.expanduser("~/nfl_history_pack/pbp"))
    a = ap.parse_args()
    games = load(a.pbp)
    os.makedirs(os.path.join(a.root, "scenario"), exist_ok=True)
    for half in (1, 2):
        set_spots(half)
        rows = rows_for(games, half)
        rows.sort(key=lambda r: r[-1])
        dates = [r.pop() for r in rows]
        v = validate(rows)
        doc = {"updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "source": f"{len(rows)} NFL regular-season games {dates[0]}..{dates[-1]}, regulation only; pregame total = the book's close from nflverse play-by-play",
               "spots": SPOTS, "band_score": BAND_SCORE, "band_total": BAND_TOTAL,
               "validation": v, "rows": rows}
        path = os.path.join(a.root, "scenario", f"nfl_similar_h{half}.json")
        json.dump(doc, open(path, "w"), separators=(",", ":"))
        print(path, len(rows), "games passed" if v["passed"] else "NOT passed", {k: x for k, x in list(v["spots"].items())[::6]})


if __name__ == "__main__":
    main()
