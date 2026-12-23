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


def test_value_chip_stays_bright_on_not_proven_but_dims_on_not_a_bet():
    assert 'const dimVerdict = c => isHeld(c) && !(c.verdict === "value" && !trustChip(c));' in HTML
    assert 'isHeld(c) ? " muted"' not in HTML      # every verdict chip goes through dimVerdict
    assert HTML.count("dimVerdict(c)") >= 3        # use sites: verdictChip (card and streak chip) and the two tables
