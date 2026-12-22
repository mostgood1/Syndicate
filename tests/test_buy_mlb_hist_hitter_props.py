import json
import re
from pathlib import Path

import pytest

from scripts import buy_mlb_hist_hitter_props as b

ROOT = Path(__file__).resolve().parents[1]


class FakeApi:
    def __init__(self):
        self.calls = []

    def __call__(self, url, params):
        self.calls.append((url, dict(params)))
        if url.endswith("/events"):
            d = params["date"][:10]
            return {"data": [{"id": f"e{d}-{i}", "commence_time": f"{d}T23:10:00Z"} for i in range(2)]}, {}
        mk = [{"key": m, "outcomes": [
            {"name": "Over", "description": "Some Guy", "point": 0.5, "price": -120},
            {"name": "Under", "description": "Some Guy", "point": 0.5, "price": 100}]} for m in b.MARKETS]
        return {"timestamp": params["date"], "data": {"bookmakers": [{"key": "fanduel", "markets": mk}]}}, {}


def test_sample_dates_match_the_preregistration():
    t = (ROOT / ".syndicate" / "prereg_2026-12-22_mlb_hitter_props_combined.md").read_text(encoding="utf-8")
    assert re.findall(r"2026-\d\d-\d\d", t.split("327 games:")[1].split(".")[0]) == list(b.SAMPLE_DATES)
    assert len(b.SAMPLE_DATES) == 25


def test_dry_run_makes_no_network_call_and_prices_the_plan(capsys):
    assert b.main([]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["dry_run"] and out["network_calls"] == 0
    assert b.plan({d: 13 for d in b.SAMPLE_DATES})["credits"] == 25 * 13 * 40 + 25


def test_execute_refuses_without_approval_or_cap(capsys):
    assert b.main(["--execute"]) == 2
    assert b.main(["--execute", "--approved", "x"]) == 2


def test_cap_is_enforced_before_the_call_and_resume_buys_nothing_twice(tmp_path):
    api = FakeApi()
    r = b.run(tmp_path, http_get=api, api_key="k", max_credits=100, dates=("2026-07-16", "2026-07-19"))
    assert r["stopped"] == "cap" and r["spent"] <= 100
    paid = sum(1 for u, _ in api.calls)
    api2 = FakeApi()
    r2 = b.run(tmp_path, http_get=api2, api_key="k", max_credits=10_000, dates=("2026-07-16", "2026-07-19"))
    assert r2["stopped"] is None and r2["skipped"] == r["bought"]
    assert r["bought"] + r2["bought"] == 4  # 2 dates x 2 games, none bought twice


def test_output_loads_in_the_backtest_and_is_pregame_stamped(tmp_path):
    from scripts import backtest_mlb_lines_props as bt
    b.run(tmp_path, http_get=FakeApi(), api_key="k", max_credits=10_000, dates=("2026-07-16",))
    data = tmp_path / "mlb_source" / "source_artifacts" / "data"
    snaps = bt.load_snapshots(data, "hitter_props")
    docs = snaps["2026-07-16"]
    assert len(docs) == 2 and all(d["_retrieved"].strftime("%H:%M") == "23:00" for d in docs)
    assert "some guy" in docs[0]["hitter_props"]
