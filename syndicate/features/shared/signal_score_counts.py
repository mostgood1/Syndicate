"""Signal-score stage COUNTS: how many priced lines are at each stage, and why the last stage is empty.

Lane `signal-scoring`, 2026-12-26. Design: `.syndicate/signal_scoring_design_2026-12-26.md`; file contract:
`.syndicate/signal_score_file_contract_2026-12-26.md` (the `counts.json` part). Records only; nothing here places, sizes
or holds a bet, and nothing reads this file to decide one. Not a betting change.

THE FUNNEL, as counted (one distinct line = one `(sport, phase, record key)` in the day's `opportunity_population`):
  all_lines      every priced line the board saw
  with_sim       the record carries a sim probability (`mp`)
  eligible       with a sim AND its cell is not a measured loser to the market (`vc != loses_to_market`)
  opportunity    eligible AND carries a PROVEN signal's points (a signal is proven only when its game-clustered
                 log-loss gain on unseen games has a lower bound above 0)
  place          opportunity AND the other Place This Bet rules (>=3 families, mix record, price gate, no contradiction)

TODAY THE PROVEN SET IS EMPTY (four registered tests, 2026-12-26: none beat the market's own chance). So `opportunity`
and `place` are 0, and the file says WHY in a fixed code and sentence -- an empty last stage must be stated, not hidden.
The proven set is passed in (`proven`), never assumed; a later change that fits points supplies it.

DEFAULT OFF (`SYNDICATE_SIGNAL_SCORE_WRITE`; absent = off). The writer is atomic (temp file, fsync, rename) so a reader never
sees half a file, and it never raises into its caller.
"""

from __future__ import annotations

import glob
import json
import os
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ENV_FLAG = "SYNDICATE_SIGNAL_SCORE_WRITE"
MODEL_VERSION = "ss-0"
SCHEMA = 1
STALE_AFTER_S = {"pregame": 1800, "live": 180}
SUBDIR = "signal_score"
FILENAME = "counts.json"
_ON = frozenset({"1", "true", "on", "yes"})
LOSES = "loses_to_market"

# One fixed sentence per code, so the empty-stage message does not depend on any page's wording.
REASON_TEXT: dict[str, str] = {
    "no_proven_signal": "No signal has improved the chance on unseen games with its lower bound above zero, so the chance used equals the market's chance and nothing is promoted on a signal.",
    "no_opportunity": "No line reached Opportunity, so none can reach Place This Bet.",
    "fewer_than_3_families": "Fewer than three independent signal families agree.",
    "price_gate": "The price no longer clears the honest-edge gate after fees.",
    "cell_tripped": "The cell's stop rule is tripped.",
    "stale_data": "The quote or input is older than the limit.",
    "unclear_injury": "An injury status is unclear.",
    "same_game_contradiction": "Another line in the same game contradicts it.",
    "model_off": "The scoring model is switched off.",
}


def write_enabled() -> bool:
    return str(os.environ.get(ENV_FLAG) or "").strip().lower() in _ON


def _phase(rec: Mapping[str, Any]) -> str:
    from syndicate.features.shared.measured_bucket_skill import _phase as phase_of

    return phase_of(rec.get("gs"), sighted_at=rec.get("t"), commence_time=rec.get("ct"))


def _kind(rec: Mapping[str, Any]) -> str:
    kind = str(rec.get("kind") or "").strip().lower()
    return kind if kind in ("game", "prop") else "other"


def build_counts(
    records: Iterable[Mapping[str, Any]],
    *,
    now: datetime | None = None,
    proven: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Counts document (the `counts.json` body) from one day's population records. Pure: no I/O."""
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    proven_list = [dict(p) for p in proven or () if isinstance(p, Mapping)]
    seen: set[tuple[str, str, str]] = set()
    cells: dict[tuple[str, str, str], dict[str, int]] = defaultdict(lambda: {"all_lines": 0, "with_sim": 0, "eligible": 0})
    for rec in records or ():
        if not isinstance(rec, Mapping):
            continue
        key = str(rec.get("k") or "")
        sport = str(rec.get("sport") or "").strip().lower()
        if not key or not sport:
            continue
        phase = _phase(rec)
        ident = (sport, phase, key)
        if ident in seen:
            continue
        seen.add(ident)
        cell = cells[(sport, phase, _kind(rec))]
        cell["all_lines"] += 1
        if rec.get("mp") is not None:
            cell["with_sim"] += 1
            if str(rec.get("vc") or "").strip().lower() != LOSES:
                cell["eligible"] += 1
    any_proven = bool(proven_list)
    stages = []
    used: set[str] = set()
    for (sport, phase, kind), c in sorted(cells.items()):
        # No proven signal supplies points yet, so no line can be promoted; the codes say which gate is closed.
        blocked = {"opportunity": None if any_proven else "no_proven_signal", "place": "no_opportunity"}
        if any_proven:
            blocked["opportunity"] = "fewer_than_3_families" if c["eligible"] else "no_opportunity"
        used.update(v for v in blocked.values() if v)
        stages.append({"sport": sport, "phase": phase, "type": kind, **c, "opportunity": 0, "place": 0, "blocked": blocked})
    totals = {k: sum(s[k] for s in stages) for k in ("all_lines", "with_sim", "eligible", "opportunity", "place")}
    doc = {
        "schema": SCHEMA,
        "updated_at": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stale_after_s": dict(STALE_AFTER_S),
        "model_version": MODEL_VERSION,
        "proven": {
            "any": any_proven,
            "signals": proven_list,
            "why_empty": None if any_proven else REASON_TEXT["no_proven_signal"],
        },
        "totals": totals,
        "stages": stages,
        "record": {"opportunity": {"n": 0, "roi_pct": None, "ci": None}, "place": {"n": 0, "roi_pct": None, "ci": None}},
        "reason_text": {code: REASON_TEXT[code] for code in sorted(used)},
    }
    return doc


def counts_path(root: Path | str) -> Path:
    return Path(root) / SUBDIR / FILENAME


def write_counts(doc: Mapping[str, Any], root: Path | str) -> Path:
    """Atomic write: temp file in the same folder, fsync, rename."""
    target = counts_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + f".tmp{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, sort_keys=True, separators=(",", ":"))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, target)
    return target


def iter_day_records(date: str, *, reports_root: Path | str | None = None) -> Iterable[dict[str, Any]]:
    """Every population record of one board day, all sports, one at a time (nothing is held). A malformed line is skipped."""
    from syndicate.features.shared.opportunity_population_ledger import population_dir

    folder = population_dir(reports_root)
    for path in sorted(glob.glob(str(folder / f"{date}__*__part*.jsonl"))):
        try:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(rec, dict):
                        yield rec
        except OSError:
            continue


DAILY_KEEP_DAYS = 14


def write_daily_copy(doc: Mapping[str, Any], root: Path | str, date: str, *, keep_days: int = DAILY_KEEP_DAYS, now: datetime | None = None) -> None:
    """The ONE small daily copy kept for grading: `signal_score/daily/<date>.json`, overwritten by each run of that day (the
    day's last counts win). Days older than `keep_days` are removed, and so is any orphaned temp file over an hour old, so
    nothing here grows without bound. Every other file in `signal_score/` is overwritten in place by each run."""
    folder = Path(root) / SUBDIR / "daily"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{date}.json"
    tmp = target.with_name(target.name + f".tmp{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, sort_keys=True, separators=(",", ":"))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, target)
    today = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    for path in folder.iterdir():
        try:
            if ".tmp" in path.name:
                if __import__("time").time() - path.stat().st_mtime > 3600:
                    path.unlink(missing_ok=True)
                continue
            day = datetime.strptime(path.stem, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            if (today - day).days > keep_days:
                path.unlink(missing_ok=True)
        except (ValueError, OSError):
            continue


def load_day_records(date: str, *, reports_root: Path | str | None = None) -> list[dict[str, Any]]:
    return list(iter_day_records(date, reports_root=reports_root))


_last_run: dict[str, float] = {}
_last_lists: dict[str, float] = {}
LISTS_INTERVAL_S = 600.0
MIN_INTERVAL_ENV = "SYNDICATE_SIGNAL_SCORE_MIN_INTERVAL_S"
DEFAULT_MIN_INTERVAL_S = 60.0


def _min_interval() -> float:
    try:
        return max(0.0, float(os.environ.get(MIN_INTERVAL_ENV) or DEFAULT_MIN_INTERVAL_S))
    except ValueError:
        return DEFAULT_MIN_INTERVAL_S


def refresh_counts(
    date: str,
    *,
    now: datetime | None = None,
    reports_root: Path | str | None = None,
    data_root: Path | str | None = None,
    proven: Iterable[Mapping[str, Any]] = (),
    throttle: bool = False,
    live_chance: Any = None,
    reasons: Any = None,
    current_state: Any = None,
) -> dict[str, Any]:
    """The worker's one call. OFF unless `SYNDICATE_SIGNAL_SCORE_WRITE` is on. Never raises; returns what happened.

    `throttle=True` (the worker's call) skips when the last count in this process was under `MIN_INTERVAL` ago, so a
    count never runs on every board build. Records are streamed, so memory is the dedup set, not the day's file."""
    if not write_enabled():
        return {"status": "off"}
    try:
        import time

        if throttle:
            gap = _min_interval()
            last = _last_run.get(str(date))
            if last is not None and time.monotonic() - last < gap:
                return {"status": "throttled"}
            _last_run[str(date)] = time.monotonic()
        started = time.monotonic()
        root = data_root or os.environ.get("SYNDICATE_DATA_ROOT") or "data"
        n = [0]

        # The LISTS (top, games, graded) share this pass: own switch, own slower cadence, never fatal to the counts.
        builder = None
        try:
            from syndicate.features.shared import signal_score_lists as ssl

            last = _last_lists.get(str(date))
            if ssl.lists_enabled() and not (throttle and last is not None and time.monotonic() - last < LISTS_INTERVAL_S):
                builder = ssl.ListsBuilder(date, idmap=ssl.load_game_id_map(), proven=bool(list(proven or ())), now=datetime.now(timezone.utc).timestamp(),
                                         live_chance=live_chance, current_state=current_state, reasons=reasons)
        except Exception:
            builder = None

        def _counted():
            for rec in iter_day_records(date, reports_root=reports_root):
                n[0] += 1
                if builder is not None:
                    try:
                        builder.add(rec)
                    except Exception:
                        pass
                yield rec

        doc = build_counts(_counted(), now=now, proven=proven)
        path = write_counts(doc, root)
        try:
            write_daily_copy(doc, root, str(date), now=now)
        except Exception:
            pass
        out = {"status": "written", "path": str(path), "records": n[0], "totals": doc["totals"]}
        if builder is not None:
            try:
                from syndicate.features.shared import signal_score_lists as ssl

                out["lists"] = ssl.write_files(builder.files(now=now, graded=ssl.graded_with_asks()), root)
                _last_lists[str(date)] = time.monotonic()
            except Exception as exc:
                out["lists_error"] = f"{type(exc).__name__}: {exc}"
        out["seconds"] = round(time.monotonic() - started, 2)
        return out
    except Exception as exc:  # a counting failure must never reach the caller's build
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
