"""Kalshi LIP maker pilot (lane portfolio-monitor, F24): off is inert, the cap holds, post-only, disarm cancels."""
from __future__ import annotations

import datetime as dt

import pytest

from syndicate.features.shared import kalshi_lip_pilot as lip

NOW = dt.datetime(2026, 12, 22, 15, 0, tzinfo=dt.timezone.utc)
END = (NOW + dt.timedelta(days=2)).isoformat()


def _book(yes_ref=0.40, no_ref=0.55):
    # target 100 -> reference is the first level reaching 20 contracts
    return ([(yes_ref + 0.02, 5.0), (yes_ref, 30.0), (yes_ref - 0.05, 500.0)],
            [(no_ref + 0.01, 5.0), (no_ref, 40.0), (no_ref - 0.05, 500.0)])


class FakeVenue:
    def __init__(self, books, programs):
        self.books, self.programs = books, programs
        self.posts, self.cancels, self.gets = [], [], []

    def get(self, path, params=None):
        self.gets.append(path)
        if path == "/incentive_programs":
            return {"incentive_programs": self.programs}
        if path.endswith("/orderbook"):
            t = path.split("/")[2]
            y, n = self.books[t]
            return {"orderbook_fp": {"yes_dollars": [[str(p), q] for p, q in y],
                                     "no_dollars": [[str(p), q] for p, q in n]}}
        if path.startswith("/markets/"):
            return {"market": {"exchange_index": 2, "status": "active", "result": ""}}
        raise AssertionError(path)

    def post(self, body):
        self.posts.append(body)
        return {"order": {"order_id": f"o{len(self.posts)}"}}

    def cancel(self, order_id, shard, ticker):
        self.cancels.append(order_id)
        return {"status": "ok"}

    def read_order(self, order_id):
        return {"status": "ok", "order": {"order_id": order_id, "status": "resting", "remaining_count_fp": "100",
                                           "fill_count_fp": "0"}}

    def venue(self, live=True):
        return lip.Venue(get=self.get, post=self.post if live else None, cancel=self.cancel if live else None,
                         read_order=self.read_order if live else None)


def _program(t, reward=5_000_000):
    return {"incentive_type": "liquidity", "market_ticker": t, "start_date": (NOW - dt.timedelta(days=1)).isoformat(),
            "end_date": END, "period_reward": reward, "target_size_fp": "100", "discount_factor_bps": 5000,
            "event_ticker": "E" + t, "series_ticker": "S", "id": "p" + t}


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    for k in (lip.SWITCH, lip.CAP_ENV, lip.SIZE_ENV, "SYNDICATE_EXECUTION_KILL_SWITCH"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SYNDICATE_EXECUTION_MODE", "live")
    monkeypatch.setenv("SYNDICATE_EXECUTION_LIVE_ARMED", "1")
    monkeypatch.setattr(lip, "armed_live", lambda: True)


def _fake(n=3):
    tickers = [f"M{i}" for i in range(n)]
    return FakeVenue({t: _book() for t in tickers}, [_program(t) for t in tickers])


def test_off_is_inert_and_sends_nothing():
    v = _fake()
    assert lip.run_tick(v.venue(), now=NOW) == {"mode": "off"}
    assert v.gets == [] and v.posts == []


def test_cap_ceiling_cannot_be_raised(monkeypatch):
    monkeypatch.setenv(lip.CAP_ENV, "5000")
    assert lip.capital_cap() == 500.0
    monkeypatch.setenv(lip.CAP_ENV, "nan")
    assert lip.capital_cap() == 500.0
    monkeypatch.setenv(lip.CAP_ENV, "200")
    assert lip.capital_cap() == 200.0


def test_shadow_posts_nothing_and_logs_would_post(monkeypatch, capsys):
    monkeypatch.setenv(lip.SWITCH, "shadow")
    v = _fake()
    out = lip.run_tick(v.venue(live=False), now=NOW)
    assert out["mode"] == "shadow" and out["posts"] > 0
    assert v.posts == [] and v.cancels == []
    assert "LIP_PILOT WOULD_POST" in capsys.readouterr().out


def test_off_differs_from_on_reachability(monkeypatch):
    v = _fake()
    off = lip.run_tick(v.venue(), now=NOW)
    monkeypatch.setenv(lip.SWITCH, "live")
    on = lip.run_tick(v.venue(), now=NOW)
    assert off != on and len(v.posts) == on["posts"] > 0


def test_live_posts_are_post_only_and_never_cross_the_cap(monkeypatch):
    monkeypatch.setenv(lip.SWITCH, "live")
    monkeypatch.setenv(lip.CAP_ENV, "120")  # one market's two legs (100 x (0.40 + 0.55) = $95) fit, two do not
    v = _fake(3)
    out = lip.run_tick(v.venue(), now=NOW)
    assert out["in_use_after"] <= 120 + 1e-9
    assert v.posts and all(b["post_only"] is True for b in v.posts)
    assert all(b["client_order_id"].startswith("lip-") for b in v.posts)
    cost = sum(float(b["count"]) * (float(b["price"]) if b["side"] == "bid" else 1 - float(b["price"]))
               for b in v.posts)
    assert cost <= 120 + 1e-9


def test_no_leg_is_quoted_as_an_ask_at_the_complement(monkeypatch):
    monkeypatch.setenv(lip.SWITCH, "live")
    v = _fake(1)
    lip.run_tick(v.venue(), now=NOW)
    sides = {b["side"]: float(b["price"]) for b in v.posts}
    assert sides["bid"] == pytest.approx(0.40) and sides["ask"] == pytest.approx(1 - 0.55)
    assert all(b["expiration_time"] <= int((NOW + dt.timedelta(minutes=lip.EXPIRY_MINUTES)).timestamp())
               for b in v.posts)


def test_second_tick_keeps_unchanged_orders_and_reprices_moved_ones(monkeypatch):
    monkeypatch.setenv(lip.SWITCH, "live")
    v = _fake(1)
    lip.run_tick(v.venue(), now=NOW)
    n = len(v.posts)
    lip.run_tick(v.venue(), now=NOW + dt.timedelta(minutes=1))
    assert len(v.posts) == n and v.cancels == []
    v.books["M0"] = _book(yes_ref=0.35)
    lip.run_tick(v.venue(), now=NOW + dt.timedelta(minutes=2))
    assert len(v.cancels) == 1 and len(v.posts) == n + 1


def test_disarmed_cancels_everything_and_posts_nothing(monkeypatch):
    monkeypatch.setenv(lip.SWITCH, "live")
    v = _fake(1)
    lip.run_tick(v.venue(), now=NOW)
    posted = len(v.posts)
    monkeypatch.setattr(lip, "armed_live", lambda: False)
    out = lip.run_tick(v.venue(), now=NOW + dt.timedelta(minutes=1))
    assert out["armed"] is False and len(v.posts) == posted and len(v.cancels) == posted


def test_fill_cap_stops_a_side_for_the_day():
    day = lip.central_day(NOW)
    orders = [{"ticker": "M0", "leg": "yes", "filled": 10, "fill_day": day}] * lip.MAX_FILLS_PER_SIDE
    book = [{"ticker": "M0", "target": 100, "end": END}]
    q = lip.desired_quotes(book, {"M0": _book()}, lip.fills_by_side(orders, day), 100, NOW)
    assert [x.leg for x in q] == ["no"]


def test_unsettled_inventory_counts_against_the_cap():
    orders = [{"ticker": "M0", "leg": "yes", "filled": 100, "price": 0.4, "closed": True}]
    assert lip.inventory_cost(orders) == pytest.approx(40.0)
    desired = [lip.Quote("M1", "yes", 0.5, 100, NOW + dt.timedelta(minutes=20))]
    posts, _, cap = lip.plan_tick(desired, [], lip.inventory_cost(orders), 80.0, NOW)
    assert posts == [] and cap["inventory"] == 40.0


def test_pilot_ids_are_not_read_as_lost_ledger_rows():
    from syndicate.features.shared.execution_ledger import _is_our_key

    assert not _is_our_key(lip.new_client_order_id())


def test_venue_side_breach_kills_and_latches(monkeypatch):
    monkeypatch.setenv(lip.SWITCH, "live")
    v = _fake(1)
    lip.run_tick(v.venue(), now=NOW)
    # The venue shows a pilot order we do not track, big enough to cross the cap.
    stray = {"order_id": "x1", "client_order_id": "lip-stray", "ticker": "M9", "side": "bid", "status": "resting",
             "yes_price_dollars": "0.50", "remaining_count_fp": "2000", "fill_count_fp": "0"}
    venue = v.venue()
    venue.list_orders = lambda: {"status": "ok", "orders": [stray]}
    out = lip.run_tick(venue, now=NOW + dt.timedelta(minutes=1))
    assert str(out["killed"]).startswith("venue_over_cap")
    assert "x1" in v.cancels
    posted = len(v.posts)
    again = lip.run_tick(v.venue(), now=NOW + dt.timedelta(minutes=2))
    assert again["killed"] and len(v.posts) == posted
    assert lip.reserved_dollars()[0] == 0.0


def test_live_pilot_reserves_its_unused_cap_from_sports_balance_reads(monkeypatch):
    from syndicate.features.shared import venue_balances as vb

    stamp = {"recorded_at": "2026-12-22T15:00:00Z",
             "venues": {"kalshi": {"status": "ok", "dollars": 900.0, "shards": {"0": 600.0, "3": 300.0}}}}
    monkeypatch.setattr(vb, "read_json_file", lambda path: stamp)
    assert vb.read_venue_balances()["venues"]["kalshi"]["dollars"] == 900.0  # off: unchanged
    monkeypatch.setenv(lip.SWITCH, "live")
    lip.save_state({"capital": {"in_use_after": 120.0}, "reserve_shard": "0"})
    k = vb.read_venue_balances()["venues"]["kalshi"]
    assert k["dollars"] == 520.0 and k["shards"] == {"0": 220.0, "3": 300.0} and k["lip_reserved_dollars"] == 380.0
    monkeypatch.setenv(lip.SWITCH, "shadow")
    assert vb.read_venue_balances()["venues"]["kalshi"]["dollars"] == 900.0
