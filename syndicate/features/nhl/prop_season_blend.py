"""NHL props: blend the sim's per-player mean with the player's own current-season average (default OFF).

Lane `nhl-period-lines` (NHL owner thread), accuracy program (Amyn 12-04: "We need our sim engines, both pregame
and live, for all sports to be focused on accuracy across games and props").

WHY. Held out (fit 11-05..11-20, test 11-21..12-03, 101 games, fleet opportunity-population recorder rows as
served), a plain current-season per-game average beat hockeysim's SOG mean on its own (Brier vs the de-vigged
market +0.0045 vs the sim's +0.0087), and a blend fitted on the FIT window only cut the sim's gap on three markets,
paired game-bootstrap CIs excluding zero:
    SOG      w 0.4   +0.0087 -> +0.0038   blend - served -0.0049 [-0.0072, -0.0026]
    ASSISTS  w 0.3   +0.0057 -> +0.0030   blend - served -0.0027 [-0.0045, -0.0009]
    POINTS   w 0.3   +0.0038 -> +0.0012   blend - served -0.0026 [-0.0045, -0.0009]
    GOALS    w 0.0   (the fit chose none); SAVES not blended (233 held-out rows, CI spans +-0.026).
The sim's inputs ARE fed (lineup TOI from the NHL API, real PP minutes, in-season blended player rates, confirmed
goalies), but its per-player mean under-uses what the player has actually done this season. Findings:
`.syndicate/findings_2026-12-04_nhl_props_accuracy.md`.

WHAT. lam = (1 - w) * sim_lam + w * season_avg, per market, for a player with >= MIN_GAMES current-season
regular-season games BEFORE the slate date (from the boxscore cache `refresh_inseason_season_inputs` keeps under
`<nhl root>/data/ingestion_cache/`). Fewer games, no cache, or a market not in BLEND_W: the sim's mean, unchanged.

SWITCH. SYNDICATE_NHL_PROP_SEASON_BLEND=1 (absent = off: byte-identical artifacts). Loading it changes served prop
prices, so it is a BETTING CHANGE: a betting-change window and the user's LOAD YES. Never raises.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Iterable, Mapping, Optional, Tuple

ENV = "SYNDICATE_NHL_PROP_SEASON_BLEND"
# Weight on the season average, fitted on 2026-11-05..11-20 by log loss (grid 0.0..1.0 step 0.1), frozen.
BLEND_W: Dict[str, float] = {"SOG": 0.4, "ASSISTS": 0.3, "POINTS": 0.3}
MIN_GAMES = 5
# box score skater field per market
_FIELD = {"SOG": "sog", "GOALS": "goals", "ASSISTS": "assists", "POINTS": "points"}


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(ENV) or "").strip().lower()
    return raw in {"1", "true", "on", "yes"}


def season_averages(cache_dir: Path, before_date: str) -> Dict[int, Tuple[int, Dict[str, float]]]:
    """{player_id: (games, {market: per-game average})} over finished regular-season games dated < before_date.

    Reads `boxscore_<gid>.json` (regular season: gid digits 5-6 == "02"). Unreadable files are skipped."""
    totals: Dict[int, Dict[str, float]] = {}
    games: Dict[int, int] = {}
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
        for side in ("homeTeam", "awayTeam"):
            grp = pbs.get(side) or {}
            for pos in ("forwards", "defense"):
                for pl in grp.get(pos) or []:
                    try:
                        pid = int(pl.get("playerId"))
                    except (TypeError, ValueError):
                        continue
                    toi = str(pl.get("toi") or "0:00")
                    if toi in {"", "0:00", "00:00"}:
                        continue
                    acc = totals.setdefault(pid, {m: 0.0 for m in _FIELD})
                    for market, field in _FIELD.items():
                        try:
                            acc[market] += float(pl.get(field) or 0)
                        except (TypeError, ValueError):
                            pass
                    games[pid] = games.get(pid, 0) + 1
    return {pid: (games[pid], {m: v / games[pid] for m, v in acc.items()}) for pid, acc in totals.items()}


def blend_lambda(market: str, sim_lam: float, history: Optional[Tuple[int, Dict[str, float]]]) -> float:
    w = BLEND_W.get(str(market).upper())
    if not w or history is None or history[0] < MIN_GAMES:
        return float(sim_lam)
    avg = history[1].get(str(market).upper())
    if avg is None:
        return float(sim_lam)
    return (1.0 - w) * float(sim_lam) + w * float(avg)


def apply_season_blend(projections: Iterable, averages: Mapping[int, Tuple[int, Dict[str, float]]],
                       counts: Optional[Dict[str, int]] = None) -> list:
    """Return the projections with `proj_lambda` / `proj` blended (dataclasses.replace); others unchanged."""
    from dataclasses import replace

    out = []
    for p in projections:
        market = str(getattr(p, "market", "")).upper()
        hist = averages.get(int(getattr(p, "player_id", 0) or 0))
        new = blend_lambda(market, float(p.proj_lambda), hist)
        if market in BLEND_W and counts is not None:
            key = "blended" if new != float(p.proj_lambda) else "no_history"
            counts[key] = counts.get(key, 0) + 1
        out.append(p if new == float(p.proj_lambda) else replace(p, proj_lambda=round(new, 4), proj=round(new, 4)))
    return out
