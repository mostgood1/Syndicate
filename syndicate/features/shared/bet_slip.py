"""Bet slip: "place this bet" picks at DraftKings and Fanatics, with every shown pick logged and graded.

Lane `syndicate-decision-engine`. User decision 2026-12-07 (Amyn, "ok move forward, I do like the lean idea. Ensure
that this is being tracked once live"). Design doc: "Place this bet: DraftKings and Fanatics pick list".

WHAT. Every book-grid build on refresh-worker calls `record_round(grid, sport, date)` (behind `SYNDICATE_BET_SLIP`,
OFF when absent). It reads the rows that build already holds -- the live game-line block (`live_gameline`) for in-play
rows, the pregame `projection` for pregame rows, and each book's own `cells` price -- and keeps a pick only when:

  1. its cell is on the frozen `RULES` list (graded proof only: the rail's certified live rules, the tournament's
     NCAAF pregame cell, NHL assists pregame);
  2. DraftKings or Fanatics has a current, non-stale price for that exact line;
  3. that price clears the rule's bar after shrinking the model toward the market (`take_at`).

It writes (all under the data root's `reports/intelligence/bet_slip/`, per sport so concurrent builds never share a
file):

  * `slip_<sport>_<date>.json`   the picks of this build, plus why rows were not picks (the "no bet" reasons);
  * `picks_<sport>_<date>.jsonl` one record per pick, appended the FIRST time it is shown, at the price shown;
  * `track_<sport>_<date>.json`  per logged pick: the book's pregame close, the +300 s live mark-out, the final.

The grid's own finals settle game lines here; `scripts/bet_slip_grade.py` settles props from box scores nightly and
writes `record.json` (per rule, level, sport), which the web panel and Engine Watch read.

DISPLAY ONLY. Nothing here reads or writes an order, a portfolio or an execution file: switching it on changes no
automatic bet, so it is not a betting change. Never raises into the grid build.

LEVELS. Every rule starts at `lean` (half stake). A rule moves to `bet` on its OWN record at these books (>= 100
graded picks over >= 30 games, ROI lower 95% bound > 0) and leaves the list when its record loses beyond noise
(`effective_level`). Nobody edits a level by hand.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

FLAG = "SYNDICATE_BET_SLIP"
UNIT_ENV = "SYNDICATE_BET_SLIP_UNIT_DOLLARS"
RULES_VERSION = "bet_slip_rules_v1"
BOOKS = ("draftkings", "fanatics")
BOOK_LABELS = {"draftkings": "DraftKings", "fanatics": "Fanatics", "betmgm": "BetMGM"}
# PAPER BOOKS (2026-12-08, user "Yes test paper BetMGM", relayed by the coordinator): a book the slip GRADES at but never
# shows or places. BetMGM is the only book with a positive cheat-sheet Value record in both NBA (116 bets, +10.5%) and
# NHL (195, +2.3%), and the value parlays' edge sits there too (+27.2% on 179 tickets). Its own switch, OFF when absent.
BETMGM_PAPER_FLAG = "SYNDICATE_BET_SLIP_BETMGM_PAPER"
PAPER = "paper"
LEVEL_STAKE = {"bet": 1.0, "lean": 0.5, "shadow": 0.0, "paper": 0.0}
# SHADOW (2026-12-08, user via the coordinator: "display-only until they earn it"): a shadow rule's picks are LOGGED and
# GRADED like every pick but never SHOWN on the slip, and never counted in its overall or per-sport record. A shadow
# rule moves to `lean` (shown) on the same promotion bar a lean rule needs for `bet`, and leaves when it loses beyond
# noise.
SHADOW = "shadow"
# The cheat sheets' "Value at the best price" rule, read from the sheets (lane `cheat-sheets` hand-off
# `.syndicate/handoff/2026-12-08_bet_slip_sheet_value_rule.md`). Its own switch, OFF when absent, inside
# SYNDICATE_BET_SLIP: off, no sheet file is read and no sheet rule runs.
SHEET_FLAG = "SYNDICATE_BET_SLIP_SHEET_VALUE"
# "I PLACED THIS" (2026-12-08, user "Do 2 and 3 first", relayed by the coordinator): Amyn's manual DraftKings / Fanatics
# bets on slip picks, at the price and stake he actually got. Written into the SAME manual-portfolio store /portfolio
# reads (`prediction_ledger.json`, id `slip:<pick_id>`), so a placed bet is one record everywhere. Its own switch, OFF
# when absent: off, no button, the write route refuses, and nothing reads the ledger.
PLACED_FLAG = "SYNDICATE_BET_SLIP_PLACED"
PLACED_ID_PREFIX = "slip:"
PLACED_UNDO_SECONDS = 600
# BOARD VINTAGE (board-memory owner's ask, 2026-12-08): every pick carries the age of the grid build that made it, and
# with `SYNDICATE_BET_SLIP_BOARD_SLA_SECONDS` set (> 0) a pick whose build is older than that is not shown
# (`board_past_sla`). Absent / 0 = off: today's behaviour (live picks still expire on their own 120 s TTL).
BOARD_SLA_ENV = "SYNDICATE_BET_SLIP_BOARD_SLA_SECONDS"
# EXCHANGE PRICES BESIDE EACH PICK (2026-12-08, cross-area item #3, coordinator relay): Kalshi's and Polymarket's
# price for the SAME bet, from execution's `venue_line_probs` artifact (PR 204), so Amyn can shop against the
# exchanges before the sportsbook. Display only: the pick, its grade and its record never read it.
#   absent / off  today's slip, nothing read
#   on            each pick carries `exchange` = {kalshi: {american, prob, contract, at}, polymarket: {...}} for the
#                 venues that priced that line. It also needs SYNDICATE_VENUE_LINE_PROBS on the web role, because the
#                 reader returns nothing without it.
EXCHANGE_ENV = "SYNDICATE_BET_SLIP_EXCHANGE_PRICES"
# Lane `board-memory-owner` (unify item #4, user "lets proceed" 2026-12-08): the BOARD's age is above; this is the
# age of the live re-sim a live pick rests on (`live_gameline.as_of`, the score state the lane simmed from). The live
# join refuses an old lane only for the sports in `live_gameline_join._MAX_LANE_AGE_SECONDS_BY_SPORT`, so a pick from
# any other sport could rest on a re-sim of any age. Live picks always carry `model_as_of` (written by the worker).
# On WEB, `<s>` > 0 makes the panel show `model_age_seconds` and refuse a pick older than `s` (`model_past_sla`);
# absent / 0 = the panel shows and refuses nothing new.
MODEL_SLA_ENV = "SYNDICATE_BET_SLIP_MODEL_SLA_SECONDS"
# MEASURED PER-CELL k (rail owner, 2026-12-08, coordinator relay of the unify answer): the live rules' take-at bar
# from evaluation's per-cell k (`cell_calibration.active_table()`, logit form, the CI-upper shrink the scorecard
# cron fits daily) instead of the flat linear k = 0.5. LIVE RULES ONLY: a pregame rule's proof is a band cut on its
# own EV basis (NHL assists on the k = 0.5 shrunk EV), and swapping k under it would cut picks the proof never
# graded (measured 12-08 on the 65 logged NHL assists picks: 49 would drop). A cell absent from the table keeps 0.5.
#   absent / off  today's behaviour, nothing read
#   shadow        decisions unchanged; every live pick carries the cell-k verdict, and the slip counts would-add /
#                 would-drop (`cell_k`), so the switch is judged on a count before it decides anything
#   on            live rules decide on the cell k where the table has the cell
CELL_K_ENV = "SYNDICATE_BET_SLIP_CELL_K"

# PICK GUARDS (`SYNDICATE_BET_SLIP_PICK_GUARDS`, default off; decision-engine owner 2026-12-09, from the 12-08 NHL assists
# reading): (1) a PREGAME pick is not shown once its game has started (3 of 80 12-08 picks were first shown 1-2 min after
# puck drop); (2) a shown pick is refused when the OPPOSITE side of the same event x market x player x segment x line was
# already shown that date (Roman Josi over AND under at +110, Tomas Hertl under -205 then over +180 on 12-08). Only shown
# picks are guarded; shadow / paper readings are untouched. Off = byte-identical.
PICK_GUARDS_ENV = "SYNDICATE_BET_SLIP_PICK_GUARDS"

# KIND CAPTURE (`SYNDICATE_BET_SLIP_KIND_CAPTURE`, default off; decision-engine owner 2026-12-10, coordinator audit "which
# graded-proof cells drop to no bet only because the book is missing"). The grid marks a book's quote stale when it is
# more than 900 s older than THAT BOOK'S freshest quote on the same game (`book_grid._capture_index`, keyed book x event).
# A book's game lines and its player props reach the grid through different captures on different clocks, so a game-line
# capture that lands between two props captures flips every prop of that book on that game stale at once. Measured
# 2026-12-10 on the fleet: 8 of 49 NHL slip builds read "no bet" (10:03, 12:08, 14:12Z, every ~2 h, plus 07:46-08:28Z);
# the 14:12Z grid had all 308 DraftKings assists quotes stale with "not in draftkings's latest look at this game (22m
# older)" while the 14:22Z build, prices unchanged, showed 24 picks. On the fresh build all 206 no-price candidates were
# lines neither book carries (0 lost to our data). On: a quote the grid marked stale ONLY for that own-capture lag is
# current again when it is within the same 900 s of the book's freshest quote of the SAME KIND (game / prop) on the game
# -- the lag the grid meant, measured on the right clock. A quote gone from the book's latest props capture stays stale,
# and the 1 h seen-age cap still applies. The slip only (display; not a betting change): the grid itself is untouched,
# because portfolio_commit and the venue loop read it too.
KIND_CAPTURE_ENV = "SYNDICATE_BET_SLIP_KIND_CAPTURE"
KIND_CAPTURE_LAG_SECONDS = 900.0  # book_grid._STALE_BEST_LAG_SECONDS
_OWN_CAPTURE_REASON_PREFIX = "not in "

# Live: the pick must be acted on before the book catches up (the rail's G1 note: ~2 minutes).
LIVE_PICK_TTL_SECONDS = 120
LIVE_BOOK_MAX_SEEN_AGE_SECONDS = 90.0
PREGAME_BOOK_MAX_SEEN_AGE_SECONDS = 3600.0
MARKOUT_SECONDS = 300

# Promotion / removal on the rule's own record at these books (forward only, the tournament's confirmation bar).
PROMOTE_MIN_PICKS = 100
# CLV promotion for SHADOW rules (SYNDICATE_BET_SLIP_CLV_PROMOTE, OFF when absent; 2026-12-10 lead from cheat sheets:
# sheet Value rows beat the close at the row's book, +2.45% [+2.0, +2.9] on 384 bets / 198 games, DK +1.61%
# [+0.4, +3.0] on 36 / 32). ROI needs hundreds of picks to clear noise; the close at the same book clears it in tens.
# On: a shadow rule whose CLV at its book has a game-clustered 95% lower bound > 0 over CLV_PROMOTE_MIN_GAMES games
# earns `lean` (shown at half stake). The ROI drop still wins, and `bet` still needs ROI. Off = byte-identical.
CLV_PROMOTE_FLAG = "SYNDICATE_BET_SLIP_CLV_PROMOTE"
CLV_PROMOTE_MIN_PICKS = 30
CLV_PROMOTE_MIN_GAMES = 30
PROMOTE_MIN_GAMES = 30
DROP_MIN_GAMES = 30


@dataclass(frozen=True)
class Rule:
    id: str
    phase: str  # "live" | "pregame"
    sport: str
    kind: str  # "game" | "prop"
    markets: tuple[str, ...]
    record: str
    level: str = "lean"
    # Live: the sim-vs-fair gap and the fair quote's age, as the rail's certified rules state them.
    min_gap_pp: float | None = None
    max_quote_age_s: float | None = None
    sighting: str = "any"  # "first" | "repeat" | "any"
    from_period: int | None = None
    # Pregame: the model's EV at the book's price, unshrunk, as the proven cell was cut (percent).
    raw_ev_band: tuple[float, float | None] | None = None
    # Which probability the band is cut on: "raw" (the row's model probability) or "shrunk" (after `k`). NHL props
    # serve the RAW sim (`sim_mean_poisson`), while the orders the assists proof rests on were priced on the board's
    # blended number (board EV 2.1-5.3%, 115 of 122 unders); the shrunk EV is the closer stand-in.
    band_basis: str = "raw"
    # Shrink toward the market before the take-at price: p' = fair + k (p - fair). 0.5 is the measured overstatement
    # (NCAAB live totals first sightings hit 59.0% on a claimed 66.0%; pregame EV 2-5 claimed +4.2%, realised -4.1%).
    k: float = 0.5
    # The bar after the shrink. Live: +2%. Pregame: 0, because the proven cell is already cut on raw EV (a second
    # +2% bar on top of the band would refuse nearly every row the proof was measured on).
    min_ev_pct: float = 2.0
    # Where the candidates come from: "grid" (the book-grid rows) or "sheet" (that day's cheat sheet, priced at the
    # grid's current DraftKings / Fanatics cell).
    source: str = "grid"
    # The books this rule prices at (best current price among them).
    books: tuple[str, ...] = BOOKS
    # The env switch that must be on for this rule to run, beside SYNDICATE_BET_SLIP (None = no extra switch).
    switch: str | None = None


RULES: tuple[Rule, ...] = (
    Rule("L_ncaab_totals_first", "live", "ncaab", "game", ("totals",),
         "NCAAB live totals, sim 10+ pts off a quote 30 s or newer, first sighting: sim beats market "
         "(Brier -0.033 [-0.042, -0.024] over 406 games, 11-05..12-02)",
         min_gap_pp=10.0, max_quote_age_s=30.0, sighting="first"),
    Rule("L_ncaab_totals_2h", "live", "ncaab", "game", ("totals",),
         "NCAAB live totals, sim 10+ pts off a quote 30 s or newer, second half: sim beats market "
         "(Brier -0.029 over 487 games, 11-05..12-02)",
         min_gap_pp=10.0, max_quote_age_s=30.0, sighting="repeat", from_period=2),
    Rule("L_ncaaf_totals", "live", "ncaaf", "game", ("totals",),
         "NCAAF live totals, sim 10+ pts off a quote 30 s or newer: sim beats market "
         "(Brier -0.040 [-0.065, -0.014] over 112 games; short record)",
         min_gap_pp=10.0, max_quote_age_s=30.0, sighting="any"),
    Rule("P_ncaaf_ev5_8", "pregame", "ncaaf", "game", ("h2h", "spreads", "totals"),
         "NCAAF pregame at model EV 5-8%: beat the close by +1.34 pts (z 3.5, 32 bets; tournament discovery "
         "2026-12-06, confirming on new games)",
         raw_ev_band=(5.0, 8.0), min_ev_pct=0.0),
    Rule("P_nhl_assists", "pregame", "nhl", "prop", ("assists", "player_assists"),
         "NHL assists pregame at model EV 2-6%: +2.78 pts fee-net CLV (85 bets / 60 events, 11-06..12-05; "
         "mostly unders)",
         raw_ev_band=(2.0, 6.0), band_basis="shrunk", min_ev_pct=0.0),
    # Cheat-sheet Value at DraftKings / Fanatics, SHADOW (SYNDICATE_BET_SLIP_SHEET_VALUE). The row filter is the sheet's
    # own: a primary line, a two-sided fair, the sim backing the side. The book then has to carry the edge itself: its
    # current price beats the sheet's no-vig fair by 2-10% (cs.VALUE_EV_PCT .. cs.SUSPECT_EV_PCT). The model number is
    # the fair, so the take-at bar is exactly that +2%.
    Rule("S_sheet_value_nba", "pregame", "nba", "prop", (),
         "Cheat sheet Value, DraftKings / Fanatics itself 2%+ over the no-vig fair, sim backs the side "
         "(sheets 11-13..12-07 at DK/Fanatics: 30 rows, ROI -0.7% on 29 graded; the section's +3.4% CLV is at the "
         "best of ~6 books)", level=SHADOW, source="sheet", raw_ev_band=(2.0, 10.0), min_ev_pct=2.0, switch=SHEET_FLAG),
    Rule("S_sheet_value_nhl", "pregame", "nhl", "prop", (),
         "Cheat sheet Value, DraftKings / Fanatics itself 2%+ over the no-vig fair, sim backs the side "
         "(sheets 11-13..12-07 at DK: 10 rows, +13.5% on 8 graded; the section's +2.2% CLV is at the best book)",
         level=SHADOW, source="sheet", raw_ev_band=(2.0, 10.0), min_ev_pct=2.0, switch=SHEET_FLAG),
    Rule("S_sheet_value_nfl", "pregame", "nfl", "prop", (),
         "Cheat sheet Value, DraftKings / Fanatics itself 2%+ over the no-vig fair, sim backs the side "
         "(sheets 11-13..12-07 at DK/Fanatics: 15 rows, -28 to -35% on 15 graded, noise)",
         level=SHADOW, source="sheet", raw_ev_band=(2.0, 10.0), min_ev_pct=2.0, switch=SHEET_FLAG),
    # The same sheet Value lines graded at BetMGM on PAPER (SYNDICATE_BET_SLIP_BETMGM_PAPER): logged at BetMGM's
    # current price, tracked to its close, graded; never shown, never promoted, never placed.
    Rule("M_sheet_value_nba", "pregame", "nba", "prop", (),
         "PAPER at BetMGM: cheat sheet Value where BetMGM itself is 2%+ over the no-vig fair (sheet Value at BetMGM "
         "11-13..12-07: NBA 116 bets +10.5%)", level=PAPER, source="sheet", raw_ev_band=(2.0, 10.0), min_ev_pct=2.0,
         books=("betmgm",), switch=BETMGM_PAPER_FLAG),
    Rule("M_sheet_value_nhl", "pregame", "nhl", "prop", (),
         "PAPER at BetMGM: cheat sheet Value where BetMGM itself is 2%+ over the no-vig fair (NHL 195 bets +2.3%)",
         level=PAPER, source="sheet", raw_ev_band=(2.0, 10.0), min_ev_pct=2.0, books=("betmgm",),
         switch=BETMGM_PAPER_FLAG),
    Rule("M_sheet_value_nfl", "pregame", "nfl", "prop", (),
         "PAPER at BetMGM: cheat sheet Value where BetMGM itself is 2%+ over the no-vig fair (NFL: no BetMGM record "
         "yet)", level=PAPER, source="sheet", raw_ev_band=(2.0, 10.0), min_ev_pct=2.0, books=("betmgm",),
         switch=BETMGM_PAPER_FLAG),
)


# ---------------------------------------------------------------------------------------------------------- odds math


def american_to_decimal(price: Any) -> float | None:
    try:
        a = float(price)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(a) or -100 < a < 100:
        return None
    return 1.0 + (a / 100.0 if a > 0 else 100.0 / -a)


def decimal_to_american(dec: float) -> int | None:
    if not (isinstance(dec, (int, float)) and math.isfinite(dec)) or dec <= 1.0:
        return None
    if dec >= 2.0:
        return int(math.floor((dec - 1.0) * 100.0))  # floor: never quote a better price than the bar
    return int(math.floor(-100.0 / (dec - 1.0)))  # -121.7 -> -122: the worse side of the bar


def shrink(p_model: float, p_fair: float, k: float) -> float:
    return p_fair + k * (p_model - p_fair)


def take_at_decimal(p_used: float, min_ev_pct: float) -> float | None:
    if not (0.0 < p_used < 1.0):
        return None
    return (1.0 + min_ev_pct / 100.0) / p_used


# ------------------------------------------------------------------------------------------------------------ switch


def bet_slip_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(FLAG) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def sheet_value_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(SHEET_FLAG) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def clv_promote_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(CLV_PROMOTE_FLAG) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def _clustered_mean_ci(by_game: Mapping[str, list[float]]) -> tuple[float | None, float | None]:
    """95% CI on the pick-weighted mean, clustered by game (props on one game move together)."""
    games = [v for v in by_game.values() if v]
    g = len(games)
    n = sum(len(v) for v in games)
    if g < 2 or n == 0:
        return None, None
    mean = sum(sum(v) for v in games) / n
    resid = [sum(x - mean for x in v) for v in games]
    var = g / (g - 1) * sum(r * r for r in resid) / (n * n)
    se = math.sqrt(var)
    return mean - 1.96 * se, mean + 1.96 * se


def placed_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(PLACED_FLAG) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def exchange_prices_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(EXCHANGE_ENV) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def _exchange_row(p: Mapping[str, Any]) -> dict[str, Any]:
    """A slip pick in the board-row shape `venue_line_probs.row_key` reads."""
    return {"event_id": p.get("event_id"), "market": p.get("market"), "segment": p.get("segment") or "full",
            "line": p.get("line"), "side": p.get("side"), "player_name": p.get("player"), "team": p.get("team")}


def attach_exchange_prices(picks: list[dict[str, Any]]) -> dict[str, Any]:
    """Put `exchange` on each pick the exchanges priced. Returns {"available", "matched", "picks"}. Never raises."""
    try:
        from syndicate.features.shared import venue_line_probs as vlp
    except Exception:  # noqa: BLE001 -- the reader is not on this checkout yet: no column, said so
        return {"available": False, "matched": 0, "picks": len(picks)}
    docs: dict[str, Any] = {}
    matched = 0
    for p in picks:
        day = str(p.get("date") or "")
        try:
            if day not in docs:
                docs[day] = vlp.read_venue_line_probs(day)
            hit = vlp.venue_line_probs_for(_exchange_row(p), day, doc=docs[day]) if docs[day] else {}
        except Exception:  # noqa: BLE001 -- a broken artifact is a missing column, never a broken slip
            hit = {}
        if hit:
            p["exchange"] = {v: {k: e.get(k) for k in ("american", "prob", "contract", "venue_side", "at")}
                             for v, e in hit.items()}
            matched += 1
    return {"available": any(bool(d) for d in docs.values()), "matched": matched, "picks": len(picks)}


def board_sla_seconds(env: Mapping[str, str] | None = None) -> float | None:
    raw = (env if env is not None else os.environ).get(BOARD_SLA_ENV)
    try:
        value = float(raw) if raw not in (None, "") else 0.0
    except (TypeError, ValueError):
        value = 0.0
    return value if value > 0 else None


def model_sla_seconds(env: Mapping[str, str] | None = None) -> float | None:
    raw = (env if env is not None else os.environ).get(MODEL_SLA_ENV)
    try:
        value = float(raw) if raw not in (None, "") else 0.0
    except (TypeError, ValueError):
        value = 0.0
    return value if value > 0 and math.isfinite(value) else None


def _switch_on(name: str, env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(name) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def active_rules(env: Mapping[str, str] | None = None) -> tuple[Rule, ...]:
    """The rules this build runs: every rule with no switch of its own, plus each switched rule whose switch is on."""
    return tuple(r for r in RULES if r.switch is None or _switch_on(r.switch, env))


def cell_k_mode(env: Mapping[str, str] | None = None) -> str:
    raw = str((env if env is not None else os.environ).get(CELL_K_ENV) or "").strip().lower()
    if raw == "shadow":
        return "shadow"
    return "on" if raw in {"1", "on", "true", "yes"} else "off"


def _cell_k_table(mode: str) -> Mapping[str, float] | None:
    if mode == "off":
        return None
    try:
        from syndicate.features.shared import cell_calibration

        return cell_calibration.active_table() or {}
    except Exception:  # a broken table is the flat k, never a broken slip
        return {}


def _cell_key(c: "Candidate") -> str:
    """The cell as `cell_calibration` keys it (`measured_bucket_skill.view_from_candidate`: strip + lower, segment
    defaulting to full), so a table key and a slip candidate can never disagree on case or blanks."""
    def n(v: Any) -> str:
        return str(v or "").strip().lower()

    return f"{n(c.sport)}|{n(c.market)}|{n(c.segment) or 'full'}|{c.rule.phase}"


def unit_dollars(env: Mapping[str, str] | None = None) -> float:
    raw = (env if env is not None else os.environ).get(UNIT_ENV)
    try:
        value = float(raw) if raw not in (None, "") else 10.0
    except (TypeError, ValueError):
        value = 10.0
    return value if value > 0 else 10.0


# ------------------------------------------------------------------------------------------------------------- paths


def slip_dir() -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / "reports" / "intelligence" / "bet_slip"


def _p(kind: str, sport: str, date_str: str, ext: str) -> Path:
    return slip_dir() / f"{kind}_{str(sport).strip().lower()}_{str(date_str).strip()}.{ext}"


def slip_path(sport: str, date_str: str) -> Path:
    return _p("slip", sport, date_str, "json")


def picks_path(sport: str, date_str: str) -> Path:
    return _p("picks", sport, date_str, "jsonl")


def track_path(sport: str, date_str: str) -> Path:
    return _p("track", sport, date_str, "json")


def state_path(sport: str, date_str: str) -> Path:
    return _p("state", sport, date_str, "json")


def record_path() -> Path:
    return slip_dir() / "record.json"


def _read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, separators=(",", ":"), default=str)
    os.replace(tmp, path)


def read_picks(sport: str, date_str: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        with picks_path(sport, date_str).open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue
    except OSError:
        pass
    return out


# ----------------------------------------------------------------------------------------------------------- helpers


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _now_iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(text: Any) -> datetime | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _game_state(row: Mapping[str, Any]) -> str:
    game = row.get("game") if isinstance(row.get("game"), Mapping) else {}
    return _norm(game.get("state"))


def book_quote(row: Mapping[str, Any], book: str, side: str, *, line: Any, max_seen_age: float) -> dict[str, Any] | None:
    """The book's own current price for this side at this exact line, or None (not quoted, stale, moved or old)."""
    cells = row.get("cells") if isinstance(row.get("cells"), Mapping) else {}
    by_side = cells.get(book) if isinstance(cells.get(book), Mapping) else None
    cell = by_side.get(side) if isinstance(by_side, Mapping) else None
    if not isinstance(cell, Mapping) or cell.get("stale"):
        return None
    dec = american_to_decimal(cell.get("price"))
    if dec is None:
        return None
    cell_line = _num(cell.get("line"))
    want = _num(line)
    if want is not None and cell_line is not None and abs(cell_line - want) > 1e-6:
        # The book's number for this side (a spread side carries its own sign, so compare magnitudes too).
        if abs(abs(cell_line) - abs(want)) > 1e-6:
            return None
    seen = _num(cell.get("seen_age_seconds"))
    if seen is None:
        seen = _num(cell.get("age_seconds"))
    if seen is None or seen > max_seen_age:
        return None
    return {"book": book, "price": int(float(cell.get("price"))), "decimal": dec,
            "line": cell_line if cell_line is not None else want, "seen_age_seconds": round(seen, 1)}


def book_cell_any_line(row: Mapping[str, Any], book: str, side: str, *, line: Any, max_seen_age: float) -> dict[str, Any] | None:
    """DISPLAY ONLY: the book's own current number for this side even when it is NOT the pick's line (Fanatics often quotes 149.5 where
    the pick is 148.5). Same freshness rule as `book_quote`; `same_line` says whether it is the pick's own number. Never used to pick,
    price, stake or grade: a different number is a different bet and our chance does not apply to it."""
    cells = row.get("cells") if isinstance(row.get("cells"), Mapping) else {}
    by_side = cells.get(book) if isinstance(cells.get(book), Mapping) else None
    cell = by_side.get(side) if isinstance(by_side, Mapping) else None
    if not isinstance(cell, Mapping) or cell.get("stale") or american_to_decimal(cell.get("price")) is None:
        return None
    seen = _num(cell.get("seen_age_seconds"))
    if seen is None:
        seen = _num(cell.get("age_seconds"))
    if seen is None or seen > max_seen_age:
        return None
    cell_line, want = _num(cell.get("line")), _num(line)
    same = want is None or cell_line is None or abs(cell_line - want) <= 1e-6 or abs(abs(cell_line) - abs(want)) <= 1e-6
    return {"book": book, "price": int(float(cell.get("price"))), "line": cell_line if cell_line is not None else want,
            "seen_age_seconds": round(seen, 1), "same_line": bool(same)}


def best_book(row: Mapping[str, Any], side: str, *, line: Any, max_seen_age: float,
              books: Iterable[str] = BOOKS) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    quotes = [q for b in books if (q := book_quote(row, b, side, line=line, max_seen_age=max_seen_age))]
    if not quotes:
        return None, []
    quotes.sort(key=lambda q: -q["decimal"])
    return quotes[0], quotes


def _other_line_quotes(c: "Candidate", quotes: list[dict[str, Any]], max_seen: float) -> list[dict[str, Any]]:
    """Display only: Fanatics's (and DraftKings's) own number when it is not the pick's line, marked `same_line: False`."""
    have = {q["book"] for q in quotes}
    out = []
    for book in BOOKS:
        if book in have:
            continue
        q = book_cell_any_line(c.row, book, c.side, line=c.line, max_seen_age=max_seen)
        if q is not None and not q["same_line"]:
            out.append(q)
    return out


# --------------------------------------------------------------------------------------------------- candidate build


@dataclass
class Candidate:
    rule: Rule
    sport: str
    event_id: str
    market: str
    segment: str
    side: str
    line: float | None
    p_model: float
    p_fair: float
    row: Mapping[str, Any]
    player: str | None = None
    home_team: str | None = None
    away_team: str | None = None
    commence_time: str | None = None
    period: int | None = None
    quote_age_seconds: float | None = None
    why: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def _live_candidates(row: Mapping[str, Any], sport: str, counts: dict[str, int]) -> list[tuple[Candidate, str]]:
    """(candidate, sighting key) for a live full-game row with a live game-line projection."""
    lg = row.get("live_gameline") if isinstance(row.get("live_gameline"), Mapping) else None
    if lg is None:
        return []
    market = _norm(row.get("market"))
    segment = _norm(row.get("segment")) or "full"
    if segment not in ("full", "full_game", "game"):
        counts["live_not_full_game"] = counts.get("live_not_full_game", 0) + 1
        return []
    rules = [r for r in RULES if r.phase == "live" and r.sport == sport and market in r.markets]
    if not rules:
        counts["live_cell_not_proven"] = counts.get("live_cell_not_proven", 0) + 1
        return []
    p_home = _num(lg.get("model_home_win_prob"))
    fair = _num(lg.get("market_fair_prob"))
    if fair is None:
        fair = _num(lg.get("market_fair_prob_over"))
    if p_home is None or fair is None or not lg.get("priceable", True):
        counts["live_no_model_price"] = counts.get("live_no_model_price", 0) + 1
        return []
    # Totals: the ledger's "home" probability is P(over) (market_fair_prob_over on the same record).
    if market != "totals":
        counts["live_cell_not_proven"] = counts.get("live_cell_not_proven", 0) + 1
        return []
    side = "over" if p_home >= fair else "under"
    p_model = p_home if side == "over" else 1.0 - p_home
    p_fair = fair if side == "over" else 1.0 - fair
    game = row.get("game") if isinstance(row.get("game"), Mapping) else {}
    period = lg.get("state_period")
    if period is None:
        period = game.get("period")
    try:
        period_i = int(period) if period is not None else None
    except (TypeError, ValueError):
        period_i = None
    qage = _num(lg.get("quote_age_seconds"))
    total_mean = _num(lg.get("model_total_mean") or lg.get("total_mean"))
    hs, as_ = lg.get("state_home_score"), lg.get("state_away_score")
    why = (f"sim total {total_mean:.1f} vs line {row.get('line')}" if total_mean is not None else "sim vs line")
    if hs is not None and as_ is not None:
        why += f" at {as_}-{hs}" + (f", period {period_i}" if period_i else "")
    key = f"{sport}|{row.get('event_id')}|{market}|{side}"
    # Always stamped (display data, worker side), so the refusal needs the switch on ONE role only: web's read.
    model_extra = {"model_as_of": lg.get("as_of")}
    out = []
    for rule in rules:
        out.append((Candidate(rule=rule, sport=sport, event_id=str(row.get("event_id") or ""), market=market,
                              segment="full", side=side, line=_num(row.get("line")), p_model=p_model, p_fair=p_fair,
                              row=row, home_team=row.get("home_team"), away_team=row.get("away_team"),
                              commence_time=row.get("commence_time"), period=period_i, quote_age_seconds=qage,
                              why=why, extra=model_extra), key))
    return out


def _pregame_candidates(row: Mapping[str, Any], sport: str, counts: dict[str, int]) -> list[Candidate]:
    proj = row.get("projection") if isinstance(row.get("projection"), Mapping) else None
    market = _norm(row.get("market"))
    kind = _norm(row.get("kind")) or "game"
    rules = [r for r in RULES if r.source == "grid" and r.phase == "pregame" and r.sport == sport and r.kind == kind
             and market in r.markets]
    if not rules:
        counts["pregame_cell_not_proven"] = counts.get("pregame_cell_not_proven", 0) + 1
        return []
    if _norm(row.get("segment") or "full") not in ("full", "full_game", "game"):
        counts["pregame_not_full_game"] = counts.get("pregame_not_full_game", 0) + 1
        return []
    if proj is None:
        counts["pregame_no_projection"] = counts.get("pregame_no_projection", 0) + 1
        return []
    sides = [_norm(s) for s in (row.get("sides") or [])]
    out: list[Candidate] = []
    if "over" in sides and "under" in sides:
        p_over = _num(proj.get("model_prob_over"))
        f_over = _num(proj.get("market_fair_prob_over"))
        if p_over is None or f_over is None:
            counts["pregame_no_model_price"] = counts.get("pregame_no_model_price", 0) + 1
            return []
        pairs = [("over", p_over, f_over), ("under", 1.0 - p_over, 1.0 - f_over)]
        projected = _num(proj.get("projected"))
        why = f"projects {projected:g} vs line {row.get('line')}" if projected is not None else "model vs line"
    else:
        p_home = _num(proj.get("model_prob_home") or proj.get("model_home_win_prob") or proj.get("p_home"))
        f_home = _num(proj.get("market_fair_prob_home") or proj.get("market_fair_prob"))
        if p_home is None or f_home is None or len(sides) != 2:
            counts["pregame_no_model_price"] = counts.get("pregame_no_model_price", 0) + 1
            return []
        home_side = "home" if "home" in sides else sides[0]
        away_side = "away" if "away" in sides else sides[1]
        pairs = [(home_side, p_home, f_home), (away_side, 1.0 - p_home, 1.0 - f_home)]
        why = "model vs market"
    for rule in rules:
        for side, p_model, p_fair in pairs:
            out.append(Candidate(rule=rule, sport=sport, event_id=str(row.get("event_id") or ""), market=market,
                                 segment="full", side=side, line=_num(row.get("line")), p_model=p_model,
                                 p_fair=p_fair, row=row, player=row.get("player_name"),
                                 home_team=row.get("home_team"), away_team=row.get("away_team"),
                                 commence_time=row.get("commence_time"), why=why))
    return out


# ------------------------------------------------------------------------------------------- the cheat-sheet source


_SHEET_CACHE: dict[str, tuple[int, list[dict[str, Any]]]] = {}


def sheet_path(sport: str, date_str: str) -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / "cheatsheets" / _norm(sport) / f"{str(date_str).strip()}.json"


def sheet_value_rows(sport: str, date_str: str) -> list[dict[str, Any]]:
    """The sheet's candidate lines (hand-off filter 1-4): a primary line, not a one-sided or suspect price, the sim
    backing the side, a number for the no-vig fair. Parsed once per sheet write (keyed on mtime): a sheet is ~1 MB."""
    path = sheet_path(sport, date_str)
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return []
    key = str(path)
    hit = _SHEET_CACHE.get(key)
    if hit is not None and hit[0] == mtime:
        return hit[1]
    from syndicate.features.shared import cheat_sheets as cs

    sheet = _read_json(path)
    rows = sheet.get("rows") if isinstance(sheet, Mapping) else None
    out: list[dict[str, Any]] = []
    if isinstance(rows, list):
        rows = [r if isinstance(r, Mapping) else {} for r in rows]
        for i in sorted(cs.primary_lines(rows, rules=cs.sheet_rules(sheet))):
            row = rows[i]
            check = row.get("check") if isinstance(row.get("check"), Mapping) else {}
            if check.get("verdict") in ("one_sided_fair", "suspect_price") or not cs.sim_backs(row):
                continue
            p_fair = _num(check.get("p_market"))
            side = _norm(row.get("side"))
            if p_fair is None or not (0.0 < p_fair < 1.0) or side not in ("over", "under", "yes", "no"):
                continue
            try:
                sheet_key = cs.prop_result_key(row)
            except Exception:
                sheet_key = None
            out.append({"event_id": str(row.get("event_id") or ""), "market": _norm(row.get("market")),
                        "player": row.get("player"), "line": _num(row.get("line")), "side": side, "p_fair": p_fair,
                        "sim_edge": cs.sim_edge(row), "projected": _num(row.get("projected")),
                        "sheet_key": sheet_key, "commence_time": row.get("commence_time")})
    _SHEET_CACHE.clear()  # one sheet per process at a time is plenty; never grows
    _SHEET_CACHE[key] = (mtime, out)
    return out


def _sheet_candidates(rows: list[Mapping[str, Any]], sport: str, date_str: str,
                      rules: Iterable[Rule], counts: dict[str, int]) -> list[Candidate]:
    """One candidate per sheet line whose grid row is still pregame; the grid row carries the books' prices."""
    sheet_rules = [r for r in rules if r.source == "sheet" and r.sport == sport]
    if not sheet_rules:
        return []
    lines = sheet_value_rows(sport, date_str)
    if not lines:
        counts["sheet_none_for_day"] = counts.get("sheet_none_for_day", 0) + 1
        return []
    index: dict[tuple, Mapping[str, Any]] = {}
    for row in rows:
        if _norm(row.get("kind")) == "prop":
            index[(str(row.get("event_id") or ""), _norm(row.get("market")), _norm(row.get("player_name")),
                   _num(row.get("line")))] = row
    out: list[Candidate] = []
    for ln in lines:
        row = index.get((ln["event_id"], ln["market"], _norm(ln["player"]), ln["line"]))
        if row is None:
            counts["sheet_line_not_on_grid"] = counts.get("sheet_line_not_on_grid", 0) + 1
            continue
        if _game_state(row) not in ("", "pregame", "scheduled", "pre"):
            continue
        edge = ln.get("sim_edge")
        why = (f"cheat sheet Value: sim backs the {ln['side']}"
               + (f" by {edge:+.1f}%" if isinstance(edge, (int, float)) else "")
               + (f", projects {ln['projected']:g}" if ln.get("projected") is not None else ""))
        for rule in sheet_rules:
            out.append(Candidate(rule=rule, sport=sport, event_id=ln["event_id"], market=ln["market"],
                                 segment="full", side=ln["side"], line=ln["line"], p_model=ln["p_fair"],
                                 p_fair=ln["p_fair"], row=row, player=row.get("player_name") or ln["player"],
                                 home_team=row.get("home_team"), away_team=row.get("away_team"),
                                 commence_time=row.get("commence_time") or ln.get("commence_time"), why=why,
                                 extra={"sheet_key": ln.get("sheet_key"), "sheet_date": date_str}))
    return out


def _pick_id(date_str: str, c: Candidate) -> str:
    line = "" if c.line is None else f"{c.line:g}"
    return "|".join([date_str, c.sport, c.event_id, c.market, c.segment, _norm(c.player), c.side, line, c.rule.id])


def evaluate(c: Candidate, *, date_str: str, now: datetime, unit: float, counts: dict[str, int],
             level: str | None = None, cell_k: tuple[str, Mapping[str, float] | None] | None = None
             ) -> dict[str, Any] | None:
    """The pick this candidate makes at DraftKings / Fanatics, or None with the reason counted."""
    rule = c.rule
    live = rule.phase == "live"
    max_seen = LIVE_BOOK_MAX_SEEN_AGE_SECONDS if live else PREGAME_BOOK_MAX_SEEN_AGE_SECONDS
    if rule.phase == "pregame" and rule.source == "grid" and rule.raw_ev_band is not None:
        # DEFAULT-OFF PER-CELL STOP (`model_edge_off_cells`): a model-based pregame rule shows nothing for a listed cell.
        from syndicate.features.shared import model_edge_off_cells as _meoc

        if _meoc.is_off({"sport": c.sport, "market": c.market, "player_name": c.player}):
            counts["model_edge_off_cell"] = counts.get("model_edge_off_cell", 0) + 1
            return None
    book, quotes = best_book(c.row, c.side, line=c.line, max_seen_age=max_seen, books=rule.books)
    if book is None:
        counts["no_current_dk_fanatics_price"] = counts.get("no_current_dk_fanatics_price", 0) + 1
        return None
    raw_ev = (c.p_model * book["decimal"] - 1.0) * 100.0
    p_used = shrink(c.p_model, c.p_fair, rule.k)
    if rule.raw_ev_band is not None:
        lo, hi = rule.raw_ev_band
        band_ev = raw_ev if rule.band_basis == "raw" else (p_used * book["decimal"] - 1.0) * 100.0
        if band_ev < lo or (hi is not None and band_ev >= hi):
            counts["outside_proven_ev_band"] = counts.get("outside_proven_ev_band", 0) + 1
            return None
    bar = take_at_decimal(p_used, rule.min_ev_pct)
    ck_fields: dict[str, Any] = {}
    mode, table = cell_k if cell_k else ("off", None)
    if mode != "off" and rule.phase == "live" and table:
        ck = table.get(_cell_key(c))
        if ck is not None:
            from syndicate.features.shared.cell_calibration import calibrate

            p_ck = calibrate(c.p_model, c.p_fair, ck)
            bar_ck = take_at_decimal(p_ck, rule.min_ev_pct) if p_ck is not None else None
            flat_ok = bar is not None and book["decimal"] + 1e-9 >= bar
            ck_ok = bar_ck is not None and book["decimal"] + 1e-9 >= bar_ck
            if flat_ok != ck_ok:
                key = "cell_k_would_add" if ck_ok else "cell_k_would_drop"
                counts[key] = counts.get(key, 0) + 1
            ck_fields = {"cell_k_mode": mode, "cell_k": round(float(ck), 5),
                         "p_cell_k": round(p_ck, 4) if p_ck is not None else None,
                         "take_at_cell_k": decimal_to_american(bar_ck) if bar_ck else None,
                         "cell_k_take": ck_ok}
            if mode == "on" and p_ck is not None:
                p_used, bar = p_ck, bar_ck
    if bar is None or book["decimal"] + 1e-9 < bar:
        counts["price_below_take_at"] = counts.get("price_below_take_at", 0) + 1
        return None
    eff_level = level or rule.level
    # THE SHARED CELL GRADE (lane product-optimization-program; Amyn 2026-12-08 "yes to both",
    # docs/ai_context/unify_greens_design.md Part 2). `SYNDICATE_CELL_GRADE_READERS` bet_slip=off (absent): not read.
    # shadow: the pick carries the grade and what it would change. on: the grade is a CEILING on the level and its
    # reason line replaces the rule's typed-in proof.
    grade_fields, record_text = _grade_fields(rule, eff_level, counts)
    if grade_fields.get("grade_mode") == "on":
        eff_level = grade_fields.get("grade_level", eff_level)
        record_text = grade_fields.get("grade_line") or record_text
    if eff_level not in LEVEL_STAKE:
        counts["rule_dropped_by_record"] = counts.get("rule_dropped_by_record", 0) + 1
        return None
    stake = round(unit * LEVEL_STAKE[eff_level], 2)
    alt = [q for q in quotes if q["book"] != book["book"]]
    return {
        "pick_id": _pick_id(date_str, c),
        "rule_id": rule.id,
        "rules_version": RULES_VERSION,
        "level": eff_level,
        "phase": rule.phase,
        "sport": c.sport,
        "kind": rule.kind,
        "date": date_str,
        "event_id": c.event_id,
        "home_team": c.home_team,
        "away_team": c.away_team,
        "commence_time": c.commence_time,
        "market": c.market,
        "segment": c.segment,
        "player": c.player,
        "side": c.side,
        "line": book.get("line") if book.get("line") is not None else c.line,
        "book": book["book"],
        "book_label": BOOK_LABELS.get(book["book"], book["book"]),
        "price": book["price"],
        "book_seen_age_seconds": book["seen_age_seconds"],
        "other_book": ({"book": alt[0]["book"], "price": alt[0]["price"]} if alt else None),
        # DISPLAY ONLY (Amyn 2026-12-29, "Fanatics is my PRIMARY book"): every book's own quote for this exact line, so the page can
        # show the Fanatics line, price and age first. Nothing reads this to pick, price, stake or grade: the headline book, price,
        # take-at and stake above are unchanged, and it is not part of `_pick_id`.
        "quotes": [{"book": q["book"], "price": q["price"], "line": q.get("line"), "seen_age_seconds": q["seen_age_seconds"],
                    "same_line": True} for q in quotes] + _other_line_quotes(c, quotes, max_seen),
        "take_at": decimal_to_american(bar),
        "stake_units": LEVEL_STAKE[eff_level],
        "stake_dollars": stake,
        "p_model": round(c.p_model, 4),
        "p_fair": round(c.p_fair, 4),
        "p_used": round(p_used, 4),
        "gap_pp": round((c.p_model - c.p_fair) * 100.0, 2),
        "ev_at_book_pct": round(raw_ev, 2),
        "ev_after_shrink_pct": round((p_used * book["decimal"] - 1.0) * 100.0, 2),
        "why": c.why,
        "record": record_text,
        "period": c.period,
        "quote_age_seconds": c.quote_age_seconds,
        "shown_at": _now_iso(now),
        "expires_at": (_now_iso(datetime.fromtimestamp(now.timestamp() + LIVE_PICK_TTL_SECONDS, tz=timezone.utc))
                       if live else c.commence_time),
        "source": rule.source,
        **ck_fields,
        **grade_fields,
        **c.extra,
    }


# Which shared-grade row stands behind each rule: (cell_key, rule, dims). A rule absent here reads the whole cell.
GRADE_KEYS: dict[str, tuple[str, str | None, Mapping[str, Any] | None]] = {
    "L_ncaab_totals_first": ("ncaab|totals|full|live", "rail:G1_ncaab_totals_first", None),
    "L_ncaab_totals_2h": ("ncaab|totals|full|live", "rail:G1_ncaab_totals_repeat", None),
    "L_ncaaf_totals": ("ncaaf|totals|full|live", "rail:G5_ncaaf_totals_any", None),
    "P_ncaaf_ev5_8": ("ncaaf|*|full|pregame", None, {"ev_band": "ev5-8"}),
    "P_nhl_assists": ("nhl|assists|full|pregame", None, None),
    "S_sheet_value_nba": ("nba|sheet|full|pregame", "sheet:value@", None),
    "S_sheet_value_nhl": ("nhl|sheet|full|pregame", "sheet:value@", None),
    "S_sheet_value_nfl": ("nfl|sheet|full|pregame", "sheet:value@", None),
}


def grade_level(level: str, status: str | None) -> str:
    """The level the shared grade allows: PROVEN_LOSES -> shadow; full stake (`bet`) only on PROVEN_BEATS. Never raises
    a level (the rule's own record still promotes), and a paper rule stays paper."""
    if level == PAPER:
        return level
    if status == "PROVEN_LOSES":
        return SHADOW
    if level == "bet" and status != "PROVEN_BEATS":
        return "lean"
    return level


def _grade_fields(rule: "Rule", level: str, counts: dict[str, int]) -> tuple[dict[str, Any], str]:
    try:
        from syndicate.features.shared import cell_grades

        mode = cell_grades.reader_mode("bet_slip")
        if mode == "off":
            return {}, rule.record
        cell, grade_rule, dims = GRADE_KEYS.get(rule.id, (f"{rule.sport}|*|full|{rule.phase}", None, None))
        g = cell_grades.grade_for(cell, grade_rule, dims=dims)
        status = g.get("status") if g else None
        allowed = grade_level(level, status)
        fields: dict[str, Any] = {"grade_mode": mode, "grade_status": status,
                                  "grade_line": g.get("line") if g else "No current shared grade for this cell",
                                  "grade_rule": g.get("rule") if g else None}
        if allowed != level:
            fields["grade_level"] = allowed
            key = "grade_lowers_level" if mode == "on" else "grade_would_lower_level"
            counts[key] = counts.get(key, 0) + 1
        return fields, rule.record
    except Exception:  # noqa: BLE001 - never into the grid build; the rule's own text stands
        counts["grade_read_failed"] = counts.get("grade_read_failed", 0) + 1
        return {}, rule.record


def _live_rule_passes(c: Candidate, *, first: bool, counts: dict[str, int]) -> bool:
    rule = c.rule
    gap = (c.p_model - c.p_fair) * 100.0
    if rule.min_gap_pp is not None and gap < rule.min_gap_pp - 1e-6:
        counts["live_gap_below_rule"] = counts.get("live_gap_below_rule", 0) + 1
        return False
    if rule.max_quote_age_s is not None and (c.quote_age_seconds is None or c.quote_age_seconds > rule.max_quote_age_s):
        counts["live_quote_too_old"] = counts.get("live_quote_too_old", 0) + 1
        return False
    # A live pick only on a price that saw the game state the sim used (lane product-optimization-program, Amyn
    # 2026-12-08 "yes to both"; `live_green_fresh_quote`): the join's `quote_state_lead_s` must be known and <= 0.
    # Switch absent / off: not read. shadow: counted, the pick stands. on: refused.
    from syndicate.features.shared import live_green_fresh_quote as fresh_quote

    fq_mode = fresh_quote.mode()
    if fq_mode != fresh_quote.MODE_OFF and not fresh_quote.green_ok(
            c.row.get(fresh_quote.STAMP_KEY) if isinstance(c.row, Mapping) else None):
        if fq_mode == fresh_quote.MODE_ON:
            counts["live_price_older_than_state"] = counts.get("live_price_older_than_state", 0) + 1
            return False
        counts["fresh_quote_would_drop"] = counts.get("fresh_quote_would_drop", 0) + 1
    if rule.sighting == "first" and not first:
        counts["live_not_first_sighting"] = counts.get("live_not_first_sighting", 0) + 1
        return False
    if rule.sighting == "repeat":
        if first:
            counts["live_first_sighting_other_rule"] = counts.get("live_first_sighting_other_rule", 0) + 1
            return False
        if rule.from_period is not None and (c.period is None or c.period < rule.from_period):
            counts["live_before_rule_period"] = counts.get("live_before_rule_period", 0) + 1
            return False
    return True


# ------------------------------------------------------------------------------------------------------- the record


def _wilson_free_roi_ci(pnls: list[float]) -> tuple[float | None, float | None]:
    n = len(pnls)
    if n < 2:
        return None, None
    mean = sum(pnls) / n
    var = sum((x - mean) ** 2 for x in pnls) / (n - 1)
    se = math.sqrt(var / n)
    return mean - 1.96 * se, mean + 1.96 * se


def effective_level(rule: Rule, record: Mapping[str, Any] | None) -> str:
    """lean -> bet on the rule's own forward record at these books; `dropped` when it loses beyond noise."""
    if rule.level == PAPER:  # a paper rule is a reading, never a shown pick, whatever its record says
        return PAPER
    rec = (record or {}).get("rules", {}).get(rule.id) if isinstance(record, Mapping) else None
    if not isinstance(rec, Mapping):
        return rule.level
    games = int(rec.get("games") or 0)
    graded = int(rec.get("graded") or 0)
    lo, hi = _num(rec.get("roi_lo95")), _num(rec.get("roi_hi95"))
    if games >= DROP_MIN_GAMES and hi is not None and hi < 0:
        return "dropped"
    if graded >= PROMOTE_MIN_PICKS and games >= PROMOTE_MIN_GAMES and lo is not None and lo > 0:
        # A shadow rule earns `lean` (shown at half stake); `bet` then needs its record as a shown rule.
        return "lean" if rule.level == SHADOW else "bet"
    if rule.level == SHADOW and clv_promote_enabled():
        clv_lo = _num(rec.get("clv_lo95"))
        if (int(rec.get("clv_n") or 0) >= CLV_PROMOTE_MIN_PICKS
                and int(rec.get("clv_games") or 0) >= CLV_PROMOTE_MIN_GAMES
                and clv_lo is not None and clv_lo > 0):
            return "lean"
    return rule.level


def summarize(picks: Iterable[Mapping[str, Any]], results: Mapping[str, Mapping[str, Any]],
              tracks: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Per rule, per level and per sport: shown, graded, W-L-P, ROI per unit staked (95% CI, per pick), CLV."""
    tracks = tracks or {}
    groups: dict[str, dict[str, dict[str, Any]]] = {"rules": {}, "levels": {}, "sports": {}, "all": {}}

    def bucket(kind: str, key: str) -> dict[str, Any]:
        return groups[kind].setdefault(key, {"shown": 0, "graded": 0, "won": 0, "lost": 0, "push": 0, "open": 0,
                                            "events": set(), "pnl": [], "clv": [], "markout": [],
                                            "clv_by_game": {}})

    for p in picks:
        pid = str(p.get("pick_id") or "")
        res = results.get(pid) or {}
        trk = tracks.get(pid) or {}
        targets = [bucket("rules", str(p.get("rule_id"))), bucket("levels", str(p.get("level")))]
        if _norm(p.get("level")) not in (SHADOW, "paper"):  # never shown: kept out of the slip's own record
            targets += [bucket("sports", str(p.get("sport"))), bucket("all", "all")]
        outcome = _norm(res.get("result"))
        dec = american_to_decimal(p.get("price"))
        for b in targets:
            b["shown"] += 1
            if outcome in ("won", "lost", "push") and dec is not None:
                b["graded"] += 1
                b[outcome] += 1
                b["events"].add(str(p.get("event_id")))
                b["pnl"].append(dec - 1.0 if outcome == "won" else (-1.0 if outcome == "lost" else 0.0))
            else:
                b["open"] += 1
            clv = _num(trk.get("clv_pct"))
            if clv is not None:
                b["clv"].append(clv)
                b["clv_by_game"].setdefault(str(p.get("event_id")), []).append(clv)
            mo = _num(trk.get("markout_pct"))
            if mo is not None:
                b["markout"].append(mo)
    out: dict[str, Any] = {}
    clv_ci = clv_promote_enabled()
    for kind, items in groups.items():
        out[kind] = {}
        for key, b in items.items():
            lo, hi = _wilson_free_roi_ci(b["pnl"])
            n = len(b["pnl"])
            out[kind][key] = {
                "shown": b["shown"], "graded": b["graded"], "won": b["won"], "lost": b["lost"], "push": b["push"],
                "open": b["open"], "games": len(b["events"]),
                "roi_pct": round(100.0 * sum(b["pnl"]) / n, 2) if n else None,
                "roi_lo95": round(100.0 * lo, 2) if lo is not None else None,
                "roi_hi95": round(100.0 * hi, 2) if hi is not None else None,
                "clv_pct": round(sum(b["clv"]) / len(b["clv"]), 2) if b["clv"] else None,
                "clv_n": len(b["clv"]),
                "markout_pct": round(sum(b["markout"]) / len(b["markout"]), 2) if b["markout"] else None,
                "markout_n": len(b["markout"]),
            }
            if clv_ci:
                c_lo, c_hi = _clustered_mean_ci(b["clv_by_game"])
                out[kind][key].update({
                    "clv_games": len(b["clv_by_game"]),
                    "clv_lo95": round(c_lo, 2) if c_lo is not None else None,
                    "clv_hi95": round(c_hi, 2) if c_hi is not None else None,
                })
    return out


# ---------------------------------------------------------------------------------------------------- settlement


def settle_game_line(pick: Mapping[str, Any], away: float, home: float) -> str | None:
    """won / lost / push for a full-game line from the final score, or None if this pick is not a game line."""
    if _norm(pick.get("kind")) != "game":
        return None
    market, side = _norm(pick.get("market")), _norm(pick.get("side"))
    line = _num(pick.get("line"))
    if market == "totals" and line is not None and side in ("over", "under"):
        total = home + away
        if abs(total - line) < 1e-9:
            return "push"
        return "won" if (total > line) == (side == "over") else "lost"
    if market == "h2h" and side in ("home", "away"):
        if home == away:
            return "push"
        return "won" if (home > away) == (side == "home") else "lost"
    if market == "spreads" and line is not None and side in ("home", "away"):
        # The side's OWN line (the book cell's), so no frame flip: home -3.5 covers when home - away - 3.5 > 0.
        margin = (home - away) if side == "home" else (away - home)
        adj = margin + line
        if abs(adj) < 1e-9:
            return "push"
        return "won" if adj > 0 else "lost"
    return None


# ---------------------------------------------------------------------------------------------------- entry point


def record_round(grid: Any, *, sport: str, date_str: str, now: datetime | None = None,
                 env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Called once per book-grid build. Never raises. Off -> {"enabled": False} and nothing is read or written."""
    if not bet_slip_enabled(env):
        return {"enabled": False}
    try:
        return _record_round(grid, sport=_norm(sport), date_str=str(date_str).strip(),
                             now=now or datetime.now(timezone.utc), env=env)
    except Exception as exc:  # the grid is the product; this is a display + a record
        return {"enabled": True, "error": f"{type(exc).__name__}: {exc}"[:300]}


def restale_by_kind(rows: list[Mapping[str, Any]], books: Iterable[str],
                    lag_seconds: float = KIND_CAPTURE_LAG_SECONDS) -> tuple[list[Mapping[str, Any]], int]:
    """`rows` with each `books` quote that the grid marked stale ONLY for the own-capture lag made current again when it
    is within `lag_seconds` of that book's freshest quote of the same kind on the same event. Returns (rows, cells
    cleared). A changed row is a shallow copy with copied `cells` maps; every other row is passed through as is."""
    books = tuple(books)
    fresh: dict[tuple[str, str, str], float] = {}
    for row in rows:
        cells = row.get("cells") if isinstance(row.get("cells"), Mapping) else {}
        kind = _norm(row.get("kind")) or "game"
        event = str(row.get("event_id") or "")
        for book in books:
            by_side = cells.get(book) if isinstance(cells.get(book), Mapping) else {}
            for cell in by_side.values():
                seen = _num(cell.get("seen_age_seconds")) if isinstance(cell, Mapping) else None
                if seen is None:
                    continue
                key = (book, event, kind)
                if seen < fresh.get(key, float("inf")):
                    fresh[key] = seen
    out: list[Mapping[str, Any]] = []
    cleared = 0
    for row in rows:
        cells = row.get("cells") if isinstance(row.get("cells"), Mapping) else None
        if not cells:
            out.append(row)
            continue
        kind = _norm(row.get("kind")) or "game"
        event = str(row.get("event_id") or "")
        new_cells: dict[str, Any] | None = None
        for book in books:
            by_side = cells.get(book) if isinstance(cells.get(book), Mapping) else None
            if not by_side:
                continue
            for side, cell in by_side.items():
                if not (isinstance(cell, Mapping) and cell.get("stale")
                        and str(cell.get("reason") or "").startswith(_OWN_CAPTURE_REASON_PREFIX)):
                    continue
                seen = _num(cell.get("seen_age_seconds"))
                book_fresh = fresh.get((book, event, kind))
                if seen is None or book_fresh is None or seen - book_fresh > lag_seconds:
                    continue
                if new_cells is None:
                    new_cells = dict(cells)
                if new_cells[book] is by_side:
                    new_cells[book] = dict(by_side)
                new_cells[book][side] = {**cell, "stale": False, "stale_cleared": "kind_capture"}
                cleared += 1
        out.append(row if new_cells is None else {**row, "cells": new_cells})
    return out, cleared


def _record_round(grid: Any, *, sport: str, date_str: str, now: datetime,
                  env: Mapping[str, str] | None) -> dict[str, Any]:
    rows = [r for r in (grid or []) if isinstance(r, Mapping)]
    kind_cleared = None
    if _switch_on(KIND_CAPTURE_ENV, env):
        book_set = sorted({b for r in RULES if r.sport == sport for b in r.books})
        rows, kind_cleared = restale_by_kind(rows, book_set)
    rules_now = active_rules(env)
    if not any(r.sport == sport for r in rules_now):
        return {"enabled": True, "sport": sport, "skipped": "no_rule_for_sport"}
    counts: dict[str, int] = {}
    unit = unit_dollars(env)
    ck_mode = cell_k_mode(env)
    cell_k = (ck_mode, _cell_k_table(ck_mode))
    record = _read_json(record_path())
    levels = {r.id: effective_level(r, record) for r in rules_now}
    state = _read_json(state_path(sport, date_str)) or {}
    first_seen: dict[str, str] = dict(state.get("first_seen") or {})
    stamp = _now_iso(now)

    picks: list[dict[str, Any]] = []
    checked = 0
    for row in rows:
        gs = _game_state(row)
        if isinstance(row.get("live_gameline"), Mapping) or gs in ("live", "in_progress", "inprogress"):
            if gs in ("final", "post"):
                continue
            for cand, key in _live_candidates(row, sport, counts):
                checked += 1
                gap = (cand.p_model - cand.p_fair) * 100.0
                qualifies_sighting = (cand.rule.min_gap_pp is None or gap >= cand.rule.min_gap_pp - 1e-6) and (
                    cand.quote_age_seconds is not None and cand.quote_age_seconds <= (cand.rule.max_quote_age_s or 1e9))
                first = False
                if qualifies_sighting:
                    seen = first_seen.setdefault(key, stamp)
                    first = seen == stamp
                if not _live_rule_passes(cand, first=first, counts=counts):
                    continue
                pick = evaluate(cand, date_str=date_str, now=now, unit=unit, counts=counts,
                                level=levels.get(cand.rule.id), cell_k=cell_k)
                if pick:
                    picks.append(pick)
        elif gs in ("", "pregame", "scheduled", "pre"):
            for cand in _pregame_candidates(row, sport, counts):
                checked += 1
                pick = evaluate(cand, date_str=date_str, now=now, unit=unit, counts=counts,
                                level=levels.get(cand.rule.id))
                if pick:
                    picks.append(pick)
    for cand in _sheet_candidates(rows, sport, date_str, rules_now, counts):
        checked += 1
        pick = evaluate(cand, date_str=date_str, now=now, unit=unit, counts=counts, level=levels.get(cand.rule.id))
        if pick:
            picks.append(pick)

    # One pick per event x market x side x player: the higher-priority rule (list order), then the better price.
    # Shown and shadow picks are deduplicated apart, so a shadow rule can never displace a shown pick.
    order = {r.id: i for i, r in enumerate(RULES)}
    best: dict[tuple, dict[str, Any]] = {}
    for p in picks:
        hidden = p.get("level") in (SHADOW, PAPER)
        # A hidden pick is keyed by its book too, so the DK/Fanatics shadow and the BetMGM paper reading of one line
        # are both kept.
        k = (hidden, p["book"] if hidden else "", p["event_id"], p["market"], _norm(p.get("player")), p["side"])
        cur = best.get(k)
        if cur is None or (order[p["rule_id"]], -american_to_decimal(p["price"])) < (
                order[cur["rule_id"]], -american_to_decimal(cur["price"])):
            best[k] = p
    shown = [p for p in best.values() if p.get("level") not in (SHADOW, PAPER)]
    shadow = [p for p in best.values() if p.get("level") in (SHADOW, PAPER)]
    if _switch_on(PICK_GUARDS_ENV, env):
        shown = apply_pick_guards(shown, read_picks(sport, date_str), now=now, counts=counts)

    logged = _log_new_picks(sport, date_str, shown + shadow)
    tracked = _update_tracks(rows, sport, date_str, now)
    refreshed = maybe_refresh_record(now)
    state["first_seen"] = first_seen
    state["updated_at"] = stamp
    _write_json(state_path(sport, date_str), state)
    ck_counts = {k: counts.pop(k) for k in [k for k in counts if k.startswith("cell_k_")]}
    if kind_cleared is not None:
        counts["kind_capture_cells_cleared"] = kind_cleared
    _write_json(slip_path(sport, date_str), {
        "version": 1, "rules_version": RULES_VERSION, "sport": sport, "date": date_str, "generated_at": stamp,
        "picks": shown, "rows_checked": checked, "not_a_pick": counts, "shadow_picks": len(shadow),
        "cell_k": {"mode": ck_mode, "cells": len(cell_k[1] or {}), **ck_counts},
        "levels": {k: v for k, v in levels.items() if any(r.id == k and r.sport == sport for r in RULES)},
    })
    return {"enabled": True, "sport": sport, "date": date_str, "picks": len(shown), "shadow": len(shadow),
            "logged": logged,
            "checked": checked, "record_refreshed": refreshed, **tracked}


RECORD_REFRESH_SECONDS = 600


def _line_key(p: Mapping[str, Any]) -> tuple:
    line = _num(p.get("line"))
    return (str(p.get("event_id") or ""), _norm(p.get("market")), _norm(p.get("segment")), _norm(p.get("player")),
            None if line is None else round(line, 3))


def apply_pick_guards(shown: list[dict[str, Any]], logged: Iterable[Mapping[str, Any]], *, now: datetime,
                      counts: dict[str, int]) -> list[dict[str, Any]]:
    """`PICK_GUARDS_ENV`: drop pregame picks whose game has started, and picks whose opposite side was already shown.

    `logged` is the date's picks log (every pick ever shown). Shadow / paper levels in it do not count as shown. Within
    one round, the higher EV-after-shrink side is kept and its opposite is refused.
    """
    sides: dict[tuple, set[str]] = {}
    for p in logged:
        if p.get("level") in (SHADOW, PAPER):
            continue
        sides.setdefault(_line_key(p), set()).add(_norm(p.get("side")))
    kept: list[dict[str, Any]] = []
    for p in sorted(shown, key=lambda q: -(_num(q.get("ev_after_shrink_pct")) or 0.0)):
        if p.get("phase") != "live":
            start = _parse_iso(p.get("commence_time"))
            if start is not None and now >= start:
                counts["pregame_after_start"] = counts.get("pregame_after_start", 0) + 1
                continue
        key, side = _line_key(p), _norm(p.get("side"))
        if sides.get(key, set()) - {side}:
            counts["opposite_side_already_shown"] = counts.get("opposite_side_already_shown", 0) + 1
            continue
        sides.setdefault(key, set()).add(side)
        kept.append(p)
    order = {id(p): i for i, p in enumerate(shown)}
    return sorted(kept, key=lambda p: order[id(p)])


def build_record(now: datetime) -> dict[str, Any]:
    """`record.json` from every picks / track / box file on disk: the worker's grid-final and mark-out results plus
    the nightly box-score grader's. Small files (one record per pick shown), so a full rebuild is cheap."""
    root = slip_dir()
    all_picks: list[dict[str, Any]] = []
    results: dict[str, dict[str, Any]] = {}
    tracks_all: dict[str, dict[str, Any]] = {}
    dates: set[str] = set()
    for path in sorted(root.glob("picks_*_*.jsonl")):
        stem = path.name[len("picks_"):-len(".jsonl")]
        sport, _, day = stem.rpartition("_")
        dates.add(day)
        picks = read_picks(sport, day)
        tracks = _read_json(track_path(sport, day)) or {}
        box = _read_json(root / f"box_{sport}_{day}.json") or {}
        for p in picks:
            pid = str(p.get("pick_id"))
            t = tracks.get(pid) or {}
            tracks_all[pid] = t
            if t.get("result") in ("won", "lost", "push"):
                results[pid] = {"result": t["result"]}
            elif (box.get(pid) or {}).get("result"):
                results[pid] = {"result": box[pid]["result"]}
        all_picks.extend(picks)
    record = summarize(all_picks, results, tracks_all)
    if placed_enabled():
        try:
            record["placed"] = placed_summary(all_picks, results, placed_by_pick())
        except Exception as exc:  # the record must still build
            record["placed"] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    record["generated_at"] = _now_iso(now)
    record["rules_version"] = RULES_VERSION
    record["dates"] = sorted(dates)
    record["levels_now"] = {r.id: effective_level(r, record) for r in RULES}
    return record


def maybe_refresh_record(now: datetime, *, every_seconds: int = RECORD_REFRESH_SECONDS) -> bool:
    """Rebuild `record.json` at most every 10 minutes from the builds themselves, so the record is current even
    on a night the box-score grader does not run (it is then missing only props)."""
    path = record_path()
    prior = _parse_iso((_read_json(path) or {}).get("generated_at"))
    if prior is not None and 0 <= (now - prior).total_seconds() < every_seconds:
        return False
    if not any(slip_dir().glob("picks_*_*.jsonl")):
        return False
    _write_json(path, build_record(now))
    return True


def _log_new_picks(sport: str, date_str: str, shown: list[dict[str, Any]]) -> int:
    if not shown:
        return 0
    have = {str(p.get("pick_id")) for p in read_picks(sport, date_str)}
    new = [p for p in shown if p["pick_id"] not in have]
    if not new:
        return 0
    path = picks_path(sport, date_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    # BUILD STAMP (`SYNDICATE_BUILD_STAMP`, default off): which code + env logged the pick, so its grade can be
    # split at a load. Added to a COPY, so the shown pick is unchanged. Lane fleet-ops-owner, 12-08.
    from syndicate.features.shared import build_stamp

    with path.open("a", encoding="utf-8") as fh:
        for p in new:
            fh.write(json.dumps(build_stamp.apply(dict(p)), separators=(",", ":"), default=str) + "\n")
    return len(new)


def _update_tracks(rows: list[Mapping[str, Any]], sport: str, date_str: str, now: datetime) -> dict[str, int]:
    """For each logged pick: pregame close at its book, +300 s live mark-out at its book, and the grid's final."""
    picks = read_picks(sport, date_str)
    if not picks:
        return {"tracked": 0, "settled": 0}
    tracks: dict[str, dict[str, Any]] = dict(_read_json(track_path(sport, date_str)) or {})
    from syndicate.features.shared.live_gameline_score import build_final_scores_index

    finals = build_final_scores_index(rows, sport=sport)
    index: dict[tuple, Mapping[str, Any]] = {}
    for row in rows:
        index[(str(row.get("event_id") or ""), _norm(row.get("market")), _norm(row.get("player_name")),
               _num(row.get("line")))] = row
        index.setdefault((str(row.get("event_id") or ""), _norm(row.get("market")), _norm(row.get("player_name")),
                          None), row)
    changed = settled = 0
    for p in picks:
        pid = str(p.get("pick_id"))
        t = tracks.setdefault(pid, {})
        if t.get("result") in ("won", "lost", "push"):
            continue
        ev = str(p.get("event_id") or "")
        if ev in finals:
            away, home = finals[ev]
            res = settle_game_line(p, away, home)
            if res:
                t.update({"result": res, "settled_by": "grid_final", "final": [away, home],
                          "settled_at": _now_iso(now)})
                settled += 1
                changed += 1
                continue
        key = (ev, _norm(p.get("market")), _norm(p.get("player")), _num(p.get("line")))
        row = index.get(key)
        if row is None:
            continue
        q = book_quote(row, str(p.get("book")), str(p.get("side")), line=p.get("line"),
                       max_seen_age=LIVE_BOOK_MAX_SEEN_AGE_SECONDS if p.get("phase") == "live"
                       else PREGAME_BOOK_MAX_SEEN_AGE_SECONDS)
        if q is None:
            continue
        taken = american_to_decimal(p.get("price"))
        if p.get("phase") == "pregame" and _game_state(row) in ("", "pregame", "scheduled", "pre"):
            t.update({"close_price": q["price"], "close_seen_at": _now_iso(now),
                      "clv_pct": round((taken / q["decimal"] - 1.0) * 100.0, 2) if taken else None})
            changed += 1
        elif p.get("phase") == "live" and "markout_price" not in t:
            shown = _parse_iso(p.get("shown_at"))
            if shown is not None and (now - shown).total_seconds() >= MARKOUT_SECONDS:
                t.update({"markout_price": q["price"], "markout_at": _now_iso(now),
                          "markout_pct": round((taken / q["decimal"] - 1.0) * 100.0, 2) if taken else None})
                changed += 1
    if changed:
        _write_json(track_path(sport, date_str), tracks)
    return {"tracked": changed, "settled": settled}


# ------------------------------------------------------------------------------------------------- "I placed this"


def find_pick(pick_id: str) -> dict[str, Any] | None:
    """The logged pick for an id, read from its own `picks_<sport>_<date>.jsonl` (the id starts `<date>|<sport>|`).
    The placed route re-derives the bet from here and never trusts the client for market, side or line."""
    parts = str(pick_id or "").split("|")
    if len(parts) < 3:
        return None
    day, sport = parts[0].strip(), _norm(parts[1])
    if not (len(day) == 10 and day[4] == "-" and day[7] == "-") or not sport.isalpha():
        return None
    for p in read_picks(sport, day):
        if str(p.get("pick_id")) == pick_id:
            return p
    return None


def _placed_selection(p: Mapping[str, Any]) -> str:
    side = str(p.get("side") or "")
    line = p.get("line")
    if p.get("kind") == "prop" or p.get("market") == "totals":
        who = f"{p.get('player')} " if p.get("player") else ""
        mk = f" {str(p.get('market') or '').removeprefix('player_')}" if p.get("kind") == "prop" else ""
        return f"{who}{side.capitalize()} {'' if line is None else f'{line:g}'}{mk}".strip()
    team = p.get("home_team") if side == "home" else (p.get("away_team") if side == "away" else side)
    if p.get("market") == "spreads" and line is not None:
        return f"{team} {'+' if line > 0 else ''}{line:g}"
    return f"{team} moneyline"


def record_placed(pick_id: str, *, price: Any, stake_dollars: Any, book: Any = None, portfolio_id: Any = None,
                  now: datetime | None = None, ledger_path: Any = None) -> dict[str, Any]:
    """Write Amyn's placed bet into the manual-portfolio ledger. Re-placing the same pick replaces it."""
    pick = find_pick(pick_id)
    if pick is None:
        raise ValueError("unknown pick")
    dec = american_to_decimal(price)
    stake = _num(stake_dollars)
    if dec is None or stake is None or stake <= 0 or stake > 10000:
        raise ValueError("a price (American, |price| >= 100) and a stake between 0 and 10000 dollars are required")
    book = _norm(book) or str(pick.get("book"))
    if book not in BOOKS:
        raise ValueError("book must be draftkings or fanatics")
    from syndicate.features import prediction_ledger as pl

    pid = PLACED_ID_PREFIX + pick_id
    pl.delete_prediction(pid, ledger_path=ledger_path)
    shown_dec = american_to_decimal(pick.get("price"))
    snapshot = {
        "source": "bet_slip", "recommendation_id": pick_id, "pick": pick.get("side"), "line": pick.get("line"),
        "event_id": pick.get("event_id"), "game_date": pick.get("date"), "book": book,
        "player_name": pick.get("player"), "segment": pick.get("segment") or "full", "kind": pick.get("kind"),
        "rule_id": pick.get("rule_id"), "level": pick.get("level"), "commence_time": pick.get("commence_time"),
        "home_team": pick.get("home_team"), "away_team": pick.get("away_team"),
        "shown_price": pick.get("price"), "take_at": pick.get("take_at"),
        "slippage_pct": round((dec / shown_dec - 1.0) * 100.0, 2) if shown_dec else None,
        "placed_at": _now_iso(now or datetime.now(timezone.utc)),
    }
    return pl.record_prediction(
        sport=pick.get("sport"), market=pick.get("market"), selection=_placed_selection(pick), odds=int(float(price)),
        stake=round(stake, 2), model_probability=pick.get("p_used"), implied_probability=round(1.0 / dec, 4),
        edge=round((float(pick.get("p_used") or 0) * dec - 1.0) * 100.0, 2) if pick.get("p_used") else None,
        bet_type="straight", prediction_id=pid, features_snapshot=snapshot, portfolio_id=portfolio_id,
        timestamp=snapshot["placed_at"], ledger_path=ledger_path)


def undo_placed(pick_id: str, *, now: datetime | None = None, ledger_path: Any = None) -> bool:
    """Remove a placed record within PLACED_UNDO_SECONDS of placing it (a mis-tap), never later: after that the
    record is history, and /portfolio's own delete is the way."""
    rec = placed_by_pick(ledger_path=ledger_path).get(pick_id)
    if rec is None:
        return False
    at = _parse_iso((rec.get("features_snapshot") or {}).get("placed_at"))
    now = now or datetime.now(timezone.utc)
    if at is None or (now - at).total_seconds() > PLACED_UNDO_SECONDS:
        return False
    from syndicate.features import prediction_ledger as pl

    return pl.delete_prediction(PLACED_ID_PREFIX + pick_id, ledger_path=ledger_path)


def placed_by_pick(*, ledger_path: Any = None) -> dict[str, dict[str, Any]]:
    """{pick_id: the latest placed record} for every slip bet in the manual-portfolio ledger."""
    from syndicate.features import prediction_ledger as pl

    out: dict[str, dict[str, Any]] = {}
    try:
        records = pl.load_all_predictions(ledger_path=ledger_path)
    except Exception:
        return out
    for rec in records:
        rid = str(rec.get("id") or rec.get("prediction_id") or "")
        snap = rec.get("features_snapshot") if isinstance(rec.get("features_snapshot"), Mapping) else {}
        if rid.startswith(PLACED_ID_PREFIX) and snap.get("source") == "bet_slip":
            out[rid[len(PLACED_ID_PREFIX):]] = rec
    return out


def placed_summary(picks: Iterable[Mapping[str, Any]], results: Mapping[str, Mapping[str, Any]],
                   placed: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """The slip at Amyn's own prices: dollars staked and won, ROI at the placed price beside ROI at the shown price
    for the SAME bets, and slippage (placed vs shown). Promotion never reads this: a rule is judged on what it showed."""
    by_id = {str(p.get("pick_id")): p for p in picks}
    n = graded = 0
    staked = pnl = 0.0
    unit_placed: list[float] = []
    unit_shown: list[float] = []
    slips: list[float] = []
    for pid, rec in placed.items():
        p = by_id.get(pid)
        if p is None:
            continue
        n += 1
        snap = rec.get("features_snapshot") or {}
        if _num(snap.get("slippage_pct")) is not None:
            slips.append(float(snap["slippage_pct"]))
        outcome = _norm((results.get(pid) or {}).get("result"))
        dec, dec_shown, stake = american_to_decimal(rec.get("odds")), american_to_decimal(p.get("price")), _num(rec.get("stake"))
        if outcome not in ("won", "lost", "push") or dec is None or dec_shown is None or stake is None:
            continue
        graded += 1
        u = dec - 1.0 if outcome == "won" else (-1.0 if outcome == "lost" else 0.0)
        us = dec_shown - 1.0 if outcome == "won" else (-1.0 if outcome == "lost" else 0.0)
        unit_placed.append(u)
        unit_shown.append(us)
        staked += stake
        pnl += stake * u
    return {
        "placed": n, "graded": graded, "staked_dollars": round(staked, 2), "pnl_dollars": round(pnl, 2),
        "roi_pct": round(100.0 * pnl / staked, 2) if staked else None,
        "roi_unit_at_placed_pct": round(100.0 * sum(unit_placed) / len(unit_placed), 2) if unit_placed else None,
        "roi_unit_at_shown_pct": round(100.0 * sum(unit_shown) / len(unit_shown), 2) if unit_shown else None,
        "slippage_pct": round(sum(slips) / len(slips), 2) if slips else None, "slippage_n": len(slips),
    }


def bet_slip_build_line(result: Mapping[str, Any]) -> str:
    """One grep-able line per build in the refresh-worker log (print, not logger: see CLAUDE.md)."""
    keys = ("sport", "date", "picks", "shadow", "logged", "checked", "tracked", "settled", "skipped", "error")
    return "[bet_slip] BET_SLIP_BUILD " + " ".join(f"{k}={result[k]}" for k in keys if k in result)


# ------------------------------------------------------------------------------------------------------ web reader


def read_slip(dates: Iterable[str], *, now: datetime | None = None, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """What the panel shows. Web-safe: reads the worker's files, computes nothing but expiry."""
    if not bet_slip_enabled(env):
        return {"enabled": False}
    now = now or datetime.now(timezone.utc)
    picks: list[dict[str, Any]] = []
    not_a_pick: dict[str, int] = {}
    built: dict[str, str] = {}
    checked = 0
    root = slip_dir()
    sla = board_sla_seconds(env)
    model_sla = model_sla_seconds(env)
    for d in dates:
        for path in sorted(root.glob(f"slip_*_{d}.json")):
            doc = _read_json(path)
            if not isinstance(doc, Mapping):
                continue
            built[f"{doc.get('sport')}|{d}"] = str(doc.get("generated_at") or "")
            checked += int(doc.get("rows_checked") or 0)
            for k, v in (doc.get("not_a_pick") or {}).items():
                not_a_pick[k] = not_a_pick.get(k, 0) + int(v or 0)
            built_at = _parse_iso(doc.get("generated_at"))
            board_age = round((now - built_at).total_seconds(), 1) if built_at is not None else None
            for p in doc.get("picks") or []:
                exp = _parse_iso(p.get("expires_at"))
                if exp is not None and exp <= now:
                    continue
                if sla is not None and (board_age is None or board_age > sla):
                    not_a_pick["board_past_sla"] = not_a_pick.get("board_past_sla", 0) + 1
                    continue
                extra: dict[str, Any] = {}
                if model_sla is not None and "model_as_of" in p:
                    model_at = _parse_iso(p.get("model_as_of"))
                    model_age = round(max(0.0, (now - model_at).total_seconds()), 1) if model_at is not None else None
                    if model_age is None or model_age > model_sla:
                        not_a_pick["model_past_sla"] = not_a_pick.get("model_past_sla", 0) + 1
                        continue
                    extra["model_age_seconds"] = model_age
                picks.append({**p, "board_built_at": doc.get("generated_at"), "board_age_seconds": board_age, **extra})
    record = _read_json(record_path()) or {}
    rule_rec = (record.get("rules") or {}) if isinstance(record, Mapping) else {}
    placed_on = placed_enabled(env)
    placed = placed_by_pick() if placed_on and picks else {}
    for p in picks:
        p["track_record"] = rule_rec.get(p.get("rule_id"))
        rec = placed.get(str(p.get("pick_id")))
        if rec is not None:
            snap = rec.get("features_snapshot") or {}
            p["placed"] = {"price": rec.get("odds"), "stake_dollars": rec.get("stake"), "book": snap.get("book"),
                           "placed_at": snap.get("placed_at")}
    picks.sort(key=lambda p: (p.get("phase") != "live", -(p.get("ev_after_shrink_pct") or 0.0)))
    exchange = attach_exchange_prices(picks) if exchange_prices_enabled(env) and picks else None
    return {
        **({"exchange": exchange} if exchange is not None else {}),
        "enabled": True,
        "generated_at": _now_iso(now),
        "built": built,
        "picks": picks,
        "no_bet": not picks,
        "rows_checked": checked,
        "not_a_pick": not_a_pick,
        "rules": [asdict(r) | {"effective_level": effective_level(r, record)} for r in RULES],
        "record": {k: record.get(k) for k in ("generated_at", "all", "levels", "sports")} if record else None,
        "books": [BOOK_LABELS[b] for b in BOOKS],
        "placed_enabled": placed_on,
        "board_sla_seconds": sla,
        "placed_record": (record.get("placed") if placed_on and isinstance(record, Mapping) else None),
    }
