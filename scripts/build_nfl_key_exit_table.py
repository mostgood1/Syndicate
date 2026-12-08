"""Build the NFL key-exit table the live re-sim reads (`syndicate/features/nfl/live_key_exit.py`). READ-ONLY unless --write.

Per team in the week's ratings artifact: the depth chart's starter and backup QB (nflverse
`depth_charts_<season>.csv`, newest snapshot), and the offense delta in ENGINE units if the starter leaves:

    delta_engine = share * (backup_rate - starter_rate) * plays_per_game / NFL_RATING_SCALE

Rates are mean EPA per play over real play-by-play before `--week` (the prior season when this season has
none). A backup with fewer than MIN_BACKUP_PLAYS of his own takes the league's pooled rate of every QB the
depth chart lists below a starter. Run it on the fleet at nice 19 (it reads two seasons of pbp):

    python scripts/build_nfl_key_exit_table.py --season 2026 --week 14 [--write]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from syndicate.features.nfl import live_key_exit as K  # noqa: E402

NFL_RATING_SCALE = 20.0  # = generate_smartsim2_nfl_projections.NFL_RATING_SCALE (asserted in the tests)
MIN_BACKUP_PLAYS = 60
MIN_POOL_PLAYS = 300
# Each QB's own rate is REGRESSED toward his group's pooled rate (starters / backups) with this many plays of
# prior weight. Without it a starter's bad half-season "beats" his backup and the exit prices as nothing:
# measured 12-06 on the raw rates, 10 of 28 starters (Daniels, Penix among them) got delta 0.
PRIOR_PLAYS = 400.0


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def depth_qbs(path: Path) -> dict[str, list[dict]]:
    """team -> QBs by depth rank, from the newest `dt` snapshot in the file."""
    rows = [r for r in csv.DictReader(path.open(encoding="utf-8")) if str(r.get("pos_abb") or "").upper() == "QB"]
    if not rows:
        return {}
    newest = max(str(r.get("dt") or "") for r in rows)
    out: dict[str, list[dict]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    for r in sorted((r for r in rows if str(r.get("dt") or "") == newest), key=lambda r: int(_f(r.get("pos_rank")) or 99)):
        team = K.team_code(r.get("team"))
        gsis = str(r.get("gsis_id") or "").strip()
        if (team, gsis) in seen:
            continue
        seen.add((team, gsis))
        out[team].append({"name": r.get("player_name"), "espn_id": str(r.get("espn_id") or "").strip(),
                          "gsis_id": gsis, "rank": int(_f(r.get("pos_rank")) or 99)})
    return dict(out)


def qb_plays(plays, gsis: str) -> list[float]:
    return [e for p in plays if gsis and gsis in (p.get("passer_player_id"), p.get("rusher_player_id"))
            and (e := _f(p.get("epa"))) is not None]


def build(season: int, week: int, ratings: dict, depth: dict, cur: tuple, prior: tuple) -> dict:
    cur_before = [p for p in cur if p["week"] < week]
    starters = {qbs[0]["gsis_id"] for qbs in depth.values() if qbs and qbs[0]["gsis_id"]}
    backups = {q["gsis_id"] for qbs in depth.values() for q in qbs[1:] if q["gsis_id"]} - starters

    def _pool(ids):
        return [e for src in (cur_before, prior) for p in src
                if (p.get("passer_player_id") in ids or p.get("rusher_player_id") in ids)
                and (e := _f(p.get("epa"))) is not None]

    pool, s_pool = _pool(backups), _pool(starters)
    pool_rate = statistics.fmean(pool) if len(pool) >= MIN_POOL_PLAYS else None
    starter_pool_rate = statistics.fmean(s_pool) if len(s_pool) >= MIN_POOL_PLAYS else None
    teams, tally = {}, defaultdict(int)
    for code in sorted(set(depth) | {K.team_code(c) for c in ratings}):
        team = K.team_code(code)
        qbs = depth.get(team) or []
        if not qbs:
            tally["no_depth_chart"] += 1
            continue
        starter, backup = qbs[0], (qbs[1] if len(qbs) > 1 else None)
        team_plays = [p for p in cur_before if p.get("posteam") == team and _f(p.get("epa")) is not None]
        games = len({p.get("game_id") for p in team_plays})
        own = qb_plays(team_plays, starter["gsis_id"])
        entry = {"starter": starter, "backup": backup, "games": games, "team_plays": len(team_plays)}
        if games == 0 or not own:
            entry["method"] = "no_starter_plays"
            teams[code] = entry
            tally["no_starter_plays"] += 1
            continue
        share = len(own) / len(team_plays)
        if pool_rate is None or starter_pool_rate is None:
            entry["method"] = "no_pool_rates"
            teams[code] = entry
            tally["no_pool_rates"] += 1
            continue
        starter_rate = (sum(own) + PRIOR_PLAYS * starter_pool_rate) / (len(own) + PRIOR_PLAYS)
        b_own = qb_plays(cur_before, backup["gsis_id"]) if backup else []
        if len(b_own) < MIN_BACKUP_PLAYS and backup:
            b_own = b_own + qb_plays(prior, backup["gsis_id"])
        if len(b_own) >= MIN_BACKUP_PLAYS:
            backup_rate, method = (sum(b_own) + PRIOR_PLAYS * pool_rate) / (len(b_own) + PRIOR_PLAYS), "backup_own_epa_regressed"
        else:
            backup_rate, method = pool_rate, "league_backup_pool"
        ppg = len(team_plays) / games
        raw = share * (backup_rate - starter_rate) * ppg / NFL_RATING_SCALE
        entry.update({"method": method, "share": round(share, 4), "starter_rate": round(starter_rate, 4),
                      "starter_plays": len(own), "backup_rate": round(backup_rate, 4), "backup_plays": len(b_own),
                      "plays_per_game": round(ppg, 2), "delta_raw": round(raw, 4),
                      "delta_engine": round(max(K.MAX_DOWNGRADE, min(0.0, raw)), 4)})
        teams[code] = entry
        tally[method] += 1
    return {"season": season, "week": week, "generated_at": datetime.now(timezone.utc).isoformat(),
            "rating_scale": NFL_RATING_SCALE, "pool_rate": None if pool_rate is None else round(pool_rate, 4),
            "pool_plays": len(pool),
            "starter_pool_rate": None if starter_pool_rate is None else round(starter_pool_rate, 4),
            "starter_pool_plays": len(s_pool), "prior_plays": PRIOR_PLAYS, "counts": dict(tally), "teams": teams}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--week", type=int, required=True, help="the week being played; rates use plays before it")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    from syndicate.features.nfl.player_stats import load_player_plays
    from syndicate.features.nfl.smartsim2_projection import read_ratings_artifact
    from syndicate.features.nfl.sources import nfl_artifact_output_root

    root = nfl_artifact_output_root()
    ratings = {}
    for wk in range(args.week, 0, -1):
        ratings = read_ratings_artifact(season=args.season, week=wk, data_root=root)
        if ratings:
            break
    depth = depth_qbs(root / "tracking" / "nflverse" / "depth_charts" / f"depth_charts_{args.season}.csv")
    payload = build(args.season, args.week, ratings, depth, load_player_plays(args.season),
                    load_player_plays(args.season - 1))
    print("KEY_EXIT_TABLE", args.season, args.week, "teams", len(payload["teams"]), payload["counts"],
          "pool_rate", payload["pool_rate"],
          "starter_pool_rate", payload["starter_pool_rate"], flush=True)
    for code, e in sorted(payload["teams"].items(), key=lambda kv: kv[1].get("delta_engine", 0)):
        print(f"  {code:4} {str((e.get('starter') or {}).get('name')):24} -> {str((e.get('backup') or {}).get('name')):24}"
              f" {e.get('method'):20} delta {e.get('delta_engine')}", flush=True)
    if args.write:
        out = root / K.TABLE_NAME
        tmp = out.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
        os.replace(tmp, out)
        print("WROTE", out, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
