"""The page half of the live-read headline (lane syndicate-live-desk): readParts splits a paragraph of our read into bold key numbers and small muted notes; the headline and the paragraphs are built from text nodes."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
VIEW = ROOT / "syndicate" / "static" / "scenario" / "board_card_view.js"


def _parts(text):
    code = "const v=require(%s);process.stdout.write(JSON.stringify(v.readParts(%s)))" % (json.dumps(str(VIEW)), json.dumps(text))
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


def _show(parts):
    return [("**" if p["b"] else "~~" if p["m"] else "") + p["t"] for p in parts]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_key_numbers_bold_and_notes_muted_on_the_three_real_paragraphs():
    a = _show(_parts("Our pregame number for this game: 155.1 points (3.9 a minute; 200 simulated games from player ratings, 154.8 before calibrating to past closing lines on average (632 games)). That is our ratings talking, not this game's betting line."))
    assert a[1] == "**155.1" and a[3].startswith("~~(3.9 a minute") and a[3].endswith("(632 games))")
    b = _show(_parts("Our past-game table (past games at this clock and lead; 750 similar spots): about 106 more points, so a final game total near 150, with the middle 80% of those games from about 130 to 171."))
    assert "**106" in b and "**150" in b and b[-2] == "~~, with the middle 80% of those games from about 130 to 171" and "~~(past games at this clock and lead; 750 similar spots)" in b
    c = _show(_parts("Both numbers: ours 150 (range 130 to 171), the books' middle 153.5; between them is 150 to 154. The books' line sits ABOVE our table: our table is on the under side of it."))
    assert "**150" in c and "**153.5" in c and "**150 to 154" in c and "~~(range 130 to 171)" in c
    # nothing is lost or changed: the parts join back to the original text
    txt = "Both numbers: ours 150 (range 130 to 171), the books' middle 153.5; between them is 150 to 154."
    assert "".join(p["t"] for p in _parts(txt)) == txt


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_text_that_cannot_be_split_safely_stays_one_plain_part():
    assert _parts("unbalanced (text ours 150") == [{"t": "unbalanced (text ours 150", "b": False, "m": False}]
    assert _parts("") == []


def test_headline_and_paragraphs_use_text_nodes_only():
    src = (ROOT / "syndicate" / "static" / "scenario" / "ask.js").read_text(encoding="utf-8")
    seg = src[src.index("function cpRichP"):src.index("function cpPaintCard")]
    assert "innerHTML" not in seg and "createTextNode" in seg and 'el("strong"' in seg
    assert "cpHeadline(box, s.headline);" in src                 # first line of the read, right under the segment tabs; none when the server sends none
    assert "if (!h || !h.parts || !h.parts.length) return;" in src
