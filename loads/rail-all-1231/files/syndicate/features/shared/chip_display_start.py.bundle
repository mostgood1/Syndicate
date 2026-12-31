"""The start time a game chip DISPLAYS: ESPN's schedule time, not the book's commence time.

WHY: NBA chips carry `start_time_utc` from the books' commence time, which is ten minutes after the real tip (2026-12-31: all 9 NBA chips
read x:10, e.g. "12:10P CT" for a 12:00 game), and the rail's head shows the token made from it. This adds `start_display_utc` and `status_display`
(the same "2:00P CT" form) from ESPN's own times in the scenario files the Syndicate page already reads (`slate_board_<sport>.json` `start`,
`live_box_<ncaab|wncaab>.json` upcoming `start`), only where they differ from the chip's by a minute or more. The page shows
`status_display || status_token`. `start_time_utc` and `status_token` are NOT changed: the sort, the day split and every rule that reads them
keep the times they had. Unjoined game -> no key (the page falls back to the old token), never a guess. Display only."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

BOARD_SPORTS = ("nba", "nhl", "ncaaf", "nfl")
HOOPS = ("ncaab", "wncaab")
_MTIME: dict[str, tuple[float, Any]] = {}


def _read(path: Path) -> dict:
    try:
        mt = path.stat().st_mtime
        hit = _MTIME.get(str(path))
        if hit and hit[0] == mt:
            return hit[1]
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc = doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}
    _MTIME[str(path)] = (mt, doc)
    return doc


def _ts(value: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _norm(name: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).strip()


def _same(chip_name: str, board_name: str) -> bool:
    return bool(chip_name and board_name) and (chip_name == board_name or board_name.startswith(chip_name + " ") or chip_name.startswith(board_name + " "))


def _espn_games(sport: str, root: Path) -> list[dict]:
    if sport in BOARD_SPORTS:
        doc = _read(root / "scenario" / f"slate_board_{sport}.json")
        return [g for g in doc.get("games") or [] if isinstance(g, dict)]
    doc = _read(root / "scenario" / f"live_box_{sport}.json")
    return [g for k in ("upcoming", "games") for g in doc.get(k) or [] if isinstance(g, dict)]


def espn_start(sport: str, chip: dict, root: Path) -> str | None:
    key = str(chip.get("game_key") or "")
    games = _espn_games(sport, root)
    for g in games:
        if key and str(g.get("id") or g.get("game_id") or "") == key and g.get("start"):
            return str(g["start"])
    away, home = _norm((chip.get("away") or {}).get("name")), _norm((chip.get("home") or {}).get("name"))
    if not away or not home:
        return None
    for g in games:
        if g.get("start") and _same(away, _norm(g.get("away"))) and _same(home, _norm(g.get("home"))):
            return str(g["start"])
    return None


def attach_display_start(chips: list, root: Path) -> int:
    """Add `start_display_utc` / `status_display` to each PREGAME chip whose ESPN time differs from its own by a minute or more. Returns how many changed. Never raises."""
    from syndicate.features.shared.game_chip_scoreboard import _scheduled_status_token

    n = 0
    for chip in chips or []:
        try:
            if not isinstance(chip, dict) or chip.get("state") != "pregame":
                continue
            sport = str(chip.get("sport") or "").lower()
            if sport not in BOARD_SPORTS + HOOPS:
                continue
            espn = espn_start(sport, chip, Path(root))
            a, b = _ts(espn), _ts(chip.get("start_time_utc"))
            if a is None or (b is not None and abs(a - b) < 60):
                continue
            iso = datetime.fromtimestamp(a, tz=__import__("datetime").timezone.utc).isoformat(timespec="seconds")
            token = _scheduled_status_token({"start_time_utc": iso})
            if token:
                chip["start_display_utc"], chip["status_display"] = iso, token
                n += 1
        except Exception:  # noqa: BLE001 -- a display time must never break the served chips
            continue
    return n
