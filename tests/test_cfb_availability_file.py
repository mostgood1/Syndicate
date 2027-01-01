import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cfb_availability_file as c  # noqa: E402

ROW = {"game": "Texas @ Wake Forest", "team": "Texas", "player": "A B", "position": "OL", "status": "Out", "report_time_utc": "2027-01-01T22:30:00Z",
       "source_url": "https://collegefootballplayoff.com/sports/2025/11/12/reports"}


def test_check_accepts_good_and_names_each_bad_row():
    good, errs = c.check([ROW, {**ROW, "status": "maybe"}, {**ROW, "report_time_utc": "Jan 1"}, {**ROW, "source_url": "http://x"}, {**ROW, "player": ""}])
    assert len(good) == 1 and good[0]["status"] == "out" and len(errs) == 4


def test_later_report_replaces_earlier_in_latest(tmp_path, monkeypatch):
    def run(rows, name):
        f = tmp_path / name
        with open(f, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=c.IN_COLS)
            w.writeheader()
            w.writerows(rows)
        monkeypatch.setattr(sys, "argv", ["x", "--in", str(f), "--out-dir", str(tmp_path / "out")])
        assert c.main() == 0
    run([{**ROW, "status": "questionable", "report_time_utc": "2027-01-01T01:00:00Z"}], "a.csv")
    run([{**ROW, "status": "out", "report_time_utc": "2027-01-01T22:30:00Z"}], "b.csv")
    latest = list(csv.DictReader(open(tmp_path / "out" / "cfb_availability_latest.csv")))
    assert len(latest) == 1 and latest[0]["status"] == "out"


def test_player_dropped_from_the_newest_report_leaves_the_latest_file(tmp_path, monkeypatch):
    def run(rows, name):
        f = tmp_path / name
        with open(f, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=c.IN_COLS)
            w.writeheader()
            w.writerows(rows)
        monkeypatch.setattr(sys, "argv", ["x", "--in", str(f), "--out-dir", str(tmp_path / "out")])
        assert c.main() == 0
    run([{**ROW, "player": "A", "status": "out", "report_time_utc": "2027-01-01T01:00:00Z"}, {**ROW, "player": "B", "status": "questionable", "report_time_utc": "2027-01-01T01:00:00Z"}], "a.csv")
    run([{**ROW, "player": "A", "status": "out", "report_time_utc": "2027-01-01T22:30:00Z"}], "b.csv")
    latest = list(csv.DictReader(open(tmp_path / "out" / "cfb_availability_latest.csv")))
    assert [r["player"] for r in latest] == ["A"]
