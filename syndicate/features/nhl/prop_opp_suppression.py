"""NHL SOG props: scale the sim's shots-on-goal mean by the OPPONENT's shots allowed (default OFF).

Lane `nhl-period-lines` (NHL owner thread), accuracy program (Amyn 12-04: "We need our sim engines, both pregame
and live, for all sports to be focused on accuracy across games and props").

WHY. hockeysim generates each team's shots from that team's own `shots_per_60` only (`player_props._team_rates`,
`models.TeamRates` has no opponent term), so a skater's projected SOG does not move with who he plays. Measured
2026-12-10 (`scripts/nhl_sog_team_elasticity.py`, 106 team-games): projected team SOG elasticity to the opponent's
shots allowed -0.06, actual +0.71. The book prices the opponent; the sim does not. Held out (fit dates < 11-21,
test 11-21..12-09, 2,870 graded SOG first sightings, 140 games, `scripts/nhl_sog_opponent_read.py`):
    sim alone            e 0.6   Brier - market +0.00894 -> +0.00813   paired -0.00081 [-0.00155, -0.00009]
    with season blend    e 0.5   Brier - market +0.00394 -> +0.00324   paired -0.00070 [-0.00131, -0.00008]
Findings: `.syndicate/findings_2026-12-04_nhl_props_accuracy.md` (2026-12-10 sections).

WHAT. SOG lam *= factor(opp) ** ELASTICITY, factor = (opponent's shots allowed per game before the slate, shrunk
toward the league with SHRINK_GAMES pseudo-games) / league shots per team-game. Read from the regular-season
`boxscore_<gid>.json` cache `refresh_inseason_season_inputs` keeps (`<nhl root>/data/ingestion_cache/`). An
opponent with < MIN_GAMES games, no cache, or a non-SOG market: unchanged. Applied after the season blend.

SWITCH. SYNDICATE_NHL_SOG_OPP_SUPPRESSION=1 (absent = off: byte-identical artifacts). Loading it changes served
prop prices, so it is a BETTING CHANGE: a betting-change window and the user's LOAD YES. Never raises.
"""
from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

ENV = "SYNDICATE_NHL_SOG_OPP_SUPPRESSION"
# Fitted on 2026-10-01..11-20 by log loss on top of the season blend (grid 0.0..2.0 step 0.1), frozen.
ELASTICITY = 0.5
SHRINK_GAMES = 10.0
MIN_GAMES = 5
MARKET = "SOG"


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(ENV) or "").strip().lower()
    return raw in {"1", "true", "on", "yes"}


def shots_allowed(cache_dir: Path, before_date: str) -> Dict[str, Tuple[int, float]]:
    """{team abbrev: (games, shots allowed per game)} over finished regular-season games dated < before_date.

    Shots = the sum of skater `sog` in the box score (the same count the props settle on)."""
    allowed: Dict[str, List[int]] = {}
    try:
        paths = sorted(Path(cache_dir).glob("boxscore_*.json"))
    except OSError:
        return {}
    for path in paths:
        gid = path.stem.split("_", 1)[-1]
        if len(gid) < 6 or gid[4:6] != "02":
            continue
        try:
            box = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if str(box.get("gameState") or "") not in {"OFF", "FINAL"}:
            continue
        day = str(box.get("gameDate") or "")[:10]
        if not day or day >= str(before_date)[:10]:
            continue
        pbs = box.get("playerByGameStats") or {}
        sog: Dict[str, int] = {}
        for side in ("homeTeam", "awayTeam"):
            n = 0
            for pos in ("forwards", "defense"):
                for pl in (pbs.get(side) or {}).get(pos) or []:
                    try:
                        n += int(pl.get("sog") or 0)
                    except (TypeError, ValueError):
                        continue
            sog[side] = n
        home = str((box.get("homeTeam") or {}).get("abbrev") or "").upper()
        away = str((box.get("awayTeam") or {}).get("abbrev") or "").upper()
        if not home or not away:
            continue
        allowed.setdefault(home, []).append(sog["awayTeam"])
        allowed.setdefault(away, []).append(sog["homeTeam"])
    return {t: (len(v), sum(v) / len(v)) for t, v in allowed.items() if v}


def opponent_factor(table: Mapping[str, Tuple[int, float]], opp_abbrev: Optional[str]) -> Optional[float]:
    """Shrunk opponent shots allowed / league, or None (too few games, unknown team, empty table)."""
    if not table or not opp_abbrev:
        return None
    row = table.get(str(opp_abbrev).upper())
    if row is None or row[0] < MIN_GAMES:
        return None
    games = sum(g for g, _ in table.values())
    if games <= 0:
        return None
    league = sum(g * a for g, a in table.values()) / games
    if league <= 0:
        return None
    n, avg = row
    return ((n * avg + SHRINK_GAMES * league) / (n + SHRINK_GAMES)) / league


def apply_opp_suppression(projs: Iterable, opp_factor_by_team: Mapping[str, Optional[float]],
                          counts: Optional[Dict[str, int]] = None) -> List:
    """Scale each SOG projection's mean by its opponent's factor ** ELASTICITY. Keyed by the projection's `team`."""
    out = []
    for p in projs:
        if str(getattr(p, "market", "")).upper() != MARKET:
            out.append(p)
            continue
        f = opp_factor_by_team.get(str(getattr(p, "team", "")))
        if f is None or not f > 0:
            if counts is not None:
                counts["no_factor"] = counts.get("no_factor", 0) + 1
            out.append(p)
            continue
        lam = round(float(p.proj_lambda) * float(f) ** ELASTICITY, 4)
        out.append(replace(p, proj_lambda=lam, proj=lam))
        if counts is not None:
            counts["scaled"] = counts.get("scaled", 0) + 1
    return out
