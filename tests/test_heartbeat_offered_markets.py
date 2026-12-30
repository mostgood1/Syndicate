"""The poll heartbeat's `offered` map is OFF unless SYNDICATE_HEARTBEAT_MARKETS=1, and changes only the heartbeat file."""
from syndicate.features.shared import odds_book_quotes as obq


def _rows(markets):
    return [{"event_id": "E1", "bookmaker": "fanduel", "market": m, "segment": seg, "selection": "over", "line": 1.5, "price": -110,
             "kind": "game", "commence_time": "2026-12-30T00:00:00Z"} for m, seg in markets]


def _run(tmp_path, monkeypatch, flag, markets, at):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    if flag:
        monkeypatch.setenv("SYNDICATE_HEARTBEAT_MARKETS", "1")
    else:
        monkeypatch.delenv("SYNDICATE_HEARTBEAT_MARKETS", raising=False)
    obq._HEARTBEAT_OFFERED_LAST.clear()
    obq.append_book_quotes(sport="nba", date_str="2026-12-30", rows=_rows(markets), captured_at=at, publish=False)
    return obq.read_fetch_heartbeats("nba", "2026-12-30")


def test_off_by_default(tmp_path, monkeypatch):
    hb = _run(tmp_path, monkeypatch, False, [("totals", "q4")], "2026-12-30T01:00:00+00:00")
    assert hb and "offered" not in hb[0]


def test_on_lists_markets_and_only_changes(tmp_path, monkeypatch):
    hb = _run(tmp_path, monkeypatch, True, [("totals", "q4"), ("totals", "full")], "2026-12-30T01:00:00+00:00")
    assert hb[0]["offered"] == {"E1": {"fanduel": ["totals:full", "totals:q4"]}}
    obq.append_book_quotes(sport="nba", date_str="2026-12-30", rows=_rows([("totals", "q4"), ("totals", "full")]),
                           captured_at="2026-12-30T01:01:00+00:00", publish=False)
    obq.append_book_quotes(sport="nba", date_str="2026-12-30", rows=_rows([("totals", "full")]),
                           captured_at="2026-12-30T01:02:00+00:00", publish=False)
    hb = obq.read_fetch_heartbeats("nba", "2026-12-30")
    assert hb[1]["offered"] == {}  # unchanged
    assert hb[2]["offered"] == {"E1": {"fanduel": ["totals:full"]}}  # q4 closed
