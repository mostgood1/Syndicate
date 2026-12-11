"""The `model-scorecard` Render cron: grade the priced population, publish the scorecard and overlay.

Lane `model-scorecard-cron` `[2026-09-17]`. Daily. On Mondays (Central) it also runs the
weekly backtests (`scripts/run_weekly_backtests.py`) and publishes their report.

    py -3 scripts/publish_model_scorecard.py                       # grade + write locally, publish nothing
    py -3 scripts/publish_model_scorecard.py --publish --verify    # what the cron runs
    py -3 scripts/publish_model_scorecard.py --weekly on           # force the weekly backtests

WHAT A RUN DOES, IN ORDER
1. Reads its own previous STATE, scorecard and overlay back from web. A state read that
   FAILS (anything but a clean 404) stops the run: starting from an empty state and
   publishing it would erase a month of graded history and read as a quiet first run.
2. Fetches the recorder parts (`opportunity_population_ledger`) for the board dates that can
   still change -- today, yesterday, and any date in the window not yet complete. One read at
   a time through `/api/ops/artifacts/stream` (see `WebReader`), never `export`.
3. Grades every game whose kickoff date has passed with `bucket_search.grade_population`,
   MLB props through `MlbPropGrader`, and everything else through `population_outcomes`.
4. Builds the scorecard (7d / 28d) and the validated-bucket overlay, writes them under the
   data root, publishes, and reads the scorecard back.

REFUSALS, NOT SILENT ZEROS
- No ADMIN_TOKEN: exit 2.
- Every board-date fetch failed: exit 3 -- nothing is published, because an overlay built on
  nothing would replace a real one with an empty table.
- The state read failed: exit 4.
- A publish failed: exit 5. The read-back does not match: exit 6.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import inspect
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from collections.abc import Mapping
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.shared import daily_optimizer as opt  # noqa: E402
from syndicate.features.shared import model_scorecard as msc  # noqa: E402
from syndicate.features.shared import sim_gap_ev_study as sge  # noqa: E402

# Sports with recorder parts to read.
#
# THE OFF-SEASON EXCLUSION IS A COST DECISION AND IT STAYS -- every board date would spend one
# not-found read per out-of-season sport. What changed 2026-09-20 (lane `daily-accuracy-suite`)
# is that it is no longer a hand-maintained list whose note said "add them back when their
# seasons open" and relied on somebody remembering. `SEASON_WINDOWS` decides it per run date,
# so NBA turns itself on in late October and off again in late June.
#
# The windows are deliberately COARSE. The question they answer is "should anyone expect rows
# for this sport today", not "is there a game tonight" -- a sport inside its window with no
# slate simply reads zero, which is cheap and honest. Being WRONG in the generous direction
# costs one not-found read; being wrong in the mean direction silently drops a sport from the
# accuracy job for a month, which is the failure this replaces.
#
# NCAAB's old exception -- read but not graded, for want of a team registry -- ended
# 2026-09-23 when it joined the ESPN settler's HANDLED_SPORTS. WNCAAB (added 2026-11-02, lane
# `college-basketball-settlement`) opens and closes with the men's season, and is graded
# once lane `wncaab-module`'s team map lands; until then its rows read `team_unresolved`.
SEASON_WINDOWS = {
    "mlb": ((3, 20), (11, 5)),
    "nba": ((10, 1), (6, 25)),
    "ncaab": ((11, 1), (4, 10)),
    "wncaab": ((11, 1), (4, 10)),
    "ncaaf": ((8, 20), (1, 20)),
    "nfl": ((9, 1), (2, 15)),
    "nhl": ((9, 15), (6, 30)),
    "soccer": ((7, 15), (6, 5)),
    "wnba": ((5, 1), (10, 20)),
}
ALL_SPORTS = tuple(sorted(SEASON_WINDOWS))


def in_season(sport: str, today: date) -> bool:
    """Whether `sport` is inside its (coarse) season window on `today`.

    Windows wrap the new year where the end month/day is before the start's -- NFL runs
    September to mid-February, so a January date is IN season and a May date is not.
    """
    window = SEASON_WINDOWS.get(str(sport or "").strip().lower())
    if window is None:
        return True  # unknown sport: never silently drop it
    (start_month, start_day), (end_month, end_day) = window
    start, end, now = (start_month, start_day), (end_month, end_day), (today.month, today.day)
    return start <= now or now <= end if end < start else start <= now <= end


def sports_in_season(today: date) -> tuple[str, ...]:
    return tuple(sport for sport in ALL_SPORTS if in_season(sport, today))


DEFAULT_SPORTS = ("mlb", "nfl", "ncaaf", "soccer", "wnba", "nhl")
EXPORT_PAUSE_SECONDS = 2.0
TOOL = "publish_model_scorecard"


class FetchError(RuntimeError):
    """A read that did not come back as content or a clean not-found."""


def log(message: str) -> None:
    print(f"[model_scorecard] {message}", flush=True)


def data_root() -> Path:
    root = str(os.environ.get("SYNDICATE_DATA_ROOT") or "").strip()
    return Path(root).expanduser().resolve() if root else (REPO_ROOT / "data")


try:
    from scripts._base_url import admin_token as resolve_admin_token, default_base_url
except ImportError:  # run as `python scripts/<name>.py`
    from _base_url import admin_token as resolve_admin_token, default_base_url


def base_url() -> str:
    return default_base_url("SYNDICATE_WEB_PUBLISH_URL", "SYNDICATE_BASE_URL", "BASE_URL")


def admin_token() -> str:
    """The token for `base_url()`, or "" -- `_base_url.admin_token` is the one resolver (lane
    `scripts-fleet-default`): for the fleet it reads the fleet's own token, never repo `.env`'s
    Render token, which 401s from Windows against the fleet."""
    return resolve_admin_token(base_url())


class WebReader:
    """Sequential, paced, retried reads of web's disk.

    THROUGH `/api/ops/artifacts/stream`, NOT `/export`. The first production run (2026-09-17
    15:26-15:33Z) read recorder parts through `export`: 58 calls took 290 s, one board date took
    2 m 19 s, and web answered the scoreboard with 502 right after -- the run graded nothing
    (`chips_unavailable` 61). `stream` is a `send_file` from disk with the same admin gate and
    allowlist (the weekly runner measured a 19.1 MB file in 0.9 s), so it is the one to lean on.
    """

    def __init__(self, base: str, token: str, *, attempts: int = 3, pause: float = EXPORT_PAUSE_SECONDS,
                 opener: Any = None) -> None:
        self.base, self.token, self.attempts, self.pause = base, token, attempts, pause
        self.opener = opener or urllib.request.urlopen
        self.calls = 0
        self.seconds = 0.0

    def text(self, relative: str) -> str | None:
        """File content as text, None for a clean not-found, FetchError for anything else."""
        blob = self.bytes(relative)
        return None if blob is None else blob.decode("utf-8")

    def bytes(self, relative: str) -> bytes | None:
        """File content as bytes, None for a clean not-found, FetchError for anything else."""
        url = f"{self.base}/api/ops/artifacts/stream?path={urllib.parse.quote(relative, safe='')}"
        last: Exception | None = None
        for attempt in range(self.attempts):
            if self.calls:
                time.sleep(self.pause)
            self.calls += 1
            started = time.monotonic()
            try:
                request = urllib.request.Request(url, headers={"X-Admin-Token": self.token})
                with self.opener(request, timeout=240) as response:
                    body = response.read()
                self.seconds += time.monotonic() - started
                return body
            except urllib.error.HTTPError as exc:
                self.seconds += time.monotonic() - started
                if exc.code in (403, 404):
                    return None
                last = exc
            except Exception as exc:  # network, timeout, undecodable body
                self.seconds += time.monotonic() - started
                last = exc
            time.sleep(min(30.0, 10.0 * (attempt + 1)))
        raise FetchError(f"{relative}: {type(last).__name__}: {last}")

    def json(self, relative: str) -> Any:
        text = self.text(relative)
        return None if text is None else json.loads(text)


def fetch_board_date(reader: WebReader, bs: Any, day: str, sports: list[str]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    records: list[dict[str, Any]] = []
    parts: dict[str, int] = {}
    for sport in sports:
        for part in range(bs.MAX_PARTS):
            relative = f"reports/intelligence/{bs.POPULATION_SUBDIR}/{day}__{sport}__part{part:03d}.jsonl"
            text = reader.text(relative)
            if text is None:
                break
            records.extend(bs.parse_records_text(text))
            parts[sport] = part + 1
    return records, parts


def fetch_chips_with_retry(bs: Any, day: str, *, attempts: int = 4) -> list[Any]:
    """The public scoreboard, retried: a 502 from a busy web is transient, a missing scoreboard is not."""
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return bs.SCORECARD.fetch_chips(base_url(), day, None)
        except Exception as exc:
            last = exc
            log(f"CHIPS_RETRY {day} attempt={attempt + 1} {type(exc).__name__}: {exc}")
            time.sleep(min(60.0, 15.0 * (attempt + 1)))
    raise last if last is not None else RuntimeError("unreachable")


CHIP_SCORE_REPAIR_SWITCH = "SYNDICATE_SCORECARD_CHIP_SCORE_REPAIR"


def chip_score_repair_mode() -> str:
    """`on` fills; anything else -- ABSENT included -- is `shadow`: counted and logged, chips returned unchanged.

    Why shadow by default (2026-12-03, evaluation owner): the extra grades move the daily optimizer's fits, and its
    overlay (`optimizer_overlay`, on by default) multiplies into Layer 2's rank and stake. That makes the fill a
    BETTING change in mechanism, so it loads only in a betting-change window with Amyn's LOAD YES.
    """
    return "on" if str(os.environ.get(CHIP_SCORE_REPAIR_SWITCH) or "").strip().lower() == "on" else "shadow"


def repair_chip_scores(chips: list[Any], day: str, espn: Any, *, mode: str | None = None) -> tuple[list[Any], dict[str, int]]:
    """Fill a FINAL chip's missing scores from ESPN's scoreboard before grading (evaluation owner, 2026-12-02).

    `/api/board/game-chips` served every NBA chip of 2026-11-25 (and 2026-11-05) as `final` with null scores, so
    `grade_population` counted each game line `final_score_unparseable` -- 1,618 rows on 11-25, 332 on 11-05 -- and,
    that not being a not-final reason, committed the games with those rows lost. This runs OUTSIDE the hashed grader
    core (`grader_signature`), so it resets no history: the grade is the same `settle_from_score` on the same final,
    read from ESPN's completed event instead of a chip that dropped it. Only a chip that is final, lacks a score, and
    matches exactly one COMPLETED ESPN event in its own home/away orientation is filled; anything else is left as is.
    `espn` is a `population_outcomes_espn.EspnPopulationSettler` (its scoreboard read is cached and immutable once
    every event is complete). Read-only; prices, stakes and places nothing.
    """
    from syndicate.features.shared.population_outcomes_espn import HANDLED_SPORTS

    mode = mode or chip_score_repair_mode()
    counts = {"repaired": 0, "unmatched": 0, "not_completed": 0}
    boards: dict[str, Any] = {}
    out: list[Any] = []
    for chip in chips:
        if not isinstance(chip, dict):
            out.append(chip)
            continue
        sport = str(chip.get("sport") or "").strip().lower()
        away, home = chip.get("away"), chip.get("home")
        if (sport not in HANDLED_SPORTS or str(chip.get("state") or "").strip().lower() != "final"
                or not isinstance(away, dict) or not isinstance(home, dict)):
            out.append(chip)
            continue
        try:
            int(away.get("score")), int(home.get("score"))
            out.append(chip)
            continue
        except (TypeError, ValueError):
            pass
        if sport not in boards:
            try:
                boards[sport] = espn._scoreboard(sport, day) or []
            except Exception as exc:  # noqa: BLE001 - an unreadable board leaves the chip as served
                log(f"CHIP_SCORE_REPAIR_BOARD_FAILED {sport} {day} {type(exc).__name__}: {exc}")
                boards[sport] = []

        def key(side: dict[str, Any]) -> Any:
            return espn._team_key(sport, [side.get(f) for f in ("name", "key", "abbreviation", "abbr") if side.get(f)])

        home_key, away_key = key(home), key(away)
        hits = [e for e in boards[sport] if home_key and away_key
                and espn._team_key(sport, e["home"]["names"]) == home_key
                and espn._team_key(sport, e["away"]["names"]) == away_key]
        if len(hits) != 1:
            counts["unmatched"] += 1
            out.append(chip)
            continue
        event = hits[0]
        if not event.get("completed") or event["home"].get("score") is None or event["away"].get("score") is None:
            counts["not_completed"] += 1
            out.append(chip)
            continue
        counts["repaired"] += 1
        if mode != "on":
            out.append(chip)  # SHADOW: what the fill WOULD have done is counted; the grader sees the chip as served
            continue
        out.append({**chip, "away": {**away, "score": int(round(event["away"]["score"]))},
                    "home": {**home, "score": int(round(event["home"]["score"]))}, "score_source": "espn_scoreboard"})
    if any(counts.values()):
        log(f"CHIP_SCORE_REPAIR mode={mode} {day} {json.dumps(counts, sort_keys=True)}")
    return out, counts


def fetch_chips_repaired(bs: Any, espn: Any, day: str) -> list[Any]:
    return repair_chip_scores(fetch_chips_with_retry(bs, day), day, espn)[0]


RESET_GUARD_ENV = "SYNDICATE_SCORECARD_RESET_GUARD"
RESET_ACCEPT_ENV = "SYNDICATE_SCORECARD_RESET_ACCEPT"


def reset_refusal(saved_state: Any, reset: str | None, signature: str,
                  env: Mapping[str, str] | None = None) -> str | None:
    """Why this run must NOT publish a whole-history reset, or None to go ahead.

    2026-12-11 (lane product-optimization-program, findings §27): a DEFAULT-OFF edit to `settle_from_score` changed
    the core hash and the 11:30Z run dropped 3,466 graded games to 1,135, which emptied the optimizer overlay the
    live path ranks and stakes from. The hash cannot tell an edit that changes a grade from one that does not, so a
    reset needs a person: with `SYNDICATE_SCORECARD_RESET_GUARD=on`, a signature change over a saved state that holds
    games refuses (the job fails visibly and yesterday's artifacts stand, inside their 72 h expiry) unless
    `SYNDICATE_SCORECARD_RESET_ACCEPT` names the new core hash. Absent / off: today's behaviour, exactly."""
    env = os.environ if env is None else env
    if str(env.get(RESET_GUARD_ENV) or "").strip().lower() not in ("on", "1", "true", "yes"):
        return None
    if reset != "grader_signature_changed" or not isinstance(saved_state, Mapping):
        return None
    games = len(saved_state.get("games") or {})
    if not games:
        return None
    try:
        core = str((json.loads(signature) or {}).get("core_code") or "")
    except (TypeError, ValueError):
        core = ""
    if core and core in str(env.get(RESET_ACCEPT_ENV) or ""):
        return None
    return (f"the grader signature changed ({saved_state.get('grader_signature')} -> {signature}) and the saved "
            f"state holds {games} graded games; set {RESET_ACCEPT_ENV}={core or '<core hash>'} to accept the reset")


def grader_signature(bs: Any, settler: Any) -> tuple[str, dict[str, str], dict[str, Any]]:
    """(core signature, per-sport versions, report block).

    The CORE is the code every sport grades through; a change there resets all history. Each
    sport's version is its settler's declared version -- plus, for MLB, a hash of the prop grader
    that only MLB uses -- so changing or adding one sport's settler resets only that sport.
    """
    from syndicate.features.mlb import prop_outcomes

    def digest(objects: tuple[Any, ...]) -> str:
        return hashlib.sha256("\n".join(inspect.getsource(obj) for obj in objects).encode("utf-8")).hexdigest()[:12]

    core = digest((bs.grade_population, bs.settle_from_score, bs.scorecard_record, bs.SCORECARD.grade,
                   bs.SCORECARD.match_chip))
    sport_versions = dict(settler.sport_versions)
    # The WHOLE settle path, not its two entry points: until 2026-09-28 this hashed only `settle` and
    # `final_score`, so a change to finding the game or matching the player's name (lane
    # `mlb-prop-grading-player-match`) would have pooled two grader versions without a reset.
    from syndicate.features.mlb import cards

    prop_grader = (prop_outcomes.MlbPropGrader.settle, prop_outcomes.MlbPropGrader.final_score,
                   prop_outcomes.MlbPropGrader._final_game, prop_outcomes.match_game, prop_outcomes.player_actual,
                   prop_outcomes._name_tokens, prop_outcomes._folded_match,
                   cards._normalize_live_name, cards._market_name_variants)
    sport_versions["mlb"] = f"{sport_versions.get('mlb', 'unavailable:mlb')}+props:{digest(prop_grader)}"
    signature = json.dumps({"scorecard": msc.SCORECARD_VERSION, "core_code": core}, sort_keys=True)
    grader = {"scorecard": msc.SCORECARD_VERSION, "core_code": core, "sport_versions": sport_versions,
              "settlers": settler.versions, "settlers_unavailable": sorted(settler.unavailable)}
    return signature, sport_versions, grader


def write(relative: str, content: str | bytes) -> Path:
    path = data_root() / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def publish(relative: str, token: str) -> bool:
    from syndicate.features.shared import artifact_publisher as ap

    return bool(ap._publish_streamed(  # noqa: SLF001
        data_root() / relative, relative_path=relative, url=base_url() + "/api/ops/artifacts/publish",
        token=token, timeout_seconds=300, publisher=ap.publisher_identity_for_tool(TOOL)))


def weekly_due(mode: str, today: str) -> bool:
    if mode == "on":
        return True
    if mode == "off":
        return False
    return datetime.fromisoformat(today).weekday() == 0


def run_weekly(today: str, token: str, *, publish_outputs: bool) -> dict[str, Any]:
    runner = REPO_ROOT / "scripts" / "run_weekly_backtests.py"
    if not runner.is_file():
        return {"status": "skipped", "reason": "runner_absent"}
    out_dir = Path(tempfile.mkdtemp(prefix="weekly_backtests_"))
    env = dict(os.environ, ADMIN_TOKEN=token)
    started = time.monotonic()
    proc = subprocess.run([sys.executable, str(runner), "--out-dir", str(out_dir)], cwd=REPO_ROOT, env=env,
                          capture_output=True, text=True)
    for line in (proc.stdout or "").splitlines()[-15:]:
        log("weekly | " + line[:240])
    result: dict[str, Any] = {"exit_code": proc.returncode, "seconds": round(time.monotonic() - started, 1),
                              "published": []}
    for produced in sorted(out_dir.glob("weekly_backtests_*")):
        # No ISO date in the published name (the workers' `*<date>*` pulls), whichever date the runner stamped.
        stamp = re.sub(r"(\d{4})-(\d{2})-(\d{2})", r"\1\2\3", produced.name)
        relative = f"{msc.REPORT_DIR}/weekly/{stamp}"
        write(relative, produced.read_text(encoding="utf-8"))
        if publish_outputs and publish(relative, token):
            result["published"].append(relative)
    result["status"] = "ok" if proc.returncode == 0 else "failed"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--sports", default="auto",
                        help="comma-separated, or 'auto' (default): every sport inside its "
                             "SEASON_WINDOWS entry on the run date. 'all' reads every sport regardless.")
    parser.add_argument("--max-board-dates", type=int, default=10)
    parser.add_argument("--resamples", type=int, default=None)
    parser.add_argument("--weekly", choices=("auto", "on", "off"), default="auto")
    parser.add_argument("--optimizer", choices=("on", "off"), default="on",
                        help="the daily optimizer (lane daily-optimizer): calibration + recommendation grading "
                             "and the rank/stake overlay. Fail-soft: it can never stop the scorecard publishing.")
    parser.add_argument("--simgap", choices=("on", "off"), default="on",
                        help="the sim-gap x EV study (lane sim-gap-ev-study): ROI by sim gap x EV band and the "
                             "engine read. Reporting only, fail-soft: it can never stop the scorecard publishing.")
    args = parser.parse_args(argv)

    now = datetime.now(timezone.utc)
    token = admin_token()
    if not token:
        log("REFUSING: no ADMIN_TOKEN -- every read would 401 and the scorecard would grade nothing.")
        return 2
    bs = msc.load_bucket_search()
    today = msc.central_today(now, bs.SCORECARD.central_date)
    if args.sports.strip().lower() == "auto":
        sports = list(sports_in_season(date.fromisoformat(today)))
        log(f"SPORTS_IN_SEASON date={today} sports={','.join(sports)} "
            f"off_season={','.join(s for s in ALL_SPORTS if s not in sports) or 'none'}")
    elif args.sports.strip().lower() == "all":
        sports = list(ALL_SPORTS)
    else:
        sports = [s.strip().lower() for s in args.sports.split(",") if s.strip()]
    reader = WebReader(base_url(), token)
    cache = Path(tempfile.mkdtemp(prefix="model_scorecard_cache_"))
    log(f"START today_central={today} base={base_url()} data_root={data_root()} sports={','.join(sports)}")

    from syndicate.features.mlb.prop_outcomes import MlbPropGrader
    from syndicate.features.shared.population_outcomes import build_extra_settler

    mlb = MlbPropGrader(cache_dir=cache / "statsapi")
    settler = build_extra_settler(cache_dir=cache / "settlers", fetch_export=reader.text)
    from syndicate.features.shared.population_outcomes_espn import EspnPopulationSettler
    espn_scores = EspnPopulationSettler(cache_dir=cache / "chip_score_repair")
    signature, sport_versions, grader = grader_signature(bs, settler)
    log(f"GRADER {json.dumps(grader, sort_keys=True)}")

    try:
        saved_state = msc.decode_state(reader.bytes(msc.STATE_PATH))
        previous = reader.json(msc.LATEST_PATH)
    except FetchError as exc:
        log(f"REFUSING: could not read the saved state ({exc}). Publishing a fresh state would erase history.")
        return 4
    state, reset = msc.load_state(saved_state, signature, now=now, sport_versions=sport_versions)
    refusal = reset_refusal(saved_state, reset, signature)
    if refusal:
        log(f"REFUSING_RESET: {refusal}")
        return 5
    log(f"STATE loaded={'yes' if saved_state is not None else 'no (first run)'} reset={reset} "
        f"games={len(state['games'])} pending={len(state['pending'])}")

    # The daily optimizer's own state. A FAILED read disables it for this run rather than starting it
    # empty -- an empty state published over a real one would erase its history, the same reason the
    # scorecard refuses above. It never refuses the scorecard itself.
    opt_state = None
    if args.optimizer == "on":
        try:
            opt_state, opt_reset = opt.load_state(reader.json(opt.OPT_STATE_PATH), signature,
                                                  sport_versions=sport_versions, now=now)
            log(f"OPTIMIZER_STATE games={len(opt_state['games'])} pub={len(opt_state['pub'])} reset={opt_reset}")
        except Exception as exc:
            log(f"OPTIMIZER_DISABLED state read failed: {type(exc).__name__}: {exc}")

    # The sim-gap x EV study's own state (lane `sim-gap-ev-study`), on the optimizer's rule: a FAILED read
    # disables it for this run rather than publishing an empty state over a real one.
    sg_state = None
    if args.simgap == "on":
        try:
            sg_state, sg_reset = sge.load_state(reader.json(sge.STATE_PATH), signature,
                                                sport_versions=sport_versions, now=now)
            log(f"SIMGAP_STATE games={len(sg_state['games'])} reset={sg_reset}")
        except Exception as exc:
            log(f"SIMGAP_DISABLED state read failed: {type(exc).__name__}: {exc}")

    # THE STAKED SET (lane `published-negative-ev`, 2026-10-06): the execution ledger's portfolio
    # orders. The job runs with refresh-worker's env, so the ledger is read the way the worker reads it.
    # A failed read leaves `ledger_orders` None: the report then carries NO stake-scale entries rather
    # than falling back to the published board.
    ledger_orders = None
    wanted_openings: set[str] = set()
    if opt_state is not None:
        try:
            from syndicate.features.shared import execution_ledger

            # FULL HISTORY: the 28-day staked window outlives the ledger's record
            # cap, whose trimmed rows live in the disk archive (execution-ledger-keyvalue-growth).
            ledger_orders = execution_ledger.full_history_orders()
            known = opt_state.get("orders") or {}
            wanted_openings = {str(o.get("opening_key")) for o in opt.portfolio_orders(ledger_orders)
                               if o.get("opening_key") and str(o.get("opening_key")) not in known}
            log(f"LEDGER orders={len(ledger_orders)} portfolio={len(opt.portfolio_orders(ledger_orders))} "
                f"openings_wanted={len(wanted_openings)}")
        except Exception as exc:
            ledger_orders = None
            log(f"LEDGER_UNREADABLE {type(exc).__name__}: {exc} -- no stake-scale entries this run")

    fetched_ok = 0
    merge_counts: dict[str, Any] = {}
    for day in msc.board_dates_to_fetch(state, today, limit=args.max_board_dates):
        try:
            records, parts = fetch_board_date(reader, bs, day, sports)
        except FetchError as exc:
            log(f"FETCH_FAILED board_date={day} {exc}")
            continue
        fetched_ok += 1
        merge_counts[day] = {"parts": parts, **msc.merge_board_date(
            state, day, records, today=today, central_date=bs.SCORECARD.central_date,
            fetched_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"))}
        if opt_state is not None:
            try:
                openings_text = reader.text(opt.OPENINGS_TEMPLATE.format(date=day))
                keys = opt.published_keys(openings_text, bs)
                merge_counts[day]["orders_noted"] = opt.note_orders(opt_state, openings_text, bs, wanted_openings)
                openings_text = None
            except FetchError as exc:
                log(f"OPENINGS_UNREADABLE {day} {exc} -- this date's games stay out of the published grade")
                keys = None
            try:
                merge_counts[day]["published"] = opt.note_published(opt_state, day, records, keys,
                                                                    game_key=msc.game_key,
                                                                    pending=state["pending"])
            except Exception as exc:
                log(f"OPTIMIZER_NOTE_FAILED {day} {type(exc).__name__}: {exc}")
        log(f"BOARD_DATE {day} parts={parts} {merge_counts[day]}")
    if fetched_ok == 0:
        log("REFUSING: every board-date fetch failed; publishing would replace the overlay with an empty table.")
        return 3

    base_grade = functools.partial(bs.grade_population, prop_settler=mlb.settle, score_source=mlb.final_score,
                                   extra_settler=settler)
    grade = base_grade
    if opt_state is not None:
        grade = opt.wrap_grade(grade, opt_state, game_key=msc.game_key)
    if sg_state is not None:
        # OUTSIDE the optimizer's wrapper, with its extra grading through the bare grader: through the optimizer's
        # wrapper a lead-band or single-side call would overwrite that game's optimizer candidate with a part.
        grade = sge.wrap_grade(grade, sg_state, game_key=msc.game_key, base=base_grade,
                               quiet=lambda: sge.keep_counters(settler, "handled", "errors"))
    grading = msc.grade_pending(state, today=today, grade=grade,
                                chips_for=functools.partial(fetch_chips_repaired, bs, espn_scores),
                                central_date=bs.SCORECARD.central_date)
    msc.prune(state, today)
    log(f"GRADED {grading} settlers={settler.report()}")

    run_info = {"board_dates": merge_counts, "grading": grading, "settlers": settler.report(),
                "exports": {"calls": reader.calls, "seconds": round(reader.seconds, 1)}, "reset": reset}
    scorecard, overlay = msc.build_scorecard(state, bs=bs, today=today, now=now, grader=grader, run=run_info,
                                             previous=previous, resamples=args.resamples)
    try:
        previous_overlay = reader.json(msc.OVERLAY_PATH)
    except FetchError:
        previous_overlay = None
    scorecard["overlay"]["diff"] = msc.overlay_diff(previous_overlay, overlay)

    optimizer_outputs: dict[str, str] = {}
    if opt_state is not None:
        try:
            # Staked orders whose opening date was not among the board dates read above (older dates):
            # read at most 4 such openings files per run, oldest first, so history fills in over days.
            if ledger_orders is not None:
                known = opt_state.get("orders") or {}
                pending_days = sorted({str(o.get("selected_date")) for o in opt.portfolio_orders(ledger_orders)
                                       if o.get("opening_key") and str(o.get("opening_key")) not in known
                                       and str(o.get("selected_date") or "") not in merge_counts})
                for extra_day in pending_days[:4]:
                    try:
                        noted = opt.note_orders(opt_state, reader.text(opt.OPENINGS_TEMPLATE.format(date=extra_day)),
                                                bs, wanted_openings)
                        log(f"ORDERS_NOTED {extra_day} {noted}")
                    except FetchError as exc:
                        log(f"OPENINGS_UNREADABLE {extra_day} {exc}")
            committed = opt.commit(opt_state, state["games"])
            opt.prune(opt_state, today)
            report, opt_overlay = opt.build_report(opt_state, today=today, now=now,
                                                   run={"committed": committed}, resamples=args.resamples or opt.RESAMPLES,
                                                   orders=ledger_orders)
            optimizer_outputs = {opt.OPT_STATE_PATH: opt.dumps(opt_state), opt.OPTIMIZER_PATH: opt.dumps(report),
                                 opt.OVERLAY_PATH: opt.dumps(opt_overlay)}
            scorecard["optimizer"] = {"path": opt.OPTIMIZER_PATH, "by_sport": report["by_sport"],
                                      "staked_summary": report.get("staked_summary"),
                                      "edge_shrink": len(opt_overlay["edge_shrink"]),
                                      "stake_scale": len(opt_overlay["stake_scale"]),
                                      "expires_at": opt_overlay["expires_at"]}
            log(f"OPTIMIZER committed={committed} window_games={report['window']['games']} "
                f"edge_shrink={len(opt_overlay['edge_shrink'])} stake_scale={len(opt_overlay['stake_scale'])} "
                f"by_sport={json.dumps({k: v['games'] for k, v in report['by_sport'].items()})}")
        except Exception as exc:
            log(f"OPTIMIZER_FAILED {type(exc).__name__}: {exc} -- scorecard publishes without it")
            scorecard["optimizer"] = {"error": f"{type(exc).__name__}: {exc}"}
        # THE PER-CELL CALIBRATION TABLE (todo #847, lane cell-calibration-847), from the same window of the same
        # state. Written every run; READ only by consumers whose own switch is on (all four are absent = off), so
        # writing it changes nothing served. Its own try: a failure here never costs the optimizer's outputs.
        if opt.OPT_STATE_PATH in optimizer_outputs:
            try:
                from syndicate.features.shared import cell_calibration as cc

                cell_table = cc.fit_table(opt.window_games(opt_state, today), now=now, today=today,
                                          resamples=args.resamples or opt.RESAMPLES)
                optimizer_outputs[cc.TABLE_PATH] = opt.dumps(cell_table)
                log(f"CELL_CALIBRATION cells={len(cell_table['cells'])} window={json.dumps(cell_table['window'])}")
            except Exception as exc:
                log(f"CELL_CALIBRATION_FAILED {type(exc).__name__}: {exc}")

    simgap_outputs: dict[str, str] = {}
    if sg_state is not None:
        try:
            sg_committed = sge.commit(sg_state, state["games"])
            sge.prune(sg_state, today)
            sg_report = sge.build_report(sg_state, today=today, now=now, run={"committed": sg_committed},
                                         resamples=args.resamples or sge.RESAMPLES)
            simgap_outputs = {sge.STATE_PATH: sge.dumps_state(sg_state), sge.REPORT_PATH: sge.dumps(sg_report),
                              sge.MARKDOWN_PATH: sge.markdown(sg_report)}
            scorecard["sim_gap_ev"] = {"path": sge.REPORT_PATH, "window": sg_report["window"],
                                       "tested": sg_report["betting"]["tested"],
                                       "signals": len(sg_report["betting"]["signals"])}
            log(f"SIMGAP committed={sg_committed} window_games={sg_report['window']['games']} "
                f"tested={sg_report['betting']['tested']} signals={len(sg_report['betting']['signals'])}")
        except Exception as exc:
            log(f"SIMGAP_FAILED {type(exc).__name__}: {exc} -- scorecard publishes without it")
            scorecard["sim_gap_ev"] = {"error": f"{type(exc).__name__}: {exc}"}

    weekly = None
    if weekly_due(args.weekly, today):
        weekly = run_weekly(today, token, publish_outputs=args.publish)
        scorecard["weekly_backtests"] = weekly

    outputs = {
        msc.STATE_PATH: msc.encode_state(state),
        msc.OVERLAY_PATH: json.dumps(overlay, indent=1, sort_keys=True),
        msc.scorecard_path(today): json.dumps(scorecard, indent=1, sort_keys=True, default=str),
        msc.markdown_path(today): msc.markdown(scorecard),
        msc.LATEST_PATH: json.dumps(scorecard, indent=1, sort_keys=True, default=str),
    }
    for relative, content in outputs.items():
        path = write(relative, content)
        log(f"WROTE {relative} bytes={path.stat().st_size}")
    for relative, content in list(optimizer_outputs.items()):
        try:
            log(f"WROTE {relative} bytes={write(relative, content).stat().st_size}")
        except Exception as exc:
            log(f"OPTIMIZER_WRITE_FAILED {relative} {type(exc).__name__}: {exc}")
            optimizer_outputs.pop(relative)
    for relative, content in list(simgap_outputs.items()):
        try:
            log(f"WROTE {relative} bytes={write(relative, content).stat().st_size}")
        except Exception as exc:
            log(f"SIMGAP_WRITE_FAILED {relative} {type(exc).__name__}: {exc}")
            simgap_outputs.pop(relative)
    for label, window in scorecard["windows"].items():
        log(f"WINDOW {label} {json.dumps(window['coverage']['by_sport'])} cells={len(window['cells'])} "
            f"changes={len(window['verdict_changes'])}")
    log(f"OVERLAY buckets={len(overlay['buckets'])} validated={overlay['buckets_validated']} "
        f"diff={json.dumps(scorecard['overlay']['diff'])}")

    if not args.publish:
        log("NOT PUBLISHED (--publish not given)")
        return 0
    failed = [relative for relative in outputs if not publish(relative, token)]
    if failed:
        log(f"PUBLISH_FAILED {failed}")
        return 5
    log(f"PUBLISHED {len(outputs)} files")
    for relative, content in optimizer_outputs.items():
        # After the scorecard, and never fatal: the optimizer is additive.
        try:
            log(f"OPTIMIZER_PUBLISHED {relative} ok={publish(relative, token)}")
        except Exception as exc:
            log(f"OPTIMIZER_PUBLISH_FAILED {relative} {type(exc).__name__}: {exc}")
    for relative in simgap_outputs:
        # Same rule as the optimizer: after the scorecard, never fatal.
        try:
            log(f"SIMGAP_PUBLISHED {relative} ok={publish(relative, token)}")
        except Exception as exc:
            log(f"SIMGAP_PUBLISH_FAILED {relative} {type(exc).__name__}: {exc}")
    if args.verify:
        try:
            echoed = reader.json(msc.LATEST_PATH)
        except FetchError as exc:
            echoed, error = None, str(exc)
        else:
            error = None
        if not isinstance(echoed, dict) or echoed.get("generated_at") != scorecard["generated_at"]:
            log(f"VERIFY_FAILED latest generated_at={None if not isinstance(echoed, dict) else echoed.get('generated_at')} "
                f"expected={scorecard['generated_at']} error={error}")
            return 6
        log(f"VERIFIED latest generated_at={echoed['generated_at']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
