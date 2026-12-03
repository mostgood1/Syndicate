"""todo #861 step 3b: the live buyer's verdict on every board pick, written by the buyer's own build.

Pinned here:
- the OBSERVERS change nothing: scoping, sizing and the live plan come out identical with them attached;
- each refused row's reason is the buyer's own, named per row;
- the build writes one verdict per Suggested pick per live venue, its `buying` set IS the live plan, and nothing
  is `unaccounted`;
- reachability (off != on): no `SYNDICATE_EXECUTION_VENUE`, no claims;
- a verdict failure (or an unloadable module) never costs a live plan;
- the web chip says bought / buying / not bought + why, and `pending` only for a Suggested pick it never saw.
"""

from __future__ import annotations

import sys

import pytest

from syndicate.features.shared import live_verdict
from syndicate.features.shared.layer2_ledger import pick_id
from syndicate.features.shared.portfolio_settings import PortfolioSettings

_DATE = "2026-08-22"
_TICKER = "KXNCAAFSPREAD-26AUG22AWAYHOME-HOME4"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    for key in (
        "SYNDICATE_EXECUTION_ENABLED",
        "SYNDICATE_EXECUTION_MODE",
        "SYNDICATE_EXECUTION_LIVE_ARMED",
        "SYNDICATE_EXECUTION_VENUE",
        "SYNDICATE_PORTFOLIO_COMMIT_ENABLED",
        "SYNDICATE_REFRESH_STATE_BACKEND",
        "SYNDICATE_PAPER2_VENUES",
        "SYNDICATE_PAPER2_VENUE",
        "SYNDICATE_LIVE_EV_FLOOR",
        "SYNDICATE_LIVE_CELL_GATE",
    ):
        monkeypatch.delenv(key, raising=False)
    # A FIXED historical slate, as in tests/test_kalshi_plan_placeable.py: hold the after-kickoff block off.
    monkeypatch.setenv("SYNDICATE_EXECUTION_KALSHI_PREGAME_ONLY", "off")
    live_verdict.clear_cache()
    yield
    live_verdict.clear_cache()


def _settings(**overrides) -> PortfolioSettings:
    values = dict(bankroll_units=1000.0, max_slate_exposure_fraction=1.0, min_ev_pct=-100.0,
                  max_positions=50, min_stake_units=0.0)
    values.update(overrides)
    return PortfolioSettings(**values)


def _scoped_row(event_id, *, price_source, venue_ticker=None, score=5.0):
    """A venue-scoped row, shaped like `scope_rows_to_venue`'s output."""
    return {
        "sport": "ncaaf", "event_id": event_id, "kind": "game", "market": "h2h", "segment": "full_game",
        "line": None, "player_name": None, "home_team": "Home", "away_team": "Away",
        "commence_time": "2026-08-22T23:05:00Z", "side": "home",
        "quote": {"price": -110, "bookmaker": "kalshi"}, "ev_pct": 4.5, "model_edge_pct": 3.2,
        "score": {"score": score, "price_reliability": 0.82}, "venue": "kalshi",
        "price_source": price_source, "venue_ticker": venue_ticker,
    }


def _mixed_scoped():
    return [
        _scoped_row("agg-1", price_source="aggregator", score=9.9),
        _scoped_row("agg-2", price_source="aggregator", score=9.8),
        _scoped_row("feed-no-ticker", price_source="venue_feed", venue_ticker=None, score=7.0),
        _scoped_row("feed-1", price_source="venue_feed", venue_ticker=_TICKER, score=5.0),
    ]


def _board_row(event_id, score, *, suggested=True):
    return {
        "sport": "ncaaf", "event_id": event_id, "kind": "game", "market": "h2h", "segment": "full_game",
        "line": None, "player_name": None, "home_team": f"Home {event_id}", "away_team": f"Away {event_id}",
        "commence_time": "2026-08-22T23:05:00Z", "side": "home",
        "quote": {"price": -110, "bookmaker": "draftkings", "book_prices": {"draftkings": -110, "kalshi": -102}},
        "ev_pct": 0.75, "model_edge_pct": 4.0, "score": {"score": score, "price_reliability": 0.82},
        "suggested": suggested,
    }


def _strip(plan):
    return {k: v for k, v in plan.items() if k not in {"generated_at"}}


# --------------------------------------------------------------------------------------------------------------
# The observers decide nothing
# --------------------------------------------------------------------------------------------------------------


def test_the_observers_leave_the_live_plan_identical():
    from pipeline.portfolio_commit import commit_live_venue_plan

    plain = commit_live_venue_plan(_mixed_scoped(), selected_date=_DATE, settings=_settings(max_positions=1))
    placeable = live_verdict.RefusalSink(live_verdict.STAGE_PLACEABLE)
    sizing = live_verdict.RefusalSink(live_verdict.STAGE_SIZING)
    observed = commit_live_venue_plan(_mixed_scoped(), selected_date=_DATE, settings=_settings(max_positions=1),
                                      on_refuse_placeable=placeable, on_refuse_sizing=sizing)
    assert _strip(observed) == _strip(plain)


def test_the_scope_observer_leaves_scoping_identical_and_names_each_row():
    from syndicate.features.shared.venue_scope import scope_rows_to_venue

    rows = [_board_row("feed-1", 5.0), _board_row("nope", 4.0)]
    rows[1]["quote"] = {"price": -110, "bookmaker": "draftkings", "book_prices": {"draftkings": -110}}
    plain = scope_rows_to_venue(rows, "kalshi")
    sink = live_verdict.RefusalSink(live_verdict.STAGE_SCOPE)
    observed = scope_rows_to_venue(rows, "kalshi", on_refuse=sink)
    assert observed == plain
    assert sink.by_pick == {pick_id(rows[1]): ("scope", "venue_not_quoting")}


def test_the_sizing_observer_leaves_commit_portfolio_identical():
    from syndicate.features.shared.portfolio_commit import commit_portfolio

    rows = [_scoped_row("feed-1", price_source="venue_feed", venue_ticker=_TICKER, score=5.0),
            _scoped_row("feed-2", price_source="venue_feed", venue_ticker=_TICKER, score=4.0)]
    plain = commit_portfolio(rows, selected_date=_DATE, settings=_settings(max_positions=1))
    sink = live_verdict.RefusalSink(live_verdict.STAGE_SIZING)
    observed = commit_portfolio(rows, selected_date=_DATE, settings=_settings(max_positions=1), on_refuse=sink)
    assert _strip(observed) == _strip(plain)
    assert list(sink.by_pick.values()) == [("sizing", "beyond_max_positions")]


def test_the_placeable_observer_names_each_dropped_row():
    from pipeline.portfolio_commit import commit_live_venue_plan

    sink = live_verdict.RefusalSink(live_verdict.STAGE_PLACEABLE)
    commit_live_venue_plan(_mixed_scoped(), selected_date=_DATE, settings=_settings(), on_refuse_placeable=sink)
    by_event = {pid: reason for pid, (_stage, reason) in sink.by_pick.items()}
    rows = {r["event_id"]: pick_id(r) for r in _mixed_scoped()}
    assert by_event == {rows["agg-1"]: "aggregator_priced", rows["agg-2"]: "aggregator_priced",
                        rows["feed-no-ticker"]: "no_venue_contract"}


def test_a_sink_never_raises_into_its_stage():
    sink = live_verdict.RefusalSink("scope")
    sink(None, "x")
    sink({"sport": object()}, "y")  # keyable or not, it must return
    assert sink.unkeyed >= 1


# --------------------------------------------------------------------------------------------------------------
# The build writes the verdict
# --------------------------------------------------------------------------------------------------------------


def _run_commit(monkeypatch, *, venues="kalshi", execution_venue="kalshi", orders=(), board=None):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_COMMIT_ENABLED", "1")
    monkeypatch.setenv("SYNDICATE_PAPER2_VENUES", venues)
    if execution_venue is not None:
        monkeypatch.setenv("SYNDICATE_EXECUTION_VENUE", execution_venue)
    board = board if board is not None else [
        _board_row("agg-1", 9.9), _board_row("agg-2", 9.8), _board_row("feed-1", 5.0),
        _board_row("not-a-pick", 1.0, suggested=False),
    ]
    monkeypatch.setattr("pipeline.intelligence_state.read_layer2_shortlist",
                        lambda date: {"rows": [dict(r) for r in board], "written_at": "2026-08-22T18:00:00Z"})
    from pipeline import portfolio_commit as mod

    monkeypatch.setattr(mod, "resolve_settings", lambda: _settings())
    monkeypatch.setattr("syndicate.features.shared.portfolio_commit.resolve_settings", lambda: _settings())

    def price_resolver(row):
        return -102 if row.get("event_id") == "feed-1" else None

    def ticker_resolver(row):
        return _TICKER if row.get("event_id") == "feed-1" else None

    monkeypatch.setattr(mod, "_venue_price_resolver",
                        lambda venue, date=None: (price_resolver, ticker_resolver) if venue == "kalshi" else (None, None))
    monkeypatch.setattr("syndicate.features.shared.execution_ledger._load", lambda: {"orders": list(orders)})
    result = mod.run_portfolio_commit(_DATE, settled_sample_size_by_sport={})
    assert result["status"] == "ok", result
    return mod, board


def _read_doc(mod):
    return mod.read_json_file(live_verdict.live_verdict_path(_DATE))


def test_the_build_writes_one_verdict_per_suggested_pick_and_buying_is_the_live_plan(monkeypatch, capsys):
    mod, board = _run_commit(monkeypatch)
    out = capsys.readouterr().out
    doc = _read_doc(mod)
    live = mod.read_live_portfolio_plan_for_venue(_DATE, "kalshi")

    ids = {r["event_id"]: pick_id(r) for r in board}
    # Every Suggested pick, and only those (the non-pick holds no order or position).
    assert set(doc["lines"]) == {ids["agg-1"], ids["agg-2"], ids["feed-1"]}
    assert doc["unaccounted"] == 0
    assert doc["venue_order"] == ["kalshi"]
    # BUYING IS THE LIVE PLAN, exactly.
    buying = {pid for pid, e in doc["lines"].items() if e["venues"]["kalshi"]["state"] == "buying"}
    assert buying == {ids["feed-1"]}
    assert len(live["positions"]) == 1
    assert doc["venues"]["kalshi"]["plan_positions"] == 1
    assert doc["venues"]["kalshi"]["plan_positions_off_board"] == 0
    feed = doc["lines"][ids["feed-1"]]["venues"]["kalshi"]
    assert feed["price"] == live["positions"][0]["price"]
    # The buyer's own reasons, per row.
    for event in ("agg-1", "agg-2"):
        entry = doc["lines"][ids[event]]["venues"]["kalshi"]
        assert (entry["state"], entry["stage"], entry["reason"]) == ("not_bought", "placeable", "aggregator_priced")
    assert "[live_verdict] LIVE_VERDICT_WRITTEN" in out and "unaccounted=0" in out


def test_orders_make_a_pick_bought_or_resting(monkeypatch):
    board = [_board_row("agg-1", 9.9), _board_row("feed-1", 5.0), _board_row("old-pick", 1.0, suggested=False)]
    key = lambda event: live_verdict.venue_position_key(next(r for r in board if r["event_id"] == event), "kalshi")  # noqa: E731
    orders = [
        {"mode": "live", "venue": "kalshi", "position_key": key("feed-1"), "status": "filled",
         "submitted_at": "2026-08-22T18:01:00Z", "venue_filled_at": "2026-08-22T18:01:05Z"},
        {"mode": "live", "venue": "kalshi", "position_key": key("agg-1"), "status": "submitted",
         "submitted_at": "2026-08-22T18:02:00Z"},
        # Bought while it was a pick; no longer Suggested. Still bought, so still shown.
        {"mode": "live", "venue": "kalshi", "position_key": key("old-pick"), "status": "filled",
         "submitted_at": "2026-08-22T17:00:00Z"},
        # A PAPER order is never a live verdict.
        {"mode": "paper", "venue": "kalshi", "position_key": key("agg-1"), "status": "filled"},
    ]
    mod, _ = _run_commit(monkeypatch, orders=orders, board=board)
    doc = _read_doc(mod)
    ids = {r["event_id"]: pick_id(r) for r in board}
    assert doc["lines"][ids["feed-1"]]["state"] == "bought"
    assert doc["lines"][ids["agg-1"]]["state"] == "ordered"
    assert doc["lines"][ids["old-pick"]]["state"] == "bought"
    assert doc["lines"][ids["old-pick"]]["suggested"] is False


def test_reachability_no_execution_venue_means_no_claims(monkeypatch):
    mod, _ = _run_commit(monkeypatch, execution_venue=None)
    doc = _read_doc(mod)
    assert doc["venues_source"] == "absent"
    assert doc["lines"] == {}
    assert live_verdict.tag_for(next(iter([pick_id(_board_row("feed-1", 5.0))])), doc, suggested=True) is None
    # ...and on: the same run with the key set holds the picks.
    mod, _ = _run_commit(monkeypatch, execution_venue="kalshi")
    assert len(_read_doc(mod)["lines"]) == 3


def test_an_execution_venue_without_a_plan_says_so(monkeypatch):
    mod, board = _run_commit(monkeypatch, execution_venue="kalshi,polymarket")
    doc = _read_doc(mod)
    entry = doc["lines"][pick_id(board[2])]["venues"]["polymarket"]
    assert (entry["state"], entry["stage"], entry["reason"]) == ("not_bought", "no_live_plan", "plan_not_built")


def test_a_verdict_failure_never_costs_a_live_plan(monkeypatch, capsys):
    def boom(*a, **k):
        raise RuntimeError("verdict broke")

    monkeypatch.setattr(live_verdict, "build_live_verdict", boom)
    mod, _ = _run_commit(monkeypatch)
    out = capsys.readouterr().out
    assert "[live_verdict] LIVE_VERDICT_FAILED" in out
    assert len(mod.read_live_portfolio_plan_for_venue(_DATE, "kalshi")["positions"]) == 1


def test_an_unloadable_verdict_module_never_costs_a_live_plan(monkeypatch, capsys):
    import syndicate.features.shared as shared_pkg

    monkeypatch.setitem(sys.modules, "syndicate.features.shared.live_verdict", None)
    monkeypatch.delattr(shared_pkg, "live_verdict")
    mod, _ = _run_commit(monkeypatch)
    out = capsys.readouterr().out
    assert "SINK_UNAVAILABLE" in out and "LIVE_VERDICT_FAILED" in out
    assert len(mod.read_live_portfolio_plan_for_venue(_DATE, "kalshi")["positions"]) == 1


def test_the_build_plans_are_identical_with_and_without_the_verdict(monkeypatch):
    """The whole build, observed vs not: the live and paper2 plans' positions and refusals match."""
    mod, _ = _run_commit(monkeypatch)
    observed_live = mod.read_live_portfolio_plan_for_venue(_DATE, "kalshi")
    observed_paper2 = mod.read_portfolio_plan_for_venue(_DATE, "kalshi")
    monkeypatch.setattr(mod, "_verdict_sink", lambda stage: None)
    monkeypatch.setattr(mod, "_write_live_verdict", lambda *a, **k: None)
    mod, _ = _run_commit(monkeypatch)
    plain_live = mod.read_live_portfolio_plan_for_venue(_DATE, "kalshi")
    plain_paper2 = mod.read_portfolio_plan_for_venue(_DATE, "kalshi")
    for a, b in ((observed_live, plain_live), (observed_paper2, plain_paper2)):
        assert [(p["position_key"], p["stake_dollars"]) for p in a["positions"]] == [
            (p["position_key"], p["stake_dollars"]) for p in b["positions"]]
        assert a["refusals"] == b["refusals"]
        assert a.get("venue_scope_refusals") == b.get("venue_scope_refusals")


# --------------------------------------------------------------------------------------------------------------
# The web chip
# --------------------------------------------------------------------------------------------------------------


def _doc(lines, venues=("kalshi", "polymarket")):
    return {"schema": live_verdict.SCHEMA, "generated_at": "2026-08-22T23:40:00Z", "venue_order": list(venues),
            "lines": lines}


def test_tag_bought_buying_not_bought_pending_and_none():
    doc = _doc({
        "b": {"state": "bought", "venues": {"kalshi": {"state": "bought"},
                                            "polymarket": {"state": "not_bought", "stage": "scope",
                                                           "reason": "venue_not_quoting"}}},
        "y": {"state": "buying", "venues": {"kalshi": {"state": "buying", "price": 140, "ev_net_pct": 3.14},
                                            "polymarket": {"state": "not_bought", "stage": "sizing",
                                                           "reason": "below_min_ev_pct_net_of_fee"}}},
        "n": {"state": "not_bought", "venues": {"kalshi": {"state": "not_bought", "stage": "placeable",
                                                           "reason": "aggregator_priced"},
                                                "polymarket": {"state": "not_bought", "stage": "cell_gate",
                                                               "reason": "some_new_gate_name"}}},
    })
    bought = live_verdict.tag_for("b", doc)
    assert bought["label"] == "Live buyer: bought"
    assert bought["detail"].startswith("bought at Kalshi; Polymarket doesn't list it")
    assert bought["as_of"] == "6:40 PM CT"
    buying = live_verdict.tag_for("y", doc)
    assert buying["label"] == "Live buyer: buying"
    assert "buying at Kalshi +140, +3.1% net" in buying["detail"]
    assert "Polymarket: below the EV floor after its fee" in buying["detail"]
    nope = live_verdict.tag_for("n", doc)
    assert nope["label"] == "Live buyer: passed"
    assert "Kalshi's own feed doesn't price it" in nope["detail"]
    # An unknown reason name falls back to its STAGE's words, never to nothing.
    assert "Polymarket: its live cell is paused" in nope["detail"]
    # A Suggested pick the buyer has not judged yet is pending, never "not bought".
    assert live_verdict.tag_for("new", doc, suggested=True)["state"] == "pending"
    assert live_verdict.tag_for("new", doc, suggested=False) is None
    assert live_verdict.tag_for("b", None) is None


def test_the_pending_detail_says_not_in_the_build_never_picked_after():
    # On the cheat sheets a pick's `on_board` dates from the sheet's own refresh, which can be OLDER than the buyer's
    # build, so "Picked after the live buyer's last build" could be untrue there (lead from lane
    # surface-consistency-oversight, 11-29; user "Yes, build them" 12-03). "Not in" is true on every surface.
    doc = _doc({"b": {"state": "bought", "venues": {"kalshi": {"state": "bought"}}}}, venues=("kalshi",))
    pending = live_verdict.tag_for("new", doc, suggested=True)
    assert pending["label"] == "Live buyer: not judged yet"
    assert pending["detail"] == "Not in the live buyer's last build (6:40 PM CT)"
    assert "Picked after" not in pending["detail"]


def test_bought_and_resting_tags_name_the_orders_price():
    # Lead from lane surface-consistency-oversight (12-03; user "Yes, build them"): on 12-02 the buyer ordered an alt
    # spread at Polymarket and Kalshi -113 while the board showed only BetMGM -115, and the tag said just "bought at".
    doc = _doc({"b": {"state": "bought", "venues": {"kalshi": {"state": "bought", "price": -113},
                                                    "polymarket": {"state": "ordered", "price": 105}}}})
    tag = live_verdict.tag_for("b", doc)
    assert tag["label"] == "Live buyer: bought"
    assert tag["detail"].startswith("bought at Kalshi -113; order resting at Polymarket +105")
    assert tag["venues"]["kalshi"]["text"] == "bought at Kalshi -113"
    assert tag["venues"]["polymarket"]["text"] == "order resting at Polymarket +105"
    # A document written before the price was carried still reads exactly as it did.
    old = _doc({"b": {"state": "bought", "venues": {"kalshi": {"state": "bought"},
                                                    "polymarket": {"state": "ordered"}}}})
    assert live_verdict.tag_for("b", old)["detail"].startswith("bought at Kalshi; order resting at Polymarket (as of")


def test_the_order_entry_carries_the_fill_or_asked_price_in_american_odds():
    entry = live_verdict._order_entry
    # A fill read back from the venue is in probability dollars: 0.53 is -113. It wins over the price asked.
    assert entry([{"status": "filled", "submitted_at": "t1", "fill_price": 0.53, "requested_price": -110.0}])["price"] == -113
    # No fill price recorded: the price it asked.
    assert entry([{"status": "filled", "submitted_at": "t1", "fill_price": None, "requested_price": -113.0}])["price"] == -113
    # Several fills: the latest one's.
    assert entry([{"status": "filled", "submitted_at": "t1", "fill_price": -120.0},
                  {"status": "filled", "submitted_at": "t2", "fill_price": 105.0}])["price"] == 105
    # Resting: the price it asked (a probability 0.40 is +150).
    assert entry([{"status": "submitted", "submitted_at": "t1", "requested_price": 0.40}])["price"] == 150
    # An ambiguous magnitude, neither a probability nor American odds, shows no price rather than a guessed one.
    assert "price" not in entry([{"status": "filled", "submitted_at": "t1", "fill_price": 50.0}])
    # A rejected order carries none.
    assert "price" not in entry([{"status": "rejected", "submitted_at": "t1", "requested_price": -110.0}])


def test_the_build_carries_each_orders_price_into_the_document(monkeypatch):
    # Reachability, writer to text: the orders' prices reach the document the buyer's build writes, and the tag web
    # forms from that document names them.
    board = [_board_row("agg-1", 9.9), _board_row("feed-1", 5.0)]
    key = lambda event: live_verdict.venue_position_key(next(r for r in board if r["event_id"] == event), "kalshi")  # noqa: E731
    orders = [
        {"mode": "live", "venue": "kalshi", "position_key": key("feed-1"), "status": "filled",
         "submitted_at": "2026-08-22T18:01:00Z", "venue_filled_at": "2026-08-22T18:01:05Z",
         "requested_price": -110.0, "fill_price": 0.53},
        {"mode": "live", "venue": "kalshi", "position_key": key("agg-1"), "status": "submitted",
         "submitted_at": "2026-08-22T18:02:00Z", "requested_price": -108.0},
    ]
    mod, _ = _run_commit(monkeypatch, orders=orders, board=board)
    doc = _read_doc(mod)
    ids = {r["event_id"]: pick_id(r) for r in board}
    assert doc["lines"][ids["feed-1"]]["venues"]["kalshi"]["price"] == -113
    assert doc["lines"][ids["agg-1"]]["venues"]["kalshi"]["price"] == -108
    assert live_verdict.tag_for(ids["feed-1"], doc)["venues"]["kalshi"]["text"] == "bought at Kalshi -113"
    assert live_verdict.tag_for(ids["agg-1"], doc)["venues"]["kalshi"]["text"] == "order resting at Kalshi -108"


def test_read_live_verdict_is_cached_and_checks_the_schema(tmp_path):
    calls = []

    def reader(path):
        calls.append(path)
        return _doc({})

    assert live_verdict.read_live_verdict(_DATE, reader=reader)["schema"] == live_verdict.SCHEMA
    live_verdict.read_live_verdict(_DATE, reader=reader)
    assert len(calls) == 1
    live_verdict.clear_cache()
    assert live_verdict.read_live_verdict(_DATE, reader=lambda p: {"schema": "other"}) is None
    live_verdict.clear_cache()

    def broken(path):
        raise OSError("store down")

    assert live_verdict.read_live_verdict(_DATE, reader=broken) is None


# --------------------------------------------------------------------------------------------------------------
# The surfaces: per-sport tiles and rank cards, the /intelligence board, Ask's headline
# --------------------------------------------------------------------------------------------------------------

_DAY = "2026-11-25"


def _nhl_row(**kw):
    base = {
        "sport": "nhl", "kind": "game", "market": "totals", "side": "under", "line": 6.5, "segment": "full",
        "away_team": "Winnipeg Jets", "home_team": "Boston Bruins", "commence_time": "2026-11-26T00:00:00Z",
        "game_state": "pregame", "is_live": False, "ev_pct": 3.2,
        "score_v2": {"ev_net_pct": 3.2, "fee_per_contract": 0.0}, "score": {"score": 1.0},
        "suggested": True, "suggested_reasons": [],
        "quote": {"bookmaker": "fanduel", "price": -105, "fair_probability": 0.53, "books_quoting": 9},
    }
    base.update(kw)
    return base


def _doc_for(rows_and_states, day=_DAY):
    lines = {}
    for row, state, venue_entry in rows_and_states:
        lines[pick_id(row)] = {"state": state, "suggested": row.get("suggested") is True,
                               "venues": {"kalshi": venue_entry}}
    return {"schema": live_verdict.SCHEMA, "selected_date": day, "generated_at": "2026-11-25T23:40:00Z",
            "venue_order": ["kalshi"], "lines": lines}


@pytest.fixture
def board_picks(monkeypatch):
    from syndicate.features.shared import board_game_picks as bgp

    bgp.clear_cache()
    yield bgp
    bgp.clear_cache()


def test_tiles_and_rank_cards_carry_the_buyers_verdict(monkeypatch, board_picks):
    bgp = board_picks
    row = _nhl_row()
    doc = _doc_for([(row, "not_bought", {"state": "not_bought", "stage": "scope", "reason": "venue_not_quoting"})])
    seen = []
    monkeypatch.setattr(live_verdict, "read_live_verdict", lambda day, reader=None: seen.append(day) or doc)
    view = bgp.sport_view("nhl", _DAY, reader=lambda d: {"rows": [row], "written_at": "x"} if d == _DAY else None)
    pick = view.picks[0]
    assert pick.pick_id == pick_id(row) and pick.board_date == _DAY
    payload = pick.as_dict()
    assert payload["pick_id"] == pick_id(row)
    assert payload["live_verdict"]["label"] == "Live buyer: passed"
    tile = bgp.board_tile(view, "Winnipeg Jets", "Boston Bruins")
    assert tile["sub"].endswith("| Live buyer: passed")
    card = bgp.board_pick_cards(view)[0]
    assert {"label": "Live buyer", "value": "Passed"} in card["metrics"]
    assert "Live buyer: Kalshi doesn't list it" in " ".join(card["list_items"])
    assert set(seen) == {_DAY}


def test_tiles_without_a_verdict_document_are_unchanged(monkeypatch, board_picks):
    bgp = board_picks
    row = _nhl_row()
    monkeypatch.setattr(live_verdict, "read_live_verdict", lambda day, reader=None: None)
    view = bgp.sport_view("nhl", _DAY, reader=lambda d: {"rows": [row], "written_at": "x"} if d == _DAY else None)
    assert view.picks[0].as_dict()["live_verdict"] is None
    assert "Live buyer" not in bgp.board_tile(view, "Winnipeg Jets", "Boston Bruins")["sub"]
    assert all(m["label"] != "Live buyer" for m in bgp.board_pick_cards(view)[0]["metrics"])


def test_the_board_stamp_tags_pick_cards_and_never_mutates_the_cached_response():
    pick = {**_nhl_row(), "pick_id": pick_id(_nhl_row())}
    other = {**_nhl_row(side="over", suggested=False)}
    other["pick_id"] = pick_id(other)
    fresh = {**_nhl_row(market="spreads", line=1.5)}
    fresh["pick_id"] = pick_id(fresh)
    doc = _doc_for([(pick, "buying", {"state": "buying", "price": 120, "ev_net_pct": 2.5})])
    cached = {"recommendations": [pick, other, fresh], "top_opportunities": [pick],
              "board_contract": {"schema": "x", "cards": [pick, other]},
              "response": {"ranked_all": [pick, other]}}
    import copy as _copy

    before = _copy.deepcopy(cached)
    out = live_verdict.stamp_board_payload(cached, [_DAY], reader=lambda p: doc)
    assert cached == before  # COPY ON WRITE: the cached response is untouched
    recs = out["recommendations"]
    assert recs[0]["live_verdict"]["label"] == "Live buyer: buying"
    assert recs[1] is other and "live_verdict" not in recs[1]  # a non-pick the buyer never saw: same object, no tag
    assert recs[2]["live_verdict"]["state"] == "pending"  # Suggested, picked after the buyer's build
    assert out["top_opportunities"][0]["live_verdict"]["label"] == "Live buyer: buying"
    assert out["board_contract"]["cards"][0]["live_verdict"]["state"] == "buying"
    assert out["response"]["ranked_all"][0]["live_verdict"]["state"] == "buying"
    # No document for the window: the payload is returned as it came.
    live_verdict.clear_cache()
    assert live_verdict.stamp_board_payload(cached, [_DAY], reader=lambda p: None) is cached


def test_the_board_route_helper_degrades_to_the_untagged_board(monkeypatch):
    from syndicate.blueprints import intelligence as bp

    def boom(*a, **k):
        raise RuntimeError("stamp broke")

    monkeypatch.setattr(live_verdict, "stamp_board_payload", boom)
    payload = {"recommendations": [], "dates_covered": [_DAY]}
    assert bp._stamp_live_buyer(payload) is payload


def test_ask_headline_rows_carry_pick_id_and_the_buyers_verdict(monkeypatch):
    from syndicate.blueprints import ask_the_syndicate_adapter as adapter

    row = _nhl_row()
    doc = _doc_for([(row, "bought", {"state": "bought"})])
    monkeypatch.setattr(live_verdict, "read_live_verdict", lambda day, reader=None: doc if day == _DAY else None)
    fields = adapter._live_buyer_fields(row, _DAY)
    assert fields["pick_id"] == pick_id(row)
    assert fields["live_verdict"]["label"] == "Live buyer: bought"
    monkeypatch.setattr(live_verdict, "read_live_verdict", lambda day, reader=None: None)
    assert adapter._live_buyer_fields(row, _DAY) == {"pick_id": pick_id(row)}


def test_every_renderer_draws_the_chip():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    board = (root / "syndicate/templates/intelligence.html").read_text(encoding="utf-8")
    assert board.count("liveBuyerChip(item)") >= 3  # the helper's use in renderCard (2) + the row view (1)
    assert "function liveBuyerChip(item)" in board
    assert "buyerChip(row)" in (root / "syndicate/static/shared/ask_bar.js").read_text(encoding="utf-8")
    assert "item.live_verdict.label" in (root / "syndicate/templates/syndicate.html").read_text(encoding="utf-8")
    css = (root / "syndicate/static/shared/board_cards.css").read_text(encoding="utf-8")
    assert ".board-badge--buyer-bought" in css and ".ask-bar__answer-pick-buyer--buying" in css
