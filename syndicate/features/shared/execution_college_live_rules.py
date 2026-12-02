"""College live entry rules C3 and C4r (todo #830), for the in-game entry loop -- DEFAULT OFF.

USER DECISION 2026-12-02 ~1:13 PM CST (project thread, answering the coordinator's "Act on the execution findings C3
and C4r? This would be a betting change for a window."): "yes to all". Built default-off; each load still needs the
user's own LOAD YES in a betting-change window. Owner: lane portfolio-monitor (area execution), cross-area live-rail.

THE EVIDENCE (`.syndicate/findings_2026-11-17_live_bet_timing.md`, "Forward test RESULTS", registered verdict 12-02):
  * C3 ride the run (NCAAB). The live model's flags (|edge_pp| >= 3) on FRESH quotes, graded hit - fair against the
    books' de-vigged price: totals flags WITH the heat +17.8 pp [+14.6, +20.9] on 354 games (against +10.6);
    spreads flags WITH the run +6.2 pp [+2.9, +9.5] on 394 games (against +2.5). HOLDS, no reversal across loads.
  * C4r (WNCAAB). The live MARKET under-prices the home moneyline: y - p_market +11.4 pp [+6.4, +16.4] on 71 games.
    A market property, not a claim about our model. HOLDS.

THE RULES. Each prices a Kalshi leg at the books' median no-vig fair (the loop's `book_fair`, >= 3 fresh books on the
exact market) PLUS a registered SHIFT, and enters only when that beats the ask and the Kalshi taker fee by MIN_EDGE:

    edge = fair_leg + SHIFT - ask - fee  >=  MIN_EDGE (0.03, the loop's own)

  SHIFT is the LOWER bound of the registered 90% CI, never the mean: totals with heat 0.146, spreads with run 0.029,
  WNCAAB home ML 0.064. The forward test measured the effect against the BOOKS' price; whether Kalshi's ask carries
  it is exactly what the paper mode measures (markout and settled P&L per entry), so the shift is the conservative
  end of what was shown.

  C4r: WNCAAB moneyline, the YES leg of the HOME team's market only (never the away team, never a NO leg).
  C3:  NCAAB full-game totals and spreads. Needs a live model flag from the fleet's NCAAB live game-line ledger for
       the SAME OddsAPI event and the SAME line, recorded <= FLAG_MAX_AGE_S ago, priceable, quote <= 60 s old and no
       older than the game's last score change we saw (the study's FRESH control), |edge_pp| >= 3. The Kalshi leg
       must be the flag's side, and the side must lean WITH the run (spreads: net >= 8 points over the last 240 s
       of game clock, toward the side that scored) or WITH the heat (totals: points in the last 240 s of game clock
       > 1.3x the line's pace for an over, < 0.7x for an under). The study's exact cut definitions
       (`scripts/live_bet_timing_study.py`, RUN_WINDOW 240, RUN_NET 8, heat 1.3 / 0.7).

MODE: `SYNDICATE_INPLAY_COLLEGE_RULES` = off (absent or anything unknown) | paper | live.
  off   -- the loop does not look at NCAAB / WNCAAB at all (no ESPN, no OddsAPI credits, no Kalshi quotes).
  paper -- the loop books would-be entries (graded by markout and settlement); nothing is sent.
  live  -- as paper, and the live placer may place them under every existing in-game guard. A BETTING CHANGE.
Unknown never maps onto a permissive value.

PURE except `LedgerFlags`, which reads the fleet's ledger file incrementally (byte offset), read-only.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

RULES_VERSION = "college_live_rules/1"
MODE_ENV = "SYNDICATE_INPLAY_COLLEGE_RULES"

# Registered shifts: the lower bound of each cell's 90% game-clustered CI in the 12-02 forward verdict.
SHIFT_C3_TOTALS = 0.146
SHIFT_C3_SPREADS = 0.029
SHIFT_C4R_HOME_ML = 0.064
MIN_EDGE = 0.03
MIN_FLAG_EDGE_PP = 3.0
FLAG_MAX_AGE_S = 90.0
FLAG_MAX_QUOTE_AGE_S = 60.0
RUN_WINDOW_S = 240.0
RUN_NET = 8
HEAT_HOT, HEAT_COLD = 1.3, 0.7

# Sport config for the entry loop: OddsAPI key, ESPN path (+ groups=50 so ESPN lists every D-I game, not only the
# top-25 default), regulation shape for the game clock, and which rule the sport runs.
COLLEGE_SPORTS: dict[str, dict[str, Any]] = {
    "ncaab": {"odds": "basketball_ncaab", "espn": "basketball/mens-college-basketball", "groups": "50",
              "periods": 2, "plen": 1200.0, "score_quiet_s": 0.0, "rule": "c3"},
    "wncaab": {"odds": "basketball_wncaab", "espn": "basketball/womens-college-basketball", "groups": "50",
               "periods": 4, "plen": 600.0, "score_quiet_s": 0.0, "rule": "c4r"},
}
COLLEGE_ENTRY_SPORTS = tuple(COLLEGE_SPORTS)


def college_mode() -> str:
    v = str(os.environ.get(MODE_ENV) or "").strip().lower()
    if v in ("paper",):
        return "paper"
    if v in ("live", "on"):
        return "live"
    return "off"


def is_college(sport: Any) -> bool:
    return str(sport or "").lower() in COLLEGE_SPORTS


def elapsed_s(sport: str, period: Any, clock_s: Any) -> float | None:
    """Game-clock seconds played in regulation (None in OT or when unreadable). PURE."""
    cfg = COLLEGE_SPORTS.get(sport)
    try:
        per, clk = int(period), float(clock_s)
    except (TypeError, ValueError):
        return None
    if cfg is None or per < 1 or per > cfg["periods"]:
        return None
    return (per - 1) * cfg["plen"] + max(0.0, cfg["plen"] - clk)


def window_state(sport: str, hist: list[tuple[float, int, int]], line: float | None) -> dict[str, Any]:
    """Run and heat over the last RUN_WINDOW_S of game clock, from (elapsed_s, home, away) samples. PURE.

    run:  'home_run' / 'away_run' when |net| >= RUN_NET, 'none', or 'early' (not yet a full window seen).
    heat: 'hot' / 'cold' / 'normal' against `line`'s regulation pace, or None.
    """
    cfg = COLLEGE_SPORTS[sport]
    if not hist:
        return {"run": "early", "heat": None, "net": None, "win_pts": None}
    e_now, h, a = hist[-1]
    base = [x for x in hist if x[0] <= e_now - RUN_WINDOW_S]
    if not base:
        return {"run": "early", "heat": None, "net": None, "win_pts": None}
    _, hb, ab = base[-1]
    net, win_pts = (h - a) - (hb - ab), (h + a) - (hb + ab)
    run = ("home_run" if net > 0 else "away_run") if abs(net) >= RUN_NET else "none"
    heat = None
    if line is not None and float(line) > 0:
        exp = float(line) * RUN_WINDOW_S / (cfg["periods"] * cfg["plen"])
        heat = "hot" if win_pts > HEAT_HOT * exp else "cold" if win_pts < HEAT_COLD * exp else "normal"
    return {"run": run, "heat": heat, "net": net, "win_pts": win_pts}


def _ts(s: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T")).timestamp()
    except ValueError:
        return None


def flag_lean(rec: Mapping[str, Any]) -> str | None:
    """'over'/'under' (totals) or 'home'/'away' (spreads) for a ledger flag, or None if not a flag. PURE.
    The ledger's model prob is P(over) for totals and P(home margin > line) for spreads; edge_pp = model - fair."""
    try:
        edge = float(rec.get("edge_pp"))
    except (TypeError, ValueError):
        return None
    if abs(edge) < MIN_FLAG_EDGE_PP:
        return None
    if rec.get("market") == "totals":
        return "over" if edge > 0 else "under"
    if rec.get("market") == "spreads":
        return "home" if edge > 0 else "away"
    return None


def leg_outcome(kind: str, team_is_home: bool | None, kalshi_line: float | None, leg: str) -> tuple[str, float] | None:
    """What a Kalshi leg pays on, in the ledger's terms: (lean, ledger_line). PURE.

    totals rung L: YES = over L, NO = under L.
    spreads rung (team T, L) -- YES = T wins by more than L:
      T home: YES = home margin > L  -> ('home', L);   NO -> ('away', L)
      T away: YES = home margin < -L -> ('away', -L);  NO -> ('home', -L)
    """
    if kalshi_line is None:
        return None
    L = float(kalshi_line)
    if kind == "totals":
        return ("over" if leg == "yes" else "under"), L
    if kind == "spreads" and team_is_home is not None:
        if team_is_home:
            return ("home" if leg == "yes" else "away"), L
        return ("away" if leg == "yes" else "home"), -L
    return None


def flag_is_fresh(rec: Mapping[str, Any], now_t: float, last_score_change_t: float | None) -> str | None:
    """None when the flag may be used, else the reason it may not. PURE."""
    if not rec.get("priceable") or rec.get("segment", "full") != "full":
        return "not_priceable"
    at = _ts(rec.get("recorded_at"))
    if at is None or now_t - at > FLAG_MAX_AGE_S:
        return "flag_stale"
    try:
        qa = float(rec.get("quote_age_seconds"))
    except (TypeError, ValueError):
        return "quote_age_unknown"
    if qa > FLAG_MAX_QUOTE_AGE_S:
        return "quote_stale"
    q_at = _ts(rec.get("quote_updated_at"))
    if last_score_change_t is not None and (q_at is None or q_at < last_score_change_t):
        return "quote_before_score"
    return None


def decide_c4r(*, kind: str, team_is_home: bool | None, leg: str, ask: float, fair_leg: float, fee: float) -> dict | None:
    """C4r for ONE Kalshi leg already priced at the books' fair. PURE. The home team's YES moneyline only."""
    if kind != "h2h" or leg != "yes" or team_is_home is not True:
        return None
    edge = fair_leg + SHIFT_C4R_HOME_ML - ask - fee
    if edge < MIN_EDGE:
        return None
    return {"rule": "C4r", "shift": SHIFT_C4R_HOME_ML, "edge": round(edge, 4), "rules_version": RULES_VERSION}


def decide_c3(*, kind: str, team_is_home: bool | None, kalshi_line: float | None, leg: str, ask: float,
              fair_leg: float, fee: float, flag: Mapping[str, Any] | None, flag_refusal: str | None,
              state: Mapping[str, Any]) -> dict | None:
    """C3 for ONE Kalshi leg already priced at the books' fair. PURE. Returns the entry dict or None."""
    if kind not in ("totals", "spreads") or flag is None or flag_refusal is not None:
        return None
    lean = flag_lean(flag)
    out = leg_outcome(kind, team_is_home, kalshi_line, leg)
    if lean is None or out is None or out[0] != lean:
        return None
    try:
        if abs(float(flag.get("line")) - out[1]) > 1e-9:
            return None
    except (TypeError, ValueError):
        return None
    if kind == "totals":
        heat = state.get("heat")
        if not ((lean == "over" and heat == "hot") or (lean == "under" and heat == "cold")):
            return None
        shift, cell = SHIFT_C3_TOTALS, "totals_with_heat"
    else:
        run = state.get("run")
        if not ((lean == "home" and run == "home_run") or (lean == "away" and run == "away_run")):
            return None
        shift, cell = SHIFT_C3_SPREADS, "spreads_with_run"
    edge = fair_leg + shift - ask - fee
    if edge < MIN_EDGE:
        return None
    return {"rule": "C3", "cell": cell, "shift": shift, "edge": round(edge, 4), "flag_edge_pp": flag.get("edge_pp"),
            "flag_recorded_at": flag.get("recorded_at"), "run": state.get("run"), "heat": state.get("heat"),
            "net": state.get("net"), "win_pts": state.get("win_pts"), "rules_version": RULES_VERSION}


class LedgerFlags:
    """Newest NCAAB live ledger record per (OddsAPI event id, market), read incrementally from the fleet's ledger.

    Read-only. Keeps one byte offset per file; each `refresh` parses only the lines written since the last one.
    """

    def __init__(self, sport: str = "ncaab", root_fn: Callable[[], Path] | None = None) -> None:
        self.sport = sport
        self.root_fn = root_fn or _data_root
        self.offsets: dict[str, int] = {}
        self.latest: dict[tuple[str, str], dict[str, Any]] = {}
        self.by_names: dict[tuple[str, str, str], dict[str, Any]] = {}

    def path(self, day: str) -> Path:
        return (Path(self.root_fn()) / f"{self.sport}_source" / "data" / "live_gameline_ledger"
                / f"live_gameline_ledger_{day}.jsonl")

    def refresh(self, days: tuple[str, ...]) -> int:
        n = 0
        for day in days:
            p = self.path(day)
            try:
                size = p.stat().st_size
            except OSError:
                continue
            off = self.offsets.get(str(p), 0)
            if size < off:
                off = 0
            if size == off:
                continue
            with open(p, "rb") as fh:
                fh.seek(off)
                chunk = fh.read(size - off)
            end = chunk.rfind(b"\n") + 1  # never parse a half-written last line
            self.offsets[str(p)] = off + end
            for line in chunk[:end].splitlines():
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("segment", "full") != "full" or r.get("market") not in ("totals", "spreads"):
                    continue
                k = (str(r.get("event_id") or ""), str(r.get("market")))
                if k[0]:
                    self.latest[k] = r
                    n += 1
                # Second key: the OddsAPI team names (the grid's rows carry them as the books do), for a row
                # whose event id is missing or differs from the loop's OddsAPI poll.
                names = (str(r.get("home_team") or ""), str(r.get("away_team") or ""))
                if all(names):
                    self.by_names[names + (str(r.get("market")),)] = r
        return n

    def get(self, event_id: Any, market: str, home: Any = None, away: Any = None) -> dict[str, Any] | None:
        r = self.latest.get((str(event_id or ""), market))
        if r is None and home and away:
            r = self.by_names.get((str(home), str(away), market))
        return r


def _data_root() -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root()
