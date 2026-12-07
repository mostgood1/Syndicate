"""The splice's shots mode (`SYNDICATE_SOCCER_UNDERSTAT_SPLICE_XG=shots`, default goals): a spliced row's xG from
the ESPN box the live poller wrote, not from goals. Reachability (goals != shots through the real loader) first."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from scripts import build_soccer_artifacts as bsa
from tests.test_soccer_understat_splice import ENV, _ratings, root  # noqa: F401  (fixture)

XG_ENV = "SYNDICATE_SOCCER_UNDERSTAT_SPLICE_XG"
EVENT = "2026-11-08Man United"          # the fixture's spliced 4-0 match


def _write_box(root, shots_home="17", on_home="8", shots_away="6", on_away="1", event=EVENT):
    d = root / "epl" / "api" / "live_state"
    d.mkdir(parents=True, exist_ok=True)
    box = {"teams": {"home": {"team": "Manchester United", "stats": {"Shots": shots_home, "On target": on_home}},
                     "away": {"team": "Wolverhampton Wanderers", "stats": {"Shots": shots_away, "On target": on_away}}}}
    (d / "live_state_2026-11-08.json").write_text(json.dumps({"match_box": {event: box}}), encoding="utf-8")


def _spliced(root, monkeypatch, mode):
    if mode is None:
        monkeypatch.delenv(XG_ENV, raising=False)
    else:
        monkeypatch.setenv(XG_ENV, mode)
    rows = pd.read_csv(root / "epl" / "team_history" / "teams_2026.csv").to_dict("records")
    return {r["team"]: r for r in bsa._understat_splice_rows("epl", root, rows, "2026-11-20")}


@pytest.mark.parametrize("value,mode", [(None, "goals"), ("", "goals"), ("goals", "goals"), ("garbage", "goals"),
                                        ("shots", "shots"), (" SHOTS ", "shots")])
def test_mode_values(monkeypatch, value, mode):
    if value is None:
        monkeypatch.delenv(XG_ENV, raising=False)
    else:
        monkeypatch.setenv(XG_ENV, value)
    assert bsa._understat_splice_xg_mode() == mode


def test_reachability_goals_is_not_shots_through_the_real_loader(root, monkeypatch):  # noqa: F811
    _write_box(root)
    monkeypatch.delenv(XG_ENV, raising=False)
    goals = _ratings(root, monkeypatch, "1")
    monkeypatch.setenv(XG_ENV, "shots")
    shots = _ratings(root, monkeypatch, "1")
    assert goals != shots
    assert shots["Manchester United"]["matches"] == goals["Manchester United"]["matches"]


def test_goals_mode_is_todays_splice_byte_for_byte(root, monkeypatch):  # noqa: F811
    _write_box(root)
    by_team = _spliced(root, monkeypatch, None)
    assert by_team["Manchester United"]["xg_for"] == 4.0 and by_team["Manchester United"]["source"] == "espn_goals_splice"


def test_shots_mode_writes_the_proxy_and_keeps_goals_and_points(root, monkeypatch):  # noqa: F811
    _write_box(root)
    by_team = _spliced(root, monkeypatch, "shots")
    home = round(-0.142 + 0.075 * 17 + 0.070 * 8 + 0.296 * 4, 4)
    away = round(max(0.0, -0.142 + 0.075 * 6 + 0.070 * 1 + 0.296 * 0), 4)
    mu, wo = by_team["Manchester United"], by_team["Wolverhampton Wanderers"]
    assert (mu["xg_for"], mu["xg_against"]) == (home, away) and (wo["xg_for"], wo["xg_against"]) == (away, home)
    assert mu["goals_for"] == 4.0 and mu["points"] == 3.0 and mu["source"] == "espn_shots_proxy_splice"


def test_a_match_without_a_box_keeps_goals(root, monkeypatch, capsys):  # noqa: F811
    _write_box(root, event="some other match")
    by_team = _spliced(root, monkeypatch, "shots")
    assert by_team["Manchester United"]["xg_for"] == 4.0 and by_team["Manchester United"]["source"] == "espn_goals_splice"
    assert "shots_matches=0 no_box_matches=1" in capsys.readouterr().out


def test_a_box_missing_a_count_keeps_goals(root, monkeypatch):  # noqa: F811
    _write_box(root, on_away=None)
    assert _spliced(root, monkeypatch, "shots")["Manchester United"]["xg_for"] == 4.0


def test_the_proxy_never_goes_negative():
    assert bsa._shots_proxy_xg(0, 0, 0) == 0.0
