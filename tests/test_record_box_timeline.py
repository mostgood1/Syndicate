import gzip
import json
from datetime import datetime, timezone

from scripts import record_box_timeline as R  # noqa: E402

NOW = datetime(2026, 12, 29, 1, 30, tzinfo=timezone.utc)


def _box(root, updated, pts=3, state="in"):
    (root / "scenario").mkdir(parents=True, exist_ok=True)
    (root / "scenario" / "live_box_nfl.json").write_text(json.dumps({"updated": updated, "games": {
        "401": {"home": "Detroit Lions", "away": "New York Giants", "period": 1, "clock_seconds": 600, "home_pts": pts, "away_pts": 0, "final": state == "post", "state": state,
                "players": [{"name": "Jahmyr Gibbs", "side": "home", "team": "DET", "car": 4.0, "rush_yds": 20.0, "tgt": 1.0}, {"name": "Jaxson Dart", "side": "away", "team": "NYG", "att": 5.0}]}}}))


def test_off_by_default_reads_and_writes_nothing(tmp_path):
    _box(tmp_path, "t1")
    assert R.one_pass(tmp_path, {}, NOW) == (0, 0)
    assert not (tmp_path / "scenario" / "box_timeline").exists()


def test_box_samples_once_per_update_and_only_in_progress(tmp_path):
    (tmp_path / "scenario").mkdir(parents=True, exist_ok=True)
    (tmp_path / "scenario" / "box_timeline.json").write_text('{"on": true}')
    st: dict = {}
    _box(tmp_path, "t1")
    assert R.one_pass(tmp_path, st, NOW)[0] == 2
    assert R.one_pass(tmp_path, st, NOW)[0] == 0                       # same box file: not recorded twice
    _box(tmp_path, "t2", pts=10)
    assert R.one_pass(tmp_path, st, NOW)[0] == 2
    _box(tmp_path, "t3", state="post")
    assert R.one_pass(tmp_path, st, NOW)[0] == 0                       # a final game is not recorded
    rows = [json.loads(x) for x in gzip.open(tmp_path / "scenario" / "box_timeline" / "live_box_timeline_nfl_2026-12-29.jsonl.gz", "rt").read().splitlines()]
    assert len(rows) == 4 and rows[0]["event_id"] == "401" and rows[0]["t"].startswith("2026-12-29T01:30") and rows[0]["car"] == 4.0 and rows[2]["home_pts"] == 10


def test_inactives_logged_when_a_list_changes_near_kickoff(tmp_path):
    (tmp_path / "scenario").mkdir(parents=True, exist_ok=True)
    (tmp_path / "scenario" / "box_timeline.json").write_text('{"on": true}')

    N = [0]

    def status(inact):
        p = tmp_path / "scenario" / "nfl_status.json"
        p.write_text(json.dumps({"built": "x", "refresh_minutes": 20, "sources": {"espn": {"feed_timestamp": "f"}}, "games": {"NYG @ DET": {
            "event_id": "401", "kickoff_utc": "2026-12-29T01:15Z", "teams": {"DET": {"inactives": inact, "injuries": [{"name": "A B", "pos": "WR", "status": "Out", "espn": "Out", "inactive": None}]}}}}}))
        import os
        n_ = N[0] = N[0] + 10; os.utime(p, (1.8e9 + n_, 1.8e9 + n_))
    st: dict = {}
    status(None)
    assert R.one_pass(tmp_path, st, NOW)[1] == 1
    status(None)
    assert R.one_pass(tmp_path, st, NOW)[1] == 0                       # nothing changed
    status([{"name": "A B"}])
    assert R.one_pass(tmp_path, st, NOW)[1] == 1
    rows = [json.loads(x) for x in (tmp_path / "scenario" / "box_timeline" / "inactives_nfl_2026-12-29.jsonl").read_text().splitlines()]
    assert rows[0]["announced"] is False and rows[1]["announced"] is True and rows[1]["resolution_min"] == 20
    far = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    status([])
    assert R.sample_inactives(tmp_path, {}, far) == 0                   # a game days away is not recorded
