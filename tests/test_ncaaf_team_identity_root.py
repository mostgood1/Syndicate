"""The team registry and branding are read from the data root when the checkout has no copy (2026-12-26: matched=0 on every card)."""
from __future__ import annotations

from pathlib import Path

from syndicate.features.ncaaf import cards as C
from syndicate.features.shared.team_branding import team_branding_index_by_id, read_team_branding_snapshot


BRANDING = (
    "team_id,abbreviation,location,display_name,primary_color,secondary_color,logo_url,source_snapshot_date\n"
    "258,UVA,Virginia,Virginia Cavaliers,#232d4b,#f84c1e,https://a.espncdn.com/i/teamlogos/ncaa/500/258.png,2026-08-02\n"
)


def _point_at(monkeypatch, tmp_path: Path, *, data_root_has_file: bool, checkout_has_file: bool = False):
    data_root = tmp_path / "root" / "source_artifacts" / "data"
    checkout = tmp_path / "checkout"
    for base, present in ((data_root, data_root_has_file), (checkout, checkout_has_file)):
        if present:
            d = base / "processed" / "team_branding"
            d.mkdir(parents=True)
            (d / "ncaaf_team_branding.csv").write_text(BRANDING, encoding="utf-8")
    monkeypatch.setattr(C, "ncaaf_source_artifacts_data_path", lambda *parts: data_root.joinpath(*parts))
    monkeypatch.setattr(C, "_processed_artifact_path", lambda *parts: checkout.joinpath("processed", *parts))
    C._IDENTITY_MISSING_REPORTED.clear()


def test_branding_comes_from_the_data_root_when_the_checkout_has_no_copy(monkeypatch, tmp_path):
    _point_at(monkeypatch, tmp_path, data_root_has_file=True)
    path = C._identity_artifact_path("team_branding", "ncaaf_team_branding.csv")
    index = team_branding_index_by_id(read_team_branding_snapshot(path))
    assert index["258"].logo_url.endswith("/258.png")
    # the join key the live state uses is the id in that logo
    from syndicate.features.ncaaf.live_game_state import espn_team_id_from_logo
    assert espn_team_id_from_logo({"logo_url": index["258"].logo_url}) == "258"


def test_the_checkout_copy_still_works_when_the_data_root_has_none(monkeypatch, tmp_path):
    _point_at(monkeypatch, tmp_path, data_root_has_file=False, checkout_has_file=True)
    path = C._identity_artifact_path("team_branding", "ncaaf_team_branding.csv")
    assert path.exists() and "checkout" in str(path)


def test_a_file_missing_in_both_places_is_named_in_the_log_once(monkeypatch, tmp_path, capsys):
    _point_at(monkeypatch, tmp_path, data_root_has_file=False)
    C._identity_artifact_path("team_branding", "ncaaf_team_branding.csv")
    C._identity_artifact_path("team_branding", "ncaaf_team_branding.csv")
    out = capsys.readouterr().out
    assert out.count("NCAAF_TEAM_IDENTITY_FILE_MISSING file=ncaaf_team_branding.csv") == 1
