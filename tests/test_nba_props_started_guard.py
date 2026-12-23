from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.nba import props as page
from syndicate.features.nba import props_started_guard as g


def _edges(tmp_path, monkeypatch):
    csv_text = ("team,commence_time\nPOR,2026-12-22T00:40:00Z\nBKN,2026-12-22T00:40:00Z\nCHA,2026-12-22T03:00:00Z\n")
    f = tmp_path / "props_edges_2026-12-21.csv"
    f.write_text(csv_text, encoding="utf-8")
    monkeypatch.setattr("syndicate.features.nba.sources.processed_path", lambda name: tmp_path / name)


NOW = datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc)


def _summary():
    play = {"market": "pts", "side": "OVER", "line": 11.5, "ev_pct": 39.8, "edge": 0.199, "price": 100.0, "book": "espnbet"}
    return {"data": [{"player": "Deni Avdija", "team": "POR", "team_tricode": "POR", "opponent": "BKN", "top_play": play},
                     {"player": "Brandon Miller", "team": "CHA", "team_tricode": "CHA", "opponent": "PHI", "top_play": play}]}


def test_started_teams_reads_tip_times(tmp_path, monkeypatch):
    _edges(tmp_path, monkeypatch)
    monkeypatch.delenv(g.GUARD_ENV, raising=False)
    assert g.started_teams("2026-12-21", now=NOW) == frozenset({"POR", "BKN"})
    assert g.started_teams("2026-12-22", now=NOW) == frozenset()


def test_started_card_hides_edge_and_ev_and_says_why(tmp_path, monkeypatch):
    _edges(tmp_path, monkeypatch)
    monkeypatch.delenv(g.GUARD_ENV, raising=False)
    started = g.started_teams("2026-12-21", now=NOW)
    cards = page._cards_from_summary(_summary(), started=started)
    a, b = cards
    assert a["badge"] == "Game started"
    labels = [m["label"] for m in a["metrics"]]
    assert "EV" not in labels and "Edge" not in labels
    assert {"label": "Pregame EV and edge", "value": g.STARTED_NOTE} in a["metrics"]
    assert "39.8" not in str(a)
    assert b["badge"] == "39.8% EV" and "EV" in [m["label"] for m in b["metrics"]]


def test_off_key_restores_every_number(tmp_path, monkeypatch):
    _edges(tmp_path, monkeypatch)
    monkeypatch.setenv(g.GUARD_ENV, "off")
    assert g.started_teams("2026-12-21", now=NOW) == frozenset()
    cards = page._cards_from_summary(_summary(), selected_date="2026-12-21")
    assert cards[0]["badge"] == "39.8% EV"


def test_missing_edges_file_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("syndicate.features.nba.sources.processed_path", lambda name: tmp_path / name)
    monkeypatch.delenv(g.GUARD_ENV, raising=False)
    assert g.started_teams("2026-12-21", now=NOW) == frozenset()
