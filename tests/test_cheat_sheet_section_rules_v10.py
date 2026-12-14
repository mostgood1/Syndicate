"""Cheat-sheet section rules v10 (todo 862, graded 2026-12-08 against the close): a player-vs-player pick also needs a
shown EV of 0 or better (`check.ev_market >= 0`). Every rule is pinned against v9 on the same rows (off != on)."""
from __future__ import annotations

import pytest

from syndicate.features.shared import cheat_sheets as cs


def _scorer(player, ev, *, side="over", poss=80, hist_side="over", event_id="e1"):
    return {"player": player, "market": "player_points", "side": side, "line": 20.5, "books_quoting": 5,
            "event_id": event_id, "commence_time": "2026-12-10T01:00:00Z",
            "check": {"verdict": "neutral", "ev_market": ev, "price": -110, "p_market": 0.5, "book": "fanduel",
                      "two_sided": True},
            "pvp": {"kind": "scorer_vs_defenders", "line": {"poss": poss}, "side": hist_side}}


def _monkey_pvp(monkeypatch):
    # The pvp shape helpers read the row's own `pvp`; pin them so the test is about the v10 floor only.
    monkeypatch.setattr(cs, "_pvp_kind", lambda r: (r.get("pvp") or {}).get("kind"))
    monkeypatch.setattr(cs, "_pvp_stat", lambda r, k: ((r.get("pvp") or {}).get("line") or {}).get(k) or 0)
    monkeypatch.setattr(cs, "pvp_points_to_side", lambda r: (r.get("pvp") or {}).get("side") == r.get("side"))
    monkeypatch.setattr(cs, "featurable", lambda r: True)


def test_v10_is_current():
    assert cs.SECTION_RULES == 10


def test_v10_drops_only_the_negative_ev_pvp_picks(monkeypatch):
    _monkey_pvp(monkeypatch)
    rows = [_scorer("Plus", 3.0, event_id="e1"), _scorer("Zero", 0.0, event_id="e2"),
            _scorer("Minus", -1.5, event_id="e3"), _scorer("NoPrice", None, event_id="e4"),
            _scorer("WrongSide", 4.0, hist_side="under", event_id="e5")]
    v9, v10 = cs.sections(rows, rules=9), cs.sections(rows, rules=10)
    names = lambda s: {rows[i]["player"] for i in s["pvp_scorers"]}
    assert names(v9) >= {"Plus", "Zero", "Minus"} and "WrongSide" not in names(v9)
    assert names(v10) == {"Plus", "Zero"}                                     # off != on
    for key in set(v9) - {"pvp_scorers"}:
        assert v10[key] == v9[key], key                                       # every other section unchanged
    assert len(v10["every_prop"]) == len(rows)                                # the rows stay on the page


@pytest.mark.parametrize("rules", [2, 5, 9])
def test_an_older_sheet_keeps_its_own_rule(monkeypatch, rules):
    _monkey_pvp(monkeypatch)
    rows = [_scorer("Minus", -1.5)]
    assert [rows[i]["player"] for i in cs.sections(rows, rules=rules)["pvp_scorers"]] == ["Minus"]


def test_the_page_says_why_under_v10():
    from pathlib import Path
    page = (Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")
    assert '(rulesOf(d) >= 10 ? " From rules v10, also only when the price is fair or better' in page
