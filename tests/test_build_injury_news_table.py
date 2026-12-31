import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_injury_news_table as b  # noqa: E402


SEQ = [("2026-12-01T10:00:00", 20.5, -110), ("2026-12-01T12:00:00", 19.5, -120), ("2026-12-01T14:00:00", 19.5, -130)]


def test_last_before_is_at_or_before_news():
    assert b.last_at_or_before(SEQ, "2026-12-01T12:00:00")[0] == "2026-12-01T12:00:00"
    assert b.last_at_or_before(SEQ, "2026-12-01T11:59:59")[0] == "2026-12-01T10:00:00"
    assert b.last_at_or_before(SEQ, "2026-12-01T09:00:00") is None


def test_first_after_is_strictly_after_news():
    assert b.first_after(SEQ, "2026-12-01T12:00:00")[0] == "2026-12-01T14:00:00"
    assert b.first_after(SEQ, "2026-12-01T14:00:00") is None


def test_seconds_between():
    assert b.secs("2026-12-01T12:05:00", "2026-12-01T12:00:00") == 300.0


def test_news_events_dedupes_and_keeps_only_new_out(tmp_path):
    import json
    rows = [
        {"event": "new", "status": "Out", "athlete": "A B", "team": "Boston Celtics", "captured_at": "2026-12-01T10:00:00Z"},
        {"event": "changed", "status": "Out", "athlete": "A B", "team": "Boston Celtics", "captured_at": "2026-12-01T10:30:00Z"},
        {"event": "changed", "status": "Out", "previous_status": "Out", "athlete": "C D", "team": "Boston Celtics", "captured_at": "2026-12-01T11:00:00Z"},
        {"event": "new", "status": "Questionable", "athlete": "E F", "team": "Boston Celtics", "captured_at": "2026-12-01T11:00:00Z"},
    ]
    (tmp_path / "2026-12-01.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    ev = b.news_events(tmp_path)
    assert [e["athlete"] for e in ev] == ["A B"]
