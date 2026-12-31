"""Static "what usually happens on this drive" table for NFL, from play-by-play. DISPLAY ONLY: never feeds a model or a bet.

One row per (down group, yards-to-the-end-zone band). Down groups: 1st, 2nd, 3rd short (3 yards or fewer to go), 3rd long
(4 or more), 4th. Bands of 10 yards (1-10 ... 91-99), merged with a neighbour until a cell has >= MIN_CASES drives; a cell
that cannot reach it is dropped. A drive is counted ONCE per cell (its first play there). Outcome = how that drive ended:
touchdown, field goal, or no points (punt, turnover, turnover on downs, missed field goal, safety, opponent touchdown).
Time = game seconds from that play to the start of the drive's last play (so a final kick or punt adds a few seconds not counted).
Plays counted: pass, run, punt, field goal attempts (so 4th down includes the usual punt or kick).
Left out: drives that end a half or the game, and drives containing a QB kneel. Regular season only.
Run: python scripts/build_football_drive_base_rates.py [--pbp DIR] [--seasons 2023,2024,2025] --out FILE
"""
from __future__ import annotations
import argparse, glob, json, os, datetime
import pandas as pd

MIN_CASES = 100
COLS = ["game_id", "season_type", "drive", "qtr", "down", "ydstogo", "yardline_100", "game_seconds_remaining",
        "play_type", "fixed_drive_result", "season"]
TD, FG = "Touchdown", "Field goal"
EXCL_RESULTS = {"End of half", "End of game"}


def down_group(down, togo):
    if down == 1: return "1st"
    if down == 2: return "2nd"
    if down == 3: return "3rd short" if togo <= 3 else "3rd long"
    if down == 4: return "4th"
    return None


def load(pbp, seasons):
    frames = []
    for s in seasons:
        d = pd.read_csv(os.path.join(pbp, f"play_by_play_{s}.csv.gz"), usecols=[c for c in COLS if c != "season"], low_memory=False)
        d["season"] = s
        frames.append(d[d.season_type == "REG"])
    return pd.concat(frames, ignore_index=True)


def cases(d):
    out = []
    d = d.sort_values(["game_id", "drive", "game_seconds_remaining"], ascending=[True, True, False])
    for (gid, drv), g in d.groupby(["game_id", "drive"], sort=False):
        if pd.isna(drv): continue
        res = g.fixed_drive_result.dropna()
        if res.empty or res.iloc[0] in EXCL_RESULTS or (g.play_type == "qb_kneel").any(): continue
        res = res.iloc[0]
        plays = g[g.down.notna() & g.yardline_100.notna() & (g.play_type.isin(["pass", "run", "punt", "field_goal"]))]
        if plays.empty: continue
        end_t = g.game_seconds_remaining.min()
        seen = set()
        for _, r in plays.iterrows():
            grp = down_group(int(r.down), r.ydstogo)
            band = min(9, max(0, int((r.yardline_100 - 1) // 10)))
            key = (grp, band)
            if grp is None or key in seen: continue
            seen.add(key)
            out.append((grp, band, "TD" if res == TD else "FG" if res == FG else "none", max(0.0, r.game_seconds_remaining - end_t)))
    return out


def label(lo, hi):
    return f"{lo*10+1}-{min(99, hi*10+10)}"


def merge(rows):
    """rows: dict band -> list of (outcome, secs). Merge adjacent bands, smallest cell first, until all >= MIN_CASES."""
    groups = [[b] for b in sorted(rows)]
    def n(gr): return sum(len(rows[b]) for b in gr)
    changed = True
    while changed and len(groups) > 1:
        changed = False
        small = [i for i, gr in enumerate(groups) if n(gr) < MIN_CASES]
        if not small: break
        i = min(small, key=lambda k: n(groups[k]))
        nb = [j for j in (i - 1, i + 1) if 0 <= j < len(groups)]
        j = min(nb, key=lambda k: n(groups[k]))
        lo, hi = min(i, j), max(i, j)
        groups[lo:hi + 1] = [groups[lo] + groups[hi]]
        changed = True
    return [gr for gr in groups if n(gr) >= MIN_CASES]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbp", default=os.path.expanduser("~/nfl_history_pack/pbp"))
    ap.add_argument("--seasons", default="2023,2024,2025")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    seasons = [int(x) for x in a.seasons.split(",")]
    d = load(a.pbp, seasons)
    cs = cases(d)
    by = {}
    for grp, band, o, t in cs:
        by.setdefault(grp, {}).setdefault(band, []).append((o, t))
    table = []
    for grp in ("1st", "2nd", "3rd short", "3rd long", "4th"):
        for bands in merge(by.get(grp, {})):
            rows = [x for b in bands for x in by[grp][b]]
            n = len(rows)
            table.append({"down": grp, "yards_to_end_zone": label(min(bands), max(bands)), "cases": n,
                          "touchdown": round(sum(1 for o, _ in rows if o == "TD") / n, 3),
                          "field_goal": round(sum(1 for o, _ in rows if o == "FG") / n, 3),
                          "no_points": round(sum(1 for o, _ in rows if o == "none") / n, 3),
                          "avg_seconds_used": round(sum(t for _, t in rows) / n, 1)})
    doc = {"what": "Past NFL drives from this down and field position: share ending in a touchdown, a field goal or no points, with average game time used. Past games only; DISPLAY ONLY, not a prediction and not a bet signal.",
           "source": f"nflverse play-by-play, NFL regular season {seasons[0]}-{seasons[-1]} ({len(set(zip(d.game_id)))} games, {len(cs)} drive-cell cases), built {datetime.date.today().isoformat()} by scripts/build_football_drive_base_rates.py",
           "rules": f"a drive counts once per cell (first play there); drives that end a half or the game and drives with a QB kneel are left out; cells under {MIN_CASES} drives are merged with a neighbouring band, or dropped; 3rd short = 3 yards or fewer to go; avg_seconds_used = game seconds from that play to the start of the drive's last play; 4th down counts every play there (go for it, punt, kick); no_points includes punts, turnovers, turnovers on downs, missed field goals, safeties and opponent touchdowns",
           "college_football": "not built: the only college data on this machine is score and clock snapshots, with no down, distance or field position",
           "sample_row": None, "rows": table}
    doc["sample_row"] = next((r for r in table if r["down"] == "1st"), None)
    json.dump(doc, open(a.out, "w"), indent=1)
    print(a.out, len(table), "cells")
    for r in table: print(r)


if __name__ == "__main__":
    main()
