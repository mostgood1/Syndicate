"""Offline A/B of the NCAAF calibration profile: promoted artifact vs in-source default.

The profile is loaded at import from SYNDICATE_CALIBRATION_PROFILE_DIR/ncaaf_profile.json (or
<checkout>/data/calibration). So each arm runs in its own process:

    # arm A: the promoted artifact (from git: `git show HEAD:data/calibration/ncaaf_profile.json`)
    SYNDICATE_CALIBRATION_PROFILE_DIR=/tmp/prof_artifact python scripts/ncaaf_profile_ab.py run --games G.json --blend B.json --out A.json
    # arm B: an empty directory, i.e. the in-source default
    SYNDICATE_CALIBRATION_PROFILE_DIR=/tmp/prof_default  python scripts/ncaaf_profile_ab.py run ...

Ratings are the saved in-season blend for each week (sp_ratings_inseason_blend_<season>.json), so both arms
see identical ratings and only the profile differs. Everything else uses the generator's own defaults
(level shrink, neutral-site symmetric). Read-only, research only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def run(games_path: Path, blend_path: Path, out: Path, seeds: int) -> None:
    import scripts.generate_smartsim2_ncaaf_projections as gen

    blend = json.loads(blend_path.read_text())["weeks"]
    games = json.loads(games_path.read_text())
    res = {}
    profile = getattr(gen, "NCAAF_CALIBRATION_PROFILE", None)
    meta = getattr(gen, "NCAAF_CALIBRATION_PROFILE_METADATA", None)
    for g in games:
        w = str(g["week"])
        if w not in blend:
            continue
        sp = {k: (float(v[0]), float(v[1])) for k, v in blend[w]["teams"].items()}
        means = gen.sp_league_means(sp)
        p = gen.build_projection(
            season=2026, week=int(w), home_team=g["home"], away_team=g["away"], game_id=str(g["gid"]),
            ppa_index={}, rating_source="ab", seeds=seeds, sp_index=sp, sp_means=means,
            neutral_site=bool(g["neutral"]),
        )
        res[str(g["gid"])] = dict(margin=p.margin_mean, total=p.total_mean, home=p.home_score_mean,
                                  away=p.away_score_mean, hwp=p.home_win_rate)
    out.write_text(json.dumps({"profile": str(getattr(profile, "name", None)), "meta": str(meta), "rows": res}))
    print(f"wrote {len(res)} rows to {out}; profile meta={meta}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--games", type=Path, required=True)
    r.add_argument("--blend", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--seeds", type=int, default=300)
    a = ap.parse_args()
    run(a.games, a.blend, a.out, a.seeds)


if __name__ == "__main__":
    main()
