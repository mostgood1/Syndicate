import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import feed_freshness as ff

NOW = dt.datetime(2026, 12, 17, 12, tzinfo=dt.timezone.utc)
FEEDS = [("nba", "q", "a", 2, (12,)), ("mlb", "q", "b", 2, (6,)), ("nhl", "q", "c", 2, (12,))]


def test_fresh_stale_offseason_missing():
    found = {"a": [3, NOW.timestamp() - 3600 * 5], "b": [1, NOW.timestamp() - 3600 * 50], "c": [0, 0.0]}
    rows = {r["sport"]: r["status"] for r in ff.judge(found, NOW, FEEDS)}
    assert rows == {"nba": "STALE", "mlb": "OFFSEASON", "nhl": "MISSING"}


def test_fresh():
    r = ff.judge({"a": [1, NOW.timestamp() - 600]}, NOW, FEEDS[:1])[0]
    assert r["status"] == "FRESH"


def test_email_dedup(tmp_path):
    st = tmp_path / "s.json"
    bad = [{"sport": "nba", "feed": "q"}]
    assert ff._should_email(bad, NOW, st) is True
    assert ff._should_email(bad, NOW + dt.timedelta(hours=1), st) is False
    assert ff._should_email(bad + [{"sport": "nhl", "feed": "q"}], NOW + dt.timedelta(hours=1), st) is True
    assert ff._should_email(bad + [{"sport": "nhl", "feed": "q"}], NOW + dt.timedelta(hours=8), st) is True
