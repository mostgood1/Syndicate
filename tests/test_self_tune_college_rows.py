import json

import pytest

from scripts.self_tune import college_rows as cr
from scripts.self_tune import run as st


def _q(home, away, book, sel, price, cap, start="2026-12-13 19:00:00+00:00"):
    return json.dumps({"captured_at": cap, "commence_time": start, "home_team": home, "away_team": away,
                       "bookmaker": book, "market": "h2h", "segment": "full", "selection": sel, "price": price})


def test_predict_is_the_served_blend():
    rows = [{"raw": 0.7, "book": 0.6}]
    assert cr.predict_weight(rows, 0.0)[0] == pytest.approx(0.6)
    assert cr.predict_weight(rows, 1.0)[0] == pytest.approx(0.7)
    assert 0.6 < cr.predict_weight(rows, 0.5)[0] < 0.7


def test_closing_probs_last_pregame_quote_per_book_devigged_and_averaged():
    lines = [
        _q("A", "B", "fd", "home", -200, "2026-12-13T17:00:00+00:00"),
        _q("A", "B", "fd", "away", 170, "2026-12-13T17:00:00+00:00"),
        _q("A", "B", "fd", "home", -150, "2026-12-13T18:00:00+00:00"),   # later pregame: wins
        _q("A", "B", "fd", "away", 130, "2026-12-13T18:00:00+00:00"),
        _q("A", "B", "fd", "home", -900, "2026-12-13T19:30:00+00:00"),   # in play: ignored
        _q("A", "B", "dk", "home", -110, "2026-12-13T18:00:00+00:00"),
        _q("A", "B", "dk", "away", -110, "2026-12-13T18:00:00+00:00"),
        _q("A", "B", "mg", "home", -120, "2026-12-13T18:00:00+00:00"),   # one-sided: ignored
    ]
    p, n = cr.closing_book_probs(lines)[("A", "B")]
    fd = (150 / 250) / (150 / 250 + 100 / 230)
    assert n == 2
    assert p == pytest.approx((fd + 0.5) / 2)


def test_rows_for_day_joins_flips_and_skips(tmp_path, monkeypatch):
    import syndicate.features.shared.team_aliases as ta

    monkeypatch.setattr(ta, "chip_join_key", lambda league, name: name.lower())
    src = tmp_path / "ncaab_source"
    (src / "data" / "pregame_sim").mkdir(parents=True)
    (src / "data" / "scoreboard").mkdir(parents=True)
    (src / "tracking" / "book_quotes").mkdir(parents=True)
    sims = {"games": {
        "1": {"home_win_prob": 0.7, "home": {"key": "a"}, "away": {"key": "b"}},
        "2": {"home_win_prob": 0.4, "home": {"key": "c"}, "away": {"key": "d"}},   # book has it reversed
        "3": {"home_win_prob": 0.5, "home": {"key": "e"}, "away": {"key": "f"}},   # no book
        "4": {"home_win_prob": 0.5, "home": {"key": "g"}, "away": {"key": "h"}},   # not final
    }}
    (src / "data" / "pregame_sim" / "pregame_sim_2026-12-13.json").write_text(json.dumps(sims))
    fin = lambda eid, hs, as_, final=True: {"event_id": eid, "home": {"score": hs}, "away": {"score": as_},
                                            "live_state": {"final": final}}
    sb = {"games": [fin("1", 70, 60), fin("2", 50, 60), fin("3", 1, 0), fin("4", 0, 0, False)]}
    (src / "data" / "scoreboard" / "scoreboard_2026-12-13.json").write_text(json.dumps(sb))
    quotes = [_q("A", "B", "dk", "home", -110, "2026-12-13T18:00:00+00:00"),
              _q("A", "B", "dk", "away", -110, "2026-12-13T18:00:00+00:00"),
              _q("D", "C", "dk", "home", -300, "2026-12-13T18:00:00+00:00"),
              _q("D", "C", "dk", "away", 300, "2026-12-13T18:00:00+00:00")]
    (src / "tracking" / "book_quotes" / "2026-12-13.jsonl").write_text("\n".join(quotes) + "\n")
    rows, skip = cr.rows_for_day(tmp_path, "ncaab", "2026-12-13")
    by = {r["game"]: r for r in rows}
    assert set(by) == {"ncaab:1", "ncaab:2"}
    assert by["ncaab:1"]["y"] == 1 and by["ncaab:1"]["book"] == pytest.approx(0.5)
    assert by["ncaab:2"]["y"] == 0 and by["ncaab:2"]["book"] == pytest.approx(0.25)   # flipped: home C is the dog
    assert skip == {"no_final": 1, "no_raw": 0, "no_book": 1}


def test_declaration_validates():
    decls = [d for d in st.load_declarations("college_basketball")]
    assert [d["id"] for d in decls] == ["college_basketball.margin_model_weight"]
    assert st.validate(decls[0]) == []
