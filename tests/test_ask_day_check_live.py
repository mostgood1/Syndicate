"""The post-load live round of scripts/ask_day_check.py: a ticket on a live game, then where are we / cash out / should I hedge, each with the ticket's value."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

BOX = {"games": {"G1": {
    "state": "in", "period": 2, "clock_seconds": 400, "home": "Chicago Bears", "away": "Green Bay Packers", "home_pts": 10, "away_pts": 7,
    "players": [
        {"name": "Luther Burden", "team": "CHI", "rec": 2, "rec_yds": 30, "tgt": 4, "car": 0},
        {"name": "D'Andre Swift", "team": "CHI", "rec": 0, "rec_yds": 0, "tgt": 0, "car": 9, "rush_yds": 41},
    ],
}}}


import pytest


@pytest.fixture(autouse=True)
def _env_restored(monkeypatch, tmp_path):
    """ask_day_check.main sets SYNDICATE_DATA_ROOT itself; without this it leaked into every later test on the worker (the ncaaf builder tests then wrote into this test's tmp dir)."""
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))


def test_live_round_gives_a_ticket_value_on_every_question(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_ASK_TALK", "on")
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "live_box_nfl.json").write_text(json.dumps(BOX))
    from syndicate.app import app
    import ask_day_check as D

    client = app.test_client()

    def post(url, text, state):
        res = client.post("/api/ask/talk", json={"text": text, "state": state}).get_json()
        return " ".join(b.get("text", "") for b in res["blocks"] if b.get("type") == "text"), res.get("state")

    monkeypatch.setattr(D, "_post", post)
    code = D.live_round("http://unused", tmp_path)
    out = capsys.readouterr().out
    assert code == 0, out
    assert "1 live game(s); 1 gave a ticket value on every question" in out


def test_live_round_with_no_game_in_progress_says_so(tmp_path, capsys):
    import ask_day_check as D

    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "live_box_nfl.json").write_text(json.dumps({"games": {"G": {"state": "pre", "players": []}}}))
    assert D.live_round("http://unused", tmp_path) == 0
    assert "no game in progress" in capsys.readouterr().out


def test_games_already_started_or_over_are_not_counted_as_missing_tickets(tmp_path, monkeypatch, capsys):
    """After kickoff 'open <game>' gives the live or final view (no legs): that is not a failed ticket. A game before kickoff still must build one."""
    import io
    import urllib.request
    from datetime import datetime, timedelta, timezone
    import ask_day_check as D

    now = datetime.now(timezone.utc)
    iso = lambda d: d.isoformat().replace("+00:00", "Z")
    cands = [{"matchup": "GB @ CHI", "event_id": "A", "commence_time": iso(now - timedelta(hours=2))},
             {"matchup": "DAL @ PHI", "event_id": "B", "commence_time": iso(now + timedelta(hours=3))}]
    (tmp_path / "most_likely").mkdir()
    (tmp_path / "most_likely" / "nfl_2026-12-27.json").write_text(json.dumps({"candidates": cands}))

    def fake(req, timeout=0):
        text = json.loads(req.data)["text"]
        body = ({"blocks": [{"type": "text", "text": "Packers 7, Bears 10, Q2 6:40."}], "state": {"legs": []}} if text.endswith("A")
                else {"blocks": [{"type": "legs", "items": []}], "state": {"legs": [{"id": "x"}]}})
        return io.BytesIO(json.dumps(body).encode())
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    assert D.main(["--url", "http://x", "--root", str(tmp_path), "--date", "2026-12-27", "--sport", "nfl"]) == 0
    out = capsys.readouterr().out
    assert "1 built a ticket; 0 opened none by design" in out and "0 did not; 1 already started or over" in out
    # a game before kickoff that builds nothing still fails the check
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: io.BytesIO(json.dumps({"blocks": [{"type": "text", "text": "no priced legs"}], "state": {"legs": []}}).encode()))
    assert D.main(["--url", "http://x", "--root", str(tmp_path), "--date", "2026-12-27", "--sport", "nfl"]) == 1


def test_no_ticket_by_design_is_not_counted_as_a_built_ticket(tmp_path, monkeypatch, capsys):
    """NYG @ DET 12-28: Ask opened no leg because none is backed by our own numbers. That passes (it is by design) but is not 'built a ticket'."""
    import io
    import urllib.request
    from datetime import datetime, timedelta, timezone
    import ask_day_check as D

    now = datetime.now(timezone.utc)
    cands = [{"matchup": "NYG @ DET", "event_id": "B", "commence_time": (now + timedelta(hours=3)).isoformat().replace("+00:00", "Z")}]
    (tmp_path / "most_likely").mkdir()
    (tmp_path / "most_likely" / "nfl_2026-12-28.json").write_text(json.dumps({"candidates": cands}))
    body = {"blocks": [{"type": "text", "text": "I have no priced legs for this game that our own numbers back, so I won't open a ticket on the price alone."}], "state": {"legs": []}}
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: io.BytesIO(json.dumps(body).encode()))
    assert D.main(["--url", "http://x", "--root", str(tmp_path), "--date", "2026-12-28", "--sport", "nfl"]) == 0
    out = capsys.readouterr().out
    assert "0 built a ticket; 1 opened none by design" in out and "none*" in out and "0 did not" in out
