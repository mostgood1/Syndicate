from syndicate.features.shared import chip_display_abbr as M

# A small branding snapshot in the committed column layout, so the test needs no data/ tree.
CSV = (
    "team_id,abbreviation,location,display_name,primary_color,secondary_color,logo_url,source_snapshot_date\n"
    "57,FLA,Florida,Florida Gators,#0021a5,#fa4616,u,2026-08-02\n"
    "145,MISS,Ole Miss,Ole Miss Rebels,#14213d,#ce1126,u,2026-08-02\n"
    "99,UCLA,UCLA,UCLA Bruins,#2d68c4,#f2a900,u,2026-08-02\n"
)


def _patch(monkeypatch, tmp_path):
    f = tmp_path / "ncaaf_team_branding.csv"
    f.write_text(CSV)
    monkeypatch.setattr(M.TL, "_branding_files", lambda sport: [f] if sport in ("ncaaf", "ncaab") else [])
    M._index.cache_clear()


def test_college_football_uses_espn_label_not_initials(monkeypatch, tmp_path):
    _patch(monkeypatch, tmp_path)
    chips = [{"sport": "ncaaf", "away": {"abbr": "FLO", "name": "Florida"}, "home": {"abbr": "OM", "name": "Ole Miss"}}]
    assert M.attach_display_abbr(chips) == 2
    assert chips[0]["away"]["abbr"] == "FLO" and chips[0]["home"]["abbr"] == "OM"  # the matching key is untouched
    assert chips[0]["away"]["abbr_display"] == "FLA" and chips[0]["home"]["abbr_display"] == "MISS"
    M._index.cache_clear()


def test_womens_basketball_falls_back_to_the_school_in_the_mens_snapshot(monkeypatch, tmp_path):
    _patch(monkeypatch, tmp_path)
    assert M.display_abbr("wncaab", "UCLA") == "UCLA"
    M._index.cache_clear()


def test_pro_sports_unknown_teams_soccer_and_junk_get_no_key(monkeypatch, tmp_path):
    _patch(monkeypatch, tmp_path)
    chips = [{"sport": "ncaaf", "away": {"abbr": "ZZZ", "name": "Nowhere State"}, "home": {}},
             {"sport": "nba", "away": {"abbr": "SAS", "name": "San Antonio Spurs"}, "home": {}},
             {"sport": "soccer", "away": {"abbr": "ARS", "name": "Arsenal"}, "home": {}}, "junk", None]
    assert M.attach_display_abbr(chips) == 0
    assert all("abbr_display" not in (c.get("away") or {}) for c in chips[:3])
    M._index.cache_clear()
