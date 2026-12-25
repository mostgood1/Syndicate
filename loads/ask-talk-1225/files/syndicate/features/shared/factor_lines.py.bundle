"""One shape and one set of tags for "why" lines shown on any page (scenario game page, parlay builder, cheat sheets).

A factor line says what the factor is, whether it applies to this game or bet, how far it moves the answer, how many past games and seasons
back it up, and a plain tag. The TAG is decided by held-out evidence (see tag_for), never by the size of a fitted coefficient. Pages do
not invent their own tags; they build lines with factor_line() and group them with group_lines().

Display-only: nothing here feeds a probability, a price or a bet.
"""
from __future__ import annotations

from typing import Any

TAGS = ("matters", "small effect", "no effect beyond the line", "too few games to tell")
MIN_GAMES = 150            # fewer past games where the factor is "on" than this -> "too few games to tell"
MATTERS_VALUE = 0.05       # held-out error reduction (same units as the fit) for "matters"
MATTERS_SEASONS = 0.6      # ... and better in at least this share of seasons


def tag_for(added_value: float, seasons_helped: int, seasons: int, games_on: int | None) -> str:
    """matters / small effect / too few games to tell / no effect beyond the line, from leave-one-season-out evidence."""
    if seasons and added_value > MATTERS_VALUE and seasons_helped >= MATTERS_SEASONS * seasons:
        return "matters"
    if added_value > 0.0 and (games_on is None or games_on >= MIN_GAMES):
        return "small effect"
    if games_on is not None and games_on < MIN_GAMES:
        return "too few games to tell"
    return "no effect beyond the line"


def factor_line(key: str, label: str, group: str, *, on: bool, tag: str, shift: float | None = None, unit: str = "points",
                record: str | None = None, seasons_helped: int | None = None, seasons: int | None = None,
                games_on: int | None = None) -> dict[str, Any]:
    if tag not in TAGS:
        raise ValueError(f"unknown tag {tag!r}")
    return {"angle": key, "label": label, "group": group, "on": bool(on), "tag": tag, "shift_points": shift, "unit": unit, "record": record,
            "seasons_helped": None if seasons_helped is None or not seasons else f"{seasons_helped} of {seasons} seasons", "games_on": games_on}


def group_lines(lines: list[dict[str, Any]], titles: dict[str, str], order: list[str]) -> list[dict[str, Any]]:
    """Groups with the lines that apply and matter first; groups that move the answer most come first (the page opens the top two)."""
    groups = []
    for gk in order:
        ls = sorted([x for x in lines if x["group"] == gk],
                    key=lambda x: (0 if x["on"] else 1, 0 if x["tag"] == "matters" else 1, -abs(x.get("shift_points") or 0.0)))
        if ls:
            groups.append({"key": gk, "title": titles.get(gk, gk), "lines": ls, "moves": round(sum(abs(x.get("shift_points") or 0.0) for x in ls), 2)})
    groups.sort(key=lambda g: -g["moves"])
    return groups
