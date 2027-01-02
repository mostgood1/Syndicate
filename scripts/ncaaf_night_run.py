"""Overnight offline run for the NCAAF number rebuild: one row per (game, variant), a per-game CSV.

Variants (same saved in-season blend ratings and seeds for every one; nothing here touches the fleet):
  restored   calibration profile = the promoted artifact      (run with SYNDICATE_CALIBRATION_PROFILE_DIR=<artifact dir>)
  default    in-source default profile, switch off            (run with SYNDICATE_CALIBRATION_PROFILE_DIR=<empty dir>)
  flat       default + flat total shift (margin held)
  own        default + the game's own-data target (plain earlier-games average, no line; margin held)
The plain earlier-games average itself is the `own_target` column (a line-free total that needs no sim).
Columns: margin, total, home win chance, drives, plays, yards per play, points per drive (per side and total), plus the
DraftKings close and the final result, so margin miss and total miss can be read side by side.

  python scripts/ncaaf_night_run.py --games graded_rows.json --blend blend.json --truth <dir with games_<Y>.json.gz> \
      --variants restored --out ~/keep/ncaafnum/night_restored.csv
Resumable: rows already in --out are skipped.
"""
from __future__ import annotations

import argparse, csv, gzip, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

COLS = ["gid", "week", "variant", "home", "away", "neutral", "sim_margin", "sim_total", "sim_home_win", "own_target",
        "home_drives", "away_drives", "home_plays", "away_plays", "total_plays", "home_ypp", "away_ypp",
        "home_pts_per_drive", "away_pts_per_drive", "home_sec_per_play", "away_sec_per_play",
        "close_margin", "close_total", "final_margin", "final_total"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=Path, required=True, help="graded_rows.json (gid, week, home, away, neutral, draftkings_m/_t, fin_m/_t)")
    ap.add_argument("--blend", type=Path, required=True)
    ap.add_argument("--truth", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--variants", default="default,flat,own")
    ap.add_argument("--seeds", type=int, default=200)
    ap.add_argument("--flat", type=float, default=2.3)
    ap.add_argument("--min-week", type=int, default=8)
    ap.add_argument("--every", type=int, default=3, help="take every Nth game (deterministic sample)")
    a = ap.parse_args()
    import scripts.generate_smartsim2_ncaaf_projections as gen
    from syndicate.features.ncaaf import total_target as tt
    from syndicate.features.shared.football_shape_output import ShapeAccumulator

    blend = json.loads(a.blend.read_text())["weeks"]
    allg = []
    for y in (2025, 2026):
        allg += json.loads(gzip.open(a.truth / f"games_{y}.json.gz").read())
    by_id = {g["id"]: g for g in allg}
    games = [g for g in json.loads(a.games.read_text()) if g["week"] >= a.min_week and g.get("fbs")]
    games = games[:: a.every]
    done = set()
    if a.out.exists():
        with a.out.open() as f:
            done = {(r["gid"], r["variant"]) for r in csv.DictReader(f)}
    new = not a.out.exists()
    fh = a.out.open("a", newline="")
    wr = csv.DictWriter(fh, fieldnames=COLS)
    if new:
        wr.writeheader()
    print(f"profile_source={getattr(gen, 'NCAAF_CALIBRATION_PROFILE_METADATA', {}).get('source')} games={len(games)}", flush=True)
    for g in games:
        w = str(g["week"])
        if w not in blend:
            continue
        sp = {k: (float(v[0]), float(v[1])) for k, v in blend[w]["teams"].items()}
        means = gen.sp_league_means(sp)
        asof = by_id[g["gid"]]["startDate"][:10] + "T00:00:00"
        table = tt.build_team_table(allg, season=2026, asof_iso=asof, norm=gen.norm)
        goal = tt.own_target(table, g["home"], g["away"], gen.norm)
        for var in a.variants.split(","):
            if (str(g["gid"]), var) in done:
                continue
            for k in (tt.MODE_ENV, tt.FLAT_ENV):
                os.environ.pop(k, None)
            if var == "flat":
                os.environ[tt.MODE_ENV] = "flat"; os.environ[tt.FLAT_ENV] = str(a.flat)
            elif var == "own":
                os.environ[tt.MODE_ENV] = "own"
            acc = ShapeAccumulator()
            p = gen.build_projection(season=2026, week=int(w), home_team=g["home"], away_team=g["away"],
                                     game_id=str(g["gid"]), ppa_index={}, rating_source="m", seeds=a.seeds,
                                     sp_index=sp, sp_means=means, neutral_site=bool(g["neutral"]),
                                     total_target_table=table, shape_accumulator=acc)
            s = acc.payload() or {}
            h, aw = s.get("home", {}), s.get("away", {})
            wr.writerow(dict(
                gid=g["gid"], week=g["week"], variant=var, home=g["home"], away=g["away"], neutral=int(bool(g["neutral"])),
                sim_margin=p.margin_mean, sim_total=p.total_mean, sim_home_win=p.home_win_rate,
                own_target=round(goal, 3) if goal is not None else "",
                home_drives=h.get("drives"), away_drives=aw.get("drives"), home_plays=h.get("plays"), away_plays=aw.get("plays"),
                total_plays=(s.get("total_plays") or {}).get("mean"), home_ypp=h.get("yards_per_play"), away_ypp=aw.get("yards_per_play"),
                home_pts_per_drive=h.get("points_per_drive"), away_pts_per_drive=aw.get("points_per_drive"),
                home_sec_per_play=h.get("seconds_per_play"), away_sec_per_play=aw.get("seconds_per_play"),
                close_margin=g.get("draftkings_m"), close_total=g.get("draftkings_t"),
                final_margin=g.get("fin_m"), final_total=g.get("fin_t")))
            fh.flush()
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
