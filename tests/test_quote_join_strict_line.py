"""`SYNDICATE_QUOTE_JOIN_STRICT_LINE`: a bet's chance is worked out at ONE line; a quote at another line must not stand in for it.

Off (absent) = the old answer, byte for byte; `mark` = the same answer plus `line_mismatch`; `on` = no quote when none is at the bet's own line."""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from syndicate.features.shared import odds_book_quotes as obq
from syndicate.features.shared.odds_book_quotes import append_book_quotes, quote_ref_for_bet

DATE = "2026-12-31"
CAPTURED = "2026-12-31T17:00:00Z"
NOW = datetime(2026, 12, 31, 17, 1, tzinfo=timezone.utc)


def _row(market, selection, price, line, book):
    return {"sport": "nba", "event_id": "evt-1", "home_team": "Brooklyn Nets", "away_team": "Sacramento Kings", "market": market, "selection": selection,
            "bookmaker": book, "price": price, "line": line, "captured_at": CAPTURED}


class StrictLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(obq, "data_root", lambda: Path(self.tmp.name))
        p.start()
        self.addCleanup(p.stop)
        obq._BOOK_QUOTES_CACHE.clear()
        obq._BOOK_QUOTES_INDEX_CACHE.clear()
        rows = [_row("spreads", "Sacramento Kings", -110, -5.0, b) for b in ("fanatics", "draftkings", "fanduel")]
        rows += [_row("spreads", "Brooklyn Nets", -110, 5.0, b) for b in ("fanatics", "draftkings", "fanduel")]
        append_book_quotes(sport="nba", date_str=DATE, rows=rows, captured_at=CAPTURED, publish=False)

    def _ask(self, line):
        return quote_ref_for_bet(sport="nba", date_str=DATE, market="spreads", selection="Sacramento Kings", line=line,
                                 home_team="Brooklyn Nets", away_team="Sacramento Kings", now=NOW)

    def test_off_and_absent_keep_the_old_fallback(self):
        with patch.dict(os.environ):
            os.environ.pop("SYNDICATE_QUOTE_JOIN_STRICT_LINE", None)
            ref = self._ask(-4.5)
        self.assertIsNotNone(ref)
        self.assertEqual(ref.get("line"), -5.0)
        self.assertNotIn("line_mismatch", ref)

    def test_mark_stamps_the_mismatch_and_changes_nothing_else(self):
        with patch.dict(os.environ, {"SYNDICATE_QUOTE_JOIN_STRICT_LINE": "mark"}):
            ref = self._ask(-4.5)
            same = self._ask(-5.0)
        self.assertEqual(ref["line_mismatch"], {"asked": -4.5, "quoted": -5.0})
        self.assertNotIn("line_mismatch", same)

    def test_on_refuses_a_different_line_and_keeps_a_matching_one(self):
        with patch.dict(os.environ, {"SYNDICATE_QUOTE_JOIN_STRICT_LINE": "on"}):
            self.assertIsNone(self._ask(-4.5))
            self.assertIsNotNone(self._ask(-5.0))
            self.assertIsNotNone(self._ask(None))      # moneyline / no line asked: nothing to compare

    def test_a_typo_is_off(self):
        with patch.dict(os.environ, {"SYNDICATE_QUOTE_JOIN_STRICT_LINE": "yes"}):
            self.assertEqual(obq.strict_line_mode(), "off")


if __name__ == "__main__":
    unittest.main()
