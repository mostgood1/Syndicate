from scripts.poll_pregame_lineups import WINDOW, parse_nba_report

TOKENS = ("12/25/2026 02:30 (ET) MIA@BOS Miami Heat Wiggins, Andrew Available Injury/Illness - Low Back Spasms "
          "Boston Celtics Williams, Amari Out Injury/Illness - Wisdom Teeth Extraction 05:00 (ET) PHI@LAL Philadelphia 76ers "
          "Embiid, Joel Out Injury/Illness - Left Ankle Sprain Los Angeles Lakers Doncic, Luka Out Injury/Illness - Right Quadriceps Contusion "
          "James, LeBron Available Injury/Illness - Low Back Management").split()


def test_parse_nba_report_splits_teams_players_status_reason():
    rows = parse_nba_report(TOKENS)
    assert [r["player"] for r in rows] == ["Wiggins, Andrew", "Williams, Amari", "Embiid, Joel", "Doncic, Luka", "James, LeBron"]
    assert rows[1]["team"] == "Boston Celtics" and rows[1]["matchup"] == "MIA@BOS" and rows[1]["reason"].endswith("Wisdom Teeth Extraction")
    assert rows[2]["matchup"] == "PHI@LAL" and rows[2]["time"] == "05:00" and rows[3]["team"] == "Los Angeles Lakers"
    assert rows[4]["status"] == "Available"


def test_not_yet_submitted_and_windows():
    rows = parse_nba_report("12/25/2026 05:00 (ET) PHI@LAL Philadelphia 76ers NOT YET SUBMITTED".split())
    assert rows[0]["status"] == "NOT YET SUBMITTED" and rows[0]["player"] == ""
    assert WINDOW["nfl"][0] > WINDOW["nba"][0]
