"""Venue-ladder margin anchor (lane college-venue-margin-anchor): the switch, the pre-tip read and the orientation."""
import json
from datetime import datetime, timezone

import pytest

from syndicate.features.college_basketball import venue_margin_anchor as vma

TIP = datetime(2026, 12, 6, 21, 0, tzinfo=timezone.utc)


def _pt(ts, bid, ask):
    return {"ts": ts, "yes_bid": bid, "yes": ask}


def _key(name):
    return str(name or "").strip().lower()


@pytest.mark.parametrize("raw,league,expected", [
    (None, "wncaab", False), ("", "wncaab", False), ("wncaab", "wncaab", True), ("wncaab", "ncaab", False),
    ("ncaab+wncaab", "ncaab", True), (" WNCAAB , x", "wncaab", True), ("1", "wncaab", False),
])
def test_switch_is_off_unless_the_league_is_listed(raw, league, expected):
    env = {} if raw is None else {vma.ENV: raw}
    assert vma.enabled(league, env) is expected


def test_quote_mid_needs_both_sides_and_a_tight_quote():
    assert vma.quote_mid({"yes_bid": 0.40, "yes": 0.46}) == pytest.approx(0.43)
    assert vma.quote_mid({"yes_bid": 0.40, "no_bid": 0.54}) == pytest.approx(0.43)   # ask = 1 - no_bid
    assert vma.quote_mid({"no": 0.60, "yes": 0.46}) == pytest.approx(0.43)          # bid = 1 - no ask
    assert vma.quote_mid({"yes_bid": 0.20, "yes": 0.50}) is None                    # wider than the cap
    assert vma.quote_mid({"yes": 0.01, "no_bid": None}) is None                     # one-sided (settled)


def test_ladder_margin_interpolates_the_fifty_percent_strike():
    ladder = [(3.5, [_pt("2026-12-06T20:00:00Z", 0.68, 0.72)]),
              (5.5, [_pt("2026-12-06T20:00:00Z", 0.58, 0.62)]),
              (7.5, [_pt("2026-12-06T20:00:00Z", 0.38, 0.42)])]
    assert vma.ladder_margin(ladder, TIP) == pytest.approx(6.5)


def test_a_quote_at_or_after_the_tip_never_votes():
    pre = [(5.5, [_pt("2026-12-06T20:00:00Z", 0.58, 0.62)]), (7.5, [_pt("2026-12-06T20:00:00Z", 0.38, 0.42)])]
    late = [(5.5, pre[0][1] + [_pt("2026-12-06T21:00:00Z", 0.05, 0.07)]),
            (7.5, pre[1][1] + [_pt("2026-12-06T21:30:00Z", 0.02, 0.04)])]
    assert vma.ladder_margin(late, TIP) == pytest.approx(vma.ladder_margin(pre, TIP)) == pytest.approx(6.5)
    only_after = [(5.5, [_pt("2026-12-06T21:05:00Z", 0.58, 0.62)]), (7.5, [_pt("2026-12-06T21:05:00Z", 0.38, 0.42)])]
    assert vma.ladder_margin(only_after, TIP) is None


def test_no_straddle_is_no_margin():
    ladder = [(5.5, [_pt("2026-12-06T20:00:00Z", 0.78, 0.82)]), (7.5, [_pt("2026-12-06T20:00:00Z", 0.58, 0.62)])]
    assert vma.ladder_margin(ladder, TIP) is None


def test_home_margin_negates_the_away_ladder_and_averages_both():
    home = [(5.5, [_pt("2026-12-06T20:00:00Z", 0.58, 0.62)]), (7.5, [_pt("2026-12-06T20:00:00Z", 0.38, 0.42)])]
    away = [(-8.5, [_pt("2026-12-06T20:00:00Z", 0.58, 0.62)]), (-6.5, [_pt("2026-12-06T20:00:00Z", 0.38, 0.42)])]
    assert vma.home_margin({"h": home}, "h", "a", TIP) == pytest.approx(6.5)
    assert vma.home_margin({"a": away}, "h", "a", TIP) == pytest.approx(7.5)    # away -7.5 -> home +7.5
    assert vma.home_margin({"h": home, "a": away}, "h", "a", TIP) == pytest.approx(7.0)
    assert vma.home_margin({"h": home}, "h", "a", None) is None
    assert vma.home_margin({}, "h", "a", TIP) is None


def test_spread_ladders_keeps_only_full_game_over_strikes():
    markets = {
        "A-ND6": {"market": "spreads", "line": 5.5, "side": "over", "player": "Notre Dame", "points": [1]},
        "A-ND9": {"market": "spreads", "line": "8.5", "side": "over", "player": "Notre Dame", "points": []},
        "B-TOT": {"market": "totals", "line": 140.5, "side": "over", "player": None, "points": []},
        "C-ML": {"market": "h2h", "line": None, "player": "Notre Dame", "points": []},
        "D-PM": {"market": "spreads", "line": 21.5, "side": None, "player": None, "points": []},
    }
    out = vma.spread_ladders(markets, _key)
    assert sorted(out) == ["notre dame"]
    assert sorted(s for s, _p in out["notre dame"]) == [5.5, 8.5]


def test_ladders_for_reads_the_venue_file_and_tolerates_absence(tmp_path, monkeypatch):
    from syndicate.features.shared import venue_daily_odds

    path = tmp_path / "kalshi__wncaab__2026_12_06.json"
    monkeypatch.setattr(venue_daily_odds, "daily_odds_path", lambda venue, sport, date: tmp_path / f"{venue}__{sport}__{date}.json")
    assert vma.ladders_for("wncaab", "2026_12_06", _key) == {}
    path.write_text(json.dumps({"markets": {"X": {"market": "spreads", "line": 5.5, "side": "over",
                                                  "player": "Notre Dame", "points": []}}}), encoding="utf-8")
    assert list(vma.ladders_for("wncaab", "2026_12_06", _key)) == ["notre dame"]
