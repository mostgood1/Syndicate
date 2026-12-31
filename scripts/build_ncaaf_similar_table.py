"""Build the "games shaped like this" table for college football (first and second half), THIN version.

Same file format as build_nfl_similar_table.py: <root>/scenario/ncaaf_similar_h1.json / _h2.json.
Differences, said plainly in the file:
  * the pregame total is NOT in the source (ESPN score snapshots carry score and clock only), so rows carry
    -1 for it, "band_total" is null and the reader must not filter on it;
  * the held-out set is under 300 games, so validation.passed is False by rule (n >= 300 per spot) even when
    coverage is in range. "thin": true and the measured coverage are written so a reader can choose to show
    points and ranges only, labelled with the count.
Source: ~/hunt_1230/pbp/ncaaf (score snapshots: [ts, period, clock_seconds, home, away]) and finals_ncaaf.json.
Regular season only; games that went past four periods are dropped.
Run: python scripts/build_ncaaf_similar_table.py --root <data root> [--src DIR]
"""
from __future__ import annotations
import argparse, glob, json, os, datetime

BAND_SCORE = 6
MIN_TRAIN_N = 30
ALL_SPOTS = list(range(1740, 119, -60))


def load(src):
    fin = {g["id"]: g for g in json.load(open(os.path.join(src, "finals_ncaaf.json"))) if g.get("done")}
    games = []
    for p in glob.glob(os.path.join(src, "pbp", "ncaaf", "*.json")):
        gid = os.path.basename(p)[:-5]
        f = fin.get(gid)
        if not f or f.get("ot", 4) > 4 or f.get("cat") not in (None, "regular-season"):
            continue
        rows = json.load(open(p))
        if len(rows) >= 40:
            games.append((f["start"], rows))
    games.sort(key=lambda x: x[0])
    return games


def table(games, half):
    per = (1, 2) if half == 1 else (3, 4)
    out = []
    for start, rows in games:
        h = [r for r in rows if r[1] in per]
        if len(h) < 10:
            continue
        base = 0 if half == 1 else max([r[3] + r[4] for r in rows if r[1] <= 2] or [0])
        tl = lambda r: (2 - (r[1] - per[0])) * 900 + r[2] if False else ((per[1] - r[1]) * 900 + r[2])
        pts = [(tl(r), r[3] + r[4] - base) for r in h]
        final = max(p for _, p in pts)
        row = [-1, final]
        for s in ALL_SPOTS:
            c = [p for t, p in pts if t >= s]
            near = [t for t, _ in pts if t >= s]
            row.append(c[near.index(min(near))] if near and min(near) - s <= 90 else -1)
        out.append(row)
    return out


def query(rows, k, cs):
    return [r[1] - r[2 + k] for r in rows if r[2 + k] >= 0 and abs(r[2 + k] - cs) <= BAND_SCORE]


def q(v, p):
    v = sorted(v); return v[min(len(v) - 1, int(p * len(v)))]


def validate(rows):
    cut = int(len(rows) * .7); train, test = rows[:cut], rows[cut:]
    spots = {}
    for k, s in enumerate(ALL_SPOTS):
        hit = n = 0; miss = 0.0
        for r in test:
            if r[2 + k] < 0: continue
            tc = query(train, k, r[2 + k])
            if len(tc) < MIN_TRAIN_N: continue
            a = r[1] - r[2 + k]; n += 1; hit += q(tc, .1) <= a <= q(tc, .9); miss += a - sum(tc) / len(tc)
        spots[str(s)] = {"n": n, "cover": round(hit / n, 3) if n else None, "mean_miss": round(miss / n, 2) if n else None}
    return {"train_games": len(train), "test_games": len(test), "spots": spots, "passed": False, "thin": True,
            "rule": "coverage 0.72-0.88, n >= 300 per spot; college football has far fewer games on disk, so passed is False by rule"}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--root", required=True)
    ap.add_argument("--src", default=os.path.expanduser("~/hunt_1230")); a = ap.parse_args()
    games = load(a.src)
    os.makedirs(os.path.join(a.root, "scenario"), exist_ok=True)
    for half in (1, 2):
        rows = table(games, half); v = validate(rows)
        doc = {"updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "source": f"{len(rows)} college football regular-season games (this season only), regulation only; NO pregame total (not in the source), points and ranges by score and clock only",
               "spots": ALL_SPOTS, "band_score": BAND_SCORE, "band_total": None, "validation": v, "rows": rows}
        path = os.path.join(a.root, "scenario", f"ncaaf_similar_h{half}.json")
        json.dump(doc, open(path, "w"), separators=(",", ":"))
        ok = [(k, x["n"], x["cover"], x["mean_miss"]) for k, x in list(v["spots"].items())[::5]]
        print(path, len(rows), "games, test", v["test_games"], ok)


if __name__ == "__main__":
    main()
