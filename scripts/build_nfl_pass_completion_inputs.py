"""Build the per-QB completion-rate table the pass-completions rungs read (`syndicate/features/nfl/pass_completions.py`).
READ-ONLY unless --write.

One entry per QB with a Passing Attempts row in the week's prop artifact (`nfl_prop_projections_<season>_wk<week>.json`):
official completions / attempts over real play-by-play before `--week`, the prior season appended when this season
has fewer than MIN_OWN_ATTEMPTS, regressed toward the league rate. Run on the fleet at nice 19 (reads two seasons of pbp):

    python scripts/build_nfl_pass_completion_inputs.py --season 2026 --week 14 [--write]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from syndicate.features.nfl import pass_completions as PC  # noqa: E402


def build(season: int, week: int) -> dict:
    from syndicate.features.nfl.player_stats import load_player_plays, resolve_player_id_with_prior
    from syndicate.features.nfl.props import read_nfl_prop_projection_artifact

    rows = read_nfl_prop_projection_artifact(season, week) or []
    names = sorted({str(r.get("entity") or "").strip() for r in rows
                    if str(r.get("market") or "").startswith("passing_attempts::") and r.get("entity")})
    cur, prior = load_player_plays(season), load_player_plays(season - 1)
    league = PC.league_completion_rate(cur, before_week=week) or PC.league_completion_rate(prior)
    if league is None:
        raise SystemExit("no play-by-play: cannot set a league completion rate")
    players, tally = {}, {}
    for name in names:
        pid, id_source = resolve_player_id_with_prior(season, name)
        if pid is None:
            tally[id_source] = tally.get(id_source, 0) + 1
            continue
        comp, att = PC.completion_counts(cur, pid, before_week=week)
        source = "current_season"
        if att < PC.MIN_OWN_ATTEMPTS:
            pc, pa = PC.completion_counts(prior, pid)
            comp, att, source = comp + pc, att + pa, "current_plus_prior_season"
        players[PC.name_key(name)] = {
            "player_name": name, "player_id": pid, "id_source": id_source, "completions": comp, "attempts": att,
            "cp": round(PC.regressed_rate(comp, att, league), 4), "source": source,
        }
        tally["ok"] = tally.get("ok", 0) + 1
    return {"season": season, "week": week, "generated_at": datetime.now(timezone.utc).isoformat(),
            "league_rate": round(league, 4), "prior_attempts": PC.PRIOR_ATTEMPTS, "tally": tally, "players": players}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    table = build(args.season, args.week)
    print(json.dumps({k: table[k] for k in ("season", "week", "league_rate", "tally")}), flush=True)
    for key, entry in sorted(table["players"].items(), key=lambda kv: -kv[1]["attempts"])[:40]:
        print(f"  {entry['player_name']:<24} cp {entry['cp']:.3f}  raw {entry['completions']}/{entry['attempts']}  {entry['source']}")
    if args.write:
        from syndicate.features.nfl.sources import nfl_artifact_output_root

        path = nfl_artifact_output_root() / PC.TABLE_NAME_FMT.format(season=args.season, week=args.week)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(table), encoding="utf-8")
        tmp.replace(path)
        print(f"WROTE {path}", flush=True)
    return 0 if table["players"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
