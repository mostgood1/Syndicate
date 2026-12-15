#!/usr/bin/env python3
"""Soccer rows for the self-tune loop: the own-rate blend weights of the player shots / shots-on-target props.

Tunables `soccer.own_rate_l_shots` -> `SYNDICATE_SOCCER_PROP_OWN_RATE_L_SHOTS` and `soccer.own_rate_l_sot` ->
`SYNDICATE_SOCCER_PROP_OWN_RATE_L_SOT` (read by `soccersim.player_props`; served 0.48 / 0.66 when absent). They are
ENGINE parameters: L is the weight on the model's per-appearance mean, 1 - L on the player's own current-season
per-appearance mean (the H38 blend).

EXPORT (read-only on the fleet data root, writes two files under it):
    py -3 scripts/self_tune/soccer_rows.py export --data-root R --end D [--start 2026-10-01]
  -> <R>/reports/self_tune/rows/soccer_own_rate_shots.jsonl and ..._sot.jsonl, one row per (player, line) of a player
     who APPEARED, from the PRE-KICKOFF freeze (`recommendations_prekickoff_<date>.*.json`, never the live-rewritten
     `recommendations_<date>.json`), graded on the final ESPN box through production's own player join:
     {game, date, y (stat > line), kind, line, p0 (served over-probability), model, own, l0}
  Only rows whose freeze carries `own_rate_blend` qualify: the blend only ran for them, so only they depend on L.

PREDICT HOOKS `scripts.self_tune.soccer_rows:predict_shots` / `predict_sot`: the served ladder is a start/sub mixture
that is not stored, so p(L) = p0 + [P_Poisson(X > line; L*model + (1-L)*own) - P_Poisson(X > line; mean at l0)].
Exact at L = l0; elsewhere a Poisson-mean APPROXIMATION of how the ladder moves. A promotion is a betting kit
line (Amyn's LOAD YES in a window), never applied by the loop. Betting change: no (this file loads nothing).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date as Date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

ROWS_DIR = Path("reports/self_tune/rows")
KINDS = {"shots": ("shots_over_probabilities", "model_shots", "own_shots", "L_shots", "shots"),
         "sot": ("shots_on_target_over_probabilities", "model_sot", "own_sot", "L_sot", "shots_on_target")}


def rows_path(root: Path, kind: str) -> Path:
    return root / ROWS_DIR / f"soccer_own_rate_{kind}.jsonl"


def _over(line: float, mean: float) -> float:
    """P(X > line) for X ~ Poisson(mean)."""
    if mean <= 0:
        return 0.0
    k = int(math.floor(line))
    term = cdf = math.exp(-mean)
    for i in range(1, k + 1):
        term *= mean / i
        cdf += term
    return max(0.0, 1.0 - cdf)


def p_at(row: Mapping[str, Any], value: float) -> float:
    base = float(row["p0"])
    mean = lambda l: l * float(row["model"]) + (1.0 - l) * float(row["own"])  # noqa: E731
    p = base + _over(float(row["line"]), mean(float(value))) - _over(float(row["line"]), mean(float(row["l0"])))
    return min(1.0, max(0.0, p))


def predict_shots(rows: Sequence[Mapping[str, Any]], value: float) -> list[float]:
    return [p_at(r, value) for r in rows]


predict_sot = predict_shots


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _boxes(league_dir: Path, day: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for offset in (0, 1):
        d = (Date.fromisoformat(day) + timedelta(days=offset)).isoformat()
        payload = _json(league_dir / "api" / "live_state" / f"live_state_{d}.json")
        if isinstance(payload, dict):
            out.update({str(k): v for k, v in (payload.get("match_box") or {}).items()})
    return out


def _freezes(league_dir: Path, day: str) -> list[Path]:
    rec = league_dir / "api" / "recommendations"
    found = sorted(rec.glob(f"recommendations_prekickoff_{day}.*.json"))
    refresh = [p for p in found if "refresh-worker" in p.name]
    return refresh or found


def export(root: Path, start: str, end: str, out_dir: Path | None = None) -> dict[str, Any]:
    from syndicate.features.shared.population_outcomes_soccer import find_player, is_final

    rows: dict[str, list[dict[str, Any]]] = {k: [] for k in KINDS}
    refused: dict[str, int] = {}
    seen: set[tuple[str, str, str]] = set()

    def refuse(why: str) -> None:
        refused[why] = refused.get(why, 0) + 1

    for league_dir in sorted(p for p in (root / "soccer_source").iterdir() if p.is_dir()):
        day, last = Date.fromisoformat(start), Date.fromisoformat(end)
        while day <= last:
            d = day.isoformat()
            day += timedelta(days=1)
            boxes = None
            for path in _freezes(league_dir, d):
                freeze = _json(path) or {}
                for match_id, match in (freeze.get("matches") or {}).items():
                    for pl in match.get("player_props") or []:
                        note = pl.get("own_rate_blend")
                        if not isinstance(note, Mapping):
                            continue
                        if boxes is None:
                            boxes = _boxes(league_dir, d)
                        box = boxes.get(str(match_id))
                        if not box or not is_final(box):
                            refuse("match_not_final")
                            continue
                        player, why = find_player(box, pl.get("player_name"))
                        if player is None or not player.get("appeared"):
                            refuse(why or "did_not_appear")
                            continue
                        for kind, (ladder_key, model_key, own_key, l_key, stat) in KINDS.items():
                            if (str(match_id), str(pl.get("player_id")), kind) in seen:
                                continue
                            seen.add((str(match_id), str(pl.get("player_id")), kind))
                            actual = player.get(stat)
                            if actual is None or note.get(model_key) is None or note.get(own_key) is None:
                                refuse(f"{kind}_missing")
                                continue
                            for line, p0 in (pl.get(ladder_key) or {}).items():
                                rows[kind].append({
                                    "game": f"{league_dir.name}:{match_id}", "date": d, "kind": kind,
                                    "y": 1.0 if float(actual) > float(line) else 0.0, "line": float(line),
                                    "p0": float(p0), "model": float(note[model_key]), "own": float(note[own_key]),
                                    "l0": float(note[l_key])})
    written = {}
    for kind, items in rows.items():
        path = (out_dir / f"soccer_own_rate_{kind}.jsonl") if out_dir else rows_path(root, kind)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in items), encoding="utf-8")
        written[kind] = {"path": str(path), "rows": len(items), "games": len({r["game"] for r in items})}
    return {"written": written, "refused": refused}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export")
    ex.add_argument("--data-root", required=True)
    ex.add_argument("--end", required=True)
    ex.add_argument("--start", default="2026-10-01")
    args = ap.parse_args(argv)
    print(json.dumps(export(Path(args.data_root), args.start, args.end), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
