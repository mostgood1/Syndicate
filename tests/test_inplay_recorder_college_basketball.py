"""The recorder can be pointed at college basketball (opt-in) without touching the default sports."""
import importlib.util
import pathlib

_SPEC = importlib.util.spec_from_file_location(
    "inplay_recorder", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "inplay_recorder.py")
rec = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rec)


def test_college_basketball_entries_are_complete():
    for key, odds in (("ncaab", "basketball_ncaab"), ("wncaab", "basketball_wncaab")):
        cfg = rec.SPORTS[key]
        assert cfg["odds"] == odds
        assert cfg["espn"].startswith("basketball/")
        assert "groups=50" in cfg["espn_q"]  # all Division I, not the featured list


def test_no_kalshi_series_so_discovery_skips_college_basketball():
    assert rec.FULL_GAME_SERIES.get("ncaab", ()) == ()
    assert rec.FULL_GAME_SERIES.get("wncaab", ()) == ()


def test_default_sports_unchanged():
    import re
    src = (pathlib.Path(rec.__file__)).read_text(encoding="utf-8")
    m = re.search(r'--sports", default="([^"]+)"', src)
    assert m and m.group(1) == "nba,nhl"


def test_new_flags_exist_and_default_off():
    src = pathlib.Path(rec.__file__).read_text(encoding="utf-8")
    assert '"--max-credits", type=int, default=0' in src
    assert '"--bookmakers", default=""' in src
