"""The persisted close index for past quote shards gives the SAME closes as the stream  [2026-12-03, lane
clv-fair-close, `SYNDICATE_CLV_QUOTE_CLOSE_INDEX`, default off].

Measured on refresh-worker 11-27..12-03: the straggler quote fallback cost 547-3,200 s a day, re-streaming the same
past soccer shards (1-2 M rows, 20-119 s each) on every board build. The index reads a past shard once per version
and must be indistinguishable from the stream for any set of openings: same best entry per key and book (first row
at the latest stamp), same siblings, same `seen`, rows with no `commence_time` judged against the opening's kickoff.
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import clv_join as cj
from syndicate.features.shared import odds_book_quotes as obq

_NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
_KICK = datetime(2026, 11, 20, 20, 0, tzinfo=timezone.utc)  # central date 2026-11-20
_EVENTS = ["ev-a", "ev-b", "ev-c", "ev-d"]
_BOOKS = ["fanduel", "draftkings", "kalshi", "polymarket"]
_SELECTIONS = {"h2h": ["home", "away", "draw"], "spreads": ["home", "away"], "totals": ["over", "under"]}


def _iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _rows(seed: int) -> list[str]:
    rng = random.Random(seed)
    lines: list[str] = []
    stamps = [_KICK - timedelta(minutes=m) for m in (600, 300, 120, 60, 30, 5, 1)] + [
        _KICK + timedelta(minutes=m) for m in (0, 3, 45)]
    for _ in range(4000):
        event = rng.choice(_EVENTS)
        market = rng.choice(list(_SELECTIONS))
        selection = rng.choice(_SELECTIONS[market])
        line = None if market == "h2h" else rng.choice([-1.5, 1.5, 2.5]) if market == "spreads" else rng.choice(
            [2.5, 3.5])
        if market == "spreads" and selection == "away" and line is not None:
            line = -line
        row = {"event_id": event, "market": market, "segment": "full", "selection": selection,
               "player_name": None, "line": line, "bookmaker": rng.choice(_BOOKS),
               "price": rng.choice([-120, -110, 100, 105, 130, 0.45, 0.55]),
               "captured_at": _iso(rng.choice(stamps)), "sport": "soccer"}
        roll = rng.random()
        if roll < 0.12:
            pass  # no commence_time: the opening's kickoff decides
        elif roll < 0.18:
            row["commence_time"] = _iso(_KICK + timedelta(hours=1))  # the book's own, later kickoff
        else:
            row["commence_time"] = _iso(_KICK)
        if rng.random() < 0.02:
            row["price"] = None
        if rng.random() < 0.02:
            row["bookmaker"] = ""
        if rng.random() < 0.01:
            row.pop("captured_at")
        lines.append(json.dumps(row))
    lines.insert(7, "{not json")
    lines.insert(11, json.dumps({"market": "h2h", "price": 100}))  # no event id: the raw-line filter drops it
    return lines


def _openings(seed: int) -> list[dict]:
    rng = random.Random(seed + 1)
    out = []
    for event in _EVENTS[:3] + ["ev-missing"]:
        for market, selections in _SELECTIONS.items():
            for selection in selections:
                for line in ([None] if market == "h2h" else [-1.5, 1.5, 2.5, 3.5]):
                    if rng.random() < 0.5:
                        continue
                    out.append({"sport": "soccer", "event_id": event, "market": market, "side": selection,
                                "line": line, "segment": "full", "player_name": None,
                                "commence_time": _iso(_KICK),
                                "quote": {"price": 100, "bookmaker": rng.choice(_BOOKS)}})
    return out


@pytest.fixture
def shard(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path / "reports"))
    monkeypatch.delenv(cj.CLOSE_INDEX_ENV, raising=False)
    cj._CLOSE_INDEX_MEMO.clear()
    files = {}

    def resolve(sport, date_str):
        return files.get(date_str, tmp_path / "absent" / f"{sport}_{date_str}.jsonl")

    monkeypatch.setattr(obq, "resolve_book_quotes_path", resolve)

    def write(seed):
        path = tmp_path / "quotes" / "soccer_2026-11-20.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(_rows(seed)) + "\n", encoding="utf-8")
        files["2026-11-20"] = path
        return path

    yield write
    cj._CLOSE_INDEX_MEMO.clear()


def _run(openings):
    return cj._quote_closes_for_openings(openings, "soccer", cj.read_quote_rows_for_events, now=_NOW)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_the_index_resolves_every_opening_exactly_as_the_stream(shard, monkeypatch, seed):
    shard(seed)
    openings = _openings(seed)
    off_rows, off_stats = _run(openings)
    assert "shards_indexed" not in off_stats
    monkeypatch.setenv(cj.CLOSE_INDEX_ENV, "on")
    on_rows, on_stats = _run(openings)
    assert on_stats["shards_indexed"] == ["2026-11-20"]  # reachability: the index path really ran
    assert on_stats["rows_parsed"] == 0 and off_stats["rows_parsed"] > 0
    assert on_rows == off_rows
    assert sum(1 for r in on_rows if r.get("close_price") is not None) > 10  # a live population, not all refusals
    # Warm from DISK, as a respawned child is: same answer with the memory memo gone.
    cj._CLOSE_INDEX_MEMO.clear()
    again, _ = _run(openings)
    assert again == off_rows


def test_off_is_today_and_writes_nothing(shard, tmp_path):
    shard(9)
    _run(_openings(9))
    assert not (tmp_path / "reports" / "clv_quote_close_index").exists()


def test_a_shard_that_changes_is_reindexed(shard, monkeypatch):
    monkeypatch.setenv(cj.CLOSE_INDEX_ENV, "on")
    path = shard(11)
    openings = _openings(11)
    first, _ = _run(openings)
    shard(12)  # same path, new content
    monkeypatch.delenv(cj.CLOSE_INDEX_ENV)
    expected, _ = _run(openings)
    monkeypatch.setenv(cj.CLOSE_INDEX_ENV, "on")
    second, _ = _run(openings)
    assert second == expected
    assert path.is_file()


def test_a_recent_shard_is_streamed_not_indexed(shard, monkeypatch):
    shard(13)
    monkeypatch.setenv(cj.CLOSE_INDEX_ENV, "on")
    rows, stats = cj._quote_closes_for_openings(
        _openings(13), "soccer", cj.read_quote_rows_for_events, now=_KICK + timedelta(hours=6))
    assert stats["shards_indexed"] == [] and stats["rows_parsed"] > 0


def test_an_injected_loader_is_never_indexed(shard, monkeypatch):
    shard(14)
    monkeypatch.setenv(cj.CLOSE_INDEX_ENV, "on")
    _, stats = cj._quote_closes_for_openings(_openings(14), "soccer", lambda s, d, e: [], now=_NOW)
    assert "shards_indexed" not in stats
