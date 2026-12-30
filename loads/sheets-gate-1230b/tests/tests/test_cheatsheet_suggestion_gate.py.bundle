from syndicate.features.shared import cheat_sheets as cs


def _row(price=155, book="betmgm", ev=-13.1, verdict="value", reasons=None, prices=None, p=0.34):
    return {"suggested": True, "book_prices": prices if prices is not None else ({book: price} if price is not None else {}),
            "check": {"verdict": verdict, "price": price, "book": book if price is not None else None, "ev_market": ev,
                      "p_market": p, "reasons": reasons or ["Not proven yet. Don't bet this on our number alone.",
                                                            "best price beats the fair by -13.1%"]}}


def test_no_quote_is_withheld(monkeypatch):
    monkeypatch.delenv(cs.SUGGESTION_GATE_ENV, raising=False)
    out = cs._gate_suggestion(_row(price=None, ev=None))
    assert out["suggested"] is False and out["check"]["verdict"] == "neutral"
    assert "No book is quoting" in out["suggested_withheld"]


def test_worse_than_fair_names_fanatics_first(monkeypatch):
    monkeypatch.delenv(cs.SUGGESTION_GATE_ENV, raising=False)
    why = cs.suggestion_gate_reason(_row(book="draftkings", price=150, prices={"draftkings": 150, "fanatics": 140}))
    assert "Fanatics pays +140" in why and "against the fair" in why
    why2 = cs.suggestion_gate_reason(_row(book="draftkings", price=-111, ev=-9.1, p=0.5, prices={"draftkings": -111}))
    assert "DraftKings pays -111, -9.1%" in why2


def test_not_a_bet_withheld_and_trust_note_stays_first(monkeypatch):
    monkeypatch.delenv(cs.SUGGESTION_GATE_ENV, raising=False)
    r = _row(price=175, ev=4.95, reasons=["Not a bet. Our numbers for this market have been worse.", "the board suggests it"])
    out = cs._gate_suggestion(r)
    assert out["check"]["reasons"][0].startswith("Not a bet")
    assert out["check"]["reasons"][1].startswith("Not marked as suggested.")
    assert "the board suggests it" not in out["check"]["reasons"]


def test_good_row_untouched_and_off_key(monkeypatch):
    monkeypatch.delenv(cs.SUGGESTION_GATE_ENV, raising=False)
    good = _row(price=175, ev=2.6, reasons=["the board suggests it"])
    assert cs._gate_suggestion(good) is good
    monkeypatch.setenv(cs.SUGGESTION_GATE_ENV, "off")
    bad = _row()
    assert cs._gate_suggestion(bad) is bad
