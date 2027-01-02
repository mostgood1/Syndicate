"""The rail chip's projection line as text, server side (display only): `Proj NEB −4.0 · O/U 150.0 · NEB 62%` (live: `Proj final ...`).

A port of the page's `chipIntervals` text (`intelligence.html`, the `parts` block) so the game page and the rail say the same words. `tests/test_chip_proj_line.py` pins the
wording against the page's own source lines: a change to one without the other fails. The rail can move to this later; until then there are two copies and the test says so.
Reads `chip["intervals"]["final"]` (`game_chip_intervals.attach_interval_projections`) and `chip[side]["abbr"]`; computes nothing."""
from __future__ import annotations

from typing import Any, Mapping

MINUS = "\u2212"


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) != float("inf") else None


def proj_line(chip: Mapping[str, Any]) -> str:
    """'' when the chip has no projection."""
    iv = chip.get("intervals") if isinstance(chip, Mapping) else None
    if not isinstance(iv, Mapping):
        return ""
    final = iv.get("final") or {}
    live = iv.get("source") in ("live_resim", "pregame_pace")
    abbr = lambda side: str(((chip.get(side) or {}).get("abbr")) or ("AWY" if side == "away" else "HOM"))  # noqa: E731
    parts: list[str] = []
    m = _num(final.get("home_margin"))
    if m is not None:
        parts.append("PK" if abs(m) < 0.05 else f"{abbr('home') if m > 0 else abbr('away')} {MINUS}{abs(m):.1f}")
    t = _num(final.get("total"))
    if t is not None:
        parts.append(f"O/U {t:.1f}")
    hp, ap, dp = _num(final.get("home_win_prob")), _num(final.get("away_win_prob")), _num(final.get("draw_prob"))
    if hp is not None and dp is not None and ap is not None:
        fav = "home" if hp >= ap else "away"
        parts.append(f"{abbr(fav)} {round((hp if fav == 'home' else ap) * 100)}% \u00b7 D {round(dp * 100)}%")
    elif hp is not None:
        fav = "home" if hp >= 0.5 else "away"
        parts.append(f"{abbr(fav)} {round((hp if fav == 'home' else 1 - hp) * 100)}%")
    if not parts:
        return ""
    return ("Proj final " if live else "Proj ") + " \u00b7 ".join(parts)
