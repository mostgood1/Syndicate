"""Artifact writers — hockeysim predictions -> the exact CSV contracts the NHL UI reads.

The Syndicate NHL surfaces (``syndicate/features/nhl/cards.py`` etc.) read
``data/processed/predictions_{date}.csv`` with a fixed column set (mapped 1:1 to card fields). The
local producer must emit byte-compatible rows so the UI is untouched when the vendor subprocess is
retired (Phase 5). This module owns that column contract.

Mirrors soccer/football ``artifacts.py``: pure row-shaping + CSV writing, no simulation.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .adapters import ev_per_unit
from .contracts import HockeyGamePrediction, HockeyMarketLines, HockeyPropProjection

# Exact predictions_{date}.csv column order the UI consumes (the vendor game-predictions contract).
PREDICTIONS_COLUMNS: List[str] = [
    "home", "away", "proj_home_goals", "proj_away_goals", "model_total", "model_spread",
    "p_home_ml", "p_away_ml", "date",
    "period1_home_proj", "period1_away_proj", "period2_home_proj", "period2_away_proj",
    "period3_home_proj", "period3_away_proj",
    "p_f10_yes", "p_f10_no", "totals_line_used",
    "home_ml_odds", "away_ml_odds", "over_odds", "under_odds",
    "home_pl_-1.5_odds", "away_pl_+1.5_odds",
    "p_over", "p_under", "p_push_total", "p_home_pl_-1.5", "p_away_pl_+1.5",
    "ev_home_ml", "ev_away_ml", "ev_over", "ev_under", "ev_home_pl_-1.5", "ev_away_pl_+1.5",
    # Appended (P4, pricing plane v1) -- market-anchoring provenance. Every column above is
    # unchanged in position and value; readers use DictReader so the extra tail is inert to the UI.
    # `p_home_ml` / `p_home_pl_-1.5` are the SERVED (anchored, when `anchor_state == "anchored"`)
    # numbers; the `_raw` twins are the pure model. The market backtest scores `_raw` as the model.
    "anchor_weight", "anchor_state", "p_home_ml_raw", "p_home_pl_-1.5_raw",
    # Appended 2026-12-02 (todo #751, lane nhl-any-line-pricing): the served run's SETTLED total-goals
    # and home-margin distributions as compact JSON {goals: probability}, so `game_projections` can
    # price a total or puck line at any number. Empty on the legacy calibration.
    "settled_total_pmf", "settled_margin_pmf",
    # Appended 2026-12-04 (lane nhl-period-lines): {"p1": {"total": pmf, "margin": pmf}, ...} as compact
    # JSON. Empty unless SYNDICATE_NHL_PERIOD_PMFS is on.
    "period_pmfs",
    # Appended 2026-12-06 (lane nhl-period-lines): {"home": pmf, "away": pmf, "reg": {...}} as compact JSON.
    # Empty unless SYNDICATE_NHL_TEAM_GOAL_PMFS is on.
    "team_goal_pmfs",
]


def _period_pmfs_json(period_pmfs) -> str:
    """Compact JSON of {"p1": {"total": pmf, "margin": pmf}, ...}; '' when absent."""
    if not period_pmfs:
        return ""
    return json.dumps(
        {seg: {kind: {str(int(k)): round(float(v), 9) for k, v in sorted(pmf.items())}
               for kind, pmf in sorted(parts.items())}
         for seg, parts in sorted(period_pmfs.items())},
        separators=(",", ":"),
    )


def _team_goal_pmfs_json(team_goal_pmfs) -> str:
    """Compact JSON of {"home": pmf, "away": pmf, "reg": {...}}; '' when absent."""
    if not team_goal_pmfs:
        return ""
    out = {}
    for key in ("home", "away"):
        out[key] = {str(int(k)): round(float(v), 9) for k, v in sorted((team_goal_pmfs.get(key) or {}).items())}
    out["reg"] = {k: round(float(v), 9) for k, v in sorted((team_goal_pmfs.get("reg") or {}).items())}
    return json.dumps(out, separators=(",", ":"))


def _pmf_json(pmf: Optional[Dict[int, float]]) -> str:
    """Compact, key-sorted JSON of a pmf; '' when absent. 9 dp keeps a tail sum within 1e-8."""
    if not pmf:
        return ""
    return json.dumps({str(int(k)): round(float(v), 9) for k, v in sorted(pmf.items())},
                      separators=(",", ":"))


def _fmt(value: object) -> object:
    """Round floats to 4dp for stable output; pass through None/str/int."""
    if isinstance(value, float):
        return round(value, 6)
    return value


def prediction_to_row(pred: HockeyGamePrediction, market: Optional[HockeyMarketLines] = None) -> Dict[str, object]:
    """Map a :class:`HockeyGamePrediction` (+ its market) to a predictions_{date}.csv row dict."""
    m = market or HockeyMarketLines()
    ev = pred.ev or {}
    row: Dict[str, object] = {
        "home": pred.home,
        "away": pred.away,
        "proj_home_goals": _fmt(pred.proj_home_goals),
        "proj_away_goals": _fmt(pred.proj_away_goals),
        "model_total": _fmt(pred.model_total),
        "model_spread": _fmt(pred.model_spread),
        "p_home_ml": _fmt(pred.p_home_ml),
        "p_away_ml": _fmt(pred.p_away_ml),
        "date": pred.date,
        "period1_home_proj": _fmt(pred.period_home_proj[0]),
        "period1_away_proj": _fmt(pred.period_away_proj[0]),
        "period2_home_proj": _fmt(pred.period_home_proj[1]),
        "period2_away_proj": _fmt(pred.period_away_proj[1]),
        "period3_home_proj": _fmt(pred.period_home_proj[2]),
        "period3_away_proj": _fmt(pred.period_away_proj[2]),
        "p_f10_yes": _fmt(pred.p_f10_yes),
        "p_f10_no": _fmt(pred.p_f10_no),
        "totals_line_used": _fmt(pred.totals_line_used if pred.totals_line_used is not None else m.total_line),
        "home_ml_odds": m.home_ml_odds,
        "away_ml_odds": m.away_ml_odds,
        "over_odds": m.over_odds,
        "under_odds": m.under_odds,
        "home_pl_-1.5_odds": m.home_pl_odds,
        "away_pl_+1.5_odds": m.away_pl_odds,
        "p_over": _fmt(pred.p_over),
        "p_under": _fmt(pred.p_under),
        "p_push_total": _fmt(pred.p_push_total),
        "p_home_pl_-1.5": _fmt(pred.p_home_pl_minus_1_5),
        "p_away_pl_+1.5": _fmt(pred.p_away_pl_plus_1_5),
        "ev_home_ml": _fmt(ev.get("home_ml")),
        "ev_away_ml": _fmt(ev.get("away_ml")),
        "ev_over": _fmt(ev.get("over")),
        "ev_under": _fmt(ev.get("under")),
        "ev_home_pl_-1.5": _fmt(ev.get("home_pl_-1.5")),
        "ev_away_pl_+1.5": _fmt(ev.get("away_pl_+1.5")),
        "anchor_weight": _fmt(pred.anchor_weight),
        "anchor_state": pred.anchor_state,
        "p_home_ml_raw": _fmt(pred.p_home_ml_raw),
        "p_home_pl_-1.5_raw": _fmt(pred.p_home_pl_minus_1_5_raw),
        "settled_total_pmf": _pmf_json(pred.settled_total_pmf),
        "settled_margin_pmf": _pmf_json(pred.settled_margin_pmf),
        "period_pmfs": _period_pmfs_json(pred.period_pmfs),
        "team_goal_pmfs": _team_goal_pmfs_json(getattr(pred, "team_goal_pmfs", None)),
    }
    return row


def write_predictions_csv(
    path: Path,
    predictions: Iterable[HockeyGamePrediction],
    markets: Optional[Dict[str, HockeyMarketLines]] = None,
) -> int:
    """Write predictions_{date}.csv. ``markets`` maps game_pk -> lines. Returns the row count."""
    markets = markets or {}
    rows = [prediction_to_row(p, markets.get(p.game_pk)) for p in predictions]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=PREDICTIONS_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    freeze_period_predictions(path, rows)
    record_prediction_history(path, rows)
    return len(rows)


def period_freeze_path(path: Path) -> Path:
    """`predictions_<date>.csv` -> `predictions_<date>.period_freeze.csv` (same directory)."""
    return path.with_name(path.stem + ".period_freeze.csv")


def freeze_period_predictions(path: Path, rows: List[Dict[str, object]], *, now: Optional[str] = None) -> int:
    """Keep the FIRST row written each day for each game, with `frozen_at` (lane `nhl-period-lines`).

    WHY. `predictions_<date>.csv` is rewritten all day, re-anchored to the moving market, and its last write
    lands after the games (measured 2026-12-04: 12-02's end-of-day file moved MTL's p_home_ml 0.490 -> 0.416
    and its total line 6.0 -> 5.5 against the 12:03 PM copy). A forward grade read off that file grades
    information the market had only after puck drop. The first write of a game is the honest pregame number;
    the grade still checks `frozen_at` against each game's commence time.

    Only rows carrying `period_pmfs` are frozen, so with SYNDICATE_NHL_PERIOD_PMFS off nothing is written.
    Never raises: a grading record must not fail the predictions write. Returns the rows appended.
    """
    try:
        fresh = [row for row in rows if str(row.get("period_pmfs") or "").strip()]
        if not fresh:
            return 0
        freeze = period_freeze_path(path)
        seen = set()
        if freeze.exists():
            with freeze.open("r", encoding="utf-8", newline="") as fh:
                seen = {(r.get("home"), r.get("away")) for r in csv.DictReader(fh)}
        new = [row for row in fresh if (row.get("home"), row.get("away")) not in seen]
        if not new:
            return 0
        stamp = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
        columns = PREDICTIONS_COLUMNS + ["frozen_at"]
        write_header = not freeze.exists()
        with freeze.open("a", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
            if write_header:
                writer.writeheader()
            for row in new:
                writer.writerow({**row, "frozen_at": stamp})
        return len(new)
    except Exception as exc:  # noqa: BLE001
        print(f"[hockeysim] NHL_PERIOD_FREEZE_FAILED {type(exc).__name__}: {exc}", flush=True)
        return 0


ENV_PREDICTIONS_HISTORY = "SYNDICATE_NHL_PREDICTIONS_HISTORY"


def prediction_history_path(path: Path) -> Path:
    """`predictions_<date>.csv` -> `predictions_<date>.history.csv` (same directory)."""
    return path.with_name(path.stem + ".history.csv")


def _history_on() -> bool:
    return str(os.environ.get(ENV_PREDICTIONS_HISTORY) or "").strip().lower() in ("1", "true", "on", "yes")


def _row_digest(row: Dict[str, object]) -> str:
    return hashlib.sha1("\x1f".join(str(row.get(c, "")) for c in PREDICTIONS_COLUMNS).encode("utf-8")).hexdigest()


def record_prediction_history(path: Path, rows: List[Dict[str, object]], *, now: Optional[str] = None) -> int:
    """Append each game's row whenever it CHANGES, with `written_at` (lane `nhl-period-lines`). Record only.

    WHY. The period freeze keeps the FIRST write, and the producer first writes a slate about two days ahead,
    before any odds (measured 2026-12-15 on the fleet: every freeze row from 12-09 to 12-16 is
    `anchor_state=no_market`, frozen 2 days early). So the freeze holds neither the anchored number nor the
    confirmed goalies, and an anchor-weight grade on it has 0 rows. The history keeps every distinct write, so a
    grade can take each game's LAST row written before puck drop: the number the board actually served pregame.

    DEFAULT OFF (SYNDICATE_NHL_PREDICTIONS_HISTORY). Read by graders only; no board or bet reads it. Never raises.
    Returns the rows appended.
    """
    if not _history_on():
        return 0
    try:
        hist = prediction_history_path(path)
        last: Dict[tuple, str] = {}
        if hist.exists():
            with hist.open("r", encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    last[(r.get("home"), r.get("away"))] = str(r.get("row_digest") or "")
        stamp = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
        new = []
        for row in rows:
            digest = _row_digest(row)
            if last.get((row.get("home"), row.get("away"))) != digest:
                new.append({**row, "written_at": stamp, "row_digest": digest})
        if not new:
            return 0
        write_header = not hist.exists()
        with hist.open("a", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=PREDICTIONS_COLUMNS + ["written_at", "row_digest"],
                                    extrasaction="ignore")
            if write_header:
                writer.writeheader()
            writer.writerows(new)
        return len(new)
    except Exception as exc:  # noqa: BLE001
        print(f"[hockeysim] NHL_PREDICTIONS_HISTORY_FAILED {type(exc).__name__}: {exc}", flush=True)
        return 0


# ---------------------------------------------------------------------------
# Player props (props_recommendations_{date}.csv)
# ---------------------------------------------------------------------------

PROPS_RECOMMENDATIONS_COLUMNS: List[str] = [
    "date", "player", "team", "opp", "market", "line", "proj_lambda", "p_over",
    "over_price", "under_price", "book", "side", "price", "ev", "ev_over",
    "chosen_prob", "edge_score", "edge_drivers", "edge_reasons", "proj",
    # Line context the board's per-line gates read (`syndicate/features/nhl/prop_projections.py`).
    "line_slot", "proj_toi", "sim_starter", "game_type",
]


def prop_recommendation_row(
    proj: HockeyPropProjection,
    *,
    over_price: Optional[int],
    under_price: Optional[int],
    book: str,
    context: Optional[Dict[str, object]] = None,
) -> Optional[Dict[str, object]]:
    """Build one props_recommendations row from a projection + a book's over/under prices.

    Picks the higher-EV actionable side. Returns ``None`` when no side is playable (no prices, or
    the projection has no over/under probabilities because it lacked a line).
    """
    if proj.p_over is None or proj.p_under is None:
        return None
    ev_over = ev_per_unit(proj.p_over, over_price) if over_price is not None else None
    ev_under = ev_per_unit(proj.p_under, under_price) if under_price is not None else None
    if ev_over is None and ev_under is None:
        return None

    take_over = (ev_under is None) or (ev_over is not None and ev_over >= ev_under)
    side = "Over" if take_over else "Under"
    chosen_prob = proj.p_over if take_over else proj.p_under
    price = over_price if take_over else under_price
    ev = ev_over if take_over else ev_under
    edge_score = round(2.0 * float(chosen_prob) - 1.0, 6)

    driver = f"model leans {side}"
    if price is not None and int(price) <= -150:
        driver += " · JUICE+"
    return {
        "date": proj.date,
        "player": proj.player,
        "team": proj.team,
        "opp": proj.opp,
        "market": proj.market,
        "line": _fmt(proj.line),
        "proj_lambda": _fmt(proj.proj_lambda),
        "p_over": _fmt(proj.p_over),
        "over_price": over_price,
        "under_price": under_price,
        "book": book,
        "side": side,
        "price": price,
        "ev": _fmt(ev),
        "ev_over": _fmt(ev_over),
        "chosen_prob": _fmt(chosen_prob),
        "edge_score": edge_score,
        "edge_drivers": driver,
        "edge_reasons": driver,
        "proj": _fmt(proj.proj),
        "line_slot": (context or {}).get("line_slot"),
        "proj_toi": (context or {}).get("proj_toi"),
        "sim_starter": (context or {}).get("sim_starter"),
        "game_type": (context or {}).get("game_type"),
    }


def write_props_recommendations_csv(path: Path, rows: List[Dict[str, object]]) -> int:
    """Write props_recommendations_{date}.csv from prebuilt rows. Returns the row count."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=PROPS_RECOMMENDATIONS_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c) for c in PROPS_RECOMMENDATIONS_COLUMNS})
    return len(rows)


# ---------------------------------------------------------------------------
# Game recommendations (recommendations_sim_{date}.csv) — one leaning pick per market
# ---------------------------------------------------------------------------

RECOMMENDATIONS_SIM_COLUMNS: List[str] = [
    "market", "side", "price", "ev", "prob", "conf", "home", "away", "totals_line",
]


def recommendation_sim_rows(
    pred: HockeyGamePrediction, market: Optional[HockeyMarketLines] = None
) -> List[Dict[str, object]]:
    """The model's leaning pick per market (ML / TOTAL / PL) — ``conf`` = prob − 0.5."""
    m = market or HockeyMarketLines()
    ev = pred.ev or {}
    rows: List[Dict[str, object]] = []

    def _row(market_name, side, price, ev_val, prob):
        rows.append({
            "market": market_name, "side": side, "price": price,
            "ev": _fmt(ev_val), "prob": _fmt(prob), "conf": _fmt(max(0.0, float(prob) - 0.5)),
            "home": pred.home, "away": pred.away, "totals_line": pred.totals_line_used,
        })

    # Moneyline: pick the higher-probability side.
    if pred.p_home_ml >= pred.p_away_ml:
        _row("ML", pred.home, m.home_ml_odds, ev.get("home_ml"), pred.p_home_ml)
    else:
        _row("ML", pred.away, m.away_ml_odds, ev.get("away_ml"), pred.p_away_ml)

    # Total: Over vs Under.
    if pred.p_over >= pred.p_under:
        _row("TOTAL", "Over", m.over_odds, ev.get("over"), pred.p_over)
    else:
        _row("TOTAL", "Under", m.under_odds, ev.get("under"), pred.p_under)

    # Puck line: home -1.5 vs away +1.5.
    if pred.p_home_pl_minus_1_5 >= pred.p_away_pl_plus_1_5:
        _row("PL", f"{pred.home} -1.5", m.home_pl_odds, ev.get("home_pl_-1.5"), pred.p_home_pl_minus_1_5)
    else:
        _row("PL", f"{pred.away} +1.5", m.away_pl_odds, ev.get("away_pl_+1.5"), pred.p_away_pl_plus_1_5)
    return rows


def write_recommendations_sim_csv(
    path: Path,
    predictions: Iterable[HockeyGamePrediction],
    markets: Optional[Dict[str, HockeyMarketLines]] = None,
) -> int:
    """Write recommendations_sim_{date}.csv (leaning pick per market per game)."""
    markets = markets or {}
    rows: List[Dict[str, object]] = []
    for p in predictions:
        rows.extend(recommendation_sim_rows(p, markets.get(p.game_pk)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=RECOMMENDATIONS_SIM_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c) for c in RECOMMENDATIONS_SIM_COLUMNS})
    return len(rows)


# ---------------------------------------------------------------------------
# Every projected player x market (props_recommendations_all_markets_{date}.csv)
# ---------------------------------------------------------------------------

PROP_PROJECTIONS_COLUMNS: List[str] = [
    "date", "player", "team", "opp", "market", "proj_lambda",
    "line_slot", "proj_toi", "sim_starter", "game_type",
]


def write_prop_projections_csv(path: Path, rows: List[Dict[str, object]]) -> int:
    """Write the all-markets projection file the board falls back to. Named under the already
    allowlisted ``props_recommendations*.csv`` family; readers that want one date's file match
    ``props_recommendations_YYYY-MM-DD.csv`` exactly, so this name never stands in for it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=PROP_PROJECTIONS_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c) for c in PROP_PROJECTIONS_COLUMNS})
    return len(rows)
