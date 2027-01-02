"""Saving a college total from the Ask card: explicit, once per bet, record only, graded from the final box for full-game totals, first-half totals marked not graded yet."""
import json

import pytest

from syndicate.features.scenario import college_bets as CB


def _root(tmp_path, on=True, final=False, home=88, away=70):
    sc = tmp_path / "scenario"; sc.mkdir()
    (sc / "live_box_ncaab.json").write_text(json.dumps({"games": {"9": {"home": "Houston", "away": "Corpus Christi", "home_pts": home, "away_pts": away, "period": 2, "state": "post" if final else "in", "final": final}}}))
    if on:
        (sc / "ask_log_bets.json").write_text(json.dumps({"on": True}))
    return tmp_path


def test_off_by_default_writes_nothing(tmp_path):
    root = _root(tmp_path, on=False); led = tmp_path / "ledger.json"
    with pytest.raises(ValueError, match="off"):
        CB.save(root, eid="9", seg="g", side="under", line=158.5, price=-115, stake=50, book="fanatics", ledger_path=led)
    assert not led.exists()


def test_one_row_per_bet_with_every_field_and_a_second_tap_is_not_a_second_row(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    r1 = CB.save(root, eid="9", seg="g", side="under", line=158.5, price=-115, stake=50, book="Fanatics", ledger_path=led, now=1_800_000_000)
    r2 = CB.save(root, eid="9", seg="g", side="under", line=158.5, price=-115, stake=50, book="fanatics", ledger_path=led, now=1_800_000_060)
    assert r1["ref"] == r2["ref"]
    rows = CB.listing(root, ledger_path=led)
    assert len(rows) == 1 and rows[0]["odds"] == -115 and rows[0]["stake"] == 50 and rows[0]["book"] == "fanatics" and rows[0]["result"] == "open"
    assert "Under 158.5 Corpus Christi @ Houston (Full game)" == rows[0]["selection"] and rows[0]["saved_at"]
    CB.save(root, eid="9", seg="g", side="over", line=158.5, price=-105, stake=25, book="fanatics", ledger_path=led)
    assert len(CB.listing(root, ledger_path=led)) == 2


def test_full_game_totals_grade_from_the_final_box_and_first_half_does_not(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    CB.save(root, eid="9", seg="g", side="under", line=170.5, price=-110, stake=20, book="fanatics", ledger_path=led)
    CB.save(root, eid="9", seg="g", side="over", line=158.0, price=-110, stake=20, book="fanatics", ledger_path=led)
    CB.save(root, eid="9", seg="h1", side="under", line=75.5, price=-110, stake=20, book="fanatics", ledger_path=led)
    _root_final = json.loads((tmp_path / "scenario" / "live_box_ncaab.json").read_text())
    _root_final["games"]["9"].update({"final": True, "state": "post"})            # 158 total: under 170.5 wins, over 158.0 pushes
    (tmp_path / "scenario" / "live_box_ncaab.json").write_text(json.dumps(_root_final))
    res = {r["selection"]: r["result"] for r in CB.listing(root, ledger_path=led)}
    assert res["Under 170.5 Corpus Christi @ Houston (Full game)"] == "won" and res["Over 158 Corpus Christi @ Houston (Full game)"] == "push"
    assert res["Under 75.5 Corpus Christi @ Houston (1st half)"] == "not confirmed"


def test_bad_inputs_are_refused_and_the_game_must_be_on_the_list(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    for kw in (dict(price=50), dict(stake=0), dict(stake=20000), dict(line="x"), dict(eid="404")):
        a = dict(eid="9", seg="g", side="under", line=158.5, price=-115, stake=50, book="fanatics"); a.update(kw)
        with pytest.raises(ValueError):
            CB.save(root, ledger_path=led, **a)
    assert not led.exists() or CB.listing(root, ledger_path=led) == []


def test_a_placed_bet_saves_for_a_womens_game_and_for_a_game_no_longer_listed(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    (root / "scenario" / "live_box_wncaab.json").write_text(json.dumps({"games": {"77": {"home": "Boston College", "away": "Louisville", "state": "in"}}}))
    r = CB.save(root, eid="77", seg="g", side="under", line=146.5, price=-110, stake=250, book="fanatics", ledger_path=led, now=1_800_000_000)
    assert "Louisville @ Boston College" in r["selection"]
    r2 = CB.save(root, eid="555", seg="h1", side="under", line=60.5, price=-110, stake=50, book="fanatics", ledger_path=led, now=1_800_000_000, away="A", home="B")
    assert "A @ B" in r2["selection"]
    with pytest.raises(ValueError):
        CB.save(root, eid="556", seg="g", side="under", line=60.5, price=-110, stake=50, book="fanatics", ledger_path=led)


def test_a_boosted_bet_and_any_sportsbook_name_are_kept_and_the_capability_flag_is_exposed(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    r = CB.save(root, eid="9", seg="g", side="under", line=158.5, price=-110, stake=50, book="Hard Rock Bet", boosted=True, ledger_path=led, now=1_800_000_000)
    row = CB.listing(root, ledger_path=led)[0]
    assert row["boosted"] is True and row["book_name"] == "Hard Rock Bet" and row["book"] in ("hardrockbet", "other")
    assert CB.CAPABILITIES["save_any_game"] and CB.CAPABILITIES["womens"] and CB.CAPABILITIES["finished_games"]


def test_a_bet_saved_at_8_33_pm_central_gets_the_central_game_date_not_the_utc_one(tmp_path):
    from datetime import datetime, timezone
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    t = datetime(2026, 12, 31, 2, 33, tzinfo=timezone.utc).timestamp()          # 8:33 PM CT on 12-30 is 02:33 UTC on 12-31
    CB.save(root, eid="31", seg="g", side="under", line=139.5, price=-122, stake=100, book="betrivers", ledger_path=led, now=t, away="Duke", home="Georgia Tech")
    row = CB.listing(root, ledger_path=led, now=t)[0]
    assert row["game_date"] == "2026-12-30" and row["result"] == "open"
    assert CB.game_date_central({"start": "2026-12-31T02:00Z"}, t) == "2026-12-30"          # the game's own start wins
    assert CB.game_date_central({"start": "2026-12-31T19:00Z"}, t) == "2026-12-31"
    assert CB.game_date_central({}, t) == "2026-12-30"
