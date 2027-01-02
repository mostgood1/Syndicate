"""Live college chance for the funnel: the rail's own live sim chance, read from the live game-line ledger, joined to population lines. DEFAULT OFF, display only.

Lane `signal-scoring` (Bet scoring owner), 2026-12-31. The funnel's saved lines carry no model chance for live college basketball and football (12-30: 12,460 live lines, 0 with a
sim) although the rail prices them from `live_gameline_ledger_<date>.jsonl` under `<data root>/<sport>_source/data/live_gameline_ledger/`. This module only READS that ledger (streamed, last
record per market kept) and hands the list builder a chance plus the TIMES behind it, so a chance worked out before the latest score never shows as current.

Joined: TOTALS (the ledger's `model_home_win_prob` on a totals row is P(over); under = 1 - P(over)), H2H (home) and SPREADS. A spread's ledger `line` is the grid's canonical AWAY-frame line L
(live_gameline_join.py:1822-1830, live_gameline_score.py:117-123: home covers when margin > L) and the probability is P(home covers). So the population's AWAY key at line L takes 1 - P and the
HOME key at line -L takes P. Ledger priceability still decides what exists: men's totals are mostly withheld by the pooled calibration (12-26 finding), so few of those lines get a chance.
Unproven: a line carrying this chance can reach Watch only; nothing here raises a stage.
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ENV_FLAG = "SYNDICATE_SIGNAL_SCORE_LIVE_CHANCE"
_ON = frozenset({"1", "true", "on", "yes"})
SPORT_DIRS = {"ncaab": "ncaab_source", "wncaab": "wncaab_source", "ncaaf": "ncaaf_source"}
SIM_MAX_AGE_S = 120.0   # a chance older than this (state as of) is not current
JOINED_MARKETS = ("totals", "h2h", "spreads")


def enabled() -> bool:
    return str(os.environ.get(ENV_FLAG) or "").strip().lower() in _ON


def ledger_file(data_root: Path | str, sport: str, date: str) -> Path:
    return Path(data_root) / SPORT_DIRS[sport] / "data" / "live_gameline_ledger" / f"live_gameline_ledger_{date}.jsonl"


def _ts(value: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _iso(value: Any) -> str | None:
    t = _ts(value)
    return None if t is None else datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_latest(data_root: Path | str, date: str, sports: tuple[str, ...] = tuple(SPORT_DIRS)) -> dict[tuple, dict[str, Any]]:
    """{(event_id, segment, market, line_text): the latest PRICED ledger record}. Streams each day file; memory is one small dict per market line. Missing file = nothing."""
    out: dict[tuple, dict[str, Any]] = {}
    for sport in sports:
        try:
            fh = open(ledger_file(data_root, sport, date), encoding="utf-8")
        except (OSError, KeyError):
            continue
        with fh:
            for line in fh:
                if '"priceable":true' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("market") not in JOINED_MARKETS or r.get("model_home_win_prob") is None or not r.get("event_id"):
                    continue
                key = (str(r["event_id"]), str(r.get("segment") or "full"), r["market"], "" if r.get("line") is None else f"{float(r['line']):g}")
                out[key] = {"p_first": float(r["model_home_win_prob"]), "sim_at": _iso(r.get("live_state_as_of") or r.get("as_of")), "quote_at": _iso(r.get("quote_updated_at")),
                            "recorded_at": r.get("recorded_at"), "home": r.get("state_home_score", r.get("home_score")), "away": r.get("state_away_score", r.get("away_score")),
                            "period": r.get("state_period"), "clock_s": r.get("state_clock_seconds"), "sport": sport}
    return out


def lookup_from(latest: Mapping[tuple, Mapping[str, Any]]) -> Callable[[Mapping[str, Any]], dict[str, Any] | None]:
    """A function: population record -> {"p", "sim_at", "quote_at", "state"} or None. P is for the line's own SIDE."""
    from syndicate.features.shared.opportunity_population_ledger import parse_population_key

    def find(rec: Mapping[str, Any]) -> dict[str, Any] | None:
        kp = parse_population_key(str(rec.get("k") or ""))
        if not kp or kp["market"] not in JOINED_MARKETS:
            return None
        ledger_line = kp["line"]
        if kp["market"] == "spreads" and ledger_line is not None and kp["side"] == "home":
            ledger_line = -ledger_line        # the ledger holds the AWAY-frame line; the home key states the home line
        line = "" if ledger_line is None else f"{ledger_line:g}"
        hit = latest.get((kp["event_id"], kp["segment"] or "full", kp["market"], line))
        if not hit:
            return None
        side = kp["side"]
        if kp["market"] == "totals":
            p = hit["p_first"] if side == "over" else (1 - hit["p_first"] if side == "under" else None)
        else:       # h2h (home) and spreads (P(home covers) at the away-frame line)
            p = hit["p_first"] if side == "home" else (1 - hit["p_first"] if side == "away" else None)
        if p is None:
            return None
        return {"p": p, "sim_at": hit["sim_at"], "quote_at": hit["quote_at"], "recorded_at": hit["recorded_at"],
                "state": {"home": hit["home"], "away": hit["away"], "period": hit["period"], "clock_s": hit["clock_s"]}, "source": "live_gameline_ledger"}

    return find


def sim_current(info: Mapping[str, Any], now: float | None, current_state: Mapping[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
    """('met'|'unmet'|'unknown', detail). The chance is current only if its game state is recent AND the score has not moved since. Unknown time is never 'met'."""
    at = _ts(info.get("sim_at"))
    detail: dict[str, Any] = {"sim_at": info.get("sim_at"), "limit_s": SIM_MAX_AGE_S}
    if at is None or now is None:
        return "unknown", detail
    age = max(0.0, now - at)
    detail["age_s"] = round(age, 1)
    if age > SIM_MAX_AGE_S:
        return "unmet", {**detail, "why": "the chance was worked out from a game state older than the limit"}
    st = info.get("state") or {}
    if current_state and st.get("home") is not None and current_state.get("home") is not None:
        try:
            if (int(st["home"]), int(st["away"])) != (int(current_state["home"]), int(current_state["away"])):
                return "unmet", {**detail, "why": "the score has moved since the chance was worked out", "sim_score": [st["home"], st["away"]], "now_score": [current_state["home"], current_state["away"]]}
        except (TypeError, ValueError):
            return "unknown", detail
        return "met", detail
    return "met" if not current_state else "unknown", detail
