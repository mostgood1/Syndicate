"""/intelligence is a Jinja template full of JavaScript: a stray `{{` or `{%` inside a JS template literal is read as a
Jinja tag and the page returns 500 (12-22: `${{ beats_market: ... }[x]}` in a rail explainer did exactly that for about
30 s on the fleet). The JS tests read the file as plain text and never see it, so this one compiles and renders it through
the app's own Jinja environment."""
from __future__ import annotations

import re
from pathlib import Path

from syndicate.app import app

TEMPLATE = Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html"


def test_intelligence_template_compiles_in_the_apps_jinja_environment():
    # raises TemplateSyntaxError on a stray `{{` / `{%` in the JavaScript
    app.jinja_env.get_template("intelligence.html")


def test_no_js_template_literal_opens_a_jinja_tag():
    """`${{` (an object literal straight after `${`) is the shape that breaks; `${ {` is fine."""
    source = TEMPLATE.read_text(encoding="utf-8")
    bad = [i + 1 for i, line in enumerate(source.splitlines()) if "${{" in line]
    assert bad == [], f"`${{{{` on line(s) {bad}: Jinja reads it as a tag; hoist the object to a const or write `${{ {{`"


def test_every_double_brace_in_the_template_is_a_real_jinja_expression():
    """The template's genuine `{{ ... }}` expressions are all of the form {{ name... }} on one line; a `{{` that is not
    followed by an identifier / quote / paren is JavaScript the Jinja lexer will mangle."""
    source = TEMPLATE.read_text(encoding="utf-8")
    for n, line in enumerate(source.splitlines(), 1):
        for m in re.finditer(r"\{\{", line):
            tail = line[m.end():].lstrip()
            assert re.match(r"[A-Za-z_\"'(\-]", tail), f"line {n}: `{line.strip()[:100]}`"
