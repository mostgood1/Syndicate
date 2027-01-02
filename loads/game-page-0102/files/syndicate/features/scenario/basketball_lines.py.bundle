"""Today's basketball games and lines for Ask, read from ONE small file a script writes (`<data root>/scenario/basketball_lines_<YYYY-MM-DD>.json`, built from the saved DraftKings,
Fanatics and FanDuel quotes and the NBA candidate file). Web-safe: one small file, no network. Without the file every reader answers empty and Ask says plainly that it has no lines."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _file(root: Any, day: str | None = None) -> Path:
    d = day or datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    return Path(root) / "scenario" / f"basketball_lines_{d}.json"


def load(root: Any, day: str | None = None) -> dict:
    try:
        return json.loads(_file(root, day).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def team_names(root: Any) -> dict[str, list[str]]:
    """sport label -> team names of the day's games (for the wrong-sport guard)."""
    out: dict[str, list[str]] = {}
    for g in (load(root).get("games") or []):
        out.setdefault(str(g.get("sport_label") or g.get("sport")), []).extend(n for n in (g.get("home"), g.get("away")) if n)
    return out
