"""scripts/pm_saves_book_capture.py: standalone, public reads only, paced, record-only."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("pmc", Path(__file__).resolve().parents[1] / "scripts" / "pm_saves_book_capture.py")
pmc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pmc)

NOW = dt.datetime(2026, 12, 22, 23, 0, tzinfo=dt.timezone.utc)
START = "2026-12-23T00:00:00Z"
LIST = {"events": [{"slug": "nhl-a-b", "startTime": START}, {"slug": "nhl-c-d", "startTime": "2026-12-22T22:00:00Z"}]}
EVENT = {"event": {"slug": "nhl-a-b", "startTime": START, "markets": [
    {"slug": "astatc-nhl-a-b-2026-12-22-saves-a-gte21", "gameStartTime": START, "closed": False},
    {"slug": "astatc-nhl-a-b-2026-12-22-saves-a-gte23", "gameStartTime": START, "closed": True},
    {"slug": "tsc-nhl-a-b-2026-12-22-2pt5", "gameStartTime": START, "closed": False},
    {"slug": "astatc-nhl-c-d-2026-12-22-saves-c-gte21", "gameStartTime": "2026-12-22T22:00:00Z", "closed": False}]}}
BOOK = {"marketData": {"state": "MARKET_STATE_OPEN",
                       "bids": [{"px": {"value": "0.40"}, "qty": "120"}, {"px": {"value": "0.41"}, "qty": "30"}],
                       "offers": [{"px": {"value": "0.46"}, "qty": "55"}, {"px": {"value": "0.50"}, "qty": "9"}]}}


def test_only_open_unstarted_saves_markets_are_selected():
    got = pmc.saves_markets(EVENT, NOW)
    assert [m["slug"] for m in got] == ["astatc-nhl-a-b-2026-12-22-saves-a-gte21"]


def test_book_row_has_touch_prices_sizes_and_the_no_view():
    row = pmc.book_row("s", START, BOOK, NOW, 12)
    assert (row["yes_bid"], row["yes_bid_qty"], row["yes_ask"], row["yes_ask_qty"]) == (0.41, 30.0, 0.46, 55.0)
    assert row["no_bid"] == 0.54 and row["no_ask"] == 0.59 and len(row["bids"]) == 2


def test_a_pass_appends_rows_and_paces(tmp_path):
    sleeps, paths = [], []

    def get(path):
        paths.append(path)
        return 200, (EVENT if "/events/slug/" in path else LIST if "/events" in path else BOOK), {}

    out = pmc.run_once(pmc.Paced(get, sleep=sleeps.append), tmp_path, NOW)
    assert out["status"] == "ok" and out["rows"] == 1 and out["requests"] == 3  # list, one upcoming event, one book
    assert "/v1/events/slug/nhl-c-d" not in paths  # an already-started event is not read
    assert sleeps and all(s == pmc.PAUSE_S for s in sleeps)
    lines = (tmp_path / "reports" / "intelligence" / "pm_saves_book" / "2026-12-22.jsonl").read_text().splitlines()
    assert json.loads(lines[0])["slug"].endswith("saves-a-gte21")
    assert all(p.startswith(("/v1/sports/", "/v1/events/", "/v1/markets/")) for p in paths)  # public GETs only


def test_a_429_backs_off_on_retry_after_then_succeeds():
    sleeps, calls = [], {"n": 0}

    def get(path):
        calls["n"] += 1
        return (429, None, {"Retry-After": "9"}) if calls["n"] == 1 else (200, BOOK, {})

    paced = pmc.Paced(get, sleep=sleeps.append)
    assert paced("/v1/markets/x/book") == BOOK and paced.rate_limited == 1 and 9.0 in sleeps


def test_request_budget_bounds_a_pass():
    paced = pmc.Paced(lambda p: (200, BOOK, {}), sleep=lambda s: None, max_requests=2)
    assert paced("a") and paced("b") and paced("c") is None


def test_unreadable_events_is_a_named_failure(tmp_path):
    out = pmc.run_once(pmc.Paced(lambda p: (500, None, {}), sleep=lambda s: None), tmp_path, NOW)
    assert out["status"] == "events_unreadable"
