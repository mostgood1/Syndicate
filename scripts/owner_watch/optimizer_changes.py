"""Evaluation panel section: what the daily optimizer overlay changed (replaces the daily Claude task
`daily-optimizer-review`'s "overlay changes since last review"; credit cut, Amyn 2026-12-14). Read-only.

Keeps one snapshot per overlay `generated_at` under owner_watch/cache/optimizer_overlay/ (the 14 newest), and shows
the newest against the one before it: cells added, dropped, and factors moved, for edge_shrink (rank) and stake_scale
(stake). Also flags a stale overlay (> 30 h) or one whose cell count fell by more than half (the 12-11 reset)."""
from __future__ import annotations

import datetime as dt
import html
import json
import os
from pathlib import Path

E = html.escape
CACHE = Path(__file__).resolve().parent / "cache" / "optimizer_overlay"
REL = "reports/model_scorecard/model_scorecard_optimizer_overlay.json"


def _parse(ts):
    try:
        return dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def diff(before: dict, after: dict) -> list[tuple[str, str, object, object]]:
    out = []
    for kind in ("edge_shrink", "stake_scale"):
        b, a = (before or {}).get(kind) or {}, (after or {}).get(kind) or {}
        for cell in sorted(set(b) | set(a)):
            old, new = (b.get(cell) or {}).get("factor"), (a.get(cell) or {}).get("factor")
            if old != new:
                out.append((kind, cell, old, new))
    return out


def render(root: str, now: dt.datetime) -> str:
    path = Path(root) / REL
    try:
        cur = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"<h3>Optimizer overlay changes</h3><p class='bad'>overlay unreadable: {E(type(exc).__name__)}</p>"
    gen = str(cur.get("generated_at") or "")
    CACHE.mkdir(parents=True, exist_ok=True)
    snap = CACHE / (gen.replace(":", "").replace("-", "") + ".json")
    if gen and not snap.exists():
        snap.write_text(json.dumps(cur), encoding="utf-8")
    snaps = sorted(CACHE.glob("*.json"))
    for old in snaps[:-14]:
        old.unlink(missing_ok=True)
    snaps = sorted(CACHE.glob("*.json"))
    prev = None
    for p in reversed(snaps):
        if p != snap:
            try:
                prev = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                prev = None
            break
    n = lambda d: len((d or {}).get("edge_shrink") or {}) + len((d or {}).get("stake_scale") or {})
    flags = []
    g = _parse(gen)
    if g is None or (now - g).total_seconds() > 30 * 3600:
        flags.append(f"overlay is stale (generated {E(gen) or 'never'})")
    if prev is not None and n(prev) >= 6 and n(cur) < n(prev) / 2:
        flags.append(f"overlay cells fell {n(prev)} -> {n(cur)} (a scorecard history reset looks like this)")
    rows = diff(prev or {}, cur) if prev is not None else []
    head = (f"<h3>Optimizer overlay changes</h3><p>Overlay {E(gen)}: {len(cur.get('edge_shrink') or {})} edge shrinks, "
            f"{len(cur.get('stake_scale') or {})} stake scales"
            + (f"; against {E(str(prev.get('generated_at')))}: {len(rows)} change(s)." if prev else
               "; no earlier snapshot yet (the first build keeps one).") + "</p>")
    head += "".join(f"<p class='bad'>{f}</p>" for f in flags)
    if not rows:
        return head
    body = "".join(f"<tr><td>{E(k)}</td><td>{E(c)}</td><td>{E(str(o))}</td><td>{E(str(w))}</td></tr>"
                   for k, c, o, w in rows[:60])
    more = f"<p class='mute'>... {len(rows) - 60} more</p>" if len(rows) > 60 else ""
    return head + ("<table><thead><tr><th>kind</th><th>cell</th><th>before</th><th>now</th></tr></thead>"
                   f"<tbody>{body}</tbody></table>{more}")
