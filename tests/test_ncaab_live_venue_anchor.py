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


# ------------------------------------------------------------------------------------------- the live re-sim

from syndicate.features.ncaab import live_resim as lr  # noqa: E402

LG = "wncaab"
AWAY, HOME = "Army Black Knights", "Duke Blue Devils"
HKEY, AKEY = lr._join_key(LG, HOME), lr._join_key(LG, AWAY)
LTIP = "2026-11-29T18:00:00Z"
LADDER = [(5.5, [_pt("2026-11-29T17:30:00Z", 0.58, 0.62), _pt("2026-11-29T18:10:00Z", 0.05, 0.07)]),
          (7.5, [_pt("2026-11-29T17:30:00Z", 0.38, 0.42)])]          # home by 6.5 before the tip
VENUE = {HKEY: LADDER}
SIMS = {"401": (5.0, "10")}
NAMES = {"home": HOME, "away": AWAY}


def _facts():
    return lr.ResumeFacts("401", "10", "20", 14, 9, 2, 300.0, "home", 50, "t", tip_wallclock=LTIP)


def _close(margin):
    return [(lr._utc("2026-11-29T17:30:00Z"), f"b{i}", -float(margin), lr._utc(LTIP)) for i in range(2)]


def test_margin_anchor_off_refuses_exactly_as_before():
    r = lr.margin_anchor_for(_facts(), NAMES, league=LG, market={}, sims=SIMS)
    assert r == lr.NcaabResimRefusal("no_margin_anchor", "no closing full-game spread in the quote log")


def test_margin_anchor_on_uses_the_pre_tip_ladder_when_no_book_closed():
    a = lr.margin_anchor_for(_facts(), NAMES, league=LG, market={}, sims=SIMS, venue=VENUE)
    assert isinstance(a, lr.MarginAnchor) and a.source == vma.SOURCE and a.books == 1
    assert a.market_home_margin == pytest.approx(6.5) and a.offset == pytest.approx(1.5)
    assert a.as_dict()["source"] == "kalshi_ladder_pretip+pregame_sim"
    # Only the away side's ladder: negated onto the home side.
    away = {AKEY: [(-7.5, LADDER[0][1]), (-5.5, LADDER[1][1])]}
    b = lr.margin_anchor_for(_facts(), NAMES, league=LG, market={}, sims=SIMS, venue=away)
    assert b.market_home_margin == pytest.approx(6.5)   # away by -6.5 -> home by 6.5


def test_a_book_close_still_wins_over_the_ladder():
    a = lr.margin_anchor_for(_facts(), NAMES, league=LG, market={(HKEY, AKEY): _close(7.0)}, sims=SIMS, venue=VENUE)
    assert (a.market_home_margin, a.source) == (7.0, "book_quotes_close")


def test_an_unusable_ladder_falls_through_to_the_old_refusal():
    r = lr.margin_anchor_for(_facts(), NAMES, league=LG, market={}, sims=SIMS, venue={})
    assert r == lr.NcaabResimRefusal("no_margin_anchor", "no closing full-game spread in the quote log")


def _result(margins):
    hist = {}
    for m in margins:
        hist[str(m)] = hist.get(str(m), 0) + 1
    n = len(margins)
    return {"sims_run": n, "home_win_prob": sum(1 for m in margins if m > 0) / n, "total_mean": 140.0,
            "home_margin_mean": sum(margins) / n, "total_dist": {"140": n}, "margin_dist": hist, "segments": {}}


def _snapshot(monkeypatch, *, league=LG):
    events = [{"event_id": "401", "status_state": "in"}]
    monkeypatch.setenv("SYNDICATE_LIVE_GAMELINE_LANE_AGE_GATE", "off")
    monkeypatch.setenv("SYNDICATE_COLLEGE_LIVE_MARGIN_ANCHOR", "1")
    monkeypatch.delenv(lr.INPLAY_ANCHOR_ENV, raising=False)
    monkeypatch.setattr("syndicate.features.shared.request_path_guard.refuse_if_compute_in_request_path", lambda *_: None)
    monkeypatch.setattr("syndicate.features.shared.basketball_pbp.scoreboard_events", lambda sb: events)
    monkeypatch.setattr(lr, "load_player_priors", lambda *a, **k: lr.NcaabResimRefusal("no_player_priors"))
    monkeypatch.setattr(lr, "odds_team_names", lambda *a, **k: {})
    monkeypatch.setattr(lr, "_espn_names", lambda s: {"home": HOME, "away": AWAY, "home_id": "10", "away_id": "20"})
    monkeypatch.setattr(lr, "resume_from_summary", lambda s, **k: (None, None, _facts()))
    monkeypatch.setattr(lr, "build_engine_inputs", lambda *a, **k: {"home_players": None, "away_players": None})
    monkeypatch.setattr("syndicate.features.nba.live_resim.map_state_names", lambda gs, h, a: (gs, {}))
    monkeypatch.setattr(lr, "_anchor_sources", lambda lg, d, clock=None: ({}, SIMS))
    reads = []

    def venue_sources(lg, d, clock=None):
        reads.append((lg, d))
        return VENUE

    monkeypatch.setattr(lr, "_venue_sources", venue_sources)
    simmed = []
    margins = [m for m in range(-5, 20) for _ in range(8)]
    monkeypatch.setattr(lr, "resim_live_game", lambda inputs, gs, **kw: simmed.append(1) or _result(margins))
    lr._ROTATION_CURSOR.clear()
    lr._ANCHOR_CACHE.clear()
    snap = lr.build_live_lens_snapshot("2026-11-29", previous={}, dirs=[], budget_seconds=240.0, league=league,
                                       d1_ids=frozenset(), fetch_scoreboard=lambda *a: {},
                                       fetch_summary=lambda lg, eid: {"id": eid})
    lr._ANCHOR_CACHE.clear()
    return snap, simmed, reads


def test_off_the_game_is_refused_before_it_is_simmed_and_the_ladders_are_never_read(monkeypatch):
    monkeypatch.delenv(vma.ENV, raising=False)
    snap, simmed, reads = _snapshot(monkeypatch)
    lane = snap["games"][0]["gameLens"][0]
    assert lane["liveResimRefusal"] == "no_margin_anchor" and "modelHomeWinProb" not in lane
    assert not simmed and not reads


def test_on_the_same_game_is_simmed_and_priced_off_the_ladder(monkeypatch):
    monkeypatch.setenv(vma.ENV, "wncaab")
    snap, simmed, reads = _snapshot(monkeypatch)
    assert len(simmed) == 1 and reads == [(LG, "2026-11-29")]
    lane = snap["games"][0]["gameLens"][0]
    anchor = lane["projection"]["marginAnchor"]
    assert anchor["source"] == "kalshi_ladder_pretip+pregame_sim" and anchor["offset"] == 1.5
    assert lane["projection"]["homeMargin"] != pytest.approx(lane["projection"]["rawHomeMargin"])


def test_listing_the_womens_league_leaves_the_mens_off(monkeypatch):
    monkeypatch.setenv(vma.ENV, "wncaab")
    snap, simmed, reads = _snapshot(monkeypatch, league="ncaab")
    assert not simmed and not reads
