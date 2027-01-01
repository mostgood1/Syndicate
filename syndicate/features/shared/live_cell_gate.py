"""The per-cell live gate: a cell stops placing live money only on its OWN record, and earns it back on paper.

USER DECISION 2026-10-24 (relayed by the coordinator 332cb014, lane `live-cell-scorecard`): "Per-cell trip
only (C)" -- "Replace the one global stop with per-cell trips: a cell pauses only if its own record is
significantly negative or loses $75; all else stays live. Adds the missing re-arm."

WHAT IT REPLACES. `pipeline/portfolio_commit.live_ev_floor_stop_state`: ONE global stop over the 0% floor's
extras only, cumulative, with no re-arm ("until the key is removed"). It tripped 2026-10-24 03:56Z (103
settled, -19.2%) and, frozen, could never clear. With this gate on, that stop no longer gates the live
plans; every live row -- Suggested AND floor extras -- passes through its cell instead.

CELL = venue x sport x family x phase (`cell_key`), the scorecard's grain without the price bucket.

STATE, per cell, in `intelligence/live_cell_gate_state.json` (refresh-state store):
  armed   -> its live record SINCE `armed_since` (None = all of it) is read every evaluation. It TRIPS when
             EITHER >= TRIP_MIN_BETS settled bets on >= TRIP_MIN_GAMES games have a game-clustered CI90
             on flat ROI wholly below 0, OR its pnl since `armed_since` is <= -TRIP_LOSS_DOLLARS.
  tripped -> its PAPER TWIN since `tripped_at` (paper:<venue> and paper:<venue>:ladder, the books that
             record the same cell at the venue's price) is read. It RE-ARMS when >= REARM_MIN_BETS bets on
             >= REARM_MIN_GAMES games over >= REARM_MIN_DAYS days have a CI95 lower bound on flat ROI
             (net of fees: `pnl_dollars` is) above 0. Re-arming sets `armed_since` = now, so the old live
             record never re-trips it.
Every cell starts ARMED (option C). A cell with no state is armed with `armed_since` None.

ONE WRITER. Only `evaluate` writes, and only the refresh-worker's portfolio commit calls it (cached
EVAL_TTL_SECONDS). `allows` reads: the in-game path (live-odds-worker) may ask without evaluating.

FAIL CLOSED. An unreadable ledger or state (a read that did not return ok) makes every cell `unknown`, and
`allows` refuses it: no live row is placed on a gate that cannot read. A CONFIRMED-absent state file is not
unreadable -- it is the first run, every cell armed.

OFF unless `SYNDICATE_LIVE_CELL_GATE=on` (exact word). Off, nothing here runs and the global stop is
byte-identical.
"""

from __future__ import annotations

import os
import random
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Sequence

MODE_ENV = "SYNDICATE_LIVE_CELL_GATE"
STATE_RELPATH = ("intelligence", "live_cell_gate_state.json")
STATE_VERSION = "live_cell_gate/1"

TRIP_MIN_BETS = 40
TRIP_MIN_GAMES = 15
TRIP_CI = 0.90
TRIP_LOSS_DOLLARS = 75.0
REARM_MIN_BETS = 150
REARM_MIN_GAMES = 40
REARM_MIN_DAYS = 14
REARM_CI = 0.95
RESAMPLES = 1000
SEED = 20261024
EVAL_TTL_SECONDS = 1800.0

LIVE_VENUES = ("kalshi", "polymarket")
SETTLED = ("won", "lost", "push")
REFUSAL = "live_cell_tripped"
REFUSAL_UNKNOWN = "live_cell_gate_unknown"
REFUSAL_UNEARNED = "live_cell_unearned"

# --------------------------------------------------------------------------- paper-first start
# USER DECISION 2026-12-08 15:46Z (decision card, relayed by the coordinator): "Pause now, then earn it".
# Test B LOOK 6 (2026-12-07) put the price-shopping live arm at -6.8% flat, CI95 [-13.0, -0.6] (FUTILITY), and
# armed-by-default let 61 of 68 cells keep spending while their records built up. With
# SYNDICATE_LIVE_CELL_GATE_START=tripped, a cell has to EARN live money on its paper twin first:
#   * every armed cell that has not already re-armed on paper is converted to tripped, tagged
#     `start: paper_first`, with `tripped_at` = now - START_LOOKBACK_DAYS. Its paper twin since then is the
#     record the existing re-arm rule reads, so a cell with a long, strong paper record goes live at once, and
#     the rest wait for one;
#   * a cell the state has never seen is refused (`live_cell_unearned`), not treated as armed;
#   * cells that only the paper twin has seen are evaluated too, so they can earn.
# Re-arming keeps its existing rule (REARM_*), and a re-armed cell stays armed until its own live record trips it.
# OFF IS A REVERT. With the switch off, a `paper_first` tripped cell (one that never tripped on its own live
# record) goes back to armed with its old `armed_since`, so the stored state cannot outlive the switch.
START_ENV = "SYNDICATE_LIVE_CELL_GATE_START"
START_TRIPPED = "tripped"
START_TAG = "paper_first"
START_LOOKBACK_ENV = "SYNDICATE_LIVE_CELL_GATE_START_LOOKBACK_DAYS"
START_LOOKBACK_DAYS = 28.0

# --------------------------------------------------------------------------- env-readable constants
# Each knob is read at evaluation time. A value that is unparseable or outside its bounds falls back to the
# default and is NOT clamped (a clamp turns a typo into a different policy that still looks accepted). The
# bounds keep any accepted value a real gate: a trip cannot need zero bets, and a re-arm cannot accept a CI
# that may include zero.
_KNOBS: dict[str, tuple[str, float, float, float]] = {
    "TRIP_MIN_BETS": ("SYNDICATE_LIVE_CELL_TRIP_MIN_BETS", TRIP_MIN_BETS, 5, 1000),
    "TRIP_MIN_GAMES": ("SYNDICATE_LIVE_CELL_TRIP_MIN_GAMES", TRIP_MIN_GAMES, 3, 1000),
    "TRIP_CI": ("SYNDICATE_LIVE_CELL_TRIP_CI", TRIP_CI, 0.5, 0.99),
    "TRIP_LOSS_DOLLARS": ("SYNDICATE_LIVE_CELL_TRIP_LOSS_DOLLARS", TRIP_LOSS_DOLLARS, 5.0, 10000.0),
    "REARM_MIN_BETS": ("SYNDICATE_LIVE_CELL_REARM_MIN_BETS", REARM_MIN_BETS, 20, 10000),
    "REARM_MIN_GAMES": ("SYNDICATE_LIVE_CELL_REARM_MIN_GAMES", REARM_MIN_GAMES, 10, 10000),
    "REARM_MIN_DAYS": ("SYNDICATE_LIVE_CELL_REARM_MIN_DAYS", REARM_MIN_DAYS, 3, 365),
    "REARM_CI": ("SYNDICATE_LIVE_CELL_REARM_CI", REARM_CI, 0.8, 0.99),
    "START_LOOKBACK_DAYS": (START_LOOKBACK_ENV, START_LOOKBACK_DAYS, 0, 365),
}


# --------------------------------------------------------------------------- price-EV veto on re-arm
# AGREED 2026-12-08 (coordinator relay; evaluation publishes the file, findings §23a): a paper twin fills at the quoted
# price, so it cannot see the adverse selection a live order meets. Evaluation's nightly price-EV calibration measures it
# on LIVE orders, per gate cell (`family_cells`, keyed by `cell_of_order`). With SYNDICATE_LIVE_CELL_GATE_VETO=on, a
# tripped cell whose live price-shopping EV is OVERSTATED beyond noise (`overstated: true`) does NOT re-arm, even when
# its paper twin passes. `overstated` null (under the size floor) or a cell absent from the file is no evidence, so it
# does not veto: the paper rule still has to pass. FAIL CLOSED: with the switch on, an unreadable, malformed or stale
# file blocks every re-arm (it never trips anything). The veto never touches an armed cell.
VETO_ENV = "SYNDICATE_LIVE_CELL_GATE_VETO"
VETO_RELPATH = ("evaluation", "price_ev_calibration", "price_ev_calibration_latest.json")
VETO_MAX_AGE_HOURS = 48.0


def veto_enabled() -> bool:
    return str(os.environ.get(VETO_ENV) or "").strip().lower() == "on"


def read_veto(*, now: datetime | None = None, path=None) -> dict[str, Any]:
    """{"cells": {cell: True|False|None}, "unknown": reason|None, "generated_at": ...}. Never raises."""
    import json
    from pathlib import Path

    try:
        if path is None:
            from syndicate.features.shared.refresh_state_store import data_root

            path = data_root().joinpath(*VETO_RELPATH)
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        cells = doc.get("family_cells")
        if not isinstance(cells, dict):
            return {"cells": {}, "unknown": "family_cells missing"}
        generated = parse_ts(doc.get("generated_at"))
        age_h = None if generated is None else ((now or datetime.now(timezone.utc)) - generated).total_seconds() / 3600
        if age_h is None or age_h > VETO_MAX_AGE_HOURS:
            return {"cells": {}, "unknown": f"stale (generated_at={doc.get('generated_at')})"}
        out = {str(k): (v.get("overstated") if isinstance(v, dict) else None) for k, v in cells.items()}
        return {"cells": out, "unknown": None, "generated_at": doc.get("generated_at")}
    except Exception as exc:  # absent, unreadable, unparseable
        return {"cells": {}, "unknown": f"{type(exc).__name__}: {exc}"[:160]}


def veto_reason(cell: str, veto: Mapping[str, Any] | None) -> str | None:
    """Why `cell` may not re-arm, or None. `veto` None = the switch is off."""
    if veto is None:
        return None
    if veto.get("unknown"):
        return f"veto_unknown: {veto['unknown']}"
    if (veto.get("cells") or {}).get(cell) is True:
        return "price_ev_overstated"
    return None


# --------------------------------------------------------------------------- shared cell grade on re-arm
# Evaluation's shared per-cell grade (`cell_grades.grade_for`, main 9e9477d00; coordinator relay 2026-12-08 19:54Z).
# Registered as the `decision_engine` reader of SYNDICATE_CELL_GRADE_READERS (off when absent):
#   shadow -> each re-arm records what the grade WOULD have done (`grade_shadow`, event CELL_REARM_GRADE_SHADOW);
#             nothing changes.
#   on     -> a tripped cell re-arms only when its grade exists and is not PROVEN_LOSES. A grade is evidence; its
#             absence is NOT a pass (a grade older than 72h reads as absent), so no current grade file, or no grade
#             for the cell, blocks the re-arm (fail closed). The grade never trips an armed cell.
# The grade's key is sport|market|segment|phase; the gate's is venue|sport|family|phase. A gate cell's grade is the
# MOST CAUTIOUS over every full-game grade cell of the same sport and phase whose market `family_of` puts in the same
# family (so `totals_alt` counts for `total`, `player_points` for `prop`). The venue does not enter: the grade is
# the model's, graded at consensus prices. `sheet` rows (a cheat-sheet section, not a market) and `*` rows are skipped.
GRADE_SURFACE = "decision_engine"
_GRADE_PHASE = {"pregame": "pregame", "in_game": "live"}


def grade_mode() -> str:
    from syndicate.features.shared import cell_grades

    return cell_grades.reader_mode(GRADE_SURFACE)


def read_grades(*, now: datetime | None = None) -> dict[str, Any]:
    """{"doc": the current grade document or None, "unknown": reason|None}. Never raises."""
    try:
        from syndicate.features.shared import cell_grades

        doc = cell_grades.load_latest(now=now)
    except Exception as exc:  # noqa: BLE001
        return {"doc": None, "unknown": f"{type(exc).__name__}: {exc}"[:160]}
    if not doc:
        return {"doc": None, "unknown": "no current cell grade (absent, unreadable or past expires_at)"}
    return {"doc": doc, "unknown": None}


def grade_of_cell(cell: str, doc: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The most cautious shared grade over the grade cells this gate cell covers, or None (no evidence)."""
    from syndicate.features.shared import cell_grades

    parts = cell.split("|")
    if not doc or len(parts) != 4:
        return None
    _venue, sport, family, phase = parts
    gphase = _GRADE_PHASE.get(phase)
    if gphase is None:
        return None
    keys = set()
    for row in doc.get("rows") or ():
        bits = str(row.get("cell_key") or "").split("|")
        if len(bits) == 4 and bits[0] == sport and bits[2] == "full" and bits[3] == gphase \
                and bits[1] not in ("*", "sheet") and family_of({"market": bits[1]}) == family:
            keys.add(row["cell_key"])
    grades = [gr for gr in (cell_grades.grade_for(k, doc=doc) for k in sorted(keys)) if gr]
    if not grades:
        return None
    worst = min(grades, key=lambda gr: cell_grades._STATUS_RANK.get(str(gr.get("status")), 1))
    return {**worst, "grade_cells": len(grades)}


def grade_reason(cell: str, grades: Mapping[str, Any] | None) -> tuple[str | None, dict[str, Any] | None]:
    """(why `cell` may not re-arm or None, the grade used). `grades` None = the reader is off."""
    if grades is None:
        return None, None
    if grades.get("unknown"):
        return f"grade_unknown: {grades['unknown']}", None
    grade = grade_of_cell(cell, grades.get("doc"))
    if grade is None:
        return "cell_grade_missing", None
    if grade.get("status") == "PROVEN_LOSES":
        return "cell_grade_loses", grade
    return None, grade


def knob(name: str) -> float:
    """The constant `name`, from its env key when that parses inside the bounds, else the default."""
    env, default, low, high = _KNOBS[name]
    raw = str(os.environ.get(env) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if value != value or value < low or value > high:
        return default
    return value


def knobs() -> dict[str, float]:
    return {name: knob(name) for name in _KNOBS}


# Paper-twin hygiene. Default OFF (absent = off = today): a paper-twin order placed AFTER the game's own start on a
# pregame model view (`order_timing` class `mixed`) is not evidence for a LIVE cell, and counting it let a cell earn
# live approval on a pregame view judged against a live price. ON drops those orders from the twin record only (the
# live record, trips and every pregame cell are untouched). BETTING CHANGE: it can keep a cell tripped that would have
# re-armed, so it loads only in a window with Amyn's own yes.
TWIN_LIVE_ONLY_ENV = "SYNDICATE_LIVE_CELL_GATE_TWIN_LIVE_ONLY"


def twin_live_only() -> bool:
    return str(os.environ.get(TWIN_LIVE_ONLY_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def start_tripped() -> bool:
    return str(os.environ.get(START_ENV) or "").strip().lower() == START_TRIPPED


_CACHE: dict[str, Any] = {}


def enabled() -> bool:
    return str(os.environ.get(MODE_ENV) or "").strip().lower() == "on"


# --------------------------------------------------------------------------- classification
# The scorecard (`scripts/live_cell_scorecard.py`) imports these, so the gate and the report that
# justifies it can never disagree about which cell a bet is in.

KALSHI_SPORT = (
    ("KXWNBA", "wnba"), ("KXNBA", "nba"), ("KXMLB", "mlb"), ("KXNFL", "nfl"), ("KXNCAAF", "ncaaf"),
    ("KXNCAAB", "ncaab"), ("KXNHL", "nhl"), ("KXATP", "tennis"), ("KXWTA", "tennis"), ("KXITF", "tennis"),
    ("KXCOD", "esports"), ("KXMVE", "parlay"), ("KXMLS", "soccer"), ("KXBUNDESLIGA", "soccer"),
    ("KXEREDIVISIE", "soccer"), ("KXLALIGA", "soccer"), ("KXLIGUE1", "soccer"), ("KXSERIEA", "soccer"),
    ("KXEPL", "soccer"), ("KXUCL", "soccer"),
)
PM_FAMILY = {"aec": "h2h", "atc": "h2h", "asc": "spread", "tsc": "total", "astatc": "prop"}


def parse_ts(value: Any) -> datetime | None:
    text = str(value or "").replace("Z", "+00:00")
    text = re.sub(r"(\.\d{6})\d+", r"\1", text)  # venue timestamps carry nanoseconds
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _kalshi_sport_series(ticker: str) -> tuple[str, str]:
    series = ticker.split("-")[0].upper()
    for prefix, sport in KALSHI_SPORT:
        if series.startswith(prefix):
            return sport, series[len(prefix):]
    return "other", series


def family_of(r: Mapping[str, Any]) -> str:
    market = str(r.get("market") or "").lower()
    if market:
        if str(r.get("player_name") or "").strip() or market.startswith(("player_", "batter_", "pitcher_")) \
                or market in ("strikeouts", "outs", "receptions"):
            return "prop"
        for key, fam in (("total", "total"), ("spread", "spread"), ("h2h", "h2h")):
            if key in market:
                return fam
        return "other"
    ticker = str(r.get("venue_ticker") or "")
    if r.get("venue") == "polymarket" or ticker[:3] in ("aec", "atc", "asc", "tsc", "ast"):
        return PM_FAMILY.get(ticker.split("-")[0].lower(), "other")
    sport, rest = _kalshi_sport_series(ticker)
    if sport == "parlay":
        return "parlay"
    if rest in ("GAME", "MATCH", "WMATCH", "DOUBLES") or rest.endswith("GAME"):
        return "h2h"
    if "SPREAD" in rest:
        return "spread"
    if "TOTAL" in rest:
        return "total"
    return "prop" if rest else "other"


def sport_of(r: Mapping[str, Any]) -> str:
    sport = str(r.get("sport") or "").lower().strip()
    if sport and sport != "none":
        return sport
    ticker = str(r.get("venue_ticker") or "")
    if ticker.upper().startswith("KX"):
        return _kalshi_sport_series(ticker)[0]
    parts = ticker.split("-")
    return parts[1].lower() if len(parts) > 1 else "?"


def game_of(r: Mapping[str, Any]) -> str:
    if r.get("event_id"):
        return str(r["event_id"])
    ticker = str(r.get("venue_ticker") or "")
    parts = ticker.split("-")
    if ticker.upper().startswith("KX") and len(parts) > 1:
        return "k:" + parts[1]  # date+teams token, shared by every series on the game
    m = re.match(r"^[a-z]+-(.+?-\d{4}-\d{2}-\d{2})", ticker)
    return "p:" + (m.group(1) if m else ticker)


def phase_of(r: Mapping[str, Any]) -> str:
    venue = str(r.get("venue"))
    if venue in LIVE_VENUES:
        # Live phase is the PATH that placed the order: the in-game entry path stamps no ev_pct.
        return "in_game" if r.get("source") != "venue_rebuild" and r.get("ev_pct") is None else "pregame"
    sub, ko = parse_ts(r.get("submitted_at")), parse_ts(r.get("commence_time"))
    return "in_game" if sub and ko and sub >= ko else "pregame"


def cell_key(venue: str, sport: str, family: str, phase: str) -> str:
    return f"{venue}|{sport}|{family}|{phase}"


def cell_of_order(order: Mapping[str, Any]) -> str:
    venue = str(order.get("venue") or "")
    base = venue.split(":")[1] if venue.startswith("paper:") else venue
    return cell_key(base, sport_of(order), family_of(order), phase_of(order))


def cell_of_row(row: Mapping[str, Any], venue: str, phase: str = "pregame") -> str:
    """A plan row's cell. The pregame live plans place pregame only (in-play rows are refused upstream)."""
    return cell_key(venue, sport_of(row), family_of(row), phase)


# --------------------------------------------------------------------------- statistics

def flat_ci(bets: Sequence[Mapping[str, Any]], level: float, reps: int = RESAMPLES, seed: int = SEED) -> tuple[float, float] | None:
    """Game-clustered bootstrap percentile CI on flat ROI (mean of pnl/stake). None below 2 games."""
    by_game: dict[str, list[float]] = defaultdict(list)
    for b in bets:
        by_game[b["game"]].append(b["ret"])
    games = list(by_game.values())
    if len(games) < 2:
        return None
    rng = random.Random(seed)
    means = []
    for _ in range(reps):
        total, n = 0.0, 0
        for _g in range(len(games)):
            g = games[rng.randrange(len(games))]
            total += sum(g)
            n += len(g)
        means.append(total / n)
    means.sort()
    lo = means[int(reps * (1 - level) / 2)]
    hi = means[int(reps * (1 + level) / 2) - 1]
    return lo, hi


def _bet(order: Mapping[str, Any]) -> dict[str, Any] | None:
    if order.get("status") != "filled" or order.get("outcome") not in SETTLED:
        return None
    try:
        stake = float(order.get("fill_stake_dollars") or 0.0)
        pnl = float(order.get("pnl_dollars"))
    except (TypeError, ValueError):
        return None
    if stake <= 0:
        return None
    return {"cell": cell_of_order(order), "game": game_of(order), "stake": stake, "pnl": pnl, "ret": pnl / stake,
            "submitted_at": parse_ts(order.get("submitted_at")), "date": str(order.get("selected_date") or ""),
            "key": (str(order.get("venue")), order.get("position_key") or order.get("idempotency_key"))}


def _summary(bets: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    n = len(bets)
    return {"n": n, "games": len({b["game"] for b in bets}), "pnl": round(sum(b["pnl"] for b in bets), 2),
            "roi_flat": round(100 * sum(b["ret"] for b in bets) / n, 2) if n else None}


def trip_verdict(bets: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The trip, or None. Loss first (cheap); the CI only once its preconditions hold."""
    s = _summary(bets)
    if s["n"] and s["pnl"] <= -knob("TRIP_LOSS_DOLLARS"):
        return {**s, "reason": "loss", "ci90": None}
    if s["n"] >= knob("TRIP_MIN_BETS") and s["games"] >= knob("TRIP_MIN_GAMES") and s["roi_flat"] < 0:
        ci = flat_ci(bets, knob("TRIP_CI"))
        if ci is not None and ci[1] < 0:
            return {**s, "reason": "ci90_below_zero", "ci90": [round(100 * ci[0], 1), round(100 * ci[1], 1)]}
    return None


def rearm_verdict(bets: Sequence[Mapping[str, Any]], tripped_at: datetime, now: datetime) -> dict[str, Any] | None:
    s = _summary(bets)
    days = (now - tripped_at).total_seconds() / 86400.0
    if (s["n"] < knob("REARM_MIN_BETS") or s["games"] < knob("REARM_MIN_GAMES") or days < knob("REARM_MIN_DAYS")
            or s["roi_flat"] <= 0):
        return None
    ci = flat_ci(bets, knob("REARM_CI"))
    if ci is None or ci[0] <= 0:
        return None
    return {**s, "days": round(days, 1), "ci95": [round(100 * ci[0], 1), round(100 * ci[1], 1)]}


# --------------------------------------------------------------------------- evaluation

def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _start_convert(cells: dict[str, dict[str, Any]], universe: Iterable[str], now: datetime,
                   events: list[dict[str, Any]]) -> None:
    """START=tripped: every cell that has not earned live on paper becomes a `paper_first` tripped cell."""
    anchor = _iso(now - timedelta(days=knob("START_LOOKBACK_DAYS")))
    for cell in universe:
        entry = cells.get(cell) or {"status": "armed", "armed_since": None}
        if entry.get("status") == "tripped" or entry.get("rearmed"):
            continue  # already tripped on its own record, or already earned live on paper
        cells[cell] = {"status": "tripped", "tripped_at": anchor, "start": START_TAG,
                       "trip": {"reason": "paper_first_start", "converted_at": _iso(now)},
                       "armed_since": entry.get("armed_since")}
        events.append({"event": "CELL_PAPER_FIRST", "cell": cell, "tripped_at": anchor})


def _start_revert(cells: dict[str, dict[str, Any]], events: list[dict[str, Any]]) -> None:
    """Switch off: a `paper_first` cell that is still tripped goes back to armed as it was before."""
    for cell, entry in list(cells.items()):
        if entry.get("start") == START_TAG and entry.get("status") == "tripped":
            cells[cell] = {"status": "armed", "armed_since": entry.get("armed_since")}
            events.append({"event": "CELL_PAPER_FIRST_OFF", "cell": cell})


def evaluate(orders: Iterable[Mapping[str, Any]], state: Mapping[str, Any] | None, now: datetime,
             veto: Mapping[str, Any] | None = None,
             grades: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(new state, events). Pure: no I/O. `state` None = first run, every cell armed (tripped with START=tripped)."""
    cells: dict[str, dict[str, Any]] = {k: dict(v) for k, v in ((state or {}).get("cells") or {}).items()}
    paper_first = start_tripped()
    live: dict[str, list[dict]] = defaultdict(list)
    twin: dict[str, list[dict]] = defaultdict(list)
    seen_twin: set = set()
    for order in sorted(orders, key=lambda o: str(o.get("submitted_at") or "")):
        venue = str(order.get("venue") or "")
        bet = _bet(order)
        if bet is None:
            continue
        if venue in LIVE_VENUES:
            live[bet["cell"]].append(bet)
        elif venue.startswith("paper:") and venue.split(":")[1] in LIVE_VENUES and (
                venue.count(":") == 1 or venue.endswith(":ladder")):
            if bet["key"] in seen_twin:
                continue
            seen_twin.add(bet["key"])
            if twin_live_only() and phase_of(order) == "in_game":
                from syndicate.features.shared.order_timing import MIXED, timing_class

                if timing_class(order) == MIXED:
                    continue
            twin[bet["cell"]].append(bet)
    events: list[dict[str, Any]] = []
    universe = set(live) | set(cells)
    if paper_first:
        universe |= set(twin)
        _start_convert(cells, sorted(universe), now, events)
    else:
        _start_revert(cells, events)
    for cell in sorted(universe):
        entry = cells.get(cell) or {"status": "armed", "armed_since": None}
        if entry.get("status") == "tripped":
            tripped_at = parse_ts(entry.get("tripped_at")) or now
            fresh = [b for b in twin.get(cell, ()) if b["submitted_at"] and b["submitted_at"] >= tripped_at]
            verdict = rearm_verdict(fresh, tripped_at, now)
            entry["twin"] = _summary(fresh)
            if verdict is None and entry.get("start") == START_TAG:
                entry["earned"] = False
            blocked = veto_reason(cell, veto) if verdict is not None else None
            if blocked is not None:
                entry["vetoed"] = {"reason": blocked, "twin": verdict, "at": _iso(now)}
                events.append({"event": "CELL_REARM_VETOED", "cell": cell, "reason": blocked})
                verdict = None
            shadow = None
            if verdict is not None and grades is not None:
                why, grade = grade_reason(cell, grades)
                brief = {k: grade.get(k) for k in ("cell_key", "status", "line", "grade_cells")} if grade else None
                if grades.get("mode") == "on":
                    if why is not None:
                        entry["grade_blocked"] = {"reason": why, "grade": brief, "twin": verdict, "at": _iso(now)}
                        events.append({"event": "CELL_REARM_GRADE_BLOCKED", "cell": cell, "reason": why})
                        verdict = None
                else:
                    shadow = {"would_block": why, "grade": brief, "at": _iso(now)}
                    events.append({"event": "CELL_REARM_GRADE_SHADOW", "cell": cell, "would_block": why,
                                   "grade": (brief or {}).get("status")})
            if verdict is not None:
                entry = {"status": "armed", "armed_since": _iso(now), "rearmed": verdict,
                         "previous_trip": {k: entry.get(k) for k in ("tripped_at", "trip")},
                         **({"grade_shadow": shadow} if shadow else {})}
                events.append({"event": "CELL_REARM", "cell": cell, **verdict})
        else:
            since = parse_ts(entry.get("armed_since"))
            bets = [b for b in live.get(cell, ()) if since is None or (b["submitted_at"] and b["submitted_at"] >= since)]
            verdict = trip_verdict(bets)
            entry["live"] = _summary(bets)
            if verdict is not None:
                entry = {"status": "tripped", "tripped_at": _iso(now), "trip": verdict,
                         "armed_since": entry.get("armed_since")}
                events.append({"event": "CELL_TRIP", "cell": cell, **verdict})
        cells[cell] = entry
    out: dict[str, Any] = {"version": STATE_VERSION, "evaluated_at": _iso(now), "cells": cells}
    if paper_first:
        out["start"] = START_TRIPPED
        out["knobs"] = knobs()
    return out, events


def _state_path():
    from syndicate.features.shared.refresh_state_store import reports_root

    return reports_root().joinpath(*STATE_RELPATH)


def _read_state() -> tuple[dict | None, bool]:
    from syndicate.features.shared.refresh_state_store import read_json_file_result

    return read_json_file_result(_state_path())[:2]


def _read_orders() -> list | None:
    from syndicate.features.shared import execution_ledger
    from syndicate.features.shared.refresh_state_store import read_json_file_result

    if read_json_file_result(execution_ledger._ledger_path())[1] is not True:
        return None
    return execution_ledger.full_history_orders()


def _log(line: str) -> None:
    print(f"[live_cell_gate] {line}", flush=True)


def refresh(*, force: bool = False, now: datetime | None = None, orders_fn=None, read_state_fn=None,
            write_state_fn=None) -> dict[str, Any]:
    """Evaluate (cached EVAL_TTL_SECONDS) and persist. Returns {"cells":..., "unknown": reason|None}."""
    clock = time.time()
    cached = _CACHE.get("state")
    if cached is not None and not force and clock - float(_CACHE.get("at") or 0) < EVAL_TTL_SECONDS:
        return cached
    now = now or datetime.now(timezone.utc)
    result: dict[str, Any]
    try:
        state, ok = (read_state_fn or _read_state)()
        if ok is not True:
            raise RuntimeError("state read not ok")
        orders = (orders_fn or _read_orders)()
        if orders is None:
            raise RuntimeError("ledger live document read not ok")
        veto = read_veto(now=now) if veto_enabled() else None
        if veto is not None and veto.get("unknown"):
            _log(f"CELL_GATE_VETO_UNKNOWN error={veto['unknown']} -- no tripped cell re-arms until it reads (fail closed)")
        mode = grade_mode()
        grades = {**read_grades(now=now), "mode": mode} if mode != "off" else None
        if grades is not None and grades.get("unknown"):
            _log(f"CELL_GATE_GRADE_UNKNOWN mode={mode} error={grades['unknown']}"
                 + (" -- no tripped cell re-arms until it reads (fail closed)" if mode == "on" else ""))
        new_state, events = evaluate(orders, state, now, veto=veto, grades=grades)
        for e in events:
            detail = " ".join(f"{k}={v}" for k, v in e.items() if k not in ("event", "cell"))
            _log(f"{e['event']} cell={e['cell']} {detail}")
        if write_state_fn is not None:
            write_state_fn(new_state)
        else:
            from syndicate.features.shared.refresh_state_store import write_json_file

            write_json_file(_state_path(), new_state)
        tripped = sorted(c for c, v in new_state["cells"].items() if v.get("status") == "tripped")
        _log(f"LIVE_CELL_GATE cells={len(new_state['cells'])} tripped={len(tripped)} events={len(events)} "
             f"tripped_cells={tripped}"[:900])
        result = {"cells": new_state["cells"], "unknown": None, "start": new_state.get("start")}
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"[:160]
        _log(f"CELL_GATE_UNKNOWN error={reason} -- every cell refuses until the gate can read (fail closed)")
        result = {"cells": {}, "unknown": reason}
    _CACHE.update({"state": result, "at": clock})
    return result


def allows(cell: str, gate: Mapping[str, Any] | None = None) -> tuple[bool, str | None]:
    """(allowed, refusal). Reads the last evaluation; never evaluates. Unknown refuses (fail closed)."""
    gate = gate if gate is not None else _CACHE.get("state") or _read_only_gate()
    if gate.get("unknown"):
        return False, REFUSAL_UNKNOWN
    entry = (gate.get("cells") or {}).get(cell)
    if entry and entry.get("status") == "tripped":
        return False, REFUSAL
    if entry is None and gate.get("start") == START_TRIPPED:
        # Paper-first: a cell the evaluator has never seen has not earned live money.
        return False, REFUSAL_UNEARNED
    return True, None


#: How old the persisted evaluation may be before a READ-ONLY consumer treats the gate as unknown. The refresh-worker
#: re-evaluates on every portfolio commit with live plans (cached EVAL_TTL_SECONDS). MEASURED 2026-10-25 over 1,733
#: Kalshi live-plan writes, 10-18..10-25 (refresh-worker logs): the longest gaps between commits were 166 and 160 min,
#: both INSIDE evening slates (10-21 23:16Z->02:01Z, 10-24 23:57Z->02:37Z) -- a 3 h bound left 14 min of margin
#: exactly when in-game entries trade (raised by lane in-game-trading). 6 h is ~2x the worst gap measured.
READ_ONLY_MAX_AGE_SECONDS = 6 * 3600.0


def _read_only_gate(*, now: datetime | None = None, read_state_fn=None) -> dict[str, Any]:
    """For a process that does not evaluate (the in-game path): the persisted state, FAIL CLOSED.

    ABSENT IS NOT "ALL ARMED" HERE [2026-10-25, raised by lane in-game-trading 4 min after the first fleet up]. For the
    evaluator a confirmed-absent state is its first run. For a reader it means the evaluator has not reached the state
    -- never run, or not since READ_ONLY_MAX_AGE_SECONDS -- and reading that as "every cell armed" would make the gate
    silently inert while looking on. So absent, undated or stale -> unknown -> `allows` refuses.
    """
    try:
        state, ok = (read_state_fn or _read_state)()
        if ok is not True:
            return {"cells": {}, "unknown": "state read not ok"}
        if not state:
            return {"cells": {}, "unknown": "state absent (the refresh-worker has not evaluated)"}
        evaluated = parse_ts(state.get("evaluated_at"))
        age = None if evaluated is None else ((now or datetime.now(timezone.utc)) - evaluated).total_seconds()
        if age is None or age > READ_ONLY_MAX_AGE_SECONDS:
            return {"cells": {}, "unknown": f"state stale (evaluated_at={state.get('evaluated_at')})"}
        return {"cells": state.get("cells") or {}, "unknown": None, "start": state.get("start")}
    except Exception as exc:
        return {"cells": {}, "unknown": f"{type(exc).__name__}: {exc}"[:160]}


def filter_rows(rows: Sequence[Mapping[str, Any]], *, venue: str, gate: Mapping[str, Any]) -> tuple[list, dict[str, int]]:
    """The rows whose cell is armed, and refusal counts (the plan's `sum(refusals) + positions` contract)."""
    kept: list = []
    refused: dict[str, int] = defaultdict(int)
    for row in rows or ():
        ok, reason = allows(cell_of_row(row, venue), gate)
        if ok:
            kept.append(row)
        else:
            refused[reason] += 1
    return kept, dict(refused)


def reset_cache() -> None:
    """Tests only."""
    _CACHE.clear()
