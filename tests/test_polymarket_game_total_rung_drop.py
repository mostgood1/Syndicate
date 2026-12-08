"""SYNDICATE_POLYMARKET_GAME_TOTAL_RUNG_DROP (absent = off): a game totals ladder drops only its out-of-order rungs."""
from syndicate.features.shared import polymarket_board_join as mod

DAY = "2026-08-29"


def _tot(tok, prices):
    return {"slug": f"tsc-mls-col-rsl-{DAY}-{tok}", "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_TOTAL",
            "outcomes": '["Over","Under"]', "outcomePrices": prices}


def _board(line, side="over"):
    return {"market": "totals", "side": side, "line": line, "sport": "soccer", "selected_date": DAY,
            "home_team": "Real Salt Lake", "away_team": "Colorado Rapids", "event_id": "fixture-1"}


def _alias(monkeypatch):
    import syndicate.features.shared.team_aliases as aliases
    monkeypatch.setattr(aliases, "teams_match", lambda sport, a, b: True)
    monkeypatch.setattr(aliases, "canonical_team", lambda sport, n: "x")


# Over: 0.80, 0.62, 0.66 (one rung a tick-book out of order), 0.40, 0.25 -> one bad rung of five.
LADDER = [("1pt5", 1.5, '["0.80","0.20"]'), ("2pt5", 2.5, '["0.62","0.38"]'), ("3pt5", 3.5, '["0.66","0.34"]'),
          ("4pt5", 4.5, '["0.40","0.60"]'), ("5pt5", 5.5, '["0.25","0.75"]')]


def _run(markets, rows):
    return mod.join_polymarket_to_board(markets, rows, selected_date=DAY)


def test_off_by_absence_one_bad_rung_condemns_the_whole_ladder(monkeypatch):
    _alias(monkeypatch)
    monkeypatch.delenv(mod.GAME_TOTAL_RUNG_DROP_ENV, raising=False)
    out = _run([_tot(t, p) for t, _l, p in LADDER], [_board(l) for _t, l, _p in LADDER])
    assert out["matched"] == 0 and out["refusals"].get("ladder_not_monotonic") == 5, out["refusals"]


def test_on_only_the_out_of_order_rung_goes(monkeypatch):
    _alias(monkeypatch)
    monkeypatch.setenv(mod.GAME_TOTAL_RUNG_DROP_ENV, "on")
    out = _run([_tot(t, p) for t, _l, p in LADDER], [_board(l) for _t, l, _p in LADDER])
    assert out["matched"] == 4 and out["refusals"].get("ladder_not_monotonic") == 1, out["refusals"]
    kept = sorted(m["line"] for m in out["matches"])
    probs = [m["polymarket_probability"] for m in sorted(out["matches"], key=lambda m: m["line"])]
    assert len(kept) == 4 and all(a >= b for a, b in zip(probs, probs[1:])), (kept, probs)


def test_on_a_flipped_ladder_still_refuses_whole(monkeypatch):
    """Over/under mapped the wrong way round reverses EVERY rung: far more than a third, so nothing is kept."""
    _alias(monkeypatch)
    monkeypatch.setenv(mod.GAME_TOTAL_RUNG_DROP_ENV, "on")
    flipped = [("1pt5", 1.5, '["0.20","0.80"]'), ("2pt5", 2.5, '["0.38","0.62"]'), ("3pt5", 3.5, '["0.55","0.45"]'),
               ("4pt5", 4.5, '["0.60","0.40"]'), ("5pt5", 5.5, '["0.75","0.25"]')]
    out = _run([_tot(t, p) for t, _l, p in flipped], [_board(l) for _t, l, _p in flipped])
    assert out["matched"] == 0 and out["refusals"].get("ladder_not_monotonic") == 5, out["refusals"]


def test_on_a_two_rung_contradiction_still_refuses_whole(monkeypatch):
    _alias(monkeypatch)
    monkeypatch.setenv(mod.GAME_TOTAL_RUNG_DROP_ENV, "on")
    out = _run([_tot("2pt5", '["0.42","0.58"]'), _tot("3pt5", '["0.61","0.39"]')], [_board(2.5), _board(3.5)])
    assert out["matched"] == 0 and out["refusals"].get("ladder_not_monotonic") == 2, out["refusals"]
