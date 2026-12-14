"""One worker step for the display-only UEFA projections (lane uefa-display-sims): ratings, projections, grades.

Called on every soccer refresh tick, so each stage is throttled by its own interval and the common case is a
process spawn and three stat()s:

  ratings      weekly (--ratings-max-age-days 7): re-fetch this season's UEFA results, drop this calendar year's
               cached ESPN pulls so they are read again, re-pull, then `build_uefa_ratings.py`.
  projections  hourly: `build_uefa_projections.py` for today + 2 days (fixtures and kickoffs move).
  grades       every 6 hours: `grade_uefa_projections.py` over the last 14 slate days.

OFF unless `SYNDICATE_SOCCER_UEFA_PROJECTIONS` is on; `refresh_odds_sources._build_soccer_steps` does not even add
the step when it is off, and this script also exits 0 on its own if run by hand without it (or use `--force`).

Inputs and outputs all live under `<soccer-source-root>/uefa_model/` (SYNDICATE_DATA_ROOT on the fleet):
`uefa/<comp>/history/` (results), `raw/` (ESPN year pulls, ~0.7 GB, cached per calendar year), `domestic_rows.json`,
`uefa_flags.json`, `uefa_venues.json`, `ratings_*.json`, `grades/`, and `refresh_state.json` (this script's clock).
Runs at nice 19: the fleet shares the machine.

    python scripts/run_uefa_model_refresh.py --date 2026-12-08 [--source-root DIR] [--force] [--stage all|ratings|projections|grades]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from syndicate.features.soccer import uefa_projections as up  # noqa: E402

STATE_FILE = "refresh_state.json"
RATINGS_MAX_AGE_DAYS = 7.0
PROJECTIONS_INTERVAL_MIN = 60.0
GRADES_INTERVAL_HOURS = 6.0


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _read_state(model_root: Path) -> dict:
    try:
        return json.loads((model_root / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_state(model_root: Path, state: dict) -> None:
    model_root.mkdir(parents=True, exist_ok=True)
    tmp = model_root / (STATE_FILE + ".tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, model_root / STATE_FILE)


def _age_seconds(stamp: str | None) -> float:
    if not stamp:
        return float("inf")
    try:
        return (_now() - datetime.fromisoformat(stamp)).total_seconds()
    except ValueError:
        return float("inf")


def _run(cmd: list[str]) -> int:
    print(f"[uefa_refresh] RUN {' '.join(cmd[1:])}", flush=True)
    return subprocess.call(cmd, cwd=str(ROOT))


def _ratings_due(model_root: Path, state: dict, max_age_days: float) -> bool:
    if not (model_root / up.RATINGS_LATEST).exists():
        return True
    return _age_seconds(state.get("ratings_at")) > max_age_days * 86400


def refresh_ratings(model_root: Path, source_root: Path, day: str) -> int:
    py = sys.executable
    year = date.fromisoformat(day).year
    season = year if date.fromisoformat(day).month >= 7 else year - 1
    history_root = model_root / "uefa"
    first_fill = not history_root.exists()
    seasons = f"2014-{season}" if first_fill else f"{season - 1}-{season}"
    rc = _run([py, "scripts/fetch_uefa_history.py", "--seasons", seasons, "--out-root", str(history_root)])
    if rc != 0:
        return rc
    # The pull caches one file per (ESPN slug, calendar year) and never re-reads a cached year, so this year's
    # files are dropped first: otherwise every weekly run would rate clubs on the first pull's results.
    dropped = 0
    for path in (model_root / "raw").glob(f"*/{year}.json"):
        path.unlink()
        dropped += 1
    print(f"[uefa_refresh] RAW_CURRENT_YEAR_DROPPED year={year} files={dropped}", flush=True)
    # uefa_venues.json is fit_uefa_outscope_ratings' cache of the raw venue reads; it is rebuilt from raw/.
    venues = model_root / "uefa_venues.json"
    if venues.exists():
        venues.unlink()
    rc = _run([py, "scripts/fit_uefa_league_offsets.py", "pull", "--root", str(model_root)])
    if rc != 0:
        return rc
    return _run([py, "scripts/build_uefa_ratings.py", "--root", str(model_root), "--source-root", str(source_root),
                 "--as-of", day])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--source-root", default=None)
    ap.add_argument("--stage", choices=("all", "ratings", "projections", "grades"), default="all")
    ap.add_argument("--ratings-max-age-days", type=float, default=RATINGS_MAX_AGE_DAYS)
    ap.add_argument("--force", action="store_true", help="run with the switch off, and ignore the throttles")
    args = ap.parse_args(argv)
    if not (up.uefa_projections_enabled() or args.force):
        print(f"[uefa_refresh] UEFA_REFRESH_OFF ({up.UEFA_PROJECTIONS_ENV} not on); nothing run", flush=True)
        return 0
    if hasattr(os, "nice"):
        try:
            os.nice(19)
        except OSError:
            pass
    if args.source_root:
        source_root = Path(args.source_root).expanduser()
    else:
        from syndicate.features.soccer import sources
        source_root = sources._source_roots()[0]
    model_root = up.model_dir(source_root)
    state = _read_state(model_root)
    py = sys.executable
    worst = 0

    if args.stage in ("all", "ratings") and (args.force or _ratings_due(model_root, state, args.ratings_max_age_days)):
        rc = refresh_ratings(model_root, source_root, args.date)
        print(f"[uefa_refresh] RATINGS rc={rc}", flush=True)
        if rc == 0:
            state["ratings_at"] = _now().isoformat()
            _write_state(model_root, state)
        worst = worst or rc

    if args.stage in ("all", "projections") and (args.force or _age_seconds(state.get("projections_at")) > PROJECTIONS_INTERVAL_MIN * 60):
        rc = _run([py, "scripts/build_uefa_projections.py", "--date", args.date, "--source-root", str(source_root),
                   "--force"])
        if rc == 0:
            state["projections_at"] = _now().isoformat()
            _write_state(model_root, state)
        worst = worst or rc

    if args.stage in ("all", "grades") and (args.force or _age_seconds(state.get("grades_at")) > GRADES_INTERVAL_HOURS * 3600):
        through = (date.fromisoformat(args.date) - timedelta(days=0)).isoformat()
        rc = _run([py, "scripts/grade_uefa_projections.py", "--through", through, "--source-root", str(source_root),
                   "--force"])
        if rc == 0:
            state["grades_at"] = _now().isoformat()
            _write_state(model_root, state)
        worst = worst or rc
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
