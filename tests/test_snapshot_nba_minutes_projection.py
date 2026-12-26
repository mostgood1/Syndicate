import csv
import json
from datetime import datetime, timezone

from scripts import snapshot_nba_minutes_projection as m

SMART = {"date": "2026-12-25", "home": "BOS", "away": "MIA",
         "players": {"home": [{"player_name": "A", "player_id": 1, "min_mean": 35.3}],
                     "away": [{"player_name": "B", "player_id": 2, "min_mean": 20.0}]}}
CARDS = {"date": "2026-12-25", "games": [{"home_tri": "BOS", "away_tri": "MIA",
                                          "sim": {"players": {"home": [{"player_name": "A", "player_id": 1, "min_mean": 35.0}]}}}]}


def fake(files, mtimes):
    def run(cmd):
        if cmd.startswith("ls "):
            return "\n".join(files) + "\n"
        if cmd.startswith("stat "):
            return str(mtimes[cmd.rsplit("/", 1)[1]]) + "\n"
        return json.dumps(SMART if "smart_sim" in cmd else CARDS)
    return run


def test_extract_sides():
    rows = m.extract(SMART)
    assert {(r["side"], r["player_name"]) for r in rows} == {("home", "A"), ("away", "B")}
    assert m.extract(CARDS)[0]["side"] == "home"


def test_writes_only_changes(tmp_path):
    now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    files = ["smart_sim_2026-12-25_MIA_BOS.json", "cards_sim_detail_2026-12-25.json", "smart_sim_2026-12-01_X_Y.json"]
    mt = {f: 1766664000 for f in files}
    r1 = m.run_once(fake(files, mt), now, tmp_path, "/d")
    assert r1 == {"files": 2, "changed": 2, "rows": 3}
    r2 = m.run_once(fake(files, mt), now, tmp_path, "/d")
    assert r2["rows"] == 0 and r2["changed"] == 0
    out = list(csv.DictReader(open(tmp_path / "nba_minutes_projection_2026-12-25.csv")))
    assert len(out) == 3 and out[0]["first_seen_at"] == "2026-12-25T12:00:00Z"


def test_dry_run_writes_nothing(tmp_path):
    now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    m.run_once(fake(["cards_sim_detail_2026-12-25.json"], {"cards_sim_detail_2026-12-25.json": 1}), now, tmp_path, "/d", True)
    assert not list(tmp_path.iterdir())
