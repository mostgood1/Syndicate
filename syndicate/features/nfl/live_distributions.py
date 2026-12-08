"""Per-cell NFL live spread / total distributions (lane `nfl-live-cells`, 2026-12-06). DEFAULT OFF.

WHY. Since September the NFL live re-sim has computed a margin and a total histogram every tick and published
neither (`live_resim.build_game_lens`: "NO `totalRunsDist` / `marginDist`, DELIBERATELY"), because one cutoff-replay
grade failed one calibration bucket. With no histogram, `live_gameline_join` refuses every live NFL spread and total
row BY NAME and the recorder carries no model probability for them, so no cell could ever earn trust. The user
rejected that on 2026-12-06: "nothing should be globally thrown out -- every game, every line, is its own entity".

WHAT THE 12-06 OFFLINE GRADE SAID (published out-of-band ticks, 11-09..11-28, 31 games, game-clustered Brier gap
against the in-play de-vigged market; `.syndicate/findings_2026-12-06_nfl_live_cells.md`): no cell beats the market
yet; spreads Q4 with the model 15pp+ off the market LOSES; totals LOSE wherever the model is 5pp+ off. Spreads Q1-Q3
show no signal either way. So pricing must open cell by cell, on each cell's own forward grade.

THE SWITCH, `SYNDICATE_NFL_LIVE_DISTRIBUTIONS` (ABSENT IS OFF):
- `off`: today's behaviour, byte for byte. Nothing here runs.
- `record`: every tick's histograms and game state ride on the lane as `recordDistributions`, INCLUDING the ticks the
  uninformative-band guard refuses (0.35-0.65 win probability, most of a close game), which today leave no
  distribution anywhere. The live evidence log keeps lane keys it does not know in `extra`, so the offline per-cell
  grade can cover every state. Nothing is priced: the join reads `projection.marginDist` / `projection.totalRunsDist`
  only, and a refused lane is stamped `pregame` and indexed by nothing. NOT a betting change.
- `cells`: `record`, plus `projection.marginDist` (spreads) / `projection.totalRunsDist` (totals) on an accepted live
  lane ONLY when its cell is on `SYNDICATE_NFL_LIVE_PRICED_CELLS`. That list starts EMPTY, so `cells` with no list
  prices nothing either. A non-empty list IS a betting change (it opens pricing for that cell) and loads only in a
  betting-change window.

THE MONEYLINE BAND, per cell (coordinator 12-06, the per-line rule). `resim_live_game` refuses every tick whose win
probability sits inside 0.35-0.65 (`uninformative_probability`), i.e. most of every close game, wholesale. In `record`
and `cells` the tick's probability is kept anyway (`recordDistributions.model_home_win_prob`, `in_band`), so close-game
cells grade forward on their own. In `cells`, an `h2h:<quarter>:<gap>` entry on the allowlist ADMITS that cell's
in-band ticks: the band refusal is lifted for that tick only and the lane carries `cellAdmission`. This is how the
12-16 close-game grade (`nfl-closegame-study`) replaces the band: it names the cells that pass, and those go on the
list in a window. An empty list keeps the band exactly as today.

A CELL is `<market>:<quarter>:<score gap>`: market `h2h` | `spreads` | `totals`; quarter `Q1`..`Q4` | `OT`; score gap `0-7` |
`8-16` | `17+` (absolute, at the tick). `*` matches any part, e.g. `spreads:Q2:*`. The model-versus-market gap is a
cell the grade also slices, but the producer never sees the market, so that slice belongs to the join's own gates.
"""
from __future__ import annotations

import os
from typing import Any, Mapping

MODE_ENV = "SYNDICATE_NFL_LIVE_DISTRIBUTIONS"
CELLS_ENV = "SYNDICATE_NFL_LIVE_PRICED_CELLS"
MODES = ("off", "record", "cells")
RECORD_KEY = "recordDistributions"
MARKETS = ("spreads", "totals")
BAND_MARKET = "h2h"
_PROJECTION_KEY = {"spreads": ("marginDist", "margin_dist"), "totals": ("totalRunsDist", "total_dist")}


def mode(env: Mapping[str, str] | None = None) -> str:
    """`off` unless the switch names a known mode. An unknown value is OFF, never a guess at what was meant."""
    raw = str((env if env is not None else os.environ).get(MODE_ENV) or "").strip().lower()
    return raw if raw in MODES else "off"


def priced_cells(env: Mapping[str, str] | None = None) -> tuple[tuple[str, str, str], ...]:
    """The allowlist as (market, quarter, gap) patterns. A malformed entry is dropped, never widened to `*`."""
    raw = str((env if env is not None else os.environ).get(CELLS_ENV) or "")
    out = []
    for item in raw.split(","):
        parts = tuple(p.strip() for p in item.strip().split(":"))
        if len(parts) != 3 or not all(parts):
            continue
        if parts[0] not in MARKETS and parts[0] not in (BAND_MARKET, "*"):
            continue
        out.append(parts)
    return tuple(out)


def quarter_label(period: Any) -> str | None:
    try:
        p = int(period)
    except (TypeError, ValueError):
        return None
    if p < 1:
        return None
    return "OT" if p >= 5 else f"Q{p}"


def score_gap_label(home_score: Any, away_score: Any) -> str | None:
    try:
        gap = abs(int(home_score) - int(away_score))
    except (TypeError, ValueError):
        return None
    return "0-7" if gap <= 7 else ("8-16" if gap <= 16 else "17+")


def cell_of(state: Any, market: str) -> tuple[str, str, str] | None:
    """The tick's cell for one market; None when the state cannot place it (then it never prices)."""
    if state is None:
        return None
    quarter = quarter_label(getattr(state, "period", None))
    gap = score_gap_label(getattr(state, "home_score", None), getattr(state, "away_score", None))
    if quarter is None or gap is None:
        return None
    return (market, quarter, gap)


def cell_is_priced(cell: tuple[str, str, str] | None, allow: tuple[tuple[str, str, str], ...]) -> bool:
    if cell is None:
        return False
    return any(all(p == "*" or p == c for p, c in zip(pattern, cell)) for pattern in allow)


def wants_unguarded_result(env: Mapping[str, str] | None = None) -> bool:
    """True when the re-sim must hand back its histograms even on an in-band tick (`band_guard=False`)."""
    return mode(env) != "off"


def record_block(result: Any, state: Any) -> dict[str, Any] | None:
    """What `record` keeps for one tick: the histograms, the means and the state they came from. None on a refusal
    that never simulated (no histograms exist to keep)."""
    if not isinstance(result, Mapping):
        return None
    margin, total = result.get("margin_dist"), result.get("total_dist")
    if not isinstance(margin, Mapping) or not isinstance(total, Mapping) or not margin or not total:
        return None
    block: dict[str, Any] = {
        "margin_dist": dict(margin),
        "total_dist": dict(total),
        "margin_mean": result.get("margin_mean"),
        "total_mean": result.get("total_mean"),
        "sims_run": result.get("sims_run"),
        "model_home_win_prob": result.get("model_home_win_prob"),
        # Whether the band guard refused this tick's moneyline: the offline grade slices on it.
        "in_band": result.get("_band_refusal") is not None,
    }
    if state is not None:
        block["live_state"] = {
            "period": getattr(state, "period", None),
            "clock_seconds": getattr(state, "clock_seconds", None),
            "home_score": getattr(state, "home_score", None),
            "away_score": getattr(state, "away_score", None),
        }
    return block


def guarded(result: Any, *, anchor_active: bool, state: Any = None,
            env: Mapping[str, str] | None = None) -> Any:
    """Restore the band guard this module switched off. With the close anchor active the anchor owns that decision
    (it returns `_band_refusal` itself), so the result passes through untouched.

    In `cells`, an in-band tick whose `h2h` cell is on the allowlist is ADMITTED instead: the refusal is dropped and
    the result carries `cellAdmission`. A `*` market pattern never admits the band: only an explicit `h2h` entry does.
    """
    if anchor_active or not isinstance(result, Mapping):
        return result
    refusal = result.get("_band_refusal")
    if refusal is None:
        return result
    if mode(env) == "cells":
        allow = tuple(p for p in priced_cells(env) if p[0] == BAND_MARKET)
        cell = cell_of(state, BAND_MARKET)
        if allow and cell_is_priced(cell, allow):
            admitted = {k: v for k, v in result.items() if k != "_band_refusal"}
            admitted["cellAdmission"] = {"cell": ":".join(cell), "band": "0.35-0.65"}
            return admitted
    return refusal


def attach(lanes: list[dict[str, Any]], block: Mapping[str, Any] | None, state: Any,
           env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Put the record block on the game's lane and, in `cells`, open the allowlisted cells. Returns a tally.

    Mutates `lanes` (the list `build_game_lens` just returned). `off` touches nothing."""
    tally = {"recorded": 0, "priced_spreads": 0, "priced_totals": 0}
    current = mode(env)
    if current == "off" or not block or not lanes:
        return tally
    lane = lanes[0]
    lane[RECORD_KEY] = dict(block)
    tally["recorded"] = 1
    # An in-band tick reaches here `ok` only when its h2h cell was admitted (`guarded`); its spreads/totals still
    # need their OWN cells on the list, the same as an out-of-band tick's.
    if current != "cells" or not lane.get("ok") or (block.get("in_band") and not lane.get("cellAdmission")):
        return tally
    allow = priced_cells(env)
    if not allow:
        return tally
    projection = lane.get("projection")
    if not isinstance(projection, dict):
        return tally
    for market in MARKETS:
        if cell_is_priced(cell_of(state, market), allow):
            published, source = _PROJECTION_KEY[market]
            projection[published] = dict(block[source])
            tally[f"priced_{market}"] = 1
    return tally
