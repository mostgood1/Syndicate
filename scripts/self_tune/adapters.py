"""Data adapters: each turns graded results into GAMES the registered rule can split and score.

A game is {"game": id, "date": "YYYY-MM-DD", "loss": callable(value) -> summed loss over its rows, "rows": int}.
The loss is ALWAYS evaluated per game so the bootstrap can cluster on games.

optimizer_state  the daily optimizer's per-game cell sums (`model_scorecard_optimizer_state.json`, 35 days):
                 cal[cell] = [rows, sum d^2, sum d*r] with d = p_model - p_market, r = y - p_market. For a shrink k
                 (p = p_market + k*d) the Brier change against raw is exactly (k^2 - 1)*sum d^2 - 2(k - 1)*sum d*r,
                 so any k is scored without the raw rows. Fit: k* = sum d*r / sum d^2 (least squares), clipped.
rows_jsonl       graded rows {game, date, y, ...inputs}; the declaration names a predict hook
                 `module:function(rows, value) -> list[p]` and the loss is Brier on those probabilities.
"""
from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence


def _cells_match(cell: str, spec: Mapping[str, Any]) -> bool:
    if spec.get("cells"):
        return cell in set(spec["cells"])
    return cell.startswith(str(spec.get("cell_prefix") or "\0"))


def optimizer_state_games(state: Mapping[str, Any], spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for gk, g in (state.get("games") or {}).items():
        rows = dd = dr = 0.0
        for cell, sums in (g.get("cal") or {}).items():
            if _cells_match(cell, spec) and isinstance(sums, (list, tuple)) and len(sums) >= 3:
                rows += float(sums[0]); dd += float(sums[1]); dr += float(sums[2])
        if rows <= 0:
            continue
        out.append({"game": gk, "date": str(g.get("date") or "")[:10], "rows": int(rows), "dd": dd, "dr": dr,
                    "loss": (lambda k, dd=dd, dr=dr: (k * k - 1.0) * dd - 2.0 * (k - 1.0) * dr)})
    return out


def fit_shrink(games: Sequence[Mapping[str, Any]], bounds: Sequence[float]) -> float | None:
    dd = sum(g["dd"] for g in games)
    dr = sum(g["dr"] for g in games)
    if dd <= 0:
        return None
    return min(max(dr / dd, float(bounds[0])), float(bounds[1]))


def _hook(path: str) -> Callable[..., Any]:
    module, _, name = path.partition(":")
    return getattr(importlib.import_module(module), name)


def rows_jsonl_games(path: Path, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    predict = _hook(str(spec["predict"]))
    by_game: dict[str, list[dict[str, Any]]] = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                row = json.loads(line)
                by_game.setdefault(str(row["game"]), []).append(row)
    out = []
    for gk, rows in by_game.items():
        def loss(value: float, rows: list[dict[str, Any]] = rows) -> float:
            probs = predict(rows, value)
            return sum((float(p) - float(r["y"])) ** 2 for p, r in zip(probs, rows))
        out.append({"game": gk, "date": str(rows[0].get("date") or "")[:10], "rows": len(rows), "loss": loss})
    return out


def fit_grid(games: Sequence[Mapping[str, Any]], grid: Sequence[float]) -> float | None:
    if not games or not grid:
        return None
    return min(grid, key=lambda v: sum(g["loss"](v) for g in games))
