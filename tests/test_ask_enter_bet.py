"""scripts/ask_enter_bet.py (not part of a load bundle: scripts are run from hash-pinned copies, and the assembled load tree has no scripts/)."""
import sys
from pathlib import Path

from syndicate.features import prediction_ledger as pls
from syndicate.features.shared import ask_bets as AB
from syndicate.features.scenario import ticket_talk as T

PRE_GAME = {"event_id": "b1c4", "home": "Dallas Cowboys", "away": "Jacksonville Jaguars", "home_abbr": "DAL", "away_abbr": "JAX"}


def _leg(player, team, stat, side, line, plus=None):
    return {"id": f"player:{player.lower().replace(' ', '_')}:{stat}:{side}", "kind": "player", "player": player, "team": team, "pos": None, "stat": stat, "side": side, "line": line, "plus": plus,
            "price": -110, "book": "draftkings", "source": "named"}


def _pregame_placed():
    legs = [_leg("Trevor Lawrence", "JAX", "pass_td", "over", 1.5, 2), _leg("George Pickens", "DAL", "rec", "under", 5.5), _leg("Ryan Flournoy", "DAL", "rec", "over", 2.5, 3)]
    st = T.new_state(PRE_GAME)
    st["legs"] = legs
    st["price_seen"], st["price_boosted"] = 381, True
    return T.talk("I bet $100 at +381 boosted", st, [], {}, [PRE_GAME])["state"]


def test_entering_a_bet_by_script_writes_one_row_and_the_chat_ref_matches(tmp_path, monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import ask_enter_bet as E
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    args = ["--home", "Dallas Cowboys", "--away", "Jacksonville Jaguars", "--date", "2026-12-27", "--price", "381", "--stake", "100", "--boosted",
            "--leg", "Trevor Lawrence|JAX|pass_td|over|1.5", "--leg", "George Pickens|DAL|rec|under|5.5", "--leg", "Ryan Flournoy|DAL|rec|over|2.5"]
    assert E.main(args + ["--dry-run"]) == 0 and not (tmp_path / "ask_ledger.json").exists()
    assert E.main(args) == 0 and E.main(args) == 0                          # twice: still one row
    rows = pls.load_all_predictions(ledger_path=AB.ask_ledger_path())
    assert len(rows) == 1 and rows[0]["stake"] == 100 and rows[0]["odds"] == 381 and rows[0]["features_snapshot"]["boosted"] is True and len(rows[0]["legs"]) == 3
    assert rows[0]["id"] == "ask:" + _pregame_placed()["placed"]["ref"]       # the chat's own ref for the same ticket
