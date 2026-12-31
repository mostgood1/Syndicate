import gzip
import importlib.util
import json
import sys
from pathlib import Path

import pandas as pd

_scripts = Path(__file__).resolve().parents[1] / "scripts"
_s = importlib.util.spec_from_file_location("fact_snapshots", _scripts / "fact_snapshots.py")
fs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(fs)


def _row(ts, price, com="2026-12-20T20:00:00Z", sel="over", line=9.5):
    return {"captured_at": ts + "+00:00", "book_updated_at": ts + "Z", "sport": "nba", "kind": "prop", "event_id": "e1", "commence_time": com, "home_team": "H", "away_team": "A",
            "bookmaker": "fanatics", "market": "player_points", "segment": "full", "selection": sel, "player_name": "P", "line": line, "price": price}


def test_snapshots_only_hold_quotes_captured_before_each_cutoff(tmp_path, monkeypatch):
    d = tmp_path / "in"
    d.mkdir()
    rows = [_row("2026-12-19T10:00:00", -110), _row("2026-12-20T16:30:00", -120), _row("2026-12-20T19:45:00", -130),
            _row("2026-12-20T20:30:00", -999)]  # live: after the start, must never appear
    with gzip.open(d / "2026-12-20.jsonl.gz", "wt") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["x", "--sport", "nba", "--in-dir", str(d), "--out-dir", str(out), "--from-date", "2026-12-01"])
    assert fs.main() == 0
    t = pd.read_csv(out / "snaps_nba" / "2026-12-20.csv.gz")
    r = t.iloc[0]
    assert r["first_price"] == -110
    assert r["t3h_price"] == -120      # cutoff 17:00: the 16:30 quote counts
    assert r["t30m_price"] == -120     # cutoff 19:30: the 19:45 quote is too late
    assert r["close_price"] == -130    # cutoff 20:00
    assert -999 not in set(t[["first_price", "t3h_price", "t30m_price", "close_price"]].to_numpy().ravel())
