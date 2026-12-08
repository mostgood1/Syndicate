"""The rail's Bet slip link (intelligence.html `#board-bet-slip-link`, lane layer2-rail-monitor, user 2026-12-07).

Display only. The link is hidden in the HTML and revealed by one read of /api/bet-slip only when it answers
`enabled: true`, so it follows the bet slip page's own switch (SYNDICATE_BET_SLIP, absent = off). The JS test runs
the template's own reveal script under node against a fake DOM and fetch.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html"


def _source() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def test_link_points_at_bet_slip_and_starts_hidden():
    tag = re.search(r'<a id="board-bet-slip-link"[^>]*>', _source())
    assert tag, "the rail has no Bet slip link"
    assert 'href="/bet-slip"' in tag.group(0)
    assert re.search(r"\shidden(\s|>)", tag.group(0)), "the link must start hidden (switch off = never shown)"


def _reveal_script() -> str:
    scripts = re.findall(r"<script>\s*(// BET SLIP LINK.*?)</script>", _source(), flags=re.S)
    assert len(scripts) == 1, "exactly one Bet slip reveal script"
    return scripts[0]


def _run(payload, *, ok: bool = True) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    harness = """
const els = {
  "board-bet-slip-link": { hidden: true },
  "board-bet-slip-link-count": { textContent: "" },
};
global.document = { getElementById: (id) => els[id] || null };
const PAYLOAD = %s, OK = %s;
global.fetch = (url) => {
  if (url !== "/api/bet-slip") throw new Error("unexpected url " + url);
  return Promise.resolve({ ok: OK, json: () => Promise.resolve(PAYLOAD) });
};
%s
setTimeout(() => process.stdout.write(JSON.stringify({
  hidden: els["board-bet-slip-link"].hidden,
  text: els["board-bet-slip-link-count"].textContent,
})), 20);
""" % (json.dumps(payload), "true" if ok else "false", _reveal_script())
    out = subprocess.run([node, "-e", harness], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def test_switch_off_keeps_the_link_hidden():
    assert _run({"enabled": False})["hidden"] is True


def test_route_missing_keeps_the_link_hidden():
    assert _run(None, ok=False)["hidden"] is True


def test_switch_on_shows_the_link_with_the_pick_count():
    seen = _run({"enabled": True, "picks": [{}, {}, {}], "no_bet": False})
    assert seen == {"hidden": False, "text": "3 picks to place at DraftKings and Fanatics"}


def test_switch_on_with_no_picks_still_shows_the_link():
    seen = _run({"enabled": True, "picks": [], "no_bet": True})
    assert seen["hidden"] is False
    assert seen["text"].startswith("No bet right now")
