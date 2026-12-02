"""Owner Watch panel for area `mlb` (caretaker: evaluation owner, lane product-optimization-program).

Read-only, cheap: top-level directory listings only (a recursive walk of mlb_source over the WSL share takes minutes).
Betting change: no.

Off-season (World Series ended 10-31): the owner needs to know the pipeline went quiet on purpose, the last slate's
artifacts are intact for spring, and nothing MLB is still being written (a writer in November is a bug).
"""
from __future__ import annotations

import datetime as dt
import html
import os

E = html.escape
DIRS = [  # (label, dir under data root, what it is)
    ("pregame odds snapshots", "mlb_source/data/daily/snapshots", "one folder per slate date"),
    ("live game-line ledger", "mlb_source/data/live_gameline_ledger", "in-play prices + model"),
    ("live lens", "mlb_source/data/live_lens", "live board inputs"),
    ("book grid", "mlb_source/data/book_grid", "per-book prices"),
    ("season eval", "mlb_source/data/eval/seasons", "season evaluation manifests"),
]


def _newest(path: str) -> tuple[str | None, float | None, int]:
    try:
        with os.scandir(path) as it:
            ents = [(e.name, e.stat().st_mtime) for e in it]
    except OSError:
        return None, None, 0
    if not ents:
        return None, None, 0
    name, m = max(ents, key=lambda x: (x[1], x[0]))
    return name, m, len(ents)


def render(data_root: str, now: dt.datetime) -> str:
    root = data_root.rstrip("/\\") + "/"
    rows = []
    for label, rel, what in DIRS:
        name, m, n = _newest(root + rel)
        if m is None:
            rows.append(f"<tr><td><span class='dot stale'></span>{E(label)}</td><td colspan=3 class='bad'>"
                        f"missing: {E(rel)}</td></tr>")
            continue
        when = dt.datetime.fromtimestamp(m, dt.timezone.utc)
        # Off-season rule: a write after 11-07 means something MLB is still running.
        late = when.month in (11, 12, 1) and not (when.month == 11 and when.day <= 7)
        rows.append(f"<tr><td><span class='dot {'stale' if late else 'ok'}'></span>{E(label)}</td><td>{n}</td>"
                    f"<td>{E(name)}</td><td class='{'bad' if late else ''}'>{when:%Y-%m-%d}"
                    f"{' (writer still active off-season)' if late else ''}</td></tr>")
    return ("<h4>MLB off-season check <span class='mute'>season over 10-31; red = an MLB artifact written after "
            "11-07 (something is still running), or a folder spring needs is missing</span></h4>"
            "<table class='narrow'><thead><tr><th>artifact</th><th>entries</th><th>newest</th><th>written</th></tr>"
            f"</thead><tbody>{''.join(rows)}</tbody></table>"
            "<p class='mute small'>Panel: C:\\SyndicateProd\\owner_watch\\mlb_panel_impl.py (top-level listings only).</p>")
