"""Board-file fixtures for the game page tests and previews: the numbers are the 2026-12-31 11:16 AM CT snapshot's (San Antonio @ Charlotte, Baltimore @ Cincinnati)."""
import json
import time
from pathlib import Path

NOW = time.time()


def _iso(offset_s):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(NOW - offset_s, timezone.utc).isoformat(timespec="seconds")


def nba_game(state="pre"):
    g = {"id": "401000001", "league": "nba", "start": "2026-12-31T18:10:00Z", "state": state, "detail": "12:10 PM CT", "period": None, "clock": None, "final": False,
         "home": "Charlotte Hornets", "away": "San Antonio Spurs", "home_pts": None, "away_pts": None, "tv": ["NBA TV", "DAZN SAS"], "books": ["fanatics", "pinnacle"],
         "markets": {"ml": [{"book": "fanatics", "home": 290, "away": -375, "draw": None, "seen": _iso(2307)}, {"book": "pinnacle", "home": 297, "away": -351, "draw": None, "seen": _iso(2307)}],
                     "spread": [{"book": "fanatics", "home_line": 9.0, "home_price": -110, "away_price": -110, "seen": _iso(2307)}, {"book": "bovada", "home_line": 9.0, "home_price": -110, "away_price": -110, "seen": _iso(300)}],
                     "total": [{"book": "fanatics", "line": 206.5, "over": -110, "under": -110, "seen": _iso(2307)}, {"book": "pinnacle", "line": 206.5, "over": -108, "under": -111, "seen": _iso(2307)}]}}
    if state == "in":
        g.update(period=3, clock="5:12", detail="Q3 5:12", home_pts=71, away_pts=84)
    return g


def nfl_game():
    return {"id": "401772001", "league": "nfl", "start": "2027-01-01T01:15:00Z", "state": "pre", "detail": "7:15 PM CT", "period": None, "clock": None, "final": False,
            "home": "Cincinnati Bengals", "away": "Baltimore Ravens", "home_pts": None, "away_pts": None, "tv": ["Prime Video"], "books": ["fanatics", "draftkings"],
            "markets": {"ml": [{"book": "fanatics", "home": -600, "away": 430, "draw": None, "seen": _iso(124)}],
                        "spread": [{"book": "fanatics", "home_line": -10.5, "home_price": -110, "away_price": -110, "seen": _iso(124)}],
                        "total": [{"book": "fanatics", "line": 51.5, "over": -110, "under": -110, "seen": _iso(124)}, {"book": "draftkings", "line": 51.5, "over": -112, "under": -108, "seen": _iso(124)}]}}


PROJ = {"nba": {"h2h": {"projected": -9.45, "model_prob_over": 0.2416}, "spreads": {"projected": -9.45, "model_prob_over": 0.5011}, "totals": {"projected": 210.59, "model_prob_over": 0.5014}},
        "nfl": {"h2h": {"projected": 2.5, "model_prob_over": 0.5667}, "spreads": {"projected": 2.5, "model_prob_over": 0.2767}, "totals": {"projected": 48.273, "model_prob_over": 0.3983}}}


def write_board(root, sport, games):
    d = Path(root) / "scenario"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"slate_board_{sport}.json").write_text(json.dumps({"updated": _iso(60), "sport": sport, "games": games}), encoding="utf-8")


def live_plays():
    """A short scoring sequence (oldest first) in the parse_plays shape."""
    seq = [(2, 0, "Spurs: Castle 2-pt", "Q3 9:40"), (2, 3, "Hornets: Miller 3-pt", "Q3 9:10"), (4, 3, "Spurs: Fox layup", "Q3 8:30"), (7, 3, "Spurs: Wembanyama 3-pt", "Q3 7:55"),
           (9, 3, "Spurs: Fox layup", "Q3 7:10"), (11, 3, "Spurs: Wembanyama dunk", "Q3 6:20"), (13, 3, "Spurs: Castle layup", "Q3 5:40")]
    return [{"text": t, "type": "Made Shot", "scoring": True, "away": a, "home": h, "period": 3, "clock": c} for a, h, t, c in seq]
