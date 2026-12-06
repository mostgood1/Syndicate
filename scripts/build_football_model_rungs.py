"""Build the model-only football rungs for one slate (`football_model_rungs`). READ-ONLY unless --write.

Reads the pregame sim's segment sidecar and projection CSV for the week, pairs each sim game with the odds feed's event
(event_id / home / away / commence time, from the day's `book_quotes`), and writes every half-point spreads_alt /
totals_alt row per segment to `<data root>/<sport>_source/model_rungs/<date>.json` for execution's replay against venue
rungs. Nothing in the app reads that file. Run it at Idle / nice 19 on the fleet: book_quotes is large.

    python scripts/build_football_model_rungs.py --sport nfl --season 2026 --week 13 --date 2026-12-06 [--write]
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from syndicate.features.shared.football_model_rungs import prop_rung_rows, rung_rows  # noqa: E402
from syndicate.features.shared.team_aliases import canonical_team  # noqa: E402

SPORT_DIRS = {"nfl": ("nfl_source", "nfl_source"), "ncaaf": ("ncaaf_source/data", "ncaaf_source")}


def _norm(sport: str, name: object) -> str:
    text = str(name or "").strip()
    return str(canonical_team(sport, text) or text).strip().lower()


def load_events(path: Path, sport: str) -> dict[tuple[str, str], dict]:
    """(home, away) canonical -> the latest-captured event identity for that pair (kickoffs get revised)."""
    out: dict[tuple[str, str], dict] = {}
    if not path.exists() and Path(str(path) + ".gz").exists():
        path = Path(str(path) + ".gz")
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            if '"kind":"game"' not in line or '"market":"h2h"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            key = (_norm(sport, r.get("home_team")), _norm(sport, r.get("away_team")))
            cur = out.get(key)
            if cur is None or str(r.get("captured_at") or "") >= cur["_captured"]:
                out[key] = {"event_id": r.get("event_id"), "home_team": r.get("home_team"),
                            "away_team": r.get("away_team"), "commence_time": r.get("commence_time"),
                            "_captured": str(r.get("captured_at") or "")}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sport", choices=sorted(SPORT_DIRS), required=True)
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("--date", required=True, help="the slate's CST date, which names the book_quotes file")
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT") or "~/syndicate-prod/data")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    root = Path(os.path.expanduser(args.data_root))
    # Team aliases are read from the data root: without it a college name stays unresolved and its game unmatched.
    os.environ.setdefault("SYNDICATE_DATA_ROOT", str(root))
    sim_dir, src = SPORT_DIRS[args.sport]
    sidecar = root / sim_dir / f"smartsim2_segment_distributions_{args.season}_wk{args.week}.json"
    projections = root / sim_dir / f"smartsim2_projections_{args.season}_wk{args.week}.csv"
    games = json.loads(sidecar.read_text(encoding="utf-8")).get("games") or {}
    teams = {r["game_id"]: (r["home_team"], r["away_team"]) for r in csv.DictReader(projections.open(encoding="utf-8"))}
    events = load_events(root / src / "tracking" / "book_quotes" / f"{args.date}.jsonl", args.sport)
    rows, tally = [], Counter()
    for game_id, block in games.items():
        home, away = teams.get(game_id, (None, None))
        event = events.get((_norm(args.sport, home), _norm(args.sport, away)))
        if event is None:
            tally["no_odds_event"] += 1
            continue
        event = {k: v for k, v in event.items() if not k.startswith("_")}
        got = rung_rows(args.sport, block, event, game_id=game_id)
        tally["games"] += 1
        for r in got:
            tally[f"{r['market']}:{r['segment']}"] += 1
        rows.extend(got)
    if args.sport == "nfl":
        prop_path = root / sim_dir / f"nfl_prop_projections_{args.season}_wk{args.week}.json"
        if prop_path.exists():
            by_pair = {frozenset({str(e["home_team"]).strip().lower(), str(e["away_team"]).strip().lower()}): e
                       for e in ({k: v for k, v in ev.items() if not k.startswith("_")} for ev in events.values())}
            prop_rows, prop_tally = prop_rung_rows(
                json.loads(prop_path.read_text(encoding="utf-8")).get("sim_rows") or [], by_pair)
            rows.extend(prop_rows)
            tally.update({f"props:{k}": v for k, v in prop_tally.items()})
        else:
            tally["props:no_artifact"] += 1
    print("MODEL_RUNGS", args.sport, args.date, "rows", len(rows), dict(sorted(tally.items())), flush=True)
    if args.write:
        out = root / src / "model_rungs" / f"{args.date}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {"sport": args.sport, "date": args.date, "season": args.season, "week": args.week,
                   "generated_at": datetime.now(timezone.utc).isoformat(), "sidecar": str(sidecar),
                   "counts": dict(tally), "rows": rows}
        tmp = out.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, out)
        print("WROTE", out, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
