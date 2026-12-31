"""Build the full-game "games shaped like this" table for WOMEN's college basketball from saved ESPN play-by-play (one small file per game:
[[wall_clock, period, clock_seconds_left_in_period, away_score, home_score], ...], 4 ten-minute quarters) and write ONE file, <data root>/scenario/wncaab_similar_game.json.

Same method and the same held-out self-check as scripts/build_ncaab_similar_table.py, with one difference that is printed in the file: these past games carry NO pregame total, so games are
matched on the combined score and the clock only (not on the game's expected total). The table is therefore less sharp than the men's one; the app shows its numbers only when
its held-out check passed, and says it has no pregame total in it.

Spots are seconds left in regulation (40:00 down to 5:00, every minute). Games that went to overtime, or whose last play is not the end of the fourth quarter, are dropped.
    python scripts/build_wncaab_similar_table.py --root <data root> [--src ~/hunt_1230/pbp/hist_wncaab]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

PLEN = 600                      # seconds in a period: 10 minutes in women's college, 12 in the NBA (--nba)
SPOTS = tuple(range(38 * 60, 4 * 60, -60))      # seconds left in regulation
GAP_S = 30.0
BAND_SCORE = 5
MIN_N = 30
COVER_OK = (0.72, 0.88)
MAX_MISS = 2.0
CHECK_SPOTS = (1200, 600)       # half-time-ish and ten minutes left


def left(p: int, c: float) -> float:
    return (4 - p) * PLEN + c


def rows_from(src: Path) -> list[dict]:
    out = []
    for f in sorted(src.glob("*.json")):
        try:
            plays = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not plays or not isinstance(plays, list):
            continue
        if any(p[1] > 4 for p in plays) or plays[-1][1] != 4 or plays[-1][2] > 10:
            continue
        final = plays[-1][3] + plays[-1][4]
        if final < (150 if PLEN == 720 else 60):
            continue
        spots = {}
        for s in SPOTS:
            sel = next((p for p in plays if left(p[1], p[2]) <= s), None)
            if sel is None or s - left(sel[1], sel[2]) > GAP_S:
                continue
            spots[s] = sel[3] + sel[4]
        out.append({"id": f.stem, "date": plays[0][0], "final": final, "spots": spots})
    return out


def _q(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def lookup(rows: list[dict], secs: int, score: float) -> dict | None:
    to_go = [r["final"] - r["spots"][secs] for r in rows if secs in r["spots"] and abs(r["spots"][secs] - score) <= BAND_SCORE]
    if len(to_go) < MIN_N:
        return None
    return {"n": len(to_go), "mean": sum(to_go) / len(to_go), "p10": _q(to_go, 0.1), "p90": _q(to_go, 0.9)}


def validate(rows: list[dict]) -> dict:
    rows = sorted(rows, key=lambda r: r["date"])
    cut = int(len(rows) * 0.7)
    train, test = rows[:cut], rows[cut:]
    res = {"train_games": len(train), "test_games": len(test), "spots": {}}
    for secs in CHECK_SPOTS:
        inside = miss = n = 0
        for r in test:
            if secs not in r["spots"]:
                continue
            est = lookup(train, secs, r["spots"][secs])
            if not est:
                continue
            real = r["final"] - r["spots"][secs]
            n += 1
            inside += int(est["p10"] <= real <= est["p90"])
            miss += real - est["mean"]
        if n:
            res["spots"][str(secs)] = {"n": n, "inside_80": round(inside / n, 3), "mean_miss": round(miss / n, 2)}
    res["passed"] = bool(res["spots"]) and len(res["spots"]) == len(CHECK_SPOTS) and all(
        COVER_OK[0] <= v["inside_80"] <= COVER_OK[1] and abs(v["mean_miss"]) <= MAX_MISS and v["n"] >= 300 for v in res["spots"].values())
    return res


def build(src: Path) -> dict:
    rows = rows_from(src)
    return {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": f"{src.name} ({len(rows)} regulation {'NBA' if PLEN == 720 else 'women'}'s games; no pregame total in this table)".replace("NBA's", "NBA"),
            "spots": list(SPOTS), "band_score": BAND_SCORE, "band_total": None, "validation": validate(rows),
            "rows": [[0, r["final"]] + [r["spots"].get(s, -1) for s in SPOTS] for r in rows]}


def main() -> int:
    global PLEN, SPOTS, BAND_SCORE, CHECK_SPOTS, MAX_MISS
    ap = argparse.ArgumentParser()
    ap.add_argument("--nba", action="store_true", help="NBA: 12-minute quarters, spots 46:00 to 5:00 left, writes nba_similar_game.json (no pregame total in the past games either)")
    ap.add_argument("--root", default=None)
    ap.add_argument("--src", default=None)
    a = ap.parse_args()
    root = Path(a.root) if a.root else Path(os.environ.get("SYNDICATE_DATA_ROOT") or ".")
    src = Path(a.src) if a.src else Path.home() / "hunt_1230" / "pbp" / ("hist_nba" if a.nba else "hist_wncaab")
    outname = "nba_similar_game.json" if a.nba else "wncaab_similar_game.json"
    if a.nba:
        PLEN, SPOTS, BAND_SCORE, CHECK_SPOTS, MAX_MISS = 720, tuple(range(46 * 60, 4 * 60, -60)), 7, (1440, 720), 3.0
    doc = build(src)
    out = root / "scenario" / outname
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)
    print(f"WSIMILAR_TABLE games={len(doc['rows'])} validation={json.dumps(doc['validation'])}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
