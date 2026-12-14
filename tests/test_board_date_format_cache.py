"""The board's cached Intl.DateTimeFormat gives the same text as the per-call forms it replaced (2026-12-08)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html"


def _extract(src: str, name: str) -> str:
    start = src.index(f"function {name}(")
    depth, i = 0, src.index("{", start)
    while True:
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
        if depth == 0:
            return src[start:i]


def test_no_per_call_formatter_is_left():
    src = TEMPLATE.read_text(encoding="utf-8")
    assert "toLocaleDateString(" not in src.replace("`toLocaleDateString(loc, opts)`", "")
    assert len(re.findall(r"new Intl\.DateTimeFormat\(", src)) == 2  # the cache's own, and its comment


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_cached_text_equals_the_old_calls():
    js = "\n".join([
        _extract(TEMPLATE.read_text(encoding="utf-8"), "cachedDateFormat"),
        "const ds = ['2026-12-08T05:30:00Z','2026-12-08T06:30:00Z','2026-03-08T07:59:00Z','2026-11-01T06:30:00Z','2025-01-01T00:00:00Z'].map(s => new Date(s));",
        "const opts = [['en-CA',{timeZone:'America/Chicago'}],['en-US',{weekday:'short'}],['en-US',{month:'short'}]];",
        "const fopts = [[undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}],[undefined,{hour:'numeric',minute:'2-digit'}],"
        "[undefined,{weekday:'short'}],[undefined,{weekday:'short',month:'short',day:'numeric'}]];",
        "const bad = [];",
        "for (const d of ds) {",
        "  for (const [l,o] of opts) { const a = d.toLocaleDateString(l,o), b = cachedDateFormat(l,o).format(d); if (a !== b) bad.push([l,o,a,b]); }",
        "  for (const [l,o] of fopts) { const a = new Intl.DateTimeFormat(l,o).format(d), b = cachedDateFormat(l,o).format(d); if (a !== b) bad.push([l,o,a,b]); }",
        "}",
        "console.log(JSON.stringify({bad, cached: cachedDateFormat._cache.size}));",
    ])
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out["bad"] == [] and out["cached"] == 7
