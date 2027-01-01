"""Game SHAPE the football sim already computes and throws away: drives, plays, seconds per play, yards per
play and points per drive, per side. DEFAULT OFF, extra output only (it reads `drive_log`, never changes a score).

`SYNDICATE_FOOTBALL_SHAPE_OUTPUT` truthy adds a `shape` block to each game's entry in the segment-distributions
sidecar (so it needs `SYNDICATE_FOOTBALL_SEGMENT_DISTRIBUTIONS` on as well, and rides the same artifact and
allowlist). Means are over the game's seeds. Run/pass is NOT here: the engine's play outcome is gain / incomplete /
turnover, with no run-versus-pass label.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Mapping

ENV = "SYNDICATE_FOOTBALL_SHAPE_OUTPUT"
_TRUE = {"1", "true", "yes", "on"}


def shape_enabled(environ: Mapping[str, str] | None = None) -> bool:
    src = os.environ if environ is None else environ
    return str(src.get(ENV) or "").strip().lower() in _TRUE


@dataclass
class _Side:
    drives: float = 0.0
    plays: float = 0.0
    yards: float = 0.0
    points: float = 0.0
    seconds: float = 0.0


@dataclass
class ShapeAccumulator:
    sims: int = 0
    _sides: dict[str, _Side] = field(default_factory=lambda: {"home": _Side(), "away": _Side()})
    _total_plays_sq: float = 0.0
    _total_plays: float = 0.0

    def add(self, output: Any, *, swapped: bool = False) -> bool:
        log = getattr(output, "drive_log", None)
        if not log:
            return False
        per = {"home": _Side(), "away": _Side()}
        for d in log:
            owner = ((d.get("start_state") or {}).get("possession_owner")) or ""
            if owner not in per:
                continue
            if swapped:
                owner = "away" if owner == "home" else "home"
            s = per[owner]
            s.drives += 1
            s.plays += float(d.get("play_count") or 0)
            s.yards += float(d.get("yards_gained") or 0)
            s.points += float(d.get("points_scored") or 0)
            s.seconds += float(d.get("clock_consumed") or 0)
        for side in ("home", "away"):
            for k in ("drives", "plays", "yards", "points", "seconds"):
                setattr(self._sides[side], k, getattr(self._sides[side], k) + getattr(per[side], k))
        tp = per["home"].plays + per["away"].plays
        self._total_plays += tp
        self._total_plays_sq += tp * tp
        self.sims += 1
        return True

    def payload(self) -> dict[str, Any] | None:
        n = self.sims
        if not n:
            return None
        out: dict[str, Any] = {"sims": n, "basis": "drive_log means over seeds", "run_pass": None}
        for side, s in self._sides.items():
            out[side] = {
                "drives": round(s.drives / n, 2),
                "plays": round(s.plays / n, 2),
                "seconds_per_play": round(s.seconds / s.plays, 2) if s.plays else None,
                "yards_per_play": round(s.yards / s.plays, 3) if s.plays else None,
                "points_per_drive": round(s.points / s.drives, 3) if s.drives else None,
            }
        mean = self._total_plays / n
        out["total_plays"] = {"mean": round(mean, 2), "sd": round(max(self._total_plays_sq / n - mean * mean, 0.0) ** 0.5, 2)}
        return out
