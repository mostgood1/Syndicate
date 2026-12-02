"""scripts/soccer_live_finals.py: regulation scores from ESPN linescores, refusals by name, the grader interface."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "soccer_live_finals", Path(__file__).resolve().parents[1] / "scripts" / "soccer_live_finals.py")
slf = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(slf)


def _header(status, home, away, h_score, a_score, h_lines, a_lines, slug="usa.1"):
    def side(where, name, score, lines):
        return {"homeAway": where, "team": {"displayName": name}, "score": str(score),
                "linescores": [{"displayValue": str(x)} for x in lines]}
    return {"league": {"slug": slug}, "competitions": [{
        "date": "2026-11-29T04:00Z", "status": {"type": {"name": status}},
        "competitors": [side("home", home, h_score, h_lines), side("away", away, a_score, a_lines)]}]}


MATCH = {"date": "2026-11-28", "game_pk": "401933721", "home_team": "Portland Timbers", "away_team": "FC Dallas"}


def test_penalties_settle_on_ninety_minutes_not_the_shootout():
    # FC Dallas @ Portland 11-28 as ESPN reports it: H1 0-1, H2 2-1, ET 0-0 / 0-0, pens 3-5.
    h = _header("STATUS_FINAL_PEN", "Portland Timbers", "FC Dallas", 2, 2, [0, 2, 0, 0, 3], [1, 1, 0, 0, 5])
    row = slf.settle_match(MATCH, h)
    assert row["refused"] is None
    assert (row["ft_home"], row["ft_away"]) == (2, 2)
    assert (row["h1_home"], row["h1_away"]) == (0, 1)
    assert row["shootout"] and row["extra_time"]
    finals = slf.SoccerFinals([row])
    assert finals.score({"game_pk": "401933721", "segment": "full"}) == ((2.0, 2.0), None)
    assert finals.score({"game_pk": "401933721", "segment": "h2"}) == ((2.0, 1.0), None)
    # Joined by names when the flag carries no game_pk.
    assert finals.score({"date": "2026-11-28", "home_team": "portland timbers", "away_team": "FC Dallas",
                         "segment": "h1"}) == ((0.0, 1.0), None)


def test_extra_time_goals_are_not_counted_in_the_full_time_score():
    h = _header("STATUS_FINAL_AET", "Portland Timbers", "FC Dallas", 3, 2, [1, 1, 1, 0], [1, 1, 0, 0])
    row = slf.settle_match(MATCH, h)
    assert row["refused"] is None and (row["ft_home"], row["ft_away"]) == (2, 2)


def test_full_time_halves_must_add_up_to_the_score():
    h = _header("STATUS_FULL_TIME", "Portland Timbers", "FC Dallas", 3, 0, [1, 1], [0, 0])
    assert slf.settle_match(MATCH, h)["refused"] == slf.R_MISMATCH


def test_no_halves_is_refused_not_settled_on_score():
    h = _header("STATUS_FULL_TIME", "Portland Timbers", "FC Dallas", 1, 0, [], [])
    assert slf.settle_match(MATCH, h)["refused"] == slf.R_NO_HALVES


def test_unfinished_and_void_matches_are_refused():
    live = _header("STATUS_SECOND_HALF", "Portland Timbers", "FC Dallas", 1, 0, [1, 0], [0, 0])
    void = _header("STATUS_POSTPONED", "Portland Timbers", "FC Dallas", 0, 0, [], [])
    assert slf.settle_match(MATCH, live)["refused"] == slf.R_NOT_FINAL
    assert slf.settle_match(MATCH, void)["refused"] == slf.R_VOID


def test_swapped_sides_are_refused_never_flipped():
    h = _header("STATUS_FULL_TIME", "FC Dallas", "Portland Timbers", 1, 0, [1, 0], [0, 0])
    row = slf.settle_match(MATCH, h)
    assert row["refused"] == slf.R_SWAPPED
    assert slf.SoccerFinals([row]).score({"game_pk": "401933721", "segment": "full"}) == (None, slf.R_SWAPPED)


def test_a_derby_swap_is_caught_although_the_names_share_a_token():
    m = {**MATCH, "home_team": "Manchester United", "away_team": "Manchester City"}
    h = _header("STATUS_FULL_TIME", "Manchester City", "Manchester United", 1, 0, [1, 0], [0, 0], slug="eng.1")
    assert slf.settle_match(m, h)["refused"] == slf.R_SWAPPED


def test_aliases_found_on_the_fleet_run_match():
    for a, b in (("1. FC Köln", "FC Cologne"), ("Hamburger SV", "Hamburg SV"), ("Los Angeles FC", "LAFC"),
                 ("Rennes", "Stade Rennais"), ("St. Louis City SC", "St. Louis CITY SC")):
        assert slf.names_match(a, b), (a, b)
    assert not slf.names_match("Real Madrid", "Real Sociedad")


def test_unknown_match_and_segment_are_named():
    finals = slf.SoccerFinals([])
    assert finals.score({"game_pk": "1", "segment": "full"}) == (None, slf.R_UNKNOWN)
    h = _header("STATUS_FULL_TIME", "Portland Timbers", "FC Dallas", 1, 0, [1, 0], [0, 0])
    finals = slf.SoccerFinals([slf.settle_match(MATCH, h)])
    assert finals.score({"game_pk": "401933721", "segment": "q1"}) == (None, slf.R_SEGMENT)


KEY = {"kickoff": "2026-11-28T15:00:23Z", "halftime": "2026-11-28T15:46:49Z",
       "second_half": "2026-11-28T16:02:37Z", "end_regulation": "2026-11-28T16:50:49Z"}


def test_progress_follows_espn_wall_clocks():
    # Leeds v Coventry 11-28, ESPN keyEvents wall clocks.
    assert slf.match_progress(KEY, "2026-11-28T14:59:00Z") == (None, None, None)
    pf, per, minute = slf.match_progress(KEY, "2026-11-28T15:30:23Z")
    assert per == 1 and round(minute) == 30 and round(pf, 3) == round(30 / 90, 3)
    assert slf.match_progress(KEY, "2026-11-28T15:55:00Z") == (0.5, 1, 45.0)   # the break
    pf, per, minute = slf.match_progress(KEY, "2026-11-28T16:32:37Z")
    assert per == 2 and round(minute) == 75 and round(pf, 3) == round(75 / 90, 3)
    assert slf.match_progress(KEY, "2026-11-28T16:49:00Z")[0] == 1.0          # second-half stoppage
    assert slf.match_progress(KEY, "2026-11-28T17:10:00Z") == (1.0, 2, 90.0)  # after regulation


def test_key_times_fall_back_to_the_scheduled_kickoff_and_say_so():
    times, src = slf.fill_key_times({}, "2026-11-28T19:45Z")
    assert src == "scheduled_kickoff_estimate"
    assert slf.match_progress(times, "2026-11-28T20:15:00Z")[1] == 1
    assert slf.match_progress(times, "2026-11-28T21:17:00Z")[1] == 2
    assert slf.fill_key_times(KEY, None) == (KEY, "espn_key_events")
    assert slf.fill_key_times({"kickoff": KEY["kickoff"]}, None)[1] == "partly_estimated"


def test_progress_through_the_grader_interface():
    h = _header("STATUS_FULL_TIME", "Portland Timbers", "FC Dallas", 1, 0, [1, 0], [0, 0])
    h["_key_times"] = KEY
    finals = slf.SoccerFinals([slf.settle_match(MATCH, h)])
    pf, per, _m = finals.progress({"game_pk": "401933721", "recorded_at": "2026-11-28T16:32:37.5+00:00"})
    assert per == 2 and 0.83 < pf < 0.84
    assert finals.progress({"game_pk": "nope", "recorded_at": "2026-11-28T16:32:37Z"}) == (None, None, None)
