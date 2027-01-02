from pathlib import Path

from syndicate.features.shared.chip_proj_line import proj_line

PAGE = (Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html").read_text(encoding="utf-8")


def chip(final, source="pregame_sim"):
    return {"away": {"abbr": "NEB"}, "home": {"abbr": "FLA"}, "intervals": {"source": source, "final": final}}


def test_pinned_to_the_page_wording():
    # the page's own pieces of the line: if any of these change, this port must change with them
    for needle in ('abbr("home") : abbr("away")} \u2212${Math.abs(margin).toFixed(1)}', "O/U ${Number(final.total).toFixed(1)}", '"Proj final " : "Proj "', '"PK"', "\u00b7 D ${Math.round(dp * 100)}%"):
        assert needle.encode().decode("unicode_escape") in PAGE or needle.replace("\\u2212", "\u2212").replace("\\u00b7", "\u00b7") in PAGE, needle


def test_words():
    assert proj_line(chip({"home_margin": -4.0, "total": 150.0, "home_win_prob": 0.38})) == "Proj NEB \u22124.0 \u00b7 O/U 150.0 \u00b7 NEB 62%"
    assert proj_line(chip({"home_margin": 0.02}, "live_resim")) == "Proj final PK"
    assert proj_line(chip({"home_margin": 1.0, "home_win_prob": 0.4, "away_win_prob": 0.3, "draw_prob": 0.3}))== "Proj FLA \u22121.0 \u00b7 FLA 40% \u00b7 D 30%"
    assert proj_line({"intervals": None}) == ""
