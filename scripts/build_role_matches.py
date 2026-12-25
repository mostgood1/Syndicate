"""Second matched-player method for low lines (offline, light): same position, season-to-date average within +-12% AND recent role
(mean of the last 3 games' targets / attempts / carries) within +-20%, at least 15 matches, from the 2023-25 regular seasons.
Method and 2025-26 wk 1-15 test come from the parlay thread's scripts/matched_player_compare.py (its numbers: .syndicate/data_2026-12-25_matched_player_table.json).
Writes syndicate/features/scenario/data/nfl_role_matches.json: per player and stat, up to 150 matched players' outcomes. Refresh weekly with the stats files.
Usage: python scripts/build_role_matches.py [--pack ~/nfl_history_pack] [--out ...]"""
import argparse, glob, json, os, re
import numpy as np, pandas as pd

SPEC = {"rec": ("WR", "receptions", "targets"), "att": ("QB", "attempts", "attempts"), "car": ("RB", "carries", "carries"), "rush_yds": ("RB", "rushing_yards", "carries")}
KEEP = 150


def nk(s: str) -> str:
    return re.sub(r"[^a-z ]", "", s.lower().replace(".", "")).strip()


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--pack", default=os.path.expanduser("~/nfl_history_pack"))
    ap.add_argument("--out", default="syndicate/features/scenario/data/nfl_role_matches.json"); a = ap.parse_args()
    cols = ["player_id", "player_display_name", "position", "season", "week", "season_type", "team", "receptions", "targets", "attempts", "carries", "rushing_yards"]
    df = pd.concat([pd.read_csv(f, usecols=lambda c: c in cols, low_memory=False) for f in sorted(glob.glob(f"{a.pack}/stats_player/stats_player_week_202[3-6].csv.gz"))], ignore_index=True)
    df = df[df.season_type == "REG"].sort_values(["player_id", "season", "week"]).copy()
    last = (int(df.season.max()), int(df.loc[df.season == df.season.max(), "week"].max()))
    out = {}
    for stat, (pos, col, vol) in SPEC.items():
        d = df[df.position == pos].copy()
        g = d.groupby(["player_id", "season"])
        d["n"] = g.cumcount()
        d["avgs"] = g[col].transform(lambda s: s.shift().expanding().mean())
        d["role3"] = g[vol].transform(lambda s: s.shift().rolling(3).mean())
        pool = d[(d.season <= 2025) & (d.n >= 6)].dropna(subset=["avgs", "role3"])
        am, rm, sv = pool.avgs.values, pool.role3.values, pool[col].values
        for pid, p in d[d.season == last[0]].groupby("player_id"):
            p = p.sort_values("week")
            if int(p.week.iloc[-1]) < last[1] - 2 or len(p) < 6:
                continue
            a0, r0 = float(p[col].mean()), float(p[vol].tail(3).mean())
            m = (np.abs(am - a0) <= 0.12 * max(a0, 0.5)) & (np.abs(rm - r0) <= 0.2 * max(r0, 0.5))
            if m.sum() < 15:
                continue
            vals = np.sort(sv[m])
            if len(vals) > KEEP:
                vals = vals[np.linspace(0, len(vals) - 1, KEEP).round().astype(int)]
            out.setdefault(nk(p.player_display_name.iloc[-1]), {})[stat] = {"n": int(m.sum()), "avg": round(a0, 2), "role3": round(r0, 2), "v": [int(x) for x in vals]}
    doc = {"built": pd.Timestamp.now(tz="UTC").isoformat(), "thru": f"{last[0]} wk {last[1]}", "pool": "2023-2025 regular seasons", "players": out}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    print(os.path.getsize(a.out), "bytes;", len(out), "players")


if __name__ == "__main__":
    main()
