"""ask_bar.js sends `sport` for every sport the board shows a card for (2026-12-04: wncaab was missing)."""
from __future__ import annotations

import re
from pathlib import Path

from syndicate.blueprints.ask_the_syndicate_data import _fetchers_for_sport

ASK = Path(__file__).resolve().parents[1] / "syndicate" / "static" / "shared" / "ask_bar.js"


def _routable() -> set[str]:
    m = re.search(r"const ROUTABLE_SPORTS = new Set\(\[([^\]]*)\]\)", ASK.read_text(encoding="utf-8"))
    return set(re.findall(r'"(\w+)"', m.group(1)))


def test_wncaab_is_routable():
    assert {"ncaab", "wncaab"} <= _routable()


def test_every_routable_sport_reaches_the_board_fetcher():
    for sport in _routable():
        names = [getattr(f, "__name__", "") for f in _fetchers_for_sport(sport, "who should I bet")]
        assert "_board_candidates_evidence" in names, sport
