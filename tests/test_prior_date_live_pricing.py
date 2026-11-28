"""Prior-date live pricing (todo #869, lane ncaab-prior-date-live-pricing; user 2026-11-28 chose "Both parts").

After midnight CT a game of the previous date still in play was priced only from TODAY's quote file: the book-grid
tick rebuilt the previous date once after the roll, while that date's file took the #792 in-play pull's 60 s
quotes (measured 11-28: 403-430 rows per 10 min for the two late 11-27 NCAAB games, unpriced; today's builds wrote
0-29 rows per 10 min from the sweep copies). ONE switch, SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS:

- part 1, `run_refresh_worker`: the tick also builds the previous date for a listed sport while that date's file
  took fresh quotes, inside the window after midnight, on regular rounds and price-on-pull passes;
- part 2, `refresh_ncaab_odds_history._append_ncaab_book_quotes`: NCAAB files each quote under its Central tip day.

These drive the REAL `_run_book_grid_artifact_tick` (the harness of `test_book_grid_price_on_pull.py`, with one
shard file per date) and the real quote writer, and check off != on.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_ROOT, *rel.split("/")))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


worker = _load("run_refresh_worker_prior_date_live", "scripts/run_refresh_worker.py")
odds = _load("refresh_ncaab_odds_history_prior_date_live", "scripts/refresh_ncaab_odds_history.py")

ENV = "SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS"
TODAY = "2026-11-28"
PRIOR = "2026-11-27"
MIDNIGHT = datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc).timestamp()  # 00:00 CST 11-28
NOW = MIDNIGHT + 20 * 60  # 12:20 AM CST
LIVE = {"rows": [{"game": {"state": "live"}, "commence_time": "2026-11-28T04:30:00Z"}], "rows_total": 1}


def setup_function(_fn):
    worker._BOOK_GRID_LAST_RUN.clear()
    worker._BOOK_GRID_SPORT_STATE.clear()
    worker._BOOK_GRID_PRIOR_LIVE_STATE.clear()
    worker._BOOK_GRID_BACKGROUND_QUEUE.clear()
    for key in (ENV, "SYNDICATE_PRIOR_DATE_LIVE_PRICING_HOURS", "SYNDICATE_BOOK_GRID_PRICE_ON_PULL",
                "SYNDICATE_BOOK_GRID_SKIP_NONLIVE_SPORTS", "SYNDICATE_BOOK_GRID_REFRESH_INTERVAL_SECONDS"):
        os.environ.pop(key, None)
    # The once-a-day rebuild of yesterday has already run: only this switch can build it again.
    worker._BOOK_GRID_LAST_RUN["previous_date"] = PRIOR


def _shard(tmp_path: Path, sport: str, day: str, changed_at: float) -> Path:
    path = tmp_path / f"{sport}_{day}.jsonl"
    path.write_text("{}\n", encoding="utf-8")
    os.utime(path, (changed_at, changed_at))
    return path


def _paths(tmp_path: Path):
    return lambda sport, day: tmp_path / f"{sport}_{day}.jsonl"


def _tick(tmp_path: Path, now: float, *, env: dict | None = None, interval: int = 120, pull_only: bool = False):
    built: list[tuple[str, str]] = []
    any_shard = _shard(tmp_path, "any", "x", now - 3600)

    def _build(sport, day):
        built.append((sport, day))
        return LIVE

    with patch.dict(os.environ, env or {}), \
         patch.object(worker.time, "time", return_value=now), \
         patch.object(worker, "central_today_iso", return_value=TODAY), \
         patch.object(worker, "_book_grid_forward_days", return_value=0), \
         patch.object(worker, "_book_grid_refresh_interval_seconds", return_value=interval), \
         patch("syndicate.features.shared.book_grid_artifact.build_book_grid_artifact", side_effect=_build), \
         patch("syndicate.features.shared.book_grid_artifact.write_book_grid_artifact", return_value=any_shard), \
         patch("syndicate.features.shared.artifact_publisher.publish_hot_artifact", return_value=None), \
         patch("syndicate.features.shared.artifact_publisher.pull_streamed_artifact", return_value=None), \
         patch("syndicate.features.shared.odds_book_quotes.book_quotes_path", side_effect=_paths(tmp_path)), \
         patch("syndicate.features.shared.refresh_state_store.data_root", return_value=tmp_path):
        meta = worker._run_book_grid_artifact_tick(pull_only=pull_only)
    return built, meta


# --- part 1: the decision ----------------------------------------------------------------------------------------


def test_the_switch_lists_known_sports_only():
    with patch.dict(os.environ, {ENV: " NCAAB, wncaab ,nope,,"}):
        assert worker._prior_date_live_pricing_sports() == frozenset({"ncaab", "wncaab"})
    for value in ("", "   ", ",", "nope"):
        with patch.dict(os.environ, {ENV: value}):
            assert worker._prior_date_live_pricing_sports() == frozenset()
    assert worker._prior_date_live_pricing_sports() == frozenset()  # absent = OFF


def test_due_only_with_fresh_quotes_inside_the_window(tmp_path):
    shard = _shard(tmp_path, "ncaab", PRIOR, NOW - 30)
    with patch("syndicate.features.shared.odds_book_quotes.book_quotes_path", side_effect=_paths(tmp_path)):
        assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == []  # OFF: never
        with patch.dict(os.environ, {ENV: "ncaab"}):
            assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == ["ncaab"]
            # Quiet for more than 600 s: its games are over.
            os.utime(shard, (NOW - 700, NOW - 700))
            assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == []
            os.utime(shard, (NOW - 30, NOW - 30))
            # Outside the 6 h window after midnight; and before the date's own midnight.
            assert worker._book_grid_prior_live_due(TODAY, MIDNIGHT + 6 * 3600 + 60, on_pull=False) == []
            assert worker._book_grid_prior_live_due(TODAY, MIDNIGHT - 60, on_pull=False) == []
            with patch.dict(os.environ, {"SYNDICATE_PRIOR_DATE_LIVE_PRICING_HOURS": "0"}):
                assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == []
            # Nothing new since its last live build.
            worker._BOOK_GRID_PRIOR_LIVE_STATE["ncaab"] = {"date": PRIOR, "built_at": NOW - 20, "quotes_read_at": NOW - 25}
            assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == []
            # New quotes since: due on a round; on a pull pass the pull's 30 s minimum gap still holds.
            os.utime(shard, (NOW - 10, NOW - 10))
            assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == ["ncaab"]
            assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=True) == []
            worker._BOOK_GRID_PRIOR_LIVE_STATE["ncaab"]["built_at"] = NOW - 40
            assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=True) == ["ncaab"]
            # A state of another date is not this date's.
            worker._BOOK_GRID_PRIOR_LIVE_STATE["ncaab"] = {"date": "2026-11-26", "built_at": NOW, "quotes_read_at": NOW}
            assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == ["ncaab"]


def test_an_unlisted_sport_or_a_missing_file_is_never_due(tmp_path):
    _shard(tmp_path, "wncaab", PRIOR, NOW - 30)
    with patch("syndicate.features.shared.odds_book_quotes.book_quotes_path", side_effect=_paths(tmp_path)), \
         patch.dict(os.environ, {ENV: "ncaab,nba"}):
        assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == []


# --- part 1: the tick --------------------------------------------------------------------------------------------


def test_off_a_round_builds_no_previous_date_and_reports_nothing_new(tmp_path):
    _shard(tmp_path, "ncaab", PRIOR, NOW - 30)
    _shard(tmp_path, "ncaab", TODAY, NOW - 30)
    built, meta = _tick(tmp_path, NOW)
    assert ("ncaab", PRIOR) not in built
    assert ("ncaab", TODAY) in built
    assert meta is not None and "prior_live" not in meta and "prior_only" not in meta


def test_on_a_round_builds_the_previous_date_and_holds_the_live_cadence(tmp_path):
    _shard(tmp_path, "ncaab", PRIOR, NOW - 30)
    built, meta = _tick(tmp_path, NOW, env={ENV: "ncaab"})
    assert built == [("ncaab", PRIOR)]  # today has no ncaab file; the previous date is the live one
    assert meta["prior_live"] == ["ncaab"]
    assert f"ncaab:1@{PRIOR}" in meta["written"]
    assert worker._BOOK_GRID_LAST_RUN["any_live"] is True
    assert worker._BOOK_GRID_PRIOR_LIVE_STATE["ncaab"]["date"] == PRIOR
    # The next round with nothing new does not build it again.
    built2, meta2 = _tick(tmp_path, NOW + 130, env={ENV: "ncaab"})
    assert ("ncaab", PRIOR) not in built2
    assert meta2 is None or "prior_live" not in meta2


def test_off_and_on_differ_on_the_same_files(tmp_path):
    _shard(tmp_path, "ncaab", PRIOR, NOW - 30)
    off, _ = _tick(tmp_path, NOW)
    setup_function(None)
    on, _ = _tick(tmp_path, NOW, env={ENV: "ncaab"})
    assert ("ncaab", PRIOR) not in off and ("ncaab", PRIOR) in on


def test_on_a_pull_pass_with_nothing_of_today_builds_the_previous_date_alone(tmp_path):
    _shard(tmp_path, "ncaab", PRIOR, NOW - 30)
    _shard(tmp_path, "nba", TODAY, NOW - 30)
    worker._BOOK_GRID_LAST_RUN["all"] = NOW - 10  # the regular round ran 10 s ago: only a pull pass may run
    off, off_meta = _tick(tmp_path, NOW, pull_only=True)
    assert off == [] and off_meta is None
    on, meta = _tick(tmp_path, NOW, env={ENV: "ncaab"}, pull_only=True)
    assert on == [("ncaab", PRIOR)]  # nothing of today's, no forward date
    assert meta["prior_only"] is True and meta["prior_live"] == ["ncaab"]
    assert worker._BOOK_GRID_LAST_RUN["all"] == NOW - 10  # a pull pass never moves the regular clock


def test_on_a_queued_previous_date_job_is_built_now_and_leaves_the_queue(tmp_path):
    _shard(tmp_path, "ncaab", PRIOR, NOW - 30)
    worker._BOOK_GRID_BACKGROUND_QUEUE.append((PRIOR, "ncaab"))
    worker._BOOK_GRID_LAST_RUN["background_date"] = TODAY
    built, meta = _tick(tmp_path, NOW, env={ENV: "ncaab"})
    assert built.count(("ncaab", PRIOR)) == 1
    assert (PRIOR, "ncaab") not in worker._BOOK_GRID_BACKGROUND_QUEUE


# --- part 2: the NCAAB quote writer ------------------------------------------------------------------------------


def _wide(event_id: str, commence: str | None) -> dict:
    return {"event_id": event_id, "commence_time": commence, "home_team_name": f"H{event_id}",
            "away_team_name": f"A{event_id}", "book": "draftkings", "period": "full_game", "market": "h2h",
            "moneyline_home": -150, "moneyline_away": 130, "last_update": "2026-11-28T06:10:00Z"}


ROWS = [
    _wide("late", "2026-11-28 04:30:00+00:00"),  # 10:30 PM CST 11-27: the previous date
    _wide("today", "2026-11-28 18:00:00+00:00"),  # noon CST 11-28
    _wide("next", "2026-11-30 01:00:00+00:00"),  # 7 PM CST 11-29
    _wide("unknown", None),
]


def _append(league: str, env: dict | None = None) -> tuple[list[dict], str]:
    calls: list[dict] = []
    printed: list[str] = []
    with patch.dict(os.environ, env or {}), \
         patch("syndicate.features.shared.odds_book_quotes.append_book_quotes",
               side_effect=lambda **kw: calls.append(kw)), \
         patch("builtins.print", side_effect=lambda *a, **k: printed.append(" ".join(str(x) for x in a))):
        odds._append_ncaab_book_quotes(ROWS, date_iso=TODAY, league=league)
    return calls, "\n".join(printed)


def test_off_every_quote_is_filed_under_the_run_date_in_one_append():
    calls, printed = _append("ncaab")
    assert len(calls) == 1 and calls[0]["date_str"] == TODAY and calls[0]["sport"] == "ncaab"
    assert len(calls[0]["rows"]) == 8  # 4 events x home/away
    assert "QUOTE_SHARD_TIP_DAY" not in printed


def test_on_each_quote_is_filed_under_its_central_tip_day():
    calls, printed = _append("ncaab", {ENV: "ncaab"})
    by_date = {c["date_str"]: sorted({r["event_id"] for r in c["rows"]}) for c in calls}
    assert by_date == {PRIOR: ["late"], TODAY: ["today", "unknown"], "2026-11-29": ["next"]}
    assert len({c["captured_at"] for c in calls}) == 1  # one capture, one stamp
    assert sum(len(c["rows"]) for c in calls) == 8
    assert f"QUOTE_SHARD_TIP_DAY league=ncaab run_date={TODAY} shards={PRIOR}:2,{TODAY}:4,2026-11-29:2" in printed


def test_on_for_ncaab_leaves_wncaab_as_it_was():
    calls, _ = _append("wncaab", {ENV: "ncaab"})
    assert len(calls) == 1 and calls[0]["date_str"] == TODAY and calls[0]["sport"] == "wncaab"


def test_both_halves_read_the_same_switch():
    source = Path(_ROOT, "scripts", "refresh_ncaab_odds_history.py").read_text(encoding="utf-8")
    assert worker._PRIOR_DATE_LIVE_PRICING_ENV == ENV and f'"{ENV}"' in source
