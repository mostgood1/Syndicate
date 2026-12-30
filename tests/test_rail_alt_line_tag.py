"""Rail card: Fanatics first, DraftKings second, and an alternate-line tag (Amyn 2026-12-30). Display only.

The callout row can be an alternate number (todo #803) and the card never said so. The card now says "alternate line, main is N" with Fanatics's then
DraftKings's price at the main number, only when both rows are known and fresh; otherwise it says the main line isn't known; with the same number
shown as the main it says nothing extra."""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess

import pytest

from syndicate.features.shared import live_rail_rows as lrr

_TPL = (pathlib.Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html").read_text(encoding="utf-8")


def _card(prices):
    q = {"bookmaker": "betmgm", "book_age_seconds": 12.0}
    if prices is not None:
        q["book_prices"] = prices
    return {"kind": "game", "market_state": "live", "market": "totals", "line": 141.5, "quote": q}


def test_draftkings_price_is_carried_like_fanatics():
    q = lrr.trim_row(_card({"draftkings": -105, "fanatics": -110}))["quote"]
    assert q["draftkings_price"] == -105 and q["fanatics_price"] == -110


def test_no_draftkings_is_none_and_no_book_prices_is_absent():
    assert lrr.trim_row(_card({"fanatics": -110}))["quote"]["draftkings_price"] is None
    assert "draftkings_price" not in lrr.trim_row(_card(None))["quote"]


def test_the_page_has_the_tag_wording_and_the_freshness_rule():
    for needle in ("alternate line, main is", "main line isn't known", "LIVE_RAIL_ALT_FRESH_SECONDS", "no ${name} line"):
        assert needle in _TPL


def _render(markets):
    a = _TPL.index("    const signedPrice")
    b = _TPL.index("    const fanRow = fanLines.length")
    js = "const summary={markets:" + json.dumps(markets) + "};\n" + _TPL[a:b] + "\nconsole.log(JSON.stringify(fanLines));"
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-400:]
    return json.loads(out.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_wording_for_same_number_alternate_known_and_unknown():
    base = {"short": "Tot", "segment": "full", "fanaticsSide": "over", "fanaticsLine": 145.5}
    same = _render([{**base, "fanaticsLine": 139.5, "fanatics": -110, "draftkings": -105, "mainInfo": None}])
    assert same == ["Tot 139.5 over: Fanatics -110 · DraftKings -105"]
    known = _render([{**base, "fanatics": -115, "draftkings": None, "mainInfo": {"known": True, "line": 139.5, "fan": -110, "dk": -112}}])
    assert known == ["Tot 145.5 over: Fanatics -115 · no DraftKings line · alternate line, main is 139.5: Fanatics -110 · DraftKings -112"]
    unknown = _render([{**base, "fanatics": None, "draftkings": -120, "mainInfo": {"known": False, "line": 139.5}}])
    assert unknown == ["Tot 145.5: no Fanatics line at this number · DraftKings -120 · main line isn't known"]
    assert "alternate line" not in unknown[0]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_fanatics_stays_first_in_every_variant():
    base = {"short": "Tot", "segment": "full", "fanaticsSide": "over", "fanaticsLine": 145.5, "fanatics": -115, "draftkings": -105}
    for info in (None, {"known": True, "line": 139.5, "fan": -110, "dk": -112}):
        text = _render([{**base, "mainInfo": info}])[0]
        assert text.index("Fanatics") < text.index("DraftKings")
        if info:
            tail = text.split("alternate line")[1]
            assert tail.index("Fanatics") < tail.index("DraftKings")
