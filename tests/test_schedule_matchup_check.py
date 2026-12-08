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


def test_nomatch():
    assert smc.classify("NDSU Bison", "Gonzaga Bulldogs", ESPN) == ("nomatch", None)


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
