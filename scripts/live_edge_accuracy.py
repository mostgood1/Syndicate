"""Grade the live MODEL != LINE edges against finals, per sport x market x edge size x game phase.

Lane `live-edge-accuracy` (area live-rail). READ-ONLY: reads the fleet's live game-line ledgers
and ESPN's public scoreboard, writes a report. Nothing here prices, stakes or places anything.
Betting change: no.

THE QUESTION. The Layer 2 rail flags a live line when our live sim's probability for a side sits
at least `LIVE_EDGE_MIN_PP` (3) points over the book's no-vig fair on a quote no older than
`LIVE_EDGE_FRESH_QUOTE_SECONDS` (120 s) -- `syndicate/templates/intelligence.html`
`liveRowFreshEdge`. When it flags, who was right: the model or the line?

WHAT ALREADY EXISTS AND WHY THIS IS NOT IT.
  * `scripts/layer2_rail_flag_grade.py` (lane layer2-rail-monitor) grades the flags the rail
    page actually SHOWED, from the Windows monitor's flags.jsonl. One day at a time, buckets ALL
    / sport / market x segment only. It is the ground truth for what a viewer saw; this is the
    model's track record over every line it priced, so it reads the ledger instead. The two
    differ by the page's stale-state hold and `max age now` check, which the ledger cannot see.
  * `live_gameline_score` / `live_gameline_accuracy` score EVERY ledger row (Brier, and the
    point forecast for totals/spreads), unconditional on edge size. This conditions on the flag.

THE FLAG, REBUILT FROM THE LEDGER (`live_gameline_ledger`, v >= 7). On a row, `model_home_win_prob`
is P(home wins) for h2h, P(over) for totals and P(home covers) for spreads (`home - away > line`,
`live_gameline_score.py` "THE LINE FRAME"); `market_fair_prob` is the book's no-vig fair for the
same event; `edge_pp` = (model - fair) x 100. A row is FLAGGED when |edge_pp| >= --min-edge-pp
and `quote_age_seconds` <= --max-quote-age. The flagged SIDE is home/over when edge_pp > 0, else
away/under, and its probabilities are complemented to that side.

ONE FLAG PER LINE. The ledger writes a row whenever the model or market number moves -- hundreds
per game. A flag is graded ONCE, at its FIRST sighting, keyed (event, segment, market, line, side):
the first moment the rail could have shown it (same rule as the rail grader). And the game, not
the flag, is the independent unit: every interval is a bootstrap over GAMES.

FINALS. ESPN's scoreboard via `population_outcomes_espn.EspnPopulationSettler` -- the same team
join the priced-population grader uses (OddsAPI event ids are not ESPN's). Sports it does not
cover (nhl, soccer, mlb) are reported UNMEASURED by name, never dropped. A game ESPN does not show
as completed is not graded. Segments (h1/h2/q1..q4) grade from ESPN linescores.

PHASE. `progress_fraction` is None on every basketball row (measured 2026-12-01: 0 of 40,703 NBA),
so progress is rebuilt from `state_period` and `state_clock_seconds` (time LEFT in the period)
with each league's regulation (`_REGULATION`). Overtime is its own phase.

OUTPUT, per cell: n flags, games, hit rate of the flagged side, mean fair and mean model for that
side, hit - fair (did the model beat the line?) and hit - model (was it calibrated? negative =
over-confident), Brier model minus Brier fair (negative = the model was the better forecast), each
with a 95% bootstrap CI over games. A cell under --min-games is UNMEASURED: its counts print, its
rates do not.

    py -3 scripts/live_edge_accuracy.py --ledger-root C:\\tmp\\live_edge_accuracy\\ledgers \\
        --sports nba,ncaab,wncaab --start 2026-11-17 --end 2026-11-30 \\
        --cache-dir C:\\tmp\\live_edge_accuracy\\espn_cache --json-out out.json --flags-out flags.jsonl

`--ledger-root` holds `<sport>/live_gameline_ledger_<date>.jsonl`, or the fleet data root itself
(`<sport>_source/data/live_gameline_ledger/...`, found automatically). On Windows the WSL path
does not read over UNC; copy the files first (`wsl -- cp ...`).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# The rail's own flag rule (`intelligence.html`: LIVE_EDGE_MIN_PP, LIVE_EDGE_FRESH_QUOTE_SECONDS).
DEFAULT_MIN_EDGE_PP = 3.0
DEFAULT_MAX_QUOTE_AGE = 120.0
MIN_LEDGER_VERSION = 7

# Edge-size buckets, in points of probability over the fair.
# The two buckets under 3 pp exist for the ALL-PRICED-ROWS read (`--min-edge-pp 0`): grading only flagged rows
# mixes selection (the winner's curse of picking the biggest gaps) with calibration; the same grade over
# every priced row separates them -- hit - model flat across buckets is calibration, falling with the
# gap is selection (basketball-owner, 12-02).
EDGE_BUCKETS: tuple[tuple[str, float, float], ...] = (
    ("0-1pp", 0.0, 1.0),
    ("1-3pp", 1.0, 3.0),
    ("3-5pp", 3.0, 5.0),
    ("5-8pp", 5.0, 8.0),
    ("8-12pp", 8.0, 12.0),
    ("12pp+", 12.0, float("inf")),
)

# (periods in regulation, seconds per period). NCAAB plays two 20-minute halves; WNBA and the
# women's college game play four 10-minute quarters (`population_outcomes_espn.regulation_periods`).
_REGULATION: dict[str, tuple[int, float]] = {
    "nba": (4, 720.0),
    "wnba": (4, 600.0),
    "ncaab": (2, 1200.0),
    "wncaab": (4, 600.0),
    "nfl": (4, 900.0),
    "ncaaf": (4, 900.0),
    "nhl": (3, 1200.0),
}

PHASES = ("early", "mid", "late", "closing", "ot", "unknown")

# Markets the rail shows (LIVE_RAIL_MARKETS) and their alternates. Anything else is counted, not graded.
# Alternates are kept apart: an alt line's fair runs far from 50% (an NBA 12pp+ alt-total flag sat at a
# 0.14 fair on 11-30), so pooling them with the main line mixes two different bets.
_FAMILY = {
    "h2h": "ml",
    "spreads": "spread",
    "spreads_alt": "spread_alt",
    "totals": "total",
    "totals_alt": "total_alt",
}
# Outcome of `_OUTCOME_FAMILY[family]` decides how a final settles the flag.
_OUTCOME_FAMILY = {"ml": "ml", "spread": "spread", "spread_alt": "spread", "total": "total", "total_alt": "total"}

# THE PRE-REGISTERED #780 CELL STAYS BLIND (lane ncaab-live-edge20-prereg, `scripts/live_totals_grade.py`
# PREREG_780): NCAAB priced full-game live totals at |model - fair| >= 20 pp are graded ONCE, by that
# lane, on its own rule. This script never reads their outcomes; they are counted as withheld.
PREREG_780_BLIND = {"sport": "ncaab", "market": "totals", "segment": "full", "min_edge_pp": 20.0}
R_PREREG_BLIND = "withheld_prereg_780_blind"

R_NO_FINALS_SOURCE = "no_finals_source_for_sport"
_DRAW_SPORTS = frozenset({"soccer", "nfl", "ncaaf"})  # = live_gameline_score.DRAW_IS_A_REAL_OUTCOME
R_PUSH = "push"
R_NO_EDGE = "no_edge_pp"
R_OLD_QUOTE = "quote_older_than_max"
R_NO_QUOTE_AGE = "no_quote_age"
R_UNDER_MIN = "edge_under_min"
R_MARKET = "market_not_graded"
R_OLD_VERSION = "ledger_version_below_7"
R_NO_PROB = "no_model_or_fair_prob"


def _f(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out and out not in (float("inf"), float("-inf")) else None


def progress_and_phase(sport: str, row: Mapping[str, Any]) -> tuple[float | None, str]:
    """(fraction of regulation elapsed, phase) from the row's live state."""
    pf = _f(row.get("progress_fraction"))
    period = _f(row.get("state_period"))
    clock = _f(row.get("state_clock_seconds"))
    reg = _REGULATION.get(sport)
    if pf is None and reg and period is not None and clock is not None:
        periods, length = reg
        if period > periods:
            return 1.0, "ot"
        elapsed = (period - 1) * length + max(0.0, length - clock)
        pf = max(0.0, min(1.0, elapsed / (periods * length)))
    if pf is None:
        return None, "unknown"
    if pf < 0.35:
        return pf, "early"
    if pf < 0.70:
        return pf, "mid"
    if pf < 0.90:
        return pf, "late"
    return pf, "closing"


def edge_bucket(edge_pp: float) -> str:
    for name, lo, hi in EDGE_BUCKETS:
        if lo <= edge_pp < hi:
            return name
    return "under-3pp"


def flag_from_row(row: Mapping[str, Any], *, min_edge_pp: float, max_quote_age: float) -> tuple[dict[str, Any] | None, str | None]:
    """The flag this ledger row carries, or (None, reason)."""
    try:
        version = int(row.get("v") or 0)
    except (TypeError, ValueError):
        version = 0
    if version < MIN_LEDGER_VERSION:
        return None, R_OLD_VERSION
    market = str(row.get("market") or "").strip().lower()
    family = _FAMILY.get(market)
    if family is None:
        return None, R_MARKET
    edge = _f(row.get("edge_pp"))
    if edge is None:
        return None, R_NO_EDGE
    if abs(edge) < min_edge_pp or edge == 0:  # a zero gap has no side
        return None, R_UNDER_MIN
    age = _f(row.get("quote_age_seconds"))
    if age is None:
        return None, R_NO_QUOTE_AGE
    if age > max_quote_age:
        return None, R_OLD_QUOTE
    p_model = _f(row.get("model_home_win_prob"))
    p_fair = _f(row.get("market_fair_prob"))
    if p_model is None or p_fair is None or not (0 < p_model < 1) or not (0 < p_fair < 1):
        return None, R_NO_PROB
    positive = edge > 0  # home / over
    if _OUTCOME_FAMILY[family] == "total":
        side = "over" if positive else "under"
    else:
        side = "home" if positive else "away"
    sport = str(row.get("sport") or "").strip().lower()
    segment = str(row.get("segment") or "full").strip().lower() or "full"
    progress, phase = progress_and_phase(sport, row)
    hs, as_ = _f(row.get("state_home_score")), _f(row.get("state_away_score"))
    return {
        "sport": sport,
        "date": row.get("date"),
        "event_id": row.get("event_id"),
        "game_pk": row.get("game_pk"),
        "home_team": row.get("home_team"),
        "away_team": row.get("away_team"),
        "market": market,
        "family": family,
        "segment": segment,
        "line": _f(row.get("line")),
        "side": side,
        "edge_pp": round(abs(edge), 3),
        "edge_bucket": edge_bucket(abs(edge)),
        "p_model_side": p_model if positive else 1.0 - p_model,
        "p_fair_side": p_fair if positive else 1.0 - p_fair,
        "quote_age_seconds": age,
        "recorded_at": row.get("recorded_at"),
        "live_state_as_of": row.get("live_state_as_of"),
        "progress": None if progress is None else round(progress, 4),
        "phase": phase,
        "state_period": _f(row.get("state_period")),
        "state_clock_seconds": _f(row.get("state_clock_seconds")),
        "state_home_score": hs,
        "state_away_score": as_,
        "state_margin_home": None if hs is None or as_ is None else hs - as_,
        "model_total_mean": _f(row.get("model_total_mean")),
        "model_margin_mean": _f(row.get("model_margin_mean")),
        "prob_scale": _f(row.get("prob_scale")),
        "sims_run": _f(row.get("sims_run")),
        "priceable": bool(row.get("priceable")),
    }, None


def flag_key(flag: Mapping[str, Any]) -> tuple[Any, ...]:
    return (flag["sport"], flag["event_id"] or (flag["home_team"], flag["away_team"]),
            flag["segment"], flag["market"], flag["line"], flag["side"])


def line_key(flag: Mapping[str, Any]) -> tuple[Any, ...]:
    """flag_key without the side: one priced line of one game. Tolerates flags that carry `family` but no
    `market` (the prereg scripts' flags), and missing event fields."""
    return (flag.get("sport"), flag.get("event_id") or (flag.get("home_team"), flag.get("away_team")),
            flag.get("segment"), flag.get("market", flag.get("family")), flag.get("line"))


def first_flag_per_line(flags: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Keep only the earliest flag on each line, so a line flagged on both sides counts once."""
    first: dict[tuple[Any, ...], Mapping[str, Any]] = {}
    for f in flags:
        key = line_key(f)
        prev = first.get(key)
        if prev is None or str(f.get("recorded_at") or "") < str(prev.get("recorded_at") or ""):
            first[key] = f
    return list(first.values())


def first_sightings(rows: Iterable[Mapping[str, Any]], *, min_edge_pp: float, max_quote_age: float,
                    refusals: dict[str, int]) -> list[dict[str, Any]]:
    """One flag per (event, segment, market, line, side): its earliest `recorded_at`."""
    first: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        flag, why = flag_from_row(row, min_edge_pp=min_edge_pp, max_quote_age=max_quote_age)
        if flag is None:
            refusals[why] = refusals.get(why, 0) + 1
            continue
        key = flag_key(flag)
        prev = first.get(key)
        if prev is None or str(flag["recorded_at"] or "") < str(prev["recorded_at"] or ""):
            first[key] = flag
    return list(first.values())


def outcome(flag: Mapping[str, Any], home: float, away: float) -> bool | None:
    """Did the flagged side win? None is a push."""
    family, side, line = _OUTCOME_FAMILY[flag["family"]], flag["side"], flag["line"]
    if family == "ml":
        if home == away:
            # A level final in a sport that can draw is "home did not win" in the ledger's h2h frame
            # (`live_gameline_score.DRAW_IS_A_REAL_OUTCOME`): the away/not-home side wins. Elsewhere a push.
            if flag.get("sport") in _DRAW_SPORTS:
                return side == "away"
            return None
        return (home > away) == (side == "home")
    if line is None:
        return None
    if family == "total":
        total = home + away
        if total == line:
            return None
        return (total > line) == (side == "over")
    margin = home - away  # home covers when margin > line (the ledger's frame)
    if margin == line:
        return None
    return (margin > line) == (side == "home")


class EspnFinals:
    """(home, away) points for a flag's game and segment, from ESPN, or (None, reason)."""

    def __init__(self, *, cache_dir: str | None = None, fetch_json: Callable[[str], Any] | None = None,
                 soccer_finals: Any = None) -> None:
        from syndicate.features.shared import population_outcomes_espn as poe
        from syndicate.features.shared.population_outcomes_espn import EspnPopulationSettler, HANDLED_SPORTS

        # NHL: the settler has no hockey path, so it is added HERE, for this process only (a standalone
        # read-only script). `grade_population` never imports this module, so its NHL behaviour is
        # unchanged. Full-game finals only: ESPN's final carries overtime and the shootout's extra goal,
        # which is how books settle NHL moneylines and totals. NHL segments (periods) stay unmeasured.
        poe._SPORT_PATHS.setdefault("nhl", "hockey/nhl")
        self.handled = frozenset(HANDLED_SPORTS | {"nhl"})
        self._settler = EspnPopulationSettler(cache_dir=cache_dir, fetch_json=fetch_json)
        # The ESPN event behind the last `score` call (None when it found none): its id and team
        # abbreviations are what the rail's own flags are keyed on (`--rail-flags`).
        self.last_event: dict[str, Any] | None = None
        # SOCCER: the soccer owner's finals (`scripts/soccer_live_finals.py`, `SoccerFinals.score(flag)` ->
        # ((home, away), None) | (None, reason), ledger-oriented; full = the 90-minute score; h1 / h2).
        self.soccer = soccer_finals

    def phase_for(self, flag: Mapping[str, Any]) -> dict[str, Any]:
        """Soccer only: the ledger carries no clock, so the soccer owner's finals supply one
        (`SoccerFinals.progress(flag)` -> (progress_fraction, period, minute) at `recorded_at`, from ESPN key-event
        wall clocks). Returns the fields to overwrite on the graded flag, or {} (phase stays as the ledger had it)."""
        if flag.get("sport") != "soccer" or flag.get("progress") is not None or self.soccer is None \
                or not hasattr(self.soccer, "progress"):
            return {}
        try:
            progress, period, minute = self.soccer.progress(flag)
        except Exception:
            return {}
        if progress is None:
            return {}
        return {"progress": round(float(progress), 4), "phase": _phase_of(float(progress)),
                "state_period": period, "match_minute": minute, "progress_source": "soccer_finals_key_events"}

    def score(self, flag: Mapping[str, Any]) -> tuple[tuple[float, float] | None, str | None]:
        sport = flag["sport"]
        if sport == "soccer" and self.soccer is not None:
            self.last_event = None
            pair, why = self.soccer.score(flag)
            return (None, why or "soccer_final_unavailable") if pair is None else ((float(pair[0]), float(pair[1])), None)
        if sport not in self.handled:
            return None, R_NO_FINALS_SOURCE
        # The ledger's `date` is the board's Central slate date; ESPN files a game under its
        # Eastern date, the same day for every evening tip this platform carries.
        shaped = {"home_team": flag["home_team"], "away_team": flag["away_team"], "commence_time": flag["date"]}
        event, why = self._settler._locate(sport, shaped)
        self.last_event = event
        if event is None:
            return None, why or "game_not_found"
        if not event.get("completed"):
            return None, "game_not_final"
        if flag["segment"] in ("full", "full_game"):
            home, away = event["home"]["score"], event["away"]["score"]
            if home is None or away is None:
                return None, "final_score_missing"
            return (float(home), float(away)), None
        if sport == "nhl":
            return None, "segment_actual_unavailable"
        pair = self._settler._segment_pair(sport, flag["segment"], event)
        if pair is None:
            return None, "segment_actual_unavailable"
        return (float(pair[0]), float(pair[1])), None


def _phase_of(progress: float) -> str:
    return "early" if progress < 0.35 else "mid" if progress < 0.70 else "late" if progress < 0.90 else "closing"


def prereg_blind(flag: Mapping[str, Any]) -> bool:
    cell = PREREG_780_BLIND
    return (flag["sport"] == cell["sport"] and flag["market"] == cell["market"]
            and flag["segment"] == cell["segment"] and flag["edge_pp"] >= cell["min_edge_pp"])


def grade_flags(flags: list[dict[str, Any]], finals: Any, refusals: dict[str, int],
                *, respect_prereg: bool = True) -> list[dict[str, Any]]:
    graded = []
    for flag in flags:
        if respect_prereg and prereg_blind(flag):
            refusals[R_PREREG_BLIND] = refusals.get(R_PREREG_BLIND, 0) + 1
            continue
        pair, why = finals.score(flag)
        if pair is None:
            refusals[f"ungraded:{why}"] = refusals.get(f"ungraded:{why}", 0) + 1
            continue
        hit = outcome(flag, pair[0], pair[1])
        if hit is None:
            refusals[f"ungraded:{R_PUSH}"] = refusals.get(f"ungraded:{R_PUSH}", 0) + 1
            continue
        event = getattr(finals, "last_event", None) or {}
        extra = finals.phase_for(flag) if hasattr(finals, "phase_for") else {}
        graded.append({
            **flag, **extra, "final_home": pair[0], "final_away": pair[1], "hit": hit,
            "espn_event_id": str(event.get("event_id") or "") or None,
            "espn_home_abbr": _abbr(event.get("home")),
            "espn_away_abbr": _abbr(event.get("away")),
        })
    return graded


def _abbr(side: Any) -> str | None:
    names = side.get("names") if isinstance(side, Mapping) else None
    if isinstance(names, list) and len(names) >= 4 and names[3]:
        return str(names[3]).strip().upper()
    return None


# ---------------------------------------------------------------------------------------------
# WHAT THE RAIL ACTUALLY SHOWED (`--rail-flags`). The rail monitor (lane layer2-rail-monitor) reads
# the live page every ~20 min and appends every flag it sees to `C:\tmp\railmon\readings\flags.jsonl`
# -- the data behind the Rail Watch dashboard. A shown flag is keyed (chip = ESPN event id, market,
# segment, side text such as "o137.5", "QUIN -5.5" or "MEM"). Joining it to the ledger's flags splits
# every cell into SHOWN on the rail vs priced but NEVER SHOWN (the page's stale-state hold, its
# age-now ceiling, and the monitor's ~20 min sampling all sit between the two).
# ---------------------------------------------------------------------------------------------
_RAIL_MARKET = {"totals": "totals", "totals_alt": "totals", "spreads": "spreads", "spreads_alt": "spreads", "h2h": "h2h"}
_MINUS = "\u2212"


def _num(text: Any) -> float | None:
    if text is None:
        return None
    text = str(text).replace(_MINUS, "-").strip()
    return 0.0 if text.upper() == "PK" else _f(text)


def rail_flag_key(rail: Mapping[str, Any], home_abbr: str | None, away_abbr: str | None) -> tuple[Any, ...] | None:
    """(espn event, market, segment, ledger-frame line, ledger side) for one shown flag, or None.

    Spreads: the rail names a team and ITS handicap; the ledger's line is the home-cover threshold
    on (home - away), so a home side at L is line -L and an away side at L is line +L.
    """
    market = _RAIL_MARKET.get(str(rail.get("market") or "").strip().lower())
    if market is None:
        return None
    chip = str(rail.get("chip") or "").strip()
    segment = str(rail.get("segment") or "full").strip().lower() or "full"
    side = str(rail.get("side") or "").replace(_MINUS, "-").strip()
    if not chip or not side:
        return None
    if market == "totals":
        line = _num(side[1:])
        if side[0] not in "ou" or line is None:
            return None
        return (chip, market, segment, line, "over" if side[0] == "o" else "under")
    parts = side.split()
    team = parts[0].upper()
    if home_abbr and team == home_abbr:
        which = "home"
    elif away_abbr and team == away_abbr:
        which = "away"
    else:
        return None
    if market == "h2h":
        return (chip, market, segment, None, which)
    line = _num(parts[1]) if len(parts) > 1 else None
    if line is None:
        return None
    return (chip, market, segment, -line if which == "home" else line, which)


def ledger_rail_key(flag: Mapping[str, Any]) -> tuple[Any, ...] | None:
    if not flag.get("espn_event_id"):
        return None
    market = _RAIL_MARKET.get(flag["market"])
    line = None if market == "h2h" else flag["line"]
    return (flag["espn_event_id"], market, flag["segment"], line, flag["side"])


def mark_rail_shown(graded: list[dict[str, Any]], rail_rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Set `rail_shown` on every graded ledger flag the rail also flagged; return the join counts.

    Only games the ledger graded are joinable (their ESPN abbreviations come from that grade), so a
    shown flag on any other game is counted, never dropped silently.
    """
    abbrs: dict[str, tuple[str | None, str | None]] = {}
    for f in graded:
        if f.get("espn_event_id"):
            abbrs[f["espn_event_id"]] = (f.get("espn_home_abbr"), f.get("espn_away_abbr"))
    shown: set[tuple[Any, ...]] = set()
    counts = {"rail_flags_read": 0, "rail_flags_unique": 0, "rail_game_not_in_ledger_grade": 0,
              "rail_side_unparsed": 0, "rail_flags_keyed": 0}
    seen_raw: set[tuple[Any, ...]] = set()
    for rail in rail_rows:
        counts["rail_flags_read"] += 1
        raw = (rail.get("chip"), rail.get("market"), rail.get("segment"), rail.get("side"))
        if raw in seen_raw:
            continue
        seen_raw.add(raw)
        counts["rail_flags_unique"] += 1
        chip = str(rail.get("chip") or "").strip()
        if chip not in abbrs:
            counts["rail_game_not_in_ledger_grade"] += 1
            continue
        key = rail_flag_key(rail, *abbrs[chip])
        if key is None:
            counts["rail_side_unparsed"] += 1
            continue
        counts["rail_flags_keyed"] += 1
        shown.add(key)
    matched: set[tuple[Any, ...]] = set()
    for f in graded:
        key = ledger_rail_key(f)
        f["rail_shown"] = key in shown
        if f["rail_shown"]:
            matched.add(key)
    counts["rail_keys_matched_to_ledger"] = len(matched)
    counts["rail_keys_unmatched"] = len(shown - matched)
    counts["ledger_flags_shown"] = sum(1 for f in graded if f["rail_shown"])
    return counts


def read_rail_flags(path: Path, start: date, end: date) -> list[dict[str, Any]]:
    """Shown flags sighted on the Central slate dates start..end (06:00Z rollover)."""
    lo = f"{start.isoformat()}T06:00"
    hi = f"{(end + timedelta(days=1)).isoformat()}T06:00"
    return [row for row in read_jsonl(path) if lo <= str(row.get("read_at") or "") < hi]


def _game(flag: Mapping[str, Any]) -> Any:
    return (flag["sport"], flag["event_id"] or (flag["home_team"], flag["away_team"]))


def summarise(flags: list[Mapping[str, Any]], *, min_games: int, boot: int, rng: random.Random) -> dict[str, Any]:
    """Cell statistics with 95% CIs from a bootstrap over GAMES."""
    games: dict[Any, list[Mapping[str, Any]]] = defaultdict(list)
    for f in flags:
        games[_game(f)].append(f)
    n, g = len(flags), len(games)
    out: dict[str, Any] = {"n": n, "games": g}
    if not n:
        out["status"] = "EMPTY"
        return out

    def stats(groups: list[list[Mapping[str, Any]]]) -> tuple[float, float, float, float, float, float]:
        rows = [f for grp in groups for f in grp]
        k = len(rows)
        hit = sum(1.0 for f in rows if f["hit"]) / k
        fair = sum(f["p_fair_side"] for f in rows) / k
        model = sum(f["p_model_side"] for f in rows) / k
        bm = sum((f["p_model_side"] - (1.0 if f["hit"] else 0.0)) ** 2 for f in rows) / k
        bf = sum((f["p_fair_side"] - (1.0 if f["hit"] else 0.0)) ** 2 for f in rows) / k
        return hit, fair, model, hit - fair, hit - model, bm - bf

    point = stats(list(games.values()))
    # A line flagged on BOTH sides contributes paired hits that sum to 1, which shrinks the game-level
    # variance and understates the CI (lead 2026-12-03); report how much of the cell that is.
    sides: dict[tuple[Any, ...], set[Any]] = defaultdict(set)
    for f in flags:
        sides[line_key(f)].add(f.get("side"))
    out["two_sided_share"] = round(sum(1 for v in sides.values() if len(v) > 1) / len(sides), 4)
    out.update({
        "hit_rate": round(point[0], 4),
        "mean_fair": round(point[1], 4),
        "mean_model": round(point[2], 4),
        "mean_edge_pp": round(sum(f["edge_pp"] for f in flags) / n, 2),
        "hit_minus_fair_pp": round(point[3] * 100, 2),
        "hit_minus_model_pp": round(point[4] * 100, 2),
        "brier_model_minus_fair": round(point[5], 5),
    })
    if g < min_games:
        out["status"] = "UNMEASURED"
        return out
    keys = list(games)
    draws: list[tuple[float, ...]] = []
    for _ in range(boot):
        sample = [games[keys[rng.randrange(g)]] for _ in range(g)]
        draws.append(stats(sample))
    for idx, name, scale, nd in ((3, "hit_minus_fair_pp", 100, 2), (4, "hit_minus_model_pp", 100, 2),
                                 (5, "brier_model_minus_fair", 1, 5)):
        vals = sorted(d[idx] for d in draws)
        lo, hi = vals[int(0.025 * boot)], vals[min(boot - 1, int(0.975 * boot))]
        out[f"{name}_ci"] = [round(lo * scale, nd), round(hi * scale, nd)]
    lo, hi = out["hit_minus_fair_pp_ci"]
    out["verdict"] = ("MODEL BEATS LINE" if lo > 0 else "LINE BEATS MODEL" if hi < 0 else "NO EDGE SHOWN")
    lo, hi = out["hit_minus_model_pp_ci"]
    out["calibration"] = ("OVER-CONFIDENT" if hi < 0 else "UNDER-CONFIDENT" if lo > 0 else "CALIBRATED")
    out["status"] = "MEASURED"
    return out


def _age_bucket(flag: Mapping[str, Any]) -> str:
    age = flag["quote_age_seconds"]
    return "quote<=30s" if age <= 30 else "quote30-60s" if age <= 60 else "quote60-120s"


def _scope(flag: Mapping[str, Any]) -> str:
    return "full" if flag["segment"] in ("full", "full_game") else "segment"


def build_report(graded: list[dict[str, Any]], *, min_games: int, boot: int, seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    cuts: dict[str, Callable[[Mapping[str, Any]], tuple[Any, ...]]] = {
        "all": lambda f: ("ALL",),
        "sport": lambda f: (f["sport"],),
        "sport_market": lambda f: (f["sport"], f["family"], _scope(f)),
        "sport_market_edge": lambda f: (f["sport"], f["family"], _scope(f), f["edge_bucket"]),
        "sport_market_phase": lambda f: (f["sport"], f["family"], _scope(f), f["phase"]),
        "sport_market_segment": lambda f: (f["sport"], f["family"], f["segment"]),
        "rail_shown": lambda f: ((f["sport"], f["family"], _scope(f), "shown" if f["rail_shown"] else "not_shown")
                                 if "rail_shown" in f else None),
        # #780 showed a stale quote makes the model look better; a cell that only beats the line on
        # older quotes is the market's lag, not the model's skill.
        "sport_market_phase_quote_age": lambda f: (f["sport"], f["family"], _scope(f), f["phase"], _age_bucket(f)),
    }
    # The same market cuts on the first flag per line only (lead 2026-12-03: two-sided lines).
    one_side = first_flag_per_line(graded)
    sources: dict[str, list[Mapping[str, Any]]] = {name: graded for name in cuts}
    for name in ("sport_market", "sport_market_phase"):
        cuts[f"{name}_first_per_line"] = cuts[name]
        sources[f"{name}_first_per_line"] = one_side
    report: dict[str, Any] = {}
    for name, keyfn in cuts.items():
        groups: dict[tuple[Any, ...], list[Mapping[str, Any]]] = defaultdict(list)
        for f in sources[name]:
            key = keyfn(f)
            if key is not None:
                groups[key].append(f)
        report[name] = {" | ".join(str(p) for p in key): summarise(rows, min_games=min_games, boot=boot, rng=rng)
                        for key, rows in sorted(groups.items(), key=lambda kv: tuple(str(x) for x in kv[0]))}
    return report


def ledger_files(root: Path, sport: str, start: date, end: date) -> list[Path]:
    out = []
    day = start
    while day <= end:
        name = f"live_gameline_ledger_{day.isoformat()}.jsonl"
        for cand in (root / sport / name, root / f"{sport}_source" / "data" / "live_gameline_ledger" / name):
            if cand.exists():
                out.append(cand)
                break
        day += timedelta(days=1)
    return out


def read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def render_markdown(meta: Mapping[str, Any], report: Mapping[str, Any]) -> str:
    lines = [
        f"# Live MODEL != LINE accuracy {meta['start']}..{meta['end']}",
        "",
        f"Flag rule: |model - fair| >= {meta['min_edge_pp']} pp on a quote <= {meta['max_quote_age']:.0f} s, "
        f"first sighting per (game, segment, market, line, side). CIs: 95% bootstrap over games "
        f"({meta['boot']} draws); cells under {meta['min_games']} games are UNMEASURED.",
        "",
    ]
    header = ("| cell | flags | games | hit | fair | model | hit-fair pp [95% CI] | hit-model pp [95% CI] "
              "| Brier model-fair | verdict |")
    for cut in ("all", "sport", "sport_market", "sport_market_edge", "sport_market_phase", "sport_market_segment",
                "rail_shown", "sport_market_phase_quote_age"):
        lines += [f"## {cut}", "", header, "|---|---|---|---|---|---|---|---|---|---|"]
        for cell, s in report.get(cut, {}).items():
            if s.get("status") == "EMPTY":
                continue
            ci = s.get("hit_minus_fair_pp_ci")
            ci2 = s.get("hit_minus_model_pp_ci")
            verdict = s.get("verdict", "") + (f", {s['calibration']}" if s.get("calibration") else "")
            if s.get("status") == "UNMEASURED":
                verdict = "UNMEASURED (thin)"
            lines.append(
                f"| {cell} | {s['n']} | {s['games']} | {s['hit_rate']:.3f} | {s['mean_fair']:.3f} | {s['mean_model']:.3f} "
                f"| {s['hit_minus_fair_pp']:+.1f}" + (f" [{ci[0]:+.1f}, {ci[1]:+.1f}]" if ci else "")
                + f" | {s['hit_minus_model_pp']:+.1f}" + (f" [{ci2[0]:+.1f}, {ci2[1]:+.1f}]" if ci2 else "")
                + f" | {s['brier_model_minus_fair']:+.4f} | {verdict} |"
            )
        lines.append("")
    lines += ["## Not graded, by reason", ""]
    for sport, reasons in meta["refusals"].items():
        lines.append(f"- {sport}: " + ", ".join(f"{k} {v:,}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--ledger-root", required=True)
    ap.add_argument("--sports", default="nba,ncaab,wncaab,wnba,nfl,ncaaf,nhl,soccer,mlb")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--min-edge-pp", type=float, default=DEFAULT_MIN_EDGE_PP)
    ap.add_argument("--max-quote-age", type=float, default=DEFAULT_MAX_QUOTE_AGE)
    ap.add_argument("--min-games", type=int, default=20)
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20261201)
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--md-out", default=None)
    ap.add_argument("--include-prereg-780", action="store_true",
                    help="grade the blind #780 NCAAB totals cell too (only once that lane has graded it)")
    ap.add_argument("--rail-flags", default=None,
                    help="the rail monitor's shown flags (railmon readings/flags.jsonl): adds the shown / not-shown split")
    ap.add_argument("--soccer-finals", default=None,
                    help="soccer_live_finals.jsonl from scripts/soccer_live_finals.py (soccer owner)")
    ap.add_argument("--flags-out", default=None, help="every graded flag, one JSON per line (feature studies)")
    args = ap.parse_args(argv)

    root = Path(args.ledger_root)
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    soccer = None
    if args.soccer_finals and Path(args.soccer_finals).exists():
        from scripts.soccer_live_finals import SoccerFinals

        soccer = SoccerFinals.from_file(args.soccer_finals)
    finals = EspnFinals(cache_dir=args.cache_dir, soccer_finals=soccer)
    graded_all: list[dict[str, Any]] = []
    refusals_by_sport: dict[str, dict[str, int]] = {}
    files_by_sport: dict[str, int] = {}
    for sport in [s.strip().lower() for s in args.sports.split(",") if s.strip()]:
        files = ledger_files(root, sport, start, end)
        files_by_sport[sport] = len(files)
        refusals: dict[str, int] = {}
        flags: list[dict[str, Any]] = []
        for path in files:
            flags.extend(first_sightings(read_jsonl(path), min_edge_pp=args.min_edge_pp,
                                         max_quote_age=args.max_quote_age, refusals=refusals))
        refusals["flags_first_sighting"] = len(flags)
        graded = grade_flags(flags, finals, refusals, respect_prereg=not args.include_prereg_780)
        refusals["flags_graded"] = len(graded)
        refusals_by_sport[sport] = refusals
        graded_all.extend(graded)
        print(f"[live_edge_accuracy] {sport}: files={len(files)} flags={len(flags)} graded={len(graded)}",
              file=sys.stderr, flush=True)

    rail_counts = None
    if args.rail_flags:
        rail_counts = mark_rail_shown(graded_all, read_rail_flags(Path(args.rail_flags), start, end))
        print(f"[live_edge_accuracy] rail join: {rail_counts}", file=sys.stderr, flush=True)
    report = build_report(graded_all, min_games=args.min_games, boot=args.boot, seed=args.seed)
    meta = {
        "start": args.start, "end": args.end, "min_edge_pp": args.min_edge_pp,
        "max_quote_age": args.max_quote_age, "min_games": args.min_games, "boot": args.boot,
        "seed": args.seed, "ledger_files": files_by_sport, "refusals": refusals_by_sport,
        "espn_counters": dict(finals._settler.counters),
        "rail_join": rail_counts,
    }
    md = render_markdown(meta, report)
    print(md)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps({"meta": meta, "report": report}, indent=1), encoding="utf-8")
    if args.md_out:
        Path(args.md_out).write_text(md, encoding="utf-8")
    if args.flags_out:
        with Path(args.flags_out).open("w", encoding="utf-8") as handle:
            for f in graded_all:
                handle.write(json.dumps(f) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
