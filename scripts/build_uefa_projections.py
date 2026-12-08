"""Write the display-only UEFA projection files (lane uefa-display-sims).

For each UEFA competition and each Central slate date in [date, date + horizon], read the fixtures from the
schedule the pregame run already writes (`api/schedule/schedule_<season>.json`) and the weekly ratings artifact
(`uefa_model/ratings_latest.json`, `scripts/build_uefa_ratings.py`), and write
`<league>/api/projections/uefa_projections_<date>.json`. Nothing that prices, ranks or bets reads that file
(`syndicate/features/soccer/uefa_projections.py` says why).

OFF unless `SYNDICATE_SOCCER_UEFA_PROJECTIONS` is on: with it absent the script prints one line and exits 0, so a
job that calls it unconditionally is a no-op today. `--force` runs it regardless (a dry run into `--out-root`).

    python scripts/build_uefa_projections.py --date 2026-12-10 [--horizon-days 2] [--out-root DIR] [--force]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from syndicate.features.soccer import sources  # noqa: E402
from syndicate.features.soccer import uefa_projections as up  # noqa: E402


def _source_root() -> Path:
    return sources._source_roots()[0]


def fixtures_for(league: str, iso_date: str) -> list[dict]:
    payload = sources.schedule_payload(league, sources.default_season(league)) or {}
    out = []
    for row in payload.get("matches") or []:
        if isinstance(row, dict) and sources.fixture_slate_date(row) == iso_date:
            out.append(row)
    return sorted(out, key=lambda r: (str(r.get("date")), str(r.get("event_id"))))


def run(day: str, *, horizon_days: int, source_root: Path, out_root: Path) -> dict:
    table = up.RatingsTable.load(source_root)
    if table is None:
        print(f"[uefa_projections] UEFA_RATINGS_MISSING path={up.model_dir(source_root) / up.RATINGS_LATEST} "
              "(run scripts/build_uefa_ratings.py); nothing written", flush=True)
        return {"written": 0, "reason": "ratings_missing"}
    stamp = datetime.now(timezone.utc).isoformat()
    written, matches, unmatched = 0, 0, set()
    base = date.fromisoformat(day)
    for offset in range(horizon_days + 1):
        iso = (base + timedelta(days=offset)).isoformat()
        for league in sources.UEFA_COMPETITIONS:
            fixtures = fixtures_for(league, iso)
            if not fixtures:
                continue
            payload = up.build_payload(league, iso, fixtures, table, generated_at=stamp)
            path = up.projection_path(out_root, league, iso)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
            os.replace(tmp, path)
            written += 1
            matches += len(payload["matches"])
            unmatched.update(payload["unmatched_clubs"])
            print(f"[uefa_projections] UEFA_PROJECTIONS_WRITTEN league={league} date={iso} matches={len(payload['matches'])} "
                  f"unmatched={len(payload['unmatched_clubs'])} ratings_as_of={payload['ratings_as_of']} path={path}", flush=True)
    if unmatched:
        print(f"[uefa_projections] UEFA_CLUBS_ON_PRIOR count={len(unmatched)} clubs={sorted(unmatched)}", flush=True)
    return {"written": written, "matches": matches, "unmatched": sorted(unmatched)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--horizon-days", type=int, default=2)
    ap.add_argument("--source-root", default=None, help="where uefa_model/ lives (default: the soccer source root)")
    ap.add_argument("--out-root", default=None, help="where <league>/api/projections/ is written (default: source root)")
    ap.add_argument("--force", action="store_true", help="run even with the switch off (dry runs)")
    args = ap.parse_args(argv)
    if not (up.uefa_projections_enabled() or args.force):
        print(f"[uefa_projections] UEFA_PROJECTIONS_OFF ({up.UEFA_PROJECTIONS_ENV} not on); nothing written", flush=True)
        return 0
    source_root = Path(args.source_root).expanduser() if args.source_root else _source_root()
    out_root = Path(args.out_root).expanduser() if args.out_root else source_root
    run(args.date, horizon_days=args.horizon_days, source_root=source_root, out_root=out_root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
