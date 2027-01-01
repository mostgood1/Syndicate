import json, sys
from datetime import datetime, timezone
sys.path.insert(0, "scripts")
import log_nhl_goalie_status as m

PAGE = '<script id="__NEXT_DATA__" type="application/json">%s</script>'


def page(status, at):
    g = {"homeTeamName": "A", "awayTeamName": "B", "homeGoalieName": "G1", "awayGoalieName": "G2",
         "homeNewsStrengthName": status, "awayNewsStrengthName": None, "homeNewsCreatedAt": at,
         "awayNewsCreatedAt": None, "dateGmt": "2027-01-02T01:00:00.000Z"}
    return PAGE % json.dumps({"props": {"pageProps": {"data": [g]}}})


def test_only_changes_logged(tmp_path):
    t = datetime(2027, 1, 2, 0, 30, tzinfo=timezone.utc)
    assert "new rows 2" in m.run(str(tmp_path), "2027-01-02", t, lambda u: page(None, None))
    assert "new rows 0" in m.run(str(tmp_path), "2027-01-02", t, lambda u: page(None, None))
    assert "new rows 1" in m.run(str(tmp_path), "2027-01-02", t, lambda u: page("Confirmed", "2027-01-02T16:00:00Z"))
    assert len((tmp_path / "nhl_goalie_status_log.jsonl").read_text().splitlines()) == 3


def test_skips_after_last_game_and_flags_layout(tmp_path):
    t = datetime(2027, 1, 2, 0, 30, tzinfo=timezone.utc)
    m.run(str(tmp_path), "2027-01-02", t, lambda u: page(None, None))
    late = datetime(2027, 1, 2, 3, 0, tzinfo=timezone.utc).replace(day=3)
    assert "skipped" in m.run(str(tmp_path), "2027-01-02", late, lambda u: 1 / 0)
    assert m.run(str(tmp_path / "x"), "2027-01-02", t, lambda u: "<html>").startswith("ERROR")
