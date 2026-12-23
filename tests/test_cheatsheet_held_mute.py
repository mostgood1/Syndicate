from pathlib import Path

from syndicate.features.shared import cheat_sheets as cs

HTML = (Path(cs.__file__).resolve().parents[2] / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")


def test_not_proven_gets_its_own_muted_chip_and_dims_the_verdict():
    assert 'indexOf("Not proven yet.") === 0' in HTML
    assert ".chip.unprovenmk" in HTML
    assert "const isHeld = c => !!trustChip(c) || !!unprovenChip(c);" in HTML


def test_ev_cell_keeps_its_colour_on_held_rows():
    # The EV cell is the best price vs the de-vigged consensus (ev_market): it does not rest on our number, so a held
    # row still shows a real price advantage in green. Only the verdict chip is dimmed.
    assert ".ev.held" not in HTML
    assert 'isHeld(c) ? "held"' not in HTML
