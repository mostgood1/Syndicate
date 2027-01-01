"""What overtime and the shootout add to an NHL game total, given the goal margin and the regulation time left. Display only, read from a small file (no network).

Books settle a full-game NHL total with overtime and the shootout; a shootout winner is credited one goal (DraftKings house rules, Fanatics NHL page, and our own grading
agree). Every game tied after 60 minutes therefore adds exactly one goal, so the extra is the past share of games in this spot that were tied at 60:00.
Table: scripts/build_hockey_ot_extra.py (past regular-season games, shrunk toward a Skellam fit)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_PATH = Path(__file__).with_name("data") / "hockey_ot_extra_v1.json"


@lru_cache(maxsize=1)
def _table() -> dict | None:
    try:
        return json.loads(_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def extra_goals(margin: int, left_min: float | None) -> dict | None:
    """{'extra': 0.xx, 'games': n_past_games_behind_table} or None when the game is in overtime, the clock is unknown, or the table is missing."""
    t = _table()
    if not t or left_min is None or left_min <= 0 or left_min > 60:
        return None
    edges = t["left_edges_min"]
    b = max(i for i, e in enumerate(edges[:-1]) if e < left_min)
    cell = t["cells"].get(f"{b},{min(abs(int(margin)), int(t['margin_cap']))}")
    if not cell:
        return None
    return {"extra": float(cell["p"]), "games": int(t["games"])}
