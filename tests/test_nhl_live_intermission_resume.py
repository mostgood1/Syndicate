"""The NHL live re-sim's intermission resume and tick budget (lane nhl-live-lane-flicker, rail monitor I-30).

WHY. A live NHL game had a model in one board build and not the next. Measured from `live_evidence/nhl` over 14
slates (11-13..11-28): the `pregame_only` lanes between the `live_resim` ones were this producer's OWN refusals,
`in_intermission` (18-22% of live game-minutes on busy slates) and `budget_exhausted` (5-16%), not a second
writer. Both fixes sit behind default-off switches because they are betting changes:

  * `SYNDICATE_NHL_LIVE_INTERMISSION_RESUME` (absent = refuse, as before): an intermission after P1 / P2 resumes
    at the start of the next period;
  * `SYNDICATE_NHL_LIVE_RESIM_BUDGET_SECONDS` (absent = 25 s, as before).

REACHABILITY FIRST (`model_engine_standard` §4.3): every switch is shown to change the published lane (`off != on`)
through `build_live_lens_snapshot`, the entrypoint the live-lens loop calls, before any property of `on` is
asserted.

The intermission row is the REAL `/v1/score` shape, captured from the public scoreboard 2026-11-29 19:50:27Z
(MIN @ CHI, 2026020428): during the first intermission `periodDescriptor.number` is 1 -- the period just played --
and `clock.timeRemaining` is the intermission countdown.
"""

from __future__ import annotations

import copy

import pytest

from syndicate.features.nhl import live_resim as LR

DATE = "2026-11-29"

# Captured 2026-11-29 19:50:27Z from api-web.nhle.com/v1/score/2026-11-29 (trimmed to the fields the reader uses).
REAL_FIRST_INTERMISSION_ROW = {
    "id": 2026020428,
    "season": 20262027,
    "gameType": 2,
    "gameState": "LIVE",
    "startTimeUTC": "2026-11-29T19:00:00Z",
    "periodDescriptor": {"number": 1, "periodType": "REG", "maxRegulationPeriods": 3},
    "clock": {"timeRemaining": "16:27", "secondsRemaining": 987, "running": False, "inIntermission": True},
    "homeTeam": {"id": 16, "name": {"default": "Blackhawks"}, "abbrev": "CHI", "score": 2, "sog": 14},
    "awayTeam": {"id": 30, "name": {"default": "Wild"}, "abbrev": "MIN", "score": 1, "sog": 10},
}


def _row(pk: int, *, period: int = 2, clock: str = "10:00", intermission: bool = False,
         home_score: int = 1, away_score: int = 1, period_type: str = "REG") -> dict:
    return {
        "id": pk,
        "gameState": "LIVE",
        "periodDescriptor": {"number": period, "periodType": period_type},
        "clock": {"timeRemaining": clock, "inIntermission": intermission},
        "homeTeam": {"id": 10, "name": {"default": f"Home {pk}"}, "score": home_score},
        "awayTeam": {"id": 9, "name": {"default": f"Away {pk}"}, "score": away_score},
    }


class _Team:
    def __init__(self, name):
        self.name = name
        self.shots_per_60 = 30.0
        self.goals_per_60 = 3.0
        self.faceoff_win_pct = 0.5
        self.special_teams = {}


class _P:
    def __init__(self, pid, pos, slot):
        self.player_id, self.position, self.line_slot = pid, pos, slot

    def roster_row(self):
        return {"player_id": self.player_id, "full_name": f"P{self.player_id}", "position": self.position,
                "proj_toi": 15.0}

    def lineup_row(self):
        return {"player_id": self.player_id, "line_slot": self.line_slot}


def _players(base):
    out = [_P(base + line * 3 + k, "F", f"L{line + 1}") for line in range(4) for k in range(3)]
    out += [_P(base + 100 + pair * 2 + k, "D", f"D{pair + 1}") for pair in range(3) for k in range(2)]
    out.append(_P(base + 200, "G", None))
    return tuple(out)


class _Features:
    def __init__(self, pk):
        self.game_pk = str(pk)
        self.home, self.away = _Team("H"), _Team("A")
        self.home_players, self.away_players = _players(1000), _players(2000)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv(LR.LIVE_INTERMISSION_RESUME_ENV, raising=False)
    monkeypatch.delenv(LR.LIVE_RESIM_BUDGET_ENV, raising=False)
    LR._INTERMISSION_MEMO.clear()
    yield
    LR._INTERMISSION_MEMO.clear()


class _FakeClock:
    """`time` for the module under test: each stub re-sim costs `cost` seconds of a clock no test waits on."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


def _stub_resim(clock, cost, calls):
    def resim(features, state, *, sims=LR._DEFAULT_SIMS, **_):
        calls.append((state.game_pk, state.period, state.clock_seconds))
        clock.now += cost
        return {"home_win_prob": 0.5, "sims_run": sims, "home_margin_mean": 0.0, "total_mean": 5.5}
    return resim


def _lane(snapshot, i=0):
    return snapshot["games"][i]["gameLens"][0]


# --- the switches -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    (None, False), ("", False), ("off", False), ("0", False), ("onn", False), ("enabled", False),
    ("on", True), ("ON", True), ("1", True), ("true", True), ("yes", True),
])
def test_intermission_resume_is_on_only_for_an_explicit_on(raw, expected):
    env = {} if raw is None else {LR.LIVE_INTERMISSION_RESUME_ENV: raw}
    assert LR.live_intermission_resume_enabled(env) is expected


@pytest.mark.parametrize("raw,expected", [
    (None, 25.0), ("", 25.0), ("abc", 25.0), ("0", 25.0), ("-5", 25.0), ("nan", 25.0), ("inf", 25.0),
    ("60", 60.0), ("45.5", 45.5), ("500", 120.0),
])
def test_the_budget_reads_a_positive_finite_number_capped_at_120(raw, expected):
    env = {} if raw is None else {LR.LIVE_RESIM_BUDGET_ENV: raw}
    assert LR.live_resim_budget_seconds(env) == expected


# --- off is today ---------------------------------------------------------------------------------------------

def test_off_the_real_intermission_row_refuses_in_intermission_as_before():
    out = LR.live_state_from_score_row(REAL_FIRST_INTERMISSION_ROW)
    assert isinstance(out, LR.NhlResimRefusal) and out.reason == "in_intermission"


def test_off_the_snapshot_carries_no_new_keys_and_keeps_the_budget_at_25(monkeypatch):
    clock, calls = _FakeClock(), []
    monkeypatch.setattr(LR, "time", clock)
    monkeypatch.setattr(LR, "resim_live_game", _stub_resim(clock, 1.0, calls))
    rows = [REAL_FIRST_INTERMISSION_ROW, _row(2026020500)]
    snap = LR.build_live_lens_snapshot(DATE, sims=5, score_rows=rows,
                                       slate_features=[_Features(2026020428), _Features(2026020500)])
    assert snap["budgetSeconds"] == 25.0
    assert "intermissionResume" not in snap["coverage"]
    assert _lane(snap, 0)["liveResimRefusal"] == "in_intermission"
    assert _lane(snap, 1)["source"] == LR.LIVE_RESIM_LENS_SOURCE and "liveIntermission" not in _lane(snap, 1)
    assert calls == [("2026020500", 2, 600)]          # the intermission game is never simmed


# --- on: reachability, then the state it resumes at -------------------------------------------------------------

def test_on_the_real_first_intermission_resumes_at_the_start_of_period_two(monkeypatch):
    monkeypatch.setenv(LR.LIVE_INTERMISSION_RESUME_ENV, "on")
    state = LR.live_state_from_score_row(REAL_FIRST_INTERMISSION_ROW)
    assert isinstance(state, LR.NhlLiveGameState), state
    # The countdown (16:27) is never read as game time: P2 with a full clock, the score as it stands.
    assert (state.period, state.clock_seconds, state.intermission_after_period) == (2, 1200, 1)
    assert (state.home_score, state.away_score) == (2, 1)


def test_on_a_second_intermission_resumes_at_the_start_of_period_three(monkeypatch):
    monkeypatch.setenv(LR.LIVE_INTERMISSION_RESUME_ENV, "on")
    state = LR.live_state_from_score_row(_row(1, period=2, clock="17:00", intermission=True))
    assert (state.period, state.clock_seconds, state.intermission_after_period) == (3, 1200, 2)


@pytest.mark.parametrize("period,period_type", [(3, "REG"), (4, "OT"), (1, "OT")])
def test_on_an_intermission_after_regulation_or_outside_it_still_refuses(monkeypatch, period, period_type):
    monkeypatch.setenv(LR.LIVE_INTERMISSION_RESUME_ENV, "on")
    out = LR.live_state_from_score_row(_row(1, period=period, intermission=True, period_type=period_type))
    assert isinstance(out, LR.NhlResimRefusal) and out.reason == "in_intermission"


def test_off_differs_from_on_through_the_entrypoint_the_loop_calls(monkeypatch):
    """Reachability: the REAL engine, the REAL intermission row, the snapshot builder -- off refuses, on prices."""
    kwargs = dict(sims=5, score_rows=[REAL_FIRST_INTERMISSION_ROW], slate_features=[_Features(2026020428)])
    off = LR.build_live_lens_snapshot(DATE, **kwargs)
    monkeypatch.setenv(LR.LIVE_INTERMISSION_RESUME_ENV, "on")
    on = LR.build_live_lens_snapshot(DATE, **kwargs)
    assert _lane(off)["source"] == LR.PREGAME_LENS_SOURCE and "modelHomeWinProb" not in _lane(off)
    lane = _lane(on)
    assert lane["source"] == LR.LIVE_RESIM_LENS_SOURCE and lane["simsRun"] == 5
    assert lane["liveIntermission"] == {"afterPeriod": 1, "resumedAtPeriod": 2, "reused": False}
    assert (lane["projection"]["period"], lane["projection"]["clockSeconds"]) == (2, 1200)
    assert on["coverage"]["intermissionResume"] == {"resumed": 1, "reused": 0}
    assert LR.validate_live_lens_snapshot(on)


def test_on_the_intermission_number_is_exactly_the_start_of_the_next_period(monkeypatch):
    """The lane is the re-sim of (P2 20:00, 2-1): the same number `resim_live_game` gives that state directly."""
    monkeypatch.setenv(LR.LIVE_INTERMISSION_RESUME_ENV, "on")
    feats = _Features(2026020428)
    snap = LR.build_live_lens_snapshot(DATE, sims=20, score_rows=[REAL_FIRST_INTERMISSION_ROW], slate_features=[feats])
    direct = LR.resim_live_game(feats, LR.NhlLiveGameState(
        game_pk="2026020428", home_name="Chicago Blackhawks", away_name="Minnesota Wild",
        home_score=2, away_score=1, period=2, clock_seconds=1200, as_of="t"), sims=20)
    assert _lane(snap)["modelHomeWinProb"] == direct["home_win_prob"]


# --- on: games in play keep their claim on the budget ------------------------------------------------------------

def test_on_games_in_play_are_simmed_before_intermission_games_and_published_in_scoreboard_order(monkeypatch):
    clock, calls = _FakeClock(), []
    monkeypatch.setattr(LR, "time", clock)
    monkeypatch.setattr(LR, "resim_live_game", _stub_resim(clock, 10.0, calls))
    monkeypatch.setenv(LR.LIVE_INTERMISSION_RESUME_ENV, "on")
    rows = [_row(1, period=1, clock="15:00", intermission=True), _row(2, period=2, clock="08:00")]
    snap = LR.build_live_lens_snapshot(DATE, sims=5, budget_seconds=5.0, score_rows=rows,
                                       slate_features=[_Features(1), _Features(2)])
    # Room for one sim: the game in play gets it although it is second on the scoreboard ...
    assert calls == [("2", 2, 480)]
    assert _lane(snap, 1)["source"] == LR.LIVE_RESIM_LENS_SOURCE
    assert _lane(snap, 0)["liveResimRefusal"] == "budget_exhausted"
    # ... and the snapshot keeps the scoreboard's order (`_attach_live_player_stats` zips rows with games).
    assert [g["gameLens"][0].get("liveResimRefusal") for g in snap["games"]] == ["budget_exhausted", None]


def test_off_the_same_budget_goes_in_scoreboard_order_as_before(monkeypatch):
    clock, calls = _FakeClock(), []
    monkeypatch.setattr(LR, "time", clock)
    monkeypatch.setattr(LR, "resim_live_game", _stub_resim(clock, 10.0, calls))
    rows = [_row(1, period=2, clock="15:00"), _row(2, period=2, clock="08:00")]
    snap = LR.build_live_lens_snapshot(DATE, sims=5, budget_seconds=5.0, score_rows=rows,
                                       slate_features=[_Features(1), _Features(2)])
    assert calls == [("1", 2, 900)]
    assert _lane(snap, 1)["liveResimRefusal"] == "budget_exhausted"


# --- on: a frozen intermission is simmed once ----------------------------------------------------------------------

def test_on_a_frozen_intermission_is_simmed_once_and_reused(monkeypatch):
    clock, calls = _FakeClock(), []
    monkeypatch.setattr(LR, "time", clock)
    monkeypatch.setattr(LR, "resim_live_game", _stub_resim(clock, 1.0, calls))
    monkeypatch.setenv(LR.LIVE_INTERMISSION_RESUME_ENV, "on")
    kwargs = dict(sims=5, score_rows=[REAL_FIRST_INTERMISSION_ROW], slate_features=[_Features(2026020428)])
    first = LR.build_live_lens_snapshot(DATE, **kwargs)
    clock.now += 90.0
    second = LR.build_live_lens_snapshot(DATE, **kwargs)
    assert len(calls) == 1
    assert _lane(first)["liveIntermission"]["reused"] is False
    assert _lane(second)["liveIntermission"]["reused"] is True
    assert _lane(second)["modelHomeWinProb"] == _lane(first)["modelHomeWinProb"]
    assert second["coverage"]["intermissionResume"] == {"resumed": 0, "reused": 1}


def test_on_the_memo_is_keyed_on_the_state_and_the_inputs(monkeypatch):
    clock, calls = _FakeClock(), []
    monkeypatch.setattr(LR, "time", clock)
    monkeypatch.setattr(LR, "resim_live_game", _stub_resim(clock, 1.0, calls))
    monkeypatch.setenv(LR.LIVE_INTERMISSION_RESUME_ENV, "on")
    feats = _Features(2026020428)
    LR.build_live_lens_snapshot(DATE, sims=5, score_rows=[REAL_FIRST_INTERMISSION_ROW], slate_features=[feats])
    scored = copy.deepcopy(REAL_FIRST_INTERMISSION_ROW)
    scored["homeTeam"]["score"] = 3                       # a different state is a different number
    LR.build_live_lens_snapshot(DATE, sims=5, score_rows=[scored], slate_features=[feats])
    changed = _Features(2026020428)
    changed.home.goals_per_60 = 3.4                       # a changed input is never served from the memo
    LR.build_live_lens_snapshot(DATE, sims=5, score_rows=[REAL_FIRST_INTERMISSION_ROW], slate_features=[changed])
    assert len(calls) == 3


def test_on_a_memo_hit_is_served_even_after_the_budget_is_spent(monkeypatch):
    clock, calls = _FakeClock(), []
    monkeypatch.setattr(LR, "time", clock)
    monkeypatch.setattr(LR, "resim_live_game", _stub_resim(clock, 10.0, calls))
    monkeypatch.setenv(LR.LIVE_INTERMISSION_RESUME_ENV, "on")
    feats = [_Features(2026020428), _Features(2)]
    LR.build_live_lens_snapshot(DATE, sims=5, budget_seconds=5.0, score_rows=[REAL_FIRST_INTERMISSION_ROW],
                                slate_features=feats)
    rows = [REAL_FIRST_INTERMISSION_ROW, _row(2, period=2, clock="08:00")]
    snap = LR.build_live_lens_snapshot(DATE, sims=5, budget_seconds=5.0, score_rows=rows, slate_features=feats)
    assert _lane(snap, 1)["source"] == LR.LIVE_RESIM_LENS_SOURCE      # the game in play spent the budget ...
    assert _lane(snap, 0)["liveIntermission"]["reused"] is True        # ... and the memo still served
    assert len(calls) == 2


def test_the_memo_expires(monkeypatch):
    LR._INTERMISSION_MEMO[("k",)] = (0.0, {})
    LR._INTERMISSION_MEMO[("fresh",)] = (LR._INTERMISSION_MEMO_TTL_SECONDS + 10.0, {})
    LR._prune_intermission_memo(now=LR._INTERMISSION_MEMO_TTL_SECONDS + 20.0)
    assert list(LR._INTERMISSION_MEMO) == [("fresh",)]


# --- the budget switch: reachable from the loop's call -------------------------------------------------------------

def test_the_budget_env_reaches_the_snapshot_and_changes_what_is_refused(monkeypatch):
    clock, calls = _FakeClock(), []
    monkeypatch.setattr(LR, "time", clock)
    monkeypatch.setattr(LR, "resim_live_game", _stub_resim(clock, 10.0, calls))
    rows = [_row(pk, period=2, clock="10:00") for pk in (1, 2, 3, 4)]
    feats = [_Features(pk) for pk in (1, 2, 3, 4)]

    def refused(snap):
        return sum(1 for g in snap["games"] if g["gameLens"][0].get("liveResimRefusal") == "budget_exhausted")

    absent = LR.build_live_lens_snapshot(DATE, sims=5, score_rows=rows, slate_features=feats)
    monkeypatch.setenv(LR.LIVE_RESIM_BUDGET_ENV, "60")
    raised = LR.build_live_lens_snapshot(DATE, sims=5, score_rows=rows, slate_features=feats)
    assert (absent["budgetSeconds"], refused(absent)) == (25.0, 1)    # sims start at 0, 10, 20; the 4th at 30
    assert (raised["budgetSeconds"], refused(raised)) == (60.0, 0)


def test_an_explicit_budget_argument_still_wins_over_the_env(monkeypatch):
    monkeypatch.setenv(LR.LIVE_RESIM_BUDGET_ENV, "60")
    snap = LR.build_live_lens_snapshot(DATE, sims=5, budget_seconds=7.0, score_rows=[], slate_features=[])
    assert snap["budgetSeconds"] == 7.0
