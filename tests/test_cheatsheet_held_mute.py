from pathlib import Path

from syndicate.features.shared import cheat_sheets as cs

HTML = (Path(cs.__file__).resolve().parents[2] / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")


def test_not_proven_gets_its_own_muted_chip_and_dims_the_verdict():
    assert 'indexOf("Not proven yet.") === 0' in HTML
    assert ".chip.unprovenmk" in HTML
    assert "const isHeld = c => !!trustChip(c) || !!unprovenChip(c);" in HTML


def test_ev_cell_is_muted_on_every_held_row_in_cards_and_tables():
    assert ".ev.held" in HTML
    assert HTML.count('isHeld(c) ? "held"') == 3     # card, game-line table, every-prop table
