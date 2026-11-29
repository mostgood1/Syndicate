"""#869's prior-date live pricing for NCAAF and WNCAAB (lane layer2-live-rail, 2026-11-29).

#869 (`SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS`) was built and tested for NCAAB only, and the 12-08 window loads
`ncaab`. The fleet measured the same after-midnight gap in two more sports: on the 11-28 night four NCAAF games still
took in-play quotes 2-78 min past the 06:00Z roll (all filed in the 11-28 file), and nothing rebuilt the 11-28 live
rail after 06:01-06:03Z (deploys.md READING 2026-11-29 07:26:32Z). WNCAAB shares NCAAB's quote writer.

What these pin, through the REAL tick and the REAL writers, so listing the two sports is a value change and nothing
else:
- the tick builds the previous date for `ncaaf` / `wncaab` exactly as it does for `ncaab` (off != on);
- the NCAAF game-line writer ALREADY files each quote under its Central kickoff day, with the switch off or on, so a
  late NCAAF game's in-play quotes land in the file the tick re-reads;
- the WNCAAB writer files by tip day when `wncaab` is listed, and only then (its in-play and current paths both pass
  `league` through).
Soccer and NBA are deliberately NOT covered: soccer's live lens is keyed by its own date, and NBA's quote writer
files by the run date (both measured in `.syndicate/findings_2026-11-29_layer2_live_rail.md`).
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from unittest.mock import patch

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_ROOT, *rel.split("/")))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# #869's own harness (the real `_run_book_grid_artifact_tick`, one shard file per date), loaded once.
base = _load("test_prior_date_live_pricing_base_869", "tests/test_prior_date_live_pricing.py")
worker = base.worker
odds = base.odds
ncaaf_lines = _load("fetch_ncaaf_oddsapi_game_lines_prior_live", "scripts/fetch_ncaaf_oddsapi_game_lines.py")

ENV = base.ENV
TODAY, PRIOR, NOW = base.TODAY, base.PRIOR, base.NOW
LISTED = "ncaab,ncaaf,wncaab"


def setup_function(fn):
    base.setup_function(fn)


# --- the tick ----------------------------------------------------------------------------------------------------


def test_the_switch_accepts_ncaaf_and_wncaab():
    with patch.dict(os.environ, {ENV: LISTED}):
        assert worker._prior_date_live_pricing_sports() == frozenset({"ncaab", "ncaaf", "wncaab"})


def test_due_for_ncaaf_and_wncaab_only_when_listed(tmp_path):
    for sport in ("ncaaf", "wncaab"):
        base._shard(tmp_path, sport, PRIOR, NOW - 30)
    with patch("syndicate.features.shared.odds_book_quotes.book_quotes_path", side_effect=base._paths(tmp_path)):
        assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == []
        with patch.dict(os.environ, {ENV: "ncaab"}):  # the 12-08 item O value
            assert worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False) == []
        with patch.dict(os.environ, {ENV: LISTED}):
            assert sorted(worker._book_grid_prior_live_due(TODAY, NOW, on_pull=False)) == ["ncaaf", "wncaab"]


def test_off_and_on_differ_for_ncaaf_and_wncaab_on_the_same_files(tmp_path):
    for sport in ("ncaaf", "wncaab"):
        base._shard(tmp_path, sport, PRIOR, NOW - 30)
    off, off_meta = base._tick(tmp_path, NOW)
    assert ("ncaaf", PRIOR) not in off and ("wncaab", PRIOR) not in off
    assert off_meta is None or "prior_live" not in off_meta
    setup_function(None)
    item_o, _ = base._tick(tmp_path, NOW, env={ENV: "ncaab"})
    assert ("ncaaf", PRIOR) not in item_o and ("wncaab", PRIOR) not in item_o
    setup_function(None)
    on, meta = base._tick(tmp_path, NOW, env={ENV: LISTED})
    assert ("ncaaf", PRIOR) in on and ("wncaab", PRIOR) in on
    assert sorted(meta["prior_live"]) == ["ncaaf", "wncaab"]
    assert f"ncaaf:1@{PRIOR}" in meta["written"] and f"wncaab:1@{PRIOR}" in meta["written"]


def test_a_quiet_ncaaf_file_is_not_rebuilt(tmp_path):
    base._shard(tmp_path, "ncaaf", PRIOR, NOW - 700)  # no quote for 700 s: its games are over
    built, _ = base._tick(tmp_path, NOW, env={ENV: LISTED})
    assert ("ncaaf", PRIOR) not in built


# --- the writers -------------------------------------------------------------------------------------------------


def _ncaaf_event(event_id: str, commence: str) -> dict:
    return {"id": event_id, "commence_time": commence, "home_team": f"H{event_id}", "away_team": f"A{event_id}",
            "bookmakers": [{"key": "draftkings", "last_update": "2026-11-29T06:30:00Z", "markets": [
                {"key": "h2h", "last_update": "2026-11-29T06:30:00Z", "outcomes": [
                    {"name": f"H{event_id}", "price": -150}, {"name": f"A{event_id}", "price": 130}]}]}]}


def _ncaaf_append(env: dict | None) -> dict[str, list[str]]:
    calls: list[dict] = []

    def _capture(**kw):
        calls.append(kw)
        return {"appended": len(kw.get("rows") or [])}

    events = [_ncaaf_event("late", "2026-11-29T05:00:00Z"),  # 11 PM CST 11-28 (Sacramento St @ Hawaii's slot)
              _ncaaf_event("today", "2026-11-29T18:00:00Z")]
    with patch.dict(os.environ, env or {}), \
         patch("syndicate.features.shared.odds_book_quotes.append_book_quotes", side_effect=_capture):
        ncaaf_lines.append_quotes(events, segment_payloads=[])
    return {c["date_str"]: sorted({r.get("event_id") for r in (c.get("rows") or [])}) for c in calls}


def test_ncaaf_writer_files_by_central_kickoff_day_with_the_switch_off_or_on():
    expected = {"2026-11-28": ["late"], "2026-11-29": ["today"]}
    assert _ncaaf_append(None) == expected
    assert _ncaaf_append({ENV: LISTED}) == expected


def _wncaab_append(env: dict | None) -> list[dict]:
    calls: list[dict] = []
    with patch.dict(os.environ, env or {}), \
         patch("syndicate.features.shared.odds_book_quotes.append_book_quotes",
               side_effect=lambda **kw: calls.append(kw)), \
         patch("builtins.print"):
        odds._append_ncaab_book_quotes(base.ROWS, date_iso=TODAY, league="wncaab")
    return calls


def test_wncaab_writer_off_and_item_o_file_under_the_run_date():
    for env in (None, {ENV: "ncaab"}):
        calls = _wncaab_append(env)
        assert len(calls) == 1 and calls[0]["date_str"] == TODAY and calls[0]["sport"] == "wncaab"


def test_wncaab_writer_on_files_each_quote_under_its_central_tip_day():
    calls = _wncaab_append({ENV: LISTED})
    by_date = {c["date_str"]: sorted({r["event_id"] for r in c["rows"]}) for c in calls}
    assert by_date == {PRIOR: ["late"], TODAY: ["today", "unknown"], "2026-11-29": ["next"]}
    assert {c["sport"] for c in calls} == {"wncaab"}


def test_both_wncaab_write_paths_pass_the_league_through():
    source = Path(_ROOT, "scripts", "refresh_ncaab_odds_history.py").read_text(encoding="utf-8")
    assert source.count("_append_ncaab_book_quotes(rows, date_iso=date_iso, league=league)") == 2
