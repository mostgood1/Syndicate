"""The rest-of-period table must put each point in the window where it was scored: the score at the END of the last play that started before the mark
is the 'already scored' side; plays that start at or after the mark (a kick snapped with :03 left) are the 'still to come' side."""
import importlib.util
from pathlib import Path

import pandas as pd

spec = importlib.util.spec_from_file_location("brp", Path(__file__).resolve().parents[1] / "scripts" / "build_nfl_rest_points.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)


def test_scores_land_in_the_window_they_were_scored_in():
    rows = [  # game_seconds_remaining at the START of each play, scores AFTER each play
        (3600, 0, 0, "Half1"), (3000, 7, 0, "Half1"), (2990, 7, 0, "Half1"),       # a touchdown at 3000 (extra point row after it)
        (1900, 7, 0, "Half1"), (1850, 7, 0, "Half1"),
        (1803, 10, 0, "Half1"),                                                        # a field goal snapped with :03 left in the half
        (1800, 10, 0, "Half2"), (900, 10, 7, "Half2"), (0, 10, 7, "Half2")]
    df = pd.DataFrame(rows, columns=["game_seconds_remaining", "total_home_score", "total_away_score", "game_half"])
    df["game_id"], df["season"], df["season_type"], df["total_line"] = "G", 2024, "REG", 47.5
    g = B.games_table(df)[0]
    h1 = dict(zip(B.GRID_H1, g["h1"]))
    gg = dict(zip(B.GRID_G, g["g"]))
    assert h1[0] == 0 and h1[60] == 3            # at zero left the kick snapped with :03 left has been scored; with one minute left it is still to come
    assert h1[120] == 3                          # still to come at 2:00 (nothing scored between 1850 and 1803 except the kick)
    assert h1[1500] == 10 and h1[1140] == 3      # the touchdown (3000 = 1200 left in the half) is still to come at 25:00 left and already scored with 19:00 left
    assert h1[1800] == 10                        # at the start of the half all 10 points are still to come
    assert gg[0] == 0 and gg[900] == 7 and gg[3600] == 17
