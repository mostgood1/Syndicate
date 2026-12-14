"""Offline tests for scripts/schedule_matchup_check.py (no network)."""
from scripts import schedule_matchup_check as smc

ESPN = [
    ("Bodo/Glimt Bodo/Glimt Bodo Glimt BOD", "Lens Lens Lens Lens RCL", "Bodo/Glimt at Lens"),
    ("Olympiacos Olympiacos Piraeus Olympiacos OLY", "NK Celje Celje Celje Celje CEL", "Olympiacos at NK Celje"),
    ("St. Joseph's Hawks St. Joseph's Saint Joseph's Hawks SJU", "Villanova Wildcats Villanova Villanova Wildcats VILL", "St. Joseph's at Villanova"),
]


def test_letters_nfkd_drops_are_transliterated():
    assert smc.norm("Bodø/Glimt") == ["bodo", "glimt"]
    assert smc.norm("Jagiellonia Białystok") == ["jagiellonia", "bialystok"]


def test_club_suffixes_are_ignored():
    assert smc.norm("Besiktas JK") == ["besiktas"]
    assert smc.norm("FK Jablonec") == ["jablonec"]


def test_ok_with_aliases():
    assert smc.classify("Bodø/Glimt", "RC Lens", ESPN)[0] == "ok"
    assert smc.classify("Olympiakos Piraeus", "NK Celje", ESPN)[0] == "ok"


def test_flip_is_reported_with_the_espn_event():
    verdict, name = smc.classify("Villanova Wildcats", "Saint Joseph's Hawks", ESPN)
    assert verdict == "flip" and name == "St. Joseph's at Villanova"


def test_neutral_site_reversal_is_info_not_flip():
    espn = [("Sam Houston Bearkats Sam Houston SHSU", "Denver Pioneers Denver DEN", "Sam Houston Bearkats at Denver Pioneers", True)]
    assert smc.classify("Denver Pioneers", "Sam Houston St Bearkats", espn) == ("neutral", "Sam Houston Bearkats at Denver Pioneers")
    espn_home = [(*espn[0][:3], False)]
    assert smc.classify("Denver Pioneers", "Sam Houston St Bearkats", espn_home)[0] == "flip"


def test_nomatch():
    assert smc.classify("NDSU Bison", "Gonzaga Bulldogs", ESPN) == ("nomatch", None)


def test_sim_check_flags_games_without_a_sim():
    chips = [
        {"sport": "soccer", "league_display": "Champions League", "matchup": "PSG @ AVL",
         "start_time_utc": "2026-12-08T20:00:00+00:00", "intervals": {}, "plays": {"total": 13}},
        {"sport": "soccer", "league_display": "Championship", "matchup": "LEE @ HUL",
         "start_time_utc": "2026-12-08T20:00:00+00:00", "intervals": {"source": "pregame_sim", "sims": 100}},
        {"sport": "nhl", "matchup": "NJ @ NYR", "start_time_utc": "2026-12-08T00:00:00+00:00",
         "intervals": {"source": "pregame_sim"}},
        {"sport": "soccer", "league_display": "Europa League", "matchup": "A @ B",
         "start_time_utc": "2026-12-20T20:00:00+00:00", "intervals": None},
        # a FINAL chip has no intervals block by design: not evidence of a missing sim
        {"sport": "wncaab", "matchup": "SBU @ FAU", "state": "final",
         "start_time_utc": "2026-12-08T17:00:00+00:00", "intervals": None, "plays": {"total": 7}},
        # postponed is listed for verification, not counted red (12-09 Athletic @ Rayo was played)
        {"sport": "soccer", "league_display": "La Liga", "matchup": "ATH @ RAY", "state": "postponed",
         "start_time_utc": "2026-12-09T19:00:00+00:00", "intervals": None},
    ]
    r = smc.sim_check(chips, "2026-12-08", "2026-12-09")
    assert (r["games"], r["no_sim"], r["no_sim_with_plays"], r["finals_skipped"]) == (3, 1, 1, 1)
    assert r["missing"][0]["matchup"] == "PSG @ AVL"
    assert [p["matchup"] for p in r["postponed"]] == ["ATH @ RAY"]
    assert r["by_league"] == [{"sport": "soccer", "league": "Champions League", "games": 1, "no_sim": 1}]


def test_check_window_and_exit_shape(monkeypatch):
    monkeypatch.setattr(smc, "espn_games", lambda sport, dates: (ESPN, 0))
    games = [
        {"sport": "soccer", "matchup": "Bodø/Glimt @ RC Lens", "n": 3, "ct": ["2026-12-09T20:00"]},
        {"sport": "soccer", "matchup": "Nowhere FC @ RC Lens", "n": 1, "ct": ["2026-12-09T20:00"]},
        {"sport": "soccer", "matchup": "Bodø/Glimt @ RC Lens", "n": 1, "ct": ["2026-12-20T20:00"]},
    ]
    r = smc.check(games, "2026-12-09", "2026-12-10")
    assert r["checked"] == 2
    assert r["counts"] == {"ok": 1, "nomatch": 1}
    assert [f["matchup"] for f in r["flagged"]] == ["Nowhere FC @ RC Lens"]
