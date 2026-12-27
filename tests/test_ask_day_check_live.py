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
