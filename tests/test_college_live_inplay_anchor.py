"""A college game no book priced before the tip is anchored on its first in-play lines (lane wncaab-inplay-anchor-build;
user 2026-11-28 "Test the in-play anchor", then "Build it").

Each in-play full-game home spread is backed out with the score and clock at the book's update time,
(-line - lead) / share of regulation left, and the anchor is the median of the game's first three. Tested against the
close on 79 WNCAAB games: median abs error 0.81 vs 2.46 for the raw sim
(`.syndicate/findings_2026-11-28_wncaab_inplay_anchor.md`). OFF unless the league is listed in
SYNDICATE_COLLEGE_LIVE_INPLAY_ANCHOR_LEAGUES: a betting change, loaded only in a betting-change window."""

from __future__ import annotations

import pytest

from syndicate.features.ncaab import live_resim as lr


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    # The lane-age gate judges lanes against the wall clock, and these carry fixed past times.
    monkeypatch.setenv("SYNDICATE_LIVE_GAMELINE_LANE_AGE_GATE", "off")
    monkeypatch.delenv(lr.INPLAY_ANCHOR_ENV, raising=False)


LEAGUE = "wncaab"
AWAY, HOME = "Army Black Knights", "Duke Blue Devils"
KEY = (lr._join_key(LEAGUE, HOME), lr._join_key(LEAGUE, AWAY))
REV = (KEY[1], KEY[0])
TIP = "2026-11-29T18:00:00Z"

# (wall clock, period, clock left, home, away). Women's: 4 x 600 s, so the share left is (3 - q + 1) * 600 + clock.
TIMELINE = (
    ("2026-11-29T18:00:00Z", 1, 600.0, 0, 0),     # 1.000
    ("2026-11-29T18:01:30Z", 1, 540.0, 2, 0),     # 0.975
    ("2026-11-29T18:03:00Z", 1, 480.0, 2, 3),     # 0.950
    ("2026-11-29T18:04:30Z", 1, 420.0, 4, 3),     # 0.925
    ("2026-11-29T18:20:00Z", 2, 600.0, 10, 5),    # 0.750
    ("2026-11-29T18:25:00Z", 2, 300.0, 14, 9),    # 0.625
    ("2026-11-29T18:45:00Z", 3, 300.0, 30, 22),   # 0.375
)


def _q(captured, updated, book, line):
    return (lr._utc(captured), lr._utc(updated) if updated else None, book, float(line))


QUOTES = [  # the three a priced-late game gets in its first minutes
    _q("2026-11-29T18:02:00Z", "2026-11-29T18:01:45Z", "betrivers", -8.5),    # 2-0 at 0.975: (8.5 - 2) / 0.975
    _q("2026-11-29T18:03:10Z", "2026-11-29T18:03:05Z", "draftkings", -7.5),   # 2-3 at 0.950: (7.5 + 1) / 0.950
    _q("2026-11-29T18:05:00Z", "2026-11-29T18:04:40Z", "betrivers", -9.5),    # 4-3 at 0.925: (9.5 - 1) / 0.925
]
BACKOUTS = [(8.5 - 2) / 0.975, (7.5 + 1) / 0.95, (9.5 - 1) / 0.925]


def _read(quotes, *, flip=False, timeline=TIMELINE, tip=TIP):
    return lr.inplay_anchor_margin(quotes, timeline, tip=lr._utc(tip), flip=flip, league=LEAGUE)


# ------------------------------------------------------------------------------------------- the switch

@pytest.mark.parametrize("raw,league,on", [
    (None, "wncaab", False), ("", "wncaab", False), ("1", "wncaab", False), ("on", "wncaab", False),
    ("wncaab", "wncaab", True), (" WNCAAB ", "wncaab", True), ("wncaab", "ncaab", False),
    ("ncaab+wncaab", "ncaab", True), ("ncaab, wncaab", "wncaab", True),
])
def test_off_unless_the_league_is_listed(raw, league, on):
    env = {} if raw is None else {lr.INPLAY_ANCHOR_ENV: raw}
    assert lr.inplay_anchor_enabled(league, env) is on


# ------------------------------------------------------------------------------------------- the quotes

def test_in_play_quotes_keep_the_book_update_time_and_drop_exchanges_and_other_markets():
    def row(book, line, seen, updated=None, **kw):
        base = {"bookmaker": book, "market": "spreads", "segment": "full", "selection": "home", "line": line,
                "snapshot_ts": seen, "home_team": HOME, "away_team": AWAY}
        if updated:
            base["book_updated_at"] = updated
        return {**base, **kw}

    rows = [
        row("draftkings", -7.5, "2026-11-29T18:03:10Z", "2026-11-29T18:03:05Z"),
        row("betrivers", -8.5, "2026-11-29T18:02:00Z", "2026-11-29T18:01:45Z"),
        row("kalshi", -6.5, "2026-11-29T18:02:30Z"),                                # a strike ladder, not a spread
        row("Polymarket", -6.5, "2026-11-29T18:02:31Z"),
        row("bovada", 7.5, "2026-11-29T18:02:40Z", selection="away"),
        row("bovada", -3.5, "2026-11-29T18:02:40Z", segment="h1"),
        row("bovada", 141.5, "2026-11-29T18:02:40Z", market="totals", selection="over"),
        row("fanduel", None, "2026-11-29T18:02:40Z"),
    ]
    out = lr.inplay_home_spread_quotes(LEAGUE, "2026-11-29", rows=rows)
    assert list(out) == [KEY]
    assert out[KEY] == [QUOTES[0], QUOTES[1]], "capture order, update times kept"


# ------------------------------------------------------------------------------------------- the back-out

def test_the_anchor_is_the_median_back_out_of_the_first_three():
    read = _read(QUOTES)
    assert isinstance(read, lr.InplayAnchorRead)
    assert read.home_margin == pytest.approx(sorted(BACKOUTS)[1])
    assert read.books == 2 and read.min_remaining_fraction == pytest.approx(0.925)
    # A fourth quote never votes: the first three are the anchor.
    assert _read(QUOTES + [_q("2026-11-29T18:06:00Z", "2026-11-29T18:05:50Z", "bovada", -30.0)]) == read


def test_the_quotes_home_is_flipped_onto_the_live_home_side():
    flipped = [(c, u, b, -line) for c, u, b, line in QUOTES]
    assert _read(flipped, flip=True) == _read(QUOTES)


def test_one_sign_flipped_quote_is_absorbed():
    """Minnesota @ Missouri St 11-26: BetRivers' first in-play home line flipped sign, 32.7 pts off on its own."""
    at = ("2026-11-29T18:00:10Z", "2026-11-29T18:00:20Z", "2026-11-29T18:00:30Z")
    quotes = [_q(t, t, book, line) for t, book, line in zip(at, ("draftkings", "betrivers", "betrivers"),
                                                             (18.0, -15.2, 15.6))]
    assert _read(quotes).home_margin == pytest.approx(-15.6)


def test_a_late_captured_pregame_line_and_an_untimed_row_inside_the_first_minute_do_not_count():
    early = [
        _q("2026-11-29T18:00:30Z", "2026-11-29T17:58:00Z", "fanduel", -30.0),   # pregame line, captured after the tip
        _q("2026-11-29T18:00:40Z", None, "bovada", -30.0),                        # no update time, inside the grace
    ]
    assert _read(early + QUOTES) == _read(QUOTES)
    # From a minute after the tip an untimed row counts, at its capture time (0-0 at 1.0 of regulation left).
    untimed = [_q("2026-11-29T18:01:10Z", None, "bovada", -6.0)] + QUOTES
    assert _read(untimed).home_margin == pytest.approx(sorted([6.0] + BACKOUTS[:2])[1])


def test_too_few_quotes_late_quotes_and_unknowns_refuse():
    assert _read(QUOTES[:2]) == "2 of 3 in-play quotes"
    late = QUOTES[:2] + [_q("2026-11-29T18:25:40Z", "2026-11-29T18:25:30Z", "betrivers", -9.5)]   # at 0.625
    assert _read(late) == "an in-play quote at 0.62 of regulation left (needs 0.75)"
    at_floor = QUOTES[:2] + [_q("2026-11-29T18:21:00Z", "2026-11-29T18:20:30Z", "betrivers", -12.5)]  # at 0.75
    assert isinstance(_read(at_floor), lr.InplayAnchorRead)
    third_quarter = QUOTES[:2] + [_q("2026-11-29T18:46:00Z", "2026-11-29T18:45:00Z", "betrivers", -9.5)]
    assert _read(third_quarter) == "2 of 3 in-play quotes", "a quote with under half of regulation left never votes"
    assert _read(QUOTES, tip="") == "no tip time"
    assert _read(QUOTES, timeline=()) == "no timed plays"


def test_a_quote_newer_than_the_play_log_waits_instead_of_using_a_stale_score():
    short = TIMELINE[:4]   # the summary's plays end at 18:04:30; the third quote is at 18:04:40
    assert _read(QUOTES, timeline=short) == "waiting for plays: 2 of 3 in-play quotes timed"


def test_the_resume_records_the_play_timeline():
    class _Ev:
        def __init__(self, wall, period, clock, home, away):
            self.wallclock, self.period, self.clock_left, self.home_score, self.away_score = wall, period, clock, home, away

    events = [_Ev("T0", 1, 600.0, 0, 0), _Ev("", 1, 590.0, 0, 0), _Ev("T2", 1, 580.0, None, None), _Ev("T3", 1, 570.0, 2, 0)]
    assert lr.play_score_timeline(events) == (("T0", 1, 600.0, 0, 0), ("T3", 1, 570.0, 2, 0))
    facts = lr.ResumeFacts("1", "10", "20", 0, 0, 1, 600.0, None, 0, "t", score_timeline=TIMELINE)
    assert facts == lr.ResumeFacts("1", "10", "20", 0, 0, 1, 600.0, None, 0, "t"), "not part of equality"
    assert "score_timeline" not in repr(facts)


# ------------------------------------------------------------------------------------------- the anchor

def _facts(**kw):
    return lr.ResumeFacts("401", "10", "20", 14, 9, 2, 300.0, "home", 50, "t", tip_wallclock=TIP,
                          score_timeline=TIMELINE, **kw)


NAMES = {"home": HOME, "away": AWAY}
SIMS = {"401": (5.0, "10")}


def _close(margin, books=2):
    return [(lr._utc("2026-11-29T17:30:00Z"), f"b{i}", -float(margin), lr._utc(TIP)) for i in range(books)]


def test_off_the_anchor_refuses_exactly_as_before():
    r = lr.margin_anchor_for(_facts(), NAMES, league=LEAGUE, market={}, sims=SIMS)
    assert r == lr.NcaabResimRefusal("no_margin_anchor", "no closing full-game spread in the quote log")


def test_on_a_game_with_no_close_is_anchored_on_its_in_play_lines():
    a = lr.margin_anchor_for(_facts(), NAMES, league=LEAGUE, market={}, sims=SIMS, inplay={KEY: QUOTES})
    assert isinstance(a, lr.MarginAnchor) and a.source == lr.INPLAY_ANCHOR_SOURCE
    assert a.market_home_margin == pytest.approx(sorted(BACKOUTS)[1]) and a.sim_home_margin == 5.0
    d = a.as_dict()
    assert d["source"] == "inplay_first3+pregame_sim" and d["inplayMinRemainingFraction"] == 0.925
    assert d["offset"] == round(sorted(BACKOUTS)[1] - 5.0, 2)
    # The neutral-site case: the odds feed keyed the game the other way round.
    flipped = [(c, u, b, -line) for c, u, b, line in QUOTES]
    b = lr.margin_anchor_for(_facts(), NAMES, league=LEAGUE, market={}, sims=SIMS, inplay={REV: flipped})
    assert b == a


def test_a_close_still_wins_and_its_anchor_is_unchanged():
    a = lr.margin_anchor_for(_facts(), NAMES, league=LEAGUE, market={KEY: _close(7.0)}, sims=SIMS, inplay={KEY: QUOTES})
    assert (a.market_home_margin, a.books, a.source) == (7.0, 2, "book_quotes_close")
    assert a.as_dict() == {"marketHomeMargin": 7.0, "simHomeMargin": 5.0, "offset": 2.0, "books": 2,
                           "source": "book_quotes_close+pregame_sim"}


def test_on_a_game_short_of_three_in_play_quotes_still_refuses_by_name():
    r = lr.margin_anchor_for(_facts(), NAMES, league=LEAGUE, market={}, sims=SIMS, inplay={KEY: QUOTES[:2]})
    assert r.reason == "no_margin_anchor"
    assert r.detail == "no closing full-game spread in the quote log; in-play: 2 of 3 in-play quotes"
    r = lr.margin_anchor_for(_facts(), NAMES, league=LEAGUE, market={}, sims=SIMS, inplay={})
    assert r.detail.endswith("in-play: no in-play full-game spread")
    r = lr.margin_anchor_for(_facts(), NAMES, league=LEAGUE, market={}, sims={}, inplay={KEY: QUOTES})
    assert r.detail == "no pregame sim margin for this game"


# ------------------------------------------------------------------------------------------- off != on, end to end

def _result(margins):
    hist = {}
    for m in margins:
        hist[str(m)] = hist.get(str(m), 0) + 1
    n = len(margins)
    return {"sims_run": n, "home_win_prob": sum(1 for m in margins if m > 0) / n, "total_mean": 140.0,
            "home_margin_mean": sum(margins) / n, "total_dist": {"140": n}, "margin_dist": hist, "segments": {}}


def _snapshot(monkeypatch, *, league=LEAGUE):
    events = [{"event_id": "401", "status_state": "in"}]
    monkeypatch.setenv("SYNDICATE_COLLEGE_LIVE_MARGIN_ANCHOR", "1")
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

    def inplay_sources(lg, d, clock=None):
        reads.append((lg, d))
        return {KEY: QUOTES}

    monkeypatch.setattr(lr, "_inplay_sources", inplay_sources)
    simmed = []
    margins = [m for m in range(-5, 20) for _ in range(8)]
    monkeypatch.setattr(lr, "resim_live_game", lambda inputs, gs, **kw: simmed.append(1) or _result(margins))
    lr._ROTATION_CURSOR.clear()
    lr._ANCHOR_CACHE.clear()
    snap = lr.build_live_lens_snapshot("2026-11-29", previous={}, dirs=[], budget_seconds=240.0, league=league,
                                       d1_ids=frozenset(), fetch_scoreboard=lambda *a: {},
                                       fetch_summary=lambda lg, eid: {"id": eid})
    return snap, simmed, reads


def test_off_the_game_is_refused_before_it_is_simmed_and_the_quotes_are_never_read(monkeypatch):
    snap, simmed, reads = _snapshot(monkeypatch)
    lane = snap["games"][0]["gameLens"][0]
    assert lane["liveResimRefusal"] == "no_margin_anchor" and "modelHomeWinProb" not in lane
    assert lane["liveResimRefusalDetail"] == "no closing full-game spread in the quote log"
    assert not simmed and not reads and "inplayMarginAnchor" not in snap


def test_on_the_same_game_is_simmed_and_priced_off_its_in_play_anchor(monkeypatch):
    monkeypatch.setenv(lr.INPLAY_ANCHOR_ENV, "wncaab")
    snap, simmed, reads = _snapshot(monkeypatch)
    assert snap["inplayMarginAnchor"] == "on" and len(simmed) == 1 and reads == [(LEAGUE, "2026-11-29")]
    lane = snap["games"][0]["gameLens"][0]
    anchor = lane["projection"]["marginAnchor"]
    assert anchor["source"] == "inplay_first3+pregame_sim"
    assert anchor["offset"] == round(sorted(BACKOUTS)[1] - 5.0, 2)
    # Q2 5:00 left: 1500 / 2400 of regulation remains, so that share of the pregame gap is applied.
    assert anchor["remainingFraction"] == pytest.approx(1500 / 2400, abs=1e-4)
    assert lane["projection"]["homeMargin"] != pytest.approx(lane["projection"]["rawHomeMargin"])


def test_listing_the_womens_league_leaves_the_mens_off(monkeypatch):
    monkeypatch.setenv(lr.INPLAY_ANCHOR_ENV, "wncaab")
    snap, simmed, reads = _snapshot(monkeypatch, league="ncaab")
    assert "inplayMarginAnchor" not in snap and not simmed and not reads
