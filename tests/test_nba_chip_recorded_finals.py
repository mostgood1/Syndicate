"""Past-date NBA chips take their finals' scores from the settlement rows (todo #871, 2026-12-02).

The bug: a past date's NBA game is the game-cards row, called final by `_normalized_game_status` because its tip
is over 3 h ago, with no score anywhere. Every rebuilt past-date NBA chip read FINAL with null scores.
"""

from __future__ import annotations

import unittest
from unittest import mock

from syndicate.features.nba.cards import _game_from_row
from syndicate.features.shared import game_chip_finals as gf
from syndicate.features.shared import game_chip_scoreboard as gs
from syndicate.features.shared import settlement_sport_rows as rows

DAY = "2026-11-25"


def _cards_game(away_tri, away_name, home_tri, home_name, tip="2026-11-26T01:00:00Z", game_id="1"):
    """A past-date NBA game exactly as the provider hands it to the chip builder."""
    return _game_from_row(
        {"visitor_team": away_name, "home_team": home_name, "away_tri": away_tri, "home_tri": home_tri,
         "commence_time": tip, "game_id": game_id},
        idx=1, selected_date=DAY, rec_index={}, sim_index={}, props_index={},
    )


def _row(away, away_pts, home, home_pts, game_id="0022500300"):
    return rows._score_row("nba", game_id, home, away, float(home_pts), float(away_pts), "test", game_date=DAY)


class _Provider:
    slug = "nba"

    def __init__(self, games):
        self._games = games

    def resolve_context(self, *, requested_date):
        return mock.Mock(context_label=requested_date)

    def is_active(self, *, today_value, context_label):
        return context_label == today_value

    def games(self, context, *, is_active_today, include_upcoming=False):
        return [dict(g) for g in self._games]


class NbaRecordedFinals(unittest.TestCase):
    def setUp(self) -> None:
        gs._cache.clear()

    def _build(self, games, score_rows, today="2026-12-02"):
        provider = _Provider(games)
        with mock.patch.object(gf, "central_today_iso", return_value=today), \
                mock.patch.object(gs, "central_today_iso", return_value=today), \
                mock.patch.object(rows, "nba_rows_for_date", return_value=score_rows), \
                mock.patch("syndicate.features.shared.sport_data_provider.get_sport_data_provider", return_value=provider), \
                mock.patch.object(gs, "_attach_linescore"), mock.patch.object(gs, "_attach_trend"), \
                mock.patch.object(gs, "_attach_board_plays"), mock.patch.object(gs, "_attach_intervals"):
            gs._cache.clear()
            return gs.build_game_chips(DAY, ["nba"])

    def test_the_bug_without_a_score_row_final_has_no_score(self) -> None:
        chips = self._build([_cards_game("GSW", "Golden State Warriors", "HOU", "Houston Rockets")], [])
        self.assertEqual(chips[0]["state"], "final")
        self.assertIsNone(chips[0]["away"].get("score"))
        self.assertIsNone(chips[0]["home"].get("score"))

    def test_recorded_final_gives_the_chip_its_score(self) -> None:
        # The ESPN abbreviations (GS, NY) resolve to the cards' tris (GSW, NYK).
        games = [_cards_game("GSW", "Golden State Warriors", "HOU", "Houston Rockets"),
                 _cards_game("NYK", "New York Knicks", "BOS", "Boston Celtics", game_id="2")]
        chips = self._build(games, [_row("GS", 104, "HOU", 111), _row("NY", 99, "BOS", 101, "0022500301")])
        self.assertEqual([(c["state"], c["away"]["score"], c["home"]["score"]) for c in chips],
                         [("final", "104", "111"), ("final", "99", "101")])

    def test_off_equals_the_old_build(self) -> None:
        # Reachability: off != on, and off is exactly the pre-fix chip.
        games = [_cards_game("GSW", "Golden State Warriors", "HOU", "Houston Rockets")]
        score_rows = [_row("GS", 104, "HOU", 111)]
        on = self._build(games, score_rows)
        with mock.patch.dict("os.environ", {gf.NBA_RECORDED_FINALS_ENV: "off"}):
            off = self._build(games, score_rows)
        baseline = self._build(games, [])
        self.assertNotEqual(on, off)
        self.assertEqual(off, baseline)

    def test_unmatched_game_is_unchanged(self) -> None:
        game = _cards_game("GSW", "Golden State Warriors", "HOU", "Houston Rockets")
        with mock.patch.object(gf, "central_today_iso", return_value="2026-12-02"), \
                mock.patch.object(rows, "nba_rows_for_date", return_value=[_row("LAL", 100, "DEN", 90)]):
            out = gf.apply_nba_recorded_finals([game], DAY)
        self.assertIs(out[0], game)

    def test_today_and_future_are_untouched(self) -> None:
        game = _cards_game("GSW", "Golden State Warriors", "HOU", "Houston Rockets")
        reader = mock.Mock(return_value=[_row("GS", 104, "HOU", 111)])
        with mock.patch.object(gf, "central_today_iso", return_value=DAY), \
                mock.patch.object(rows, "nba_rows_for_date", reader):
            self.assertEqual(gf.apply_nba_recorded_finals([game], DAY), [game])
            self.assertEqual(gf.apply_nba_recorded_finals([game], "2026-11-26"), [game])
        reader.assert_not_called()

    def test_a_game_stuck_live_at_the_roll_closes(self) -> None:
        game = _cards_game("GSW", "Golden State Warriors", "HOU", "Houston Rockets")
        game["status"] = {"status": "Live", "in_progress": True, "is_live": True, "final": False}
        game["live_state"] = {"in_progress": True, "final": False, "status": "Q4 1:12", "away_pts": 98, "home_pts": 101}
        chips = self._build([game], [_row("GS", 104, "HOU", 111)])
        self.assertEqual((chips[0]["state"], chips[0]["away"]["score"], chips[0]["home"]["score"]), ("final", "104", "111"))

    def test_a_reader_failure_costs_nothing(self) -> None:
        game = _cards_game("GSW", "Golden State Warriors", "HOU", "Houston Rockets")
        with mock.patch.object(gf, "central_today_iso", return_value="2026-12-02"), \
                mock.patch.object(rows, "nba_rows_for_date", side_effect=OSError("disk")):
            self.assertEqual(gf.apply_nba_recorded_finals([game], DAY), [game])


if __name__ == "__main__":
    unittest.main()
