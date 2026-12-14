"""backtest_nfl_lines_props 2026 prop prices come from the quote log's last PREGAME quote, not the in-play week CSV."""
import gzip
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bnlp", ROOT / "scripts" / "backtest_nfl_lines_props.py")
bnlp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bnlp)


def _q(cap, line, price):
    return {"captured_at": cap, "commence_time": "2026-12-01T01:15:00Z", "kind": "prop", "segment": "full",
            "home_team": "Tampa Bay Buccaneers", "away_team": "Carolina Panthers", "bookmaker": "fanduel",
            "market": "Passing Yards", "selection": "over", "player_name": "Bryce Young", "line": line, "price": price}


def test_last_pregame_quote_wins_and_in_play_is_dropped(tmp_path, monkeypatch):
    d = tmp_path / "tracking" / "book_quotes"
    d.mkdir(parents=True)
    rows = [_q("2026-11-30T20:00:00+00:00", 210.5, -110), _q("2026-12-01T01:00:00+00:00", 205.5, -115),
            _q("2026-12-01T02:30:00+00:00", 180.5, -120)]  # the last one is in-play
    with gzip.open(d / "2026-11-30.jsonl.gz", "wt", encoding="utf-8") as fh:
        fh.write("\n".join(json.dumps(r) for r in rows) + "\n")
    monkeypatch.setattr(bnlp, "CLOSE_2026", "book_quotes")
    quotes, src = bnlp.load_quotes(tmp_path, [2026])
    lines = sorted(q["line"] for q in quotes if q["player"] == "Bryce Young")
    assert 180.5 not in lines and src["2026"]["in_play_quotes_dropped"] == 1
    assert src["2026"]["pregame_quotes"] == 2


def test_csv_mode_reads_the_week_csv(tmp_path, monkeypatch):
    (tmp_path / "odds_2026").mkdir()
    (tmp_path / "odds_2026" / "oddsapi_player_props_2026_wk13.csv").write_text(
        "player,market,line,over_price,under_price,book,game_time,home_team,away_team\n"
        "Bryce Young,Passing Yards,180.5,-120,-110,fanduel,2026-12-01T01:15:00Z,Tampa Bay Buccaneers,Carolina Panthers\n")
    monkeypatch.setattr(bnlp, "CLOSE_2026", "csv")
    quotes, src = bnlp.load_quotes(tmp_path, [2026])
    assert any(q["line"] == 180.5 for q in quotes) and src["2026"]["files"] == 1
