from __future__ import annotations

import argparse
import contextlib
import csv
import errno
import filecmp
import importlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.shared.refresh_state_store import build_input_hash
from syndicate.features.shared.refresh_state_store import path_fingerprint
from syndicate.features.shared.refresh_state_store import record_refresh_state
from syndicate.features.shared.refresh_state_store import should_recompute
from syndicate.features.shared.oddsapi_quota import record_oddsapi_quota


PRED_FILES_GLOB = "college_football_schedule_*_predicted_totals_enhanced*.csv"
_SPACE_RE = re.compile(r"\s+")

DIRECTORIES = (
    "recommendations_summary",
)

# Week-scoped capture files, relative to `<source_root>/data/`.
#
# NOT copied into the artifact bundle, and that is a reversal of this file's
# first version. The bundle copy is FLAT (`artifact_root / path.name`), so a
# props file landing there becomes
# `ncaaf_source/source_artifacts/oddsapi_player_props_*.csv` -- a path the hot
# artifact allowlist does NOT match, checked against the real matcher. The
# result would be a second, stale, undeliverable copy sitting next to the live
# one. Delivery to web is `publish_hot_artifact` on the canonical
# `data/processed/` path instead; this tuple exists so the input hash notices a
# fresh capture.
GLOB_PATTERNS = (
    "processed/oddsapi_player_props_*.csv",
)


def _props_file_name(season: int, week: int) -> str:
    return f"oddsapi_player_props_{int(season)}_wk{int(week)}.csv"


def _load_props_fetcher():
    """`scripts/fetch_ncaaf_oddsapi_props_local.py`, imported not shelled.

    Same shape as `refresh_nfl_oddsapi.py::_load_local_fetchers`. Importing
    rather than spawning keeps the props fetch inside this process's own
    `ODDS_API_*` environment, which is the whole point -- the region and
    market knobs are read from `os.environ` at call time.
    """
    scripts_root = str(Path(__file__).resolve().parent)
    if scripts_root not in sys.path:
        sys.path.insert(0, scripts_root)
    importlib.invalidate_caches()
    return importlib.import_module("fetch_ncaaf_oddsapi_props_local")


def _refresh_player_props(*, data_root: Path, season: int, week: int) -> dict[str, Any]:
    """Capture NCAAF player props for `week` next to the lines file.

    WHY THIS EXISTS, stated because its absence was invisible for a season:
    `fetch_ncaaf_oddsapi_props_local.py` has been complete and correct since
    2026-08-20 and **had no caller of any kind** -- not this runner, not the
    orchestrator, not a worker autorun. NFL's identical fetcher is invoked
    from `refresh_nfl_oddsapi.py:275`; NCAAF's was not, so NCAAF props were
    never captured once. Measured 2026-08-26 on production: every one of the
    51 served wk1 cards carried `shared_prop_rows: []`.

    NEVER FAILS THE LINES REFRESH. Props are a strictly additive capture and
    a books-have-not-posted-yet response is a 200 with no markets, not an
    error. The lines snapshot is what the board actually reads today, so a
    prop-side failure must degrade to a recorded reason rather than a
    non-zero exit -- the opposite of NFL's runner, which returns the props
    exit code and would take the whole NCAAF refresh down with it.
    """
    # UNDER `data/processed/`. The hot-artifact allowlist already carries
    # `*_source/data/processed/oddsapi_player_props_*.csv`, so this path
    # crosses to web with no edit to `artifact_publisher.py` -- which matters
    # beyond tidiness: that file is claimed by another OPEN lane. Verified
    # against `is_hot_artifact_relative_path`, not by reading the pattern.
    out_path = data_root / "data" / "processed" / _props_file_name(season, week)
    try:
        props_module = _load_props_fetcher()
        rc = props_module.main(
            [
                "--season",
                str(int(season)),
                "--week",
                str(int(week)),
                "--out",
                str(out_path),
            ]
        )
    except Exception as exc:
        print(f"[ncaaf_props] SKIPPED {type(exc).__name__}: {exc}", flush=True)
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}", "path": str(out_path)}

    rows = 0
    if out_path.exists():
        try:
            with out_path.open("r", encoding="utf-8", newline="") as handle:
                rows = max(0, sum(1 for _ in handle) - 1)
        except Exception:
            rows = 0
    status = "ok" if int(rc or 0) == 0 else "failed"

    # PUBLISH, or the capture stops on the worker's disk. Render will not share
    # a disk between the worker and web, so an artifact the worker writes is
    # invisible to the board until it is pushed across. `#208`'s lesson runs the
    # other way too: the allowlist PERMITS the transfer, it does not perform one.
    #
    # Best-effort by contract -- `publish_hot_artifact` returns False and never
    # raises on "not configured", "not allowlisted", "file missing" or a network
    # error, so this cannot fail the refresh either.
    published = False
    if rows > 0:
        try:
            from syndicate.features.shared.artifact_publisher import publish_hot_artifact

            published = bool(publish_hot_artifact(out_path))
        except Exception as exc:
            print(f"[ncaaf_props] PUBLISH_FAILED {type(exc).__name__}: {exc}", flush=True)

    # `logger.info` never reaches Render's log collector -- print/flush is the
    # only line that shows up in `fleet_logs.py`.
    print(
        f"[ncaaf_props] {status} season={season} week={week} rows={rows} rc={rc} "
        f"published={published} path={out_path}",
        flush=True,
    )
    return {"status": status, "rc": int(rc or 0), "rows": rows, "published": published, "path": str(out_path)}

ALIASES = {
    "miami oh": "miami ohio",
    "miami ohio": "miami ohio",
    "ole miss": "mississippi",
    "miss st": "mississippi state",
    "utsa": "texas san antonio",
    "ut san antonio": "texas san antonio",
    "utsa roadrunners": "texas san antonio",
    "app state": "appalachian state",
    "appalachian st": "appalachian state",
    "app st": "appalachian state",
    "southern miss": "southern mississippi",
    "hawaii": "hawaii",
    "la lafayette": "louisiana",
    "louisiana lafayette": "louisiana",
    "la monroe": "louisiana monroe",
    "umass": "massachusetts",
    "uconn": "connecticut",
    "byu cougars": "byu",
    "central florida": "ucf",
    "central florida knights": "ucf",
    "south florida": "usf",
    "south florida bulls": "usf",
    "louisiana state": "lsu",
    "louisiana state tigers": "lsu",
    "texas christian": "tcu",
    "texas christian horned frogs": "tcu",
    "southern california": "usc",
    "southern california trojans": "usc",
    "southern methodist": "smu",
    "southern methodist mustangs": "smu",
    "alabama birmingham": "uab",
    "alabama birmingham blazers": "uab",
    "texas el paso": "utep",
    "texas el paso miners": "utep",
    "texas a&m": "texas am",
    "texas a and m": "texas am",
    "penn st": "penn state",
    "penn state nittany lions": "penn state",
    "mich st": "michigan state",
    "michigan st": "michigan state",
    "florida st": "florida state",
    "florida state seminoles": "florida state",
    "boise st": "boise state",
    "boise state broncos": "boise state",
    "san josé state": "san jose state",
    "sjsu": "san jose state",
    "miami fl": "miami",
    "miami florida": "miami",
    "ole miss rebels": "mississippi",
    "arkansas razorbacks": "arkansas",
    "umass minutemen": "massachusetts",
    "notre dame fighting irish": "notre dame",
    "texas a m aggies": "texas am",
    "texas am aggies": "texas am",
    "texas a and m aggies": "texas am",
    "miami hurricanes": "miami",
    "florida gators": "florida",
    "georgia bulldogs": "georgia",
    "alabama crimson tide": "alabama",
    "oregon ducks": "oregon",
    "nebraska cornhuskers": "nebraska",
    "michigan wolverines": "michigan",
    "lsu tigers": "lsu",
    "uconn huskies": "connecticut",
    "delaware blue hens": "delaware",
    "sam houston state": "sam houston",
    "sam houston bearkats": "sam houston",
    "sam houston state bearkats": "sam houston",
    "new mexico st": "new mexico state",
    "new mexico state aggies": "new mexico state",
}


def _copy_if_exists(source: Path, destination: Path) -> bool:
    if not source.exists() or not source.is_file():
        return False
    try:
        if destination.exists() and destination.is_file() and filecmp.cmp(source, destination, shallow=False):
            return True
    except Exception:
        pass
    destination.parent.mkdir(parents=True, exist_ok=True)
    _copy_file_with_fallback(source, destination)
    return True


def _copy_tree_if_exists(source: Path, destination: Path) -> bool:
    if not source.exists() or not source.is_dir():
        return False
    try:
        if source.resolve() == destination.resolve():
            return True
    except Exception:
        pass
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Merge copy instead of rmtree+copy to avoid Windows lock/permission races.
    _copy_tree_with_fallback(source, destination)
    return True


def _copy_file_with_fallback(source: Path, destination: Path) -> None:
    try:
        shutil.copy2(source, destination)
        return
    except OSError as exc:
        if exc.errno != errno.EINVAL:
            raise
    source_fd = os.open(str(source), os.O_RDONLY)
    try:
        destination_fd = os.open(str(destination), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o666)
        try:
            while True:
                chunk = os.read(source_fd, 1024 * 1024)
                if not chunk:
                    break
                os.write(destination_fd, chunk)
        finally:
            os.close(destination_fd)
    finally:
        os.close(source_fd)
    with contextlib.suppress(OSError):
        shutil.copystat(source, destination)


def _copy_tree_with_fallback(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for root, _dirs, files in os.walk(source):
        root_path = Path(root)
        relative_root = root_path.relative_to(source)
        target_root = destination / relative_root
        target_root.mkdir(parents=True, exist_ok=True)
        for file_name in files:
            _copy_file_with_fallback(root_path / file_name, target_root / file_name)


def _base_norm(name: str) -> str:
    try:
        text = str(name or "")
    except Exception:
        return ""
    text = text.strip().lower().replace("&", " and ")
    text = text.replace("ʻ", "'").replace("’", "'")
    text = re.sub(r"[^a-z0-9 '\-]", " ", text)
    text = text.replace("hawai'i", "hawaii")
    return _SPACE_RE.sub(" ", text).strip()


def _resolve_data_root(*, source_root: Path | None, artifact_root: Path) -> Path:
    """The root everything else reads from and writes under.

    USES `_prediction_files`, THE SAME FUNCTION THE CONSUMER USES, and that is
    the fix rather than an implementation detail. This gate used to glob
    `artifact_root` ALONE while `_prediction_context` searched
    `artifact_root/data` as well -- a gate strictly narrower than the thing it
    guards, which is a shape that can only ever produce false refusals.

    Measured on production 2026-08-27, and it had been failing silently since
    the sport came into season:

        STEP_START name=ncaaf_lines_snapshot command=[... refresh_ncaaf_oddsapi.py
          --artifact-root /opt/render/project/data/ncaaf_source]
        FileNotFoundError: NCAAF runner needs --source-root or an
          --artifact-root containing the predicted schedule CSV.
        STEP_FAIL name=ncaaf_lines_snapshot return_code=1 runtime_seconds=0

    It fails in ZERO SECONDS and costs nothing, so it never showed up as a
    timeout, a memory spike or a cost line -- only as an entry in
    `ODDS_REFRESH_FAILURE_SUMMARY` that nothing alerts on. NCAAF odds and
    props could not refresh in production at all.

    Cause: `refresh_odds_sources._local_source_artifact_root` appends
    `source_artifacts` on a LOCAL path and does NOT on a hosted one, so the
    same argument names two different layouts. Rather than change that shared
    helper -- four other sports pass through it -- this searches the layouts
    that actually occur.

    Returns the SOURCE ROOT, not the directory the predictions were found in:
    `_merge_and_write` and the props capture both write under
    `<data_root>/data/`, so returning the deeper directory would scatter
    artifacts into `source_artifacts/data/` on production.
    """
    if source_root is not None:
        return source_root.resolve()
    if _prediction_files(artifact_root):
        return artifact_root.resolve()
    searched = ", ".join(str(artifact_root / rel) if rel else str(artifact_root) for rel in _PREDICTION_SEARCH_DIRS)
    raise FileNotFoundError(
        "NCAAF runner needs --source-root or an --artifact-root containing the predicted schedule CSV. "
        f"Searched: {searched}"
    )


def _norm_team(name: str) -> str:
    base = _base_norm(name)
    return ALIASES.get(base, base)


def _best_schedule_norm(raw: str, schedule_norm_set: set[str]) -> str:
    normalized = _norm_team(raw)
    if normalized in schedule_norm_set:
        return normalized
    tokens = normalized.split()
    while len(tokens) > 1:
        tokens = tokens[:-1]
        candidate = " ".join(tokens)
        if candidate in schedule_norm_set:
            return candidate
    return normalized


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _csv_row_signature(row: dict[str, Any], fieldnames: list[str]) -> tuple[str, ...]:
    return tuple(str(row.get(name, "")) for name in fieldnames)


def _csv_rows_equal(left_rows: list[dict[str, Any]], right_rows: list[dict[str, Any]], fieldnames: list[str]) -> bool:
    if len(left_rows) != len(right_rows):
        return False
    return all(_csv_row_signature(left_row, fieldnames) == _csv_row_signature(right_row, fieldnames) for left_row, right_row in zip(left_rows, right_rows))


def _parse_int(value: object) -> int | None:
    try:
        text = str(value or "").strip()
        if not text:
            return None
        return int(float(text))
    except Exception:
        return None


def _has_value(value: object) -> bool:
    return str(value or "").strip() not in {"", "nan", "None"}


def _parse_utc_datetime(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    except Exception:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


#: Where the predicted-totals CSV can live, relative to a candidate root.
#:
#: `source_artifacts` is the one that matters in production and was missing.
#: LOCALLY the orchestrator passes `data/ncaaf_source/source_artifacts` as
#: `--artifact-root` and the CSVs sit directly in it; HOSTED (the fleet,
#: and Render before it) `_local_source_artifact_root` drops that segment and passes
#: `$SYNDICATE_DATA_ROOT/ncaaf_source` (`~/syndicate-prod/data/ncaaf_source` on
#: the fleet; `/opt/render/project/data/...` on Render), where the same files are one level
#: down under `source_artifacts/`. So the layout differs by environment and
#: only the hosted one was unsearched.
_PREDICTION_SEARCH_DIRS = ("data", "", "source_artifacts")


def _prediction_files(source_root: Path) -> list[Path]:
    for relative in _PREDICTION_SEARCH_DIRS:
        candidate = source_root / relative if relative else source_root
        try:
            matches = sorted(candidate.glob(PRED_FILES_GLOB), key=lambda path: path.stat().st_mtime, reverse=True)
        except OSError:
            continue
        if matches:
            return matches
    return []


def _prediction_context(source_root: Path) -> dict[str, Any]:
    for path in _prediction_files(source_root):
        try:
            rows = _read_csv_rows(path)
        except Exception:
            continue
        if not rows or "season" not in rows[0]:
            continue
        seasons = sorted({_parse_int(row.get("season")) for row in rows if _parse_int(row.get("season")) is not None}, reverse=True)
        if not seasons:
            continue
        latest_game_dt = None
        parsed_dates = [
            parsed
            for parsed in (
                _parse_utc_datetime(row.get("start_date_api") or row.get("start_date"))
                for row in rows
            )
            if parsed is not None
        ]
        if parsed_dates:
            latest_game_dt = max(parsed_dates)
        return {
            "path": path,
            "rows": rows,
            "season": int(seasons[0]),
            "latest_game_dt": latest_game_dt,
        }
    raise FileNotFoundError(f"No predictions files found under {source_root / 'data'} or {source_root}")


def _lines_file_name(season: int) -> str:
    return f"college_football_betting_lines_{int(season)}.csv"


def _glob_data_files(source_root: Path) -> list[Path]:
    """Week-scoped bundle files, sorted so the input hash is order-stable."""
    matches: list[Path] = []
    for pattern in GLOB_PATTERNS:
        matches.extend(path for path in (source_root / "data").glob(pattern) if path.is_file())
    return sorted(matches)


def _root_files_for_season(season: int) -> tuple[str, ...]:
    return (
        "recommendations_latest.json",
        f"recommendations_{int(season)}.csv",
        _lines_file_name(int(season)),
    )


def _should_skip_auto_refresh(*, prediction_season: int, latest_game_dt: datetime | None) -> bool:
    now_utc = datetime.now(timezone.utc)
    if latest_game_dt is not None and latest_game_dt < (now_utc - timedelta(days=30)):
        return True
    from syndicate.features.shared.football_season import football_season

    return int(prediction_season) < int(football_season())


def _select_predictions_rows(source_root: Path, week: int) -> list[dict[str, str]]:
    context = _prediction_context(source_root)
    season = int(context["season"])
    subset = [row for row in context["rows"] if _parse_int(row.get("season")) == season and _parse_int(row.get("week")) == week]
    if subset:
        return subset
    raise FileNotFoundError(f"No predictions file with season {season} week {week} found under {source_root / 'data'}")


def _detect_upcoming_week(source_root: Path) -> int | None:
    context = _prediction_context(source_root)
    season = int(context["season"])
    subset = [row for row in context["rows"] if _parse_int(row.get("season")) == season]
    done = [row for row in subset if _has_value(row.get("actual_home_points")) and _has_value(row.get("actual_away_points")) and _parse_int(row.get("week")) is not None]
    if done:
        return max(_parse_int(row.get("week")) or 0 for row in done) + 1
    available_weeks = [_parse_int(row.get("week")) for row in subset]
    available_weeks = [week_value for week_value in available_weeks if week_value is not None]
    if available_weeks:
        return min(available_weeks)
    return None


def _fetch_odds(*, api_key: str, sport: str, regions: str, markets: str, odds_format: str) -> list[dict[str, Any]]:
    query = urlencode(
        {
            "regions": regions,
            "markets": markets,
            "oddsFormat": odds_format,
            "apiKey": api_key,
        }
    )
    url = f"https://api.the-odds-api.com/v4/sports/{sport}/odds/?{query}"
    try:
        with urlopen(url, timeout=15) as response:
            payload = response.read().decode("utf-8")
            status_code = getattr(response, "status", 200)
            # Full url: the recorder redacts apiKey before persisting, and
            # attribution needs the markets= in the query.
            record_oddsapi_quota(response.headers, sport="ncaaf", endpoint=url)
    except Exception as exc:
        raise RuntimeError(f"Odds API request failed: {exc}") from exc
    if status_code != 200:
        raise RuntimeError(f"Odds API error {status_code}: {payload[:400]}")
    return json.loads(payload)


def _extract_markets(bookmaker: dict[str, Any], home_team: str, away_team: str) -> dict[str, Any]:
    spread_val = None
    total_val = None
    home_ml = None
    away_ml = None
    home_norm = _norm_team(home_team)
    away_norm = _norm_team(away_team)

    def _belongs(outcome_name: str, base_name: str) -> bool:
        if outcome_name == base_name:
            return True
        return outcome_name.startswith(base_name + " ")

    for market in bookmaker.get("markets", []):
        key = market.get("key")
        outcomes = market.get("outcomes", [])
        if key == "spreads":
            for outcome in outcomes:
                team_name = _norm_team(outcome.get("name", ""))
                if _belongs(team_name, home_norm):
                    try:
                        spread_val = float(outcome.get("point"))
                    except Exception:
                        pass
                elif _belongs(team_name, away_norm) and spread_val is None:
                    try:
                        spread_val = -float(outcome.get("point"))
                    except Exception:
                        pass
        elif key == "totals":
            for outcome in outcomes:
                try:
                    total_val = float(outcome.get("point"))
                except Exception:
                    continue
                break
        elif key == "h2h":
            for outcome in outcomes:
                team_name = _norm_team(outcome.get("name", ""))
                if _belongs(team_name, home_norm):
                    home_ml = outcome.get("price")
                elif _belongs(team_name, away_norm):
                    away_ml = outcome.get("price")

    return {
        "provider": bookmaker.get("title") or bookmaker.get("key"),
        "spread": spread_val,
        "formattedSpread": (f"{home_team} {spread_val:+.1f}" if spread_val is not None else ""),
        "overUnder": total_val,
        "homeMoneyline": home_ml,
        "awayMoneyline": away_ml,
    }


def _build_lines_rows(source_root: Path, week: int, odds_events: list[dict[str, Any]], *, debug: bool = False) -> list[dict[str, Any]]:
    pred_rows = _select_predictions_rows(source_root, week)
    season = _parse_int((pred_rows[0] or {}).get("season")) if pred_rows else None
    schedule_index: dict[tuple[str, str], tuple[str, str]] = {}
    schedule_team_norms: set[str] = set()
    schedule_dates: dict[tuple[str, str], datetime] = {}

    for row in pred_rows:
        home_team = str(row["home_team"])
        away_team = str(row["away_team"])
        norm_home = _norm_team(home_team)
        norm_away = _norm_team(away_team)
        schedule_index[(norm_home, norm_away)] = (home_team, away_team)
        schedule_team_norms.update((norm_home, norm_away))
        start_date = _parse_utc_datetime(row.get("start_date"))
        if start_date is not None:
            schedule_dates[(norm_home, norm_away)] = start_date
            schedule_dates[(norm_away, norm_home)] = start_date

    week_start = None
    week_end = None
    start_dates = [parsed for parsed in (_parse_utc_datetime(row.get("start_date")) for row in pred_rows) if parsed is not None]
    if start_dates:
        week_start = min(start_dates) - timedelta(days=3)
        week_end = max(start_dates) + timedelta(days=3)

    rows: list[dict[str, Any]] = []
    unmatched: list[dict[str, str]] = []
    skipped_time = 0

    for event in odds_events:
        raw_home = event.get("home_team")
        raw_away = event.get("away_team")
        if not raw_home or not raw_away:
            continue
        norm_home = _best_schedule_norm(raw_home, schedule_team_norms)
        norm_away = _best_schedule_norm(raw_away, schedule_team_norms)
        key = (norm_home, norm_away)
        if key not in schedule_index:
            reverse_key = (norm_away, norm_home)
            if reverse_key in schedule_index:
                key = reverse_key
            else:
                unmatched.append({"home": str(raw_home), "away": str(raw_away)})
                continue

        commence_time = event.get("commence_time") or event.get("commenceTime")
        if commence_time:
            commence_dt = _parse_utc_datetime(commence_time)
            if commence_dt is not None:
                game_dt = schedule_dates.get(key)
                if game_dt is not None:
                    if commence_dt < (game_dt - timedelta(days=3)) or commence_dt > (game_dt + timedelta(days=3)):
                        skipped_time += 1
                        continue
                elif week_start is not None and week_end is not None:
                    if commence_dt < week_start or commence_dt > week_end:
                        skipped_time += 1
                        continue

        sched_home, sched_away = schedule_index[key]
        providers = []
        for bookmaker in event.get("bookmakers", []):
            try:
                providers.append(_extract_markets(bookmaker, sched_home, sched_away))
            except Exception:
                continue
        if not providers:
            continue
        rows.append(
            {
                "year": int(season or 0),
                "week": week,
                "homeTeam": sched_home,
                "awayTeam": sched_away,
                "lines": json.dumps(providers, separators=(",", ":")),
            }
        )

    if unmatched:
        print(f"[warn] Unmatched odds events: {len(unmatched)}", file=sys.stderr)
    if skipped_time and debug:
        print(f"[info] Skipped events outside inferred week window: {skipped_time}", file=sys.stderr)
    return rows


def _merge_and_write(source_root: Path, rows: list[dict[str, Any]], season: int, week: int) -> dict[str, Any]:
    lines_path = source_root / "data" / _lines_file_name(season)
    if lines_path.exists():
        try:
            old_rows = _read_csv_rows(lines_path)
        except Exception:
            old_rows = []
    else:
        old_rows = []

    def _row_key(row: dict[str, Any]) -> tuple[int, int, str, str] | None:
        year_value = _parse_int(row.get("year"))
        week_value = _parse_int(row.get("week"))
        if year_value is None or week_value is None:
            return None
        return (year_value, week_value, str(row.get("homeTeam", "")), str(row.get("awayTeam", "")))

    new_keys = {_row_key(row) for row in rows if _row_key(row) is not None}
    keep_rows = [row for row in old_rows if not (_parse_int(row.get("year")) == int(season) and _parse_int(row.get("week")) == week)]
    preserved_same_week = [row for row in old_rows if _parse_int(row.get("year")) == int(season) and _parse_int(row.get("week")) == week and _row_key(row) not in new_keys]
    merged = keep_rows + preserved_same_week + rows
    merged.sort(key=lambda row: (_parse_int(row.get("year")) or 0, _parse_int(row.get("week")) or 0, str(row.get("homeTeam", "")), str(row.get("awayTeam", ""))))

    lines_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = lines_path.with_suffix(lines_path.suffix + ".tmp")
    fieldnames = ["year", "week", "homeTeam", "awayTeam", "lines"]
    if lines_path.exists() and lines_path.is_file():
        try:
            if _csv_rows_equal(old_rows, merged, fieldnames):
                return {
                    "written_rows": len(rows),
                    "preserved_rows": len(preserved_same_week),
                    "total_rows": len(merged),
                    "path": str(lines_path),
                    "rewritten": False,
                }
        except Exception:
            pass
    with tmp_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in merged:
            writer.writerow({name: row.get(name, "") for name in fieldnames})
    os.replace(tmp_path, lines_path)
    return {
        "written_rows": len(rows),
        "preserved_rows": len(preserved_same_week),
        "total_rows": len(merged),
        "path": str(lines_path),
        "rewritten": True,
    }


def _run_refresh(*, source_root: Path, week: int, api_key: str, debug: bool = False) -> dict[str, Any]:
    context = _prediction_context(source_root)
    season = int(context["season"])
    sport = os.environ.get("ODDS_API_SPORT", "americanfootball_ncaaf")
    # OddsAPI bills PER REGION: a 4-region request costs 4x a 1-region one for
    # the same markets. This defaulted to "us,us2,eu,uk", making NCAAF a 4x
    # multiplier and the only sport in the platform not on US-only -- every
    # other lane runs with SYNDICATE_LIVE_ODDS_REFRESH_REGIONS=us. Aligning it
    # is #18, and it matters against a measured burn that has already forced a
    # plan upgrade (see docs/ai_context/todo.md).
    #
    # The trade is real, not free: _build_lines_rows keeps every bookmaker the
    # API returns with no US filter, so this drops the eu/uk books from each
    # game's provider list. That is the same set every other sport already
    # lives without. ODDS_API_REGIONS still overrides, so restoring the old
    # behaviour is an env change rather than a deploy.
    regions = os.environ.get("ODDS_API_REGIONS", "us")
    markets = os.environ.get("ODDS_API_MARKETS", "h2h,spreads,totals")
    odds_format = os.environ.get("ODDS_API_ODDS_FORMAT", "american")
    print(f"[info] Fetching OddsAPI sport={sport} season={season} week={week} regions={regions} markets={markets}")
    events = _fetch_odds(api_key=api_key, sport=sport, regions=regions, markets=markets, odds_format=odds_format)
    rows = _build_lines_rows(source_root, week, events, debug=debug)
    if not rows:
        return {"status": "empty", "season": season, "week": week, "matched_games": 0, "pred_games_in_week": len(_select_predictions_rows(source_root, week))}
    result = _merge_and_write(source_root, rows, season, week)
    return {
        "status": "ok",
        "season": season,
        "week": week,
        **result,
        "matched_games": len(rows),
        "pred_games_in_week": len(_select_predictions_rows(source_root, week)),
    }


def _materialize_artifact_bundle(*, source_root: Path, artifact_root: Path) -> dict[str, object]:
    prediction_context = _prediction_context(source_root)
    season = int(prediction_context["season"])
    input_hash = build_input_hash(
        {
            "step": "ncaaf_artifact_bundle",
            "season": season,
            "inputs": [
                *[path_fingerprint(source_root / "data" / name) for name in _root_files_for_season(season)],
                path_fingerprint(Path(prediction_context["path"])),
                *[path_fingerprint(source_root / "data" / name) for name in DIRECTORIES],
                # Week-scoped props files are fingerprinted too, or a fresh
                # capture would leave the hash unchanged and `should_recompute`
                # would short-circuit the copy that carries it into the bundle.
                *[path_fingerprint(path) for path in _glob_data_files(source_root)],
            ],
        }
    )
    if not should_recompute("ncaaf_artifact_bundle", input_hash):
        copied: dict[str, object] = {}
        for name in _root_files_for_season(season):
            destination = artifact_root / name
            if destination.exists():
                copied.setdefault("files", []).append(str(destination))
        source = Path(prediction_context["path"])
        destination = artifact_root / source.name
        if destination.exists():
            copied.setdefault("files", []).append(str(destination))
        for name in DIRECTORIES:
            destination = artifact_root / name
            if destination.exists():
                copied.setdefault("directories", []).append(str(destination))
        if copied:
            return copied

    source_data_root = source_root / "data"
    copied: dict[str, object] = {}
    context = prediction_context
    season = int(context["season"])

    for name in _root_files_for_season(season):
        source = source_data_root / name
        destination = artifact_root / name
        if _copy_if_exists(source, destination):
            copied.setdefault("files", []).append(str(destination))

    source = Path(context["path"])
    destination = artifact_root / source.name
    if _copy_if_exists(source, destination):
        copied.setdefault("files", []).append(str(destination))

    for name in DIRECTORIES:
        source = source_data_root / name
        destination = artifact_root / name
        if _copy_tree_if_exists(source, destination):
            copied.setdefault("directories", []).append(str(destination))

    if copied:
        record_refresh_state(
            "ncaaf_artifact_bundle",
            input_hash,
            outputs=[str(item) for values in copied.values() if isinstance(values, list) for item in values],
            metadata={"artifact_root": str(artifact_root), "season": season},
        )
    return copied


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh NCAAF OddsAPI lines through a Syndicate-owned runner.")
    parser.add_argument("--source-root", required=False)
    parser.add_argument("--artifact-root", required=False, default=str(REPO_ROOT / "data" / "ncaaf_source" / "source_artifacts"))
    parser.add_argument("--week", type=int, default=None)
    parser.add_argument("--api-key", type=str, default=None)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--mode", choices=("fast", "full"), default="full")
    parser.add_argument("--skip-props", action="store_true", default=True, help="Retained for compatibility; props moved to ncaaf_player_props_oddsapi.")
    args = parser.parse_args()

    artifact_root = Path(args.artifact_root).resolve()
    source_root = Path(args.source_root).resolve() if args.source_root else None
    data_root = _resolve_data_root(source_root=source_root, artifact_root=artifact_root)
    prediction_context = _prediction_context(data_root)
    prediction_season = int(prediction_context["season"])
    api_key = args.api_key or os.environ.get("ODDS_API_KEY")
    week = args.week if args.week is not None else _detect_upcoming_week(data_root)

    if args.week is None and _should_skip_auto_refresh(prediction_season=prediction_season, latest_game_dt=prediction_context.get("latest_game_dt")):
        copied = _materialize_artifact_bundle(source_root=data_root, artifact_root=artifact_root) if str(args.mode or "full").strip().lower() == "full" else {}
        print(
            json.dumps(
                {
                    "ok": True,
                    "status": "skipped",
                    "reason": "stale_source_season",
                    "season": prediction_season,
                    "latest_game_dt": prediction_context.get("latest_game_dt").isoformat() if prediction_context.get("latest_game_dt") else None,
                    "artifact_bundle_root": str(artifact_root),
                    "artifact_bundle_files": copied,
                },
                indent=2,
            )
        )
        return 0

    if not api_key:
        print(json.dumps({"ok": False, "error": "Missing Odds API key (provide --api-key or set ODDS_API_KEY)."}))
        return 2
    if week is None:
        print(json.dumps({"ok": False, "error": "Could not determine upcoming week."}))
        return 3

    try:
        result = _run_refresh(source_root=data_root, week=week, api_key=api_key, debug=args.debug)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1

    if result.get("status") == "empty":
        print("[warn] No rows matched schedule / produced provider lines; nothing written.")
    else:
        print(json.dumps(result, indent=2))

    is_full = str(args.mode or "full").strip().lower() == "full"
    # Props only on a full pass, and only after the lines refresh has already
    # produced its own result -- `--mode fast` exists to keep the cheap tick
    # cheap, and props are the expensive half (per event, per market).
    # PROPS MOVED OUT OF THIS RUNNER, 2026-08-27. They now hang off
    # `ncaaf_player_props_oddsapi` in `refresh_odds_sources._build_ncaaf_steps`,
    # beside the game-lines capture that actually runs.
    #
    # This runner cannot execute for 2026 at all -- it requires a
    # `college_football_schedule_<season>_predicted_totals_enhanced*.csv` and
    # git holds 359 of them, every one season 2025. Props wired here were
    # unreachable in the exact season they were built for. Kept behind
    # `--skip-props` (default on) so there is exactly ONE producer and no
    # double capture if the legacy path is ever revived.
    props_result = {"status": "skipped", "reason": "moved_to_ncaaf_player_props_oddsapi"}

    copied = _materialize_artifact_bundle(source_root=data_root, artifact_root=artifact_root) if is_full else {}
    print(
        json.dumps(
            {
                "ok": True,
                "season": prediction_season,
                "week": week,
                "artifact_bundle_root": str(artifact_root),
                "refresh_result": result,
                "props_result": props_result,
                "artifact_bundle_files": copied,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())