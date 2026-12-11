"""College basketball GAME-LINE projections for Layer 1 / Layer 2 (lane wncaab-module, Phase 3, 2026-11-02).

Reads the pregame sim artifact (`college_basketball/pregame_sim.py`) and prices every NCAAB / WNCAAB game
row -- moneyline, spread and total, full game and halves -- off the sim's own score histograms, through the
SAME helpers the NBA and WNBA joins use (`_projection_from_dist`, `_attach_sim_probability_edge`,
`refuse_published_certainty`). Before this, every college row read "no projection source wired".

EVERY LINE IS ITS OWN DECISION (user, 2026-10-02): no market-level withhold. A row is refused only on its
own facts, each counted by reason:
  - no pregame sim for this game (not simmed yet, or the producer refused it -- the refusal is named);
  - a segment the sim has no histogram for (a full-game mean is never stamped on a half);
  - a spread / total row with no line;
  - the game is in play (`_attach_sim_probability_edge` -> `live_edge_unavailable_reason`: the projection
    stays, the edge goes);
  - every draw on one side of the line (`refuse_published_certainty`).

MARGIN LINES ARE MARKET-ANCHORED (user 2026-11-02 "Fix + anchor"). Measured on the 2026-11-03 slate, the sim's
margins ran at ~half the market's (slope 0.51 over 109 games, correlation 0.90): spread edges had a median of
-21 points, a scale defect rather than a view. Spreads and moneylines serve the NBA logit blend
(`nba_prop_calibration.blend_with_book`) at weight SYNDICATE_COLLEGE_MARGIN_MODEL_WEIGHT (default 0.0: the
de-vigged fair itself, so no model edge). The sim's margin and raw probability stay on the row (`projected`,
`p_model_raw`). Totals are served from the sim.

THE COLLEGE FIT (2026-11-03, `college_basketball/prior_calibration.py`): the sims now start from a team prior
whose mean margin and total are refitted daily to the closing line, so the SCALE defect above is fixed at the
source and totals are no longer spread too wide. The weight stays 0 by measurement, not by default: on the
11-02/03 opener the prior's disagreement with the close carried no information about the final margin
((final - close) on (prior - close): +0.04 over 116 games).

THE JOIN. Grid rows carry the odds feed's team names; sim entries carry ESPN's. Both go through
`team_aliases.chip_join_key(league, ...)`, the registry the slate's own odds join uses. Orientation: the
slate orients a neutral-site game to the odds feed, so a row's home is the sim's home; a row whose teams
match REVERSED is refused (counted), never silently flipped.

A NON-NEUTRAL GAME THE TWO VENDORS ORIENT DIFFERENTLY (lane college-pregame-orientation, 2026-12-05). The slate
reorients only neutral-site games, and rightly: at a true home game ESPN's home is the team the sim gives home court
to. But the odds feed can still list the other order -- Saint Joseph's @ Villanova at Xfinity Mobile Arena (ESPN
401929280, neutralSite false) was "Villanova @ Saint Joseph's" in the feed, the one flipped game of 51 on the 12-05
slate -- and the ordered lookup above then refuses every row, so the board shows the market price and no model.
With SYNDICATE_COLLEGE_PREGAME_JOIN_ORIENTATION=on, a row that matches ONLY reversed gets a REVERSED VIEW of the sim
entry (`reversed_entry`): every segment's margin histogram negated (home minus away in the row's frame), totals
unchanged, names swapped. The sim's own numbers -- including which team had home court -- are not touched; only the
frame they are reported in. EXACT FIRST: a pair with a direct match never takes a view. UNKNOWN MUST NOT DEFAULT
PERMISSIVE: a dist carrying any key outside `segments` / `margin` / `total`, or a margin key that is not an integer,
gets no view (refused by name) rather than a copy that might still be in the sim's frame. ABSENT = OFF: the row is
refused exactly as before, and the coverage payload counts it (`rows_orientation_reversed_would_join`). Turning it
on adds model numbers to rows that had none, so it is a BETTING change and loads only in a betting-change window.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Iterable, Mapping

from syndicate.features.shared.probability_refusal import refuse_published_certainty
from syndicate.features.shared.prop_projections import _no_vig_over_probability
from syndicate.features.shared.timezone import central_date_from_iso
from syndicate.features.shared.wnba_game_projections import (
    _GAME_MARKET_FAMILY,
    _as_float,
    _attach_sim_probability_edge,
    _dist_segment,
    _projection_from_dist,
)

SOURCE = "college_pregame_sim"
# Grid rows name the whole game `full_game` (NCAAB, 2026-11-02) or `full` (WNCAAB); the sim names it `full`.
_SEGMENT_ALIASES = {"": "full", "full_game": "full", "game": "full", "fg": "full"}


PREGAME_ORIENTATION_ENV = "SYNDICATE_COLLEGE_PREGAME_JOIN_ORIENTATION"
REVERSED_REASON = "teams match the sim reversed: orientation differs from the slate"
_SEGMENT_KEYS = frozenset({"margin", "total"})


def pregame_orientation_enabled() -> bool:
    """ABSENT = OFF. Only an explicit on value files reversed views."""
    import os

    return str(os.environ.get(PREGAME_ORIENTATION_ENV) or "").strip().lower() in {"on", "1", "true", "yes"}


MARGIN_SCALE_ENV = "SYNDICATE_COLLEGE_PREGAME_MARGIN_SCALE"


def pregame_margin_scale() -> float:
    """THE PREGAME MARGIN IS TOO WIDE (lane college-pregame-margin-width, 2026-12-06). On 1,284 NCAAB games with Kalshi
    spread rungs (11-03..12-05) the sim's full-game margin had a mean standard deviation of 14.9 points while real margins
    scattered 12.0 around the market line, so every long-shot rung was overpriced. Compressing the histogram about its
    own mean by s, fitted on games before 11-20 (s = 0.675), lowered Brier on the 740 later games by -0.0081 [-0.0096,
    -0.0066] against s = 1 (`C:/tmp/cbbowner_bonus/kr_grade.py`); it still trails the Kalshi mid by +0.0038, so this is
    honesty in the sim's own number, not an edge. ABSENT = 1.0 = today; a value outside (0.3, 1.5] or unreadable is 1.0.
    Full-game spreads and moneylines only (the fit's population); halves and totals are untouched."""
    import os

    raw = str(os.environ.get(MARGIN_SCALE_ENV) or "").strip()
    try:
        value = float(raw) if raw else 1.0
    except ValueError:
        return 1.0
    return value if 0.3 < value <= 1.5 else 1.0


def _scaled_margin(dist: Mapping[str, Any], scale: float) -> dict[str, Any] | None:
    """The margin histogram compressed about its mean: each value v -> mean + scale * (v - mean). None if unreadable."""
    items: list[tuple[float, float]] = []
    for raw_value, raw_count in dist.items():
        try:
            value, count = float(raw_value), float(raw_count)
        except (TypeError, ValueError):
            return None
        if count > 0:
            items.append((value, count))
    total = sum(c for _, c in items)
    if total <= 0:
        return None
    mean = sum(v * c for v, c in items) / total
    out: dict[str, float] = {}
    for value, count in items:
        key = f"{mean + scale * (value - mean):.4f}"
        out[key] = out.get(key, 0.0) + count
    return out


RUNG_ROWS_ENV = "SYNDICATE_COLLEGE_RUNG_ROWS"
RUNG_SPAN_ENV = "SYNDICATE_COLLEGE_RUNG_SPAN"
RUNG_DOG_SPAN_ENV = "SYNDICATE_COLLEGE_RUNG_DOG_SPAN"
# Lane college-rung-ladder-width (2026-12-07, execution's replay of the 12-07 slate): the venues' ladders are wider
# than +-16 and two-sided. Kalshi lists BOTH clubs' "wins by over N" (the underdog's from 1.5, which is a spread line
# BELOW zero for the favourite's game) and favourite / total tails ~25 points past the main line (12-08 ladders:
# spreads 22-52 points wide, totals 42-62). At +-16 the replay left 98 Kalshi spread rungs refused
# `spread_line_orientation_mismatch` and 123 Polymarket spread + 57 Kalshi total rungs unmatched.
_RUNG_SPAN_DEFAULT = 26.0
_RUNG_DOG_SPAN_DEFAULT = 12.0
RUNG_SOURCE = "college_rung_ladder"
RUNG_EDGE_REASON = (
    "rung priced by the market-anchored sim ladder: graded at parity with Kalshi's mid (7,662 NCAAB rungs, 2026-12-06), "
    "so no edge is published"
)
_RUNG_MARKETS = {"spreads": "spreads_alt", "totals": "totals_alt"}
_ROW_IDENTITY = ("kind", "sport", "league", "event_id", "game", "home_team", "away_team", "commence_time")


def rung_rows_enabled() -> bool:
    """ABSENT = OFF (lane college-rung-rows, user 2026-12-06 "yes grab everything")."""
    import os

    return str(os.environ.get(RUNG_ROWS_ENV) or "").strip().lower() in {"on", "1", "true", "yes"}


def rung_span() -> float:
    """Points either side of the main line the ladder covers (default 26; 1..40, anything else = the default)."""
    import os

    raw = str(os.environ.get(RUNG_SPAN_ENV) or "").strip()
    try:
        value = float(raw) if raw else _RUNG_SPAN_DEFAULT
    except ValueError:
        return _RUNG_SPAN_DEFAULT
    return value if 1.0 <= value <= 40.0 else _RUNG_SPAN_DEFAULT


def rung_dog_span() -> float:
    """SPREADS ONLY: the ladder always reaches this far either side of a pick'em line (default 12; 0..30), so the
    underdog's "wins by over N" rungs exist however big the favourite is."""
    import os

    raw = str(os.environ.get(RUNG_DOG_SPAN_ENV) or "").strip()
    try:
        value = float(raw) if raw else _RUNG_DOG_SPAN_DEFAULT
    except ValueError:
        return _RUNG_DOG_SPAN_DEFAULT
    return value if 0.0 <= value <= 30.0 else _RUNG_DOG_SPAN_DEFAULT


def _books_quoting(row: Mapping[str, Any]) -> int:
    try:
        return int(row.get("books_quoting") or len(row.get("books") or ()))
    except (TypeError, ValueError):
        return 0


def add_college_rung_rows(grid: list[Any], now: Any = None) -> dict[str, Any]:
    """MODEL-ONLY ALTERNATE RUNGS (lane college-rung-rows, 2026-12-06).

    Polymarket and Kalshi list a ladder of single-line spread and total markets for every college game -- on 12-06,
    936 + 471 NCAAB and 1,208 + 781 WNCAAB spread rungs -- and the execution join keys a venue rung on
    (event_id, market, line, side, segment), so a rung with no board row at its exact line never matches. The
    sportsbooks quote 2-3 lines a game, so almost none matched. With SYNDICATE_COLLEGE_RUNG_ROWS=on this adds a
    `spreads_alt` / `totals_alt` full-game row at every half-point line within `rung_span()` of the game's MAIN line
    (the full-game row the most books quote) that the board does not already carry.

    NO BOOK QUOTE, NO EDGE. The rows carry no consensus. They are priced by the sim ANCHORED to the main line
    (`rung_anchor`, read by `_project_row`): the margin histogram is centred on the main line and compressed by
    `pregame_margin_scale()`; the total histogram is centred on the main total. Graded against 7,662 Kalshi NCAAB
    rungs (11-03..12-05) that anchored ladder reaches parity with the venue's mid at best, so every rung row's edge is
    WITHHELD by name (`RUNG_EDGE_REASON`): the rows are for matching, display and price shopping, never a sim edge.
    """
    if not rung_rows_enabled():
        return {"rung_rows": "off"}
    from datetime import datetime, timezone

    now = now or datetime.now(timezone.utc)
    span, dog_span = rung_span(), rung_dog_span()
    games: dict[tuple[Any, Any, Any], dict[str, Any]] = {}
    for row in grid:
        if not isinstance(row, Mapping) or str(row.get("kind") or "") == "prop":
            continue
        market = str(row.get("market") or "").strip().lower()
        if market not in _RUNG_MARKETS or _segment(row.get("segment")) != "full":
            continue
        line = _as_float(row.get("line"))
        if line is None:
            continue
        key = (row.get("event_id"), row.get("home_team"), row.get("away_team"))
        game = games.setdefault(key, {})
        slot = game.setdefault(market, {"lines": set(), "main": None})
        slot["lines"].add(round(line, 1))
        if slot["main"] is None or _books_quoting(row) > _books_quoting(slot["main"]):
            slot["main"] = row
    added: Counter[str] = Counter()
    skipped = 0
    new_rows: list[dict[str, Any]] = []
    for game in games.values():
        for market, slot in game.items():
            main = slot["main"]
            center = _as_float(main.get("line"))
            if center is None:
                continue
            try:
                started = datetime.fromisoformat(str(main.get("commence_time")).replace(" ", "T").replace("Z", "+00:00")) <= now
            except (TypeError, ValueError):
                started = True  # unknown start: no pregame ladder rather than one that may be live
            if started:
                skipped += 1
                continue
            lo, hi = center - span, center + span
            if market == "spreads" and dog_span > 0:  # both clubs' ladders: the line's sign is which club covers
                lo, hi = min(lo, -dog_span), max(hi, dog_span)
            for whole in range(int(lo // 1) - 1, int(hi // 1) + 2):
                rung = whole + 0.5
                if rung < lo or rung > hi or round(rung, 1) in slot["lines"]:
                    continue
                row = {k: main.get(k) for k in _ROW_IDENTITY if k in main}
                row.update(
                    market=_RUNG_MARKETS[market], segment=main.get("segment") or "full", line=rung,
                    sides=["home", "away"] if market == "spreads" else ["over", "under"],
                    consensus={}, books=[], books_quoting=0, synthetic=RUNG_SOURCE,
                    rung_anchor={"center": center, "main_line": center, "market": market},
                )
                new_rows.append(row)
                added[_RUNG_MARKETS[market]] += 1
    grid.extend(new_rows)
    return {"rung_rows": "on", "rung_span": span, "rung_rows_added": dict(added), "rung_games": len(games),
            "rung_markets_skipped_started": skipped}


SLATE_SEED_ENV = "SYNDICATE_COLLEGE_SLATE_SEED_ROWS"
SLATE_SEED_SOURCE = "college_slate_seed"


def slate_seed_enabled() -> bool:
    """ABSENT = OFF (lane college-rung-ladder-width, 2026-12-07)."""
    import os

    return str(os.environ.get(SLATE_SEED_ENV) or "").strip().lower() in {"on", "1", "true", "yes"}


def _hist_mean(dist: Any) -> float | None:
    if not isinstance(dist, Mapping):
        return None
    num = den = 0.0
    for k, v in dist.items():
        try:
            value, count = float(k), float(v)
        except (TypeError, ValueError):
            return None
        num, den = num + value * count, den + count
    return num / den if den > 0 else None


def _half_point(value: float) -> float:
    import math

    return math.floor(value) + 0.5


def add_college_slate_seed_rows(grid: list[Any], index: "CollegeGameProjectionIndex", now: Any = None) -> dict[str, Any]:
    """MODEL-ONLY ROWS FOR SLATE GAMES NO BOOK QUOTES (lane college-rung-ladder-width, 2026-12-07).

    The board grid is built from sportsbook quotes, and the books quote few college games: on 12-07 WNCAAB 2 of the
    16 the pregame sim covered, while Kalshi listed 13 (execution's census: 11 Kalshi WNCAAB events
    `event_not_on_our_board`). With SYNDICATE_COLLEGE_SLATE_SEED_ROWS=on every pregame-simmed game that has no board
    row and has not started gets a full-game h2h row plus a spreads and a totals row at the sim's own (margin-scaled)
    mean rounded to the half point; the rung ladder (`add_college_rung_rows`, its own switch) then builds around those.
    NO BOOK, NO EDGE: the rows carry no consensus, and the spreads/totals rows are priced as rungs (edge withheld by
    `RUNG_EDGE_REASON`). Event id `espn:<id>`; names are ESPN's (the venue joins resolve by club)."""
    if not slate_seed_enabled():
        return {"slate_seed_rows": "off"}
    from datetime import datetime, timezone

    from syndicate.features.shared.team_aliases import chip_join_key

    def key(name: Any) -> str:
        return chip_join_key(index.league, str(name or "")) or str(name or "").strip().lower()

    now = now or datetime.now(timezone.utc)
    on_board = set()
    for row in grid:
        if isinstance(row, Mapping) and str(row.get("kind") or "") != "prop":
            on_board.add(frozenset((key(row.get("home_team")), key(row.get("away_team")))))
    added: Counter[str] = Counter()
    skipped: Counter[str] = Counter()
    seen: set[str] = set()
    for entry in index.entries:
        if entry.event_id in seen:
            continue
        seen.add(entry.event_id)
        if entry.dist is None:
            skipped["sim_refused"] += 1
            continue
        if frozenset((key(entry.home_name), key(entry.away_name))) in on_board:
            skipped["on_board"] += 1
            continue
        try:
            start = datetime.fromisoformat(entry.start_time_utc.replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            skipped["no_start_time"] += 1
            continue
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if start <= now:
            skipped["started"] += 1
            continue
        full = _dist_segment({"dist": entry.dist}, "full") or {}
        margin, total = _hist_mean(full.get("margin")), _hist_mean(full.get("total"))
        if margin is None or total is None:
            skipped["no_full_game_histogram"] += 1
            continue
        base = {"kind": "game", "sport": entry.league, "league": entry.league, "event_id": f"espn:{entry.event_id}",
                "home_team": entry.home_name, "away_team": entry.away_name,
                "commence_time": start.strftime("%Y-%m-%d %H:%M:%S+00:00"), "segment": "full",
                "consensus": {}, "books": [], "books_quoting": 0, "synthetic": SLATE_SEED_SOURCE}
        grid.append({**base, "market": "h2h", "line": None, "sides": ["home", "away"]})
        for market, center, sides in (("spreads", _half_point(margin), ["home", "away"]),
                                      ("totals", _half_point(total), ["over", "under"])):
            grid.append({**base, "market": market, "line": center, "sides": sides,
                         "rung_anchor": {"center": center, "main_line": center, "market": market,
                                         "seed": SLATE_SEED_SOURCE}})
        added["games"] += 1
    return {"slate_seed_rows": "on", "slate_seed_games": added["games"], "slate_seed_skipped": dict(skipped)}


def _anchored_block(block: Mapping[str, Any], market: str, center: float) -> Mapping[str, Any] | None:
    """The segment's histogram centred on the main line: margin also compressed by `pregame_margin_scale()`."""
    key = "margin" if market == "spreads" else "total"
    dist = block.get(key)
    if not isinstance(dist, Mapping):
        return None
    scale = pregame_margin_scale() if key == "margin" else 1.0
    items: list[tuple[float, float]] = []
    for raw_value, raw_count in dist.items():
        try:
            value, count = float(raw_value), float(raw_count)
        except (TypeError, ValueError):
            return None
        if count > 0:
            items.append((value, count))
    total = sum(c for _, c in items)
    if total <= 0:
        return None
    mean = sum(v * c for v, c in items) / total
    out: dict[str, float] = {}
    for value, count in items:
        k = f"{center + scale * (value - mean):.4f}"
        out[k] = out.get(k, 0.0) + count
    return {**block, key: out}


def margin_model_weight() -> float:
    import os

    raw = str(os.environ.get("SYNDICATE_COLLEGE_MARGIN_MODEL_WEIGHT") or "").strip()
    try:
        return min(1.0, max(0.0, float(raw))) if raw else 0.0
    except ValueError:
        return 0.0


# COLLEGE PERIOD TOTALS SERVE THE MARKET (college-basketball owner, 2026-12-10, on evaluation's shared cell grades
# 12-10 12:45Z). `ncaab|totals|h2|pregame` grades PROVEN_LOSES: model Brier 0.2631 vs market 0.2501, skill -0.0130
# [-0.0195, -0.0065] over 726 games. Full-game totals already take the #816 calibration, which serves the market when
# its walk-forward gate fails (it has failed every day since 12-05); period totals had no calibration at all and
# were served RAW, so the board showed a sim edge on a cell measured to lose. With a league listed in
# `SYNDICATE_COLLEGE_PERIOD_TOTALS_MARKET_LEAGUES` (comma list, e.g. "ncaab"; absent / empty = off = today), a
# non-full-game total with a two-sided book price serves the de-vigged market probability (edge 0), the same
# fallback #816 uses. The projected points are unchanged. Default-off: a board/betting change for a window.
PERIOD_TOTALS_MARKET_ENV = "SYNDICATE_COLLEGE_PERIOD_TOTALS_MARKET_LEAGUES"


def period_totals_market_leagues(env: Mapping[str, str] | None = None) -> frozenset[str]:
    import os

    raw = str((os.environ if env is None else env).get(PERIOD_TOTALS_MARKET_ENV) or "")
    return frozenset(x.strip().lower() for x in raw.split(",") if x.strip())


def _served(prob: float, row: Mapping[str, Any], market: str, *, league: str | None = None,
            game_date: str | None = None, segment: str = "full") -> tuple[float, dict[str, Any]]:
    """(served probability, stamp). Margin markets blend toward the de-vigged fair; a FULL-GAME total takes the
    league's fitted per-line calibration (`#816`, `college_basketball.total_prob_calibration`) when one exists;
    everything else passes through."""
    meta: dict[str, Any] = {"p_model_raw": round(float(prob), 4)}
    if market not in {"spreads", "h2h"}:
        if market == "totals" and segment == "full" and league and game_date:
            return _served_total(prob, row, league, game_date, meta)
        if market == "totals" and segment != "full" and league and league in period_totals_market_leagues():
            fair = _no_vig_over_probability(row)
            if fair is not None and 0.0 < float(fair) < 1.0:
                meta.update(book_blend="period_totals_market", p_book=round(float(fair), 4))
                return float(fair), meta
        meta["book_blend"] = "not applied: totals served raw"
        return prob, meta
    fair = _no_vig_over_probability(row)
    if fair is None or not (0.0 < float(fair) < 1.0):
        meta["book_blend"] = "no two-sided book price for this line"
        return prob, meta
    from syndicate.features.shared.nba_prop_calibration import blend_with_book

    weight = margin_model_weight()
    meta.update(book_blend="applied", book_blend_w=weight, p_book=round(float(fair), 4),
                book_blend_basis="college margin: prior calibrated daily; no information beyond the close (+0.04, 116 games, 2026-11-03)")
    return blend_with_book(float(prob), float(fair), weight), meta


def _served_total(prob: float, row: Mapping[str, Any], league: str, game_date: str,
                  meta: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    """#816 (lane ncaab-total-overprojection; user "Spread + level"): a full-game total's P(over) is the line's market
    probability plus the league's fitted pregame level plus the fitted share of the sim's disagreement with it.
    Measured 11-02..11-16 (621 NCAAB games): the sim's distance from the close carried no information (slope 0.017 +-
    0.129) and finals landed 2.2 under the close; walk-forward Brier market 0.2500, raw 0.2798, calibrated 0.2407.
    No fit, no two-sided price, or the switch off: served raw, by name, as before."""
    from datetime import date as _date

    from syndicate.features.college_basketball import total_prob_calibration as tpc

    try:
        cal = tpc.calibration_for(league, "pregame", _date.fromisoformat(str(game_date)))
    except Exception as exc:  # noqa: BLE001 -- the board must still build
        meta["book_blend"] = f"not applied: totals served raw (total calibration unreadable: {type(exc).__name__})"
        return prob, meta
    if cal is None:
        meta["book_blend"] = "not applied: totals served raw (no total calibration in force)"
        return prob, meta
    fair = _no_vig_over_probability(row)
    if fair is None or not (0.0 < float(fair) < 1.0):
        meta["book_blend"] = "not applied: totals served raw (no two-sided book price for this line)"
        return prob, meta
    served = cal.apply(float(prob), float(fair))
    meta.update(book_blend="total_calibration", p_book=round(float(fair), 4), total_calibration=cal.stamp())
    return served, meta


def _segment(value: Any) -> str:
    text = str(value or "").strip().lower()
    return _SEGMENT_ALIASES.get(text, text)


@dataclass
class CollegeGameEntry:
    league: str
    slate_date: str
    event_id: str
    home_key: str
    away_key: str
    home_name: str
    away_name: str
    dist: Mapping[str, Any] | None = None
    sims: Any = None
    refused: str | None = None
    orientation_reversed: bool = False
    start_time_utc: str = ""  # the slate's tip time (read by the slate seed rows only)


def _reversed_dist(dist: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """The sim's histograms in the other frame: margin keys negated, totals unchanged. (None, reason) on any key
    this function cannot restate exactly."""
    extra = sorted(str(k) for k in dist if k != "segments")
    if extra:
        return None, f"dist key not restatable: {extra[0]}"
    segments = dist.get("segments")
    if not isinstance(segments, Mapping):
        return None, "dist has no segments"
    out: dict[str, Any] = {}
    for name, block in segments.items():
        if not isinstance(block, Mapping):
            return None, f"segment {name} is not a histogram block"
        unknown = sorted(str(k) for k in block if k not in _SEGMENT_KEYS)
        if unknown:
            return None, f"segment {name} key not restatable: {unknown[0]}"
        new_block: dict[str, Any] = {}
        if "total" in block:
            new_block["total"] = block["total"]
        if "margin" in block:
            margin = block["margin"]
            if not isinstance(margin, Mapping):
                return None, f"segment {name} margin is not a histogram"
            flipped: dict[str, Any] = {}
            for key, count in margin.items():
                try:
                    value = int(str(key))
                except ValueError:
                    return None, f"segment {name} margin key not an integer: {key}"
                if str(value) != str(key).strip().lstrip("+"):
                    return None, f"segment {name} margin key not an integer: {key}"
                flipped[str(-value)] = count
            new_block["margin"] = flipped
        out[str(name)] = new_block
    return {"segments": out}, None


def reversed_entry(entry: CollegeGameEntry) -> tuple[CollegeGameEntry | None, str | None]:
    """The entry restated with home and away exchanged. A refused sim (no dist) stays refused, in either frame."""
    dist = None
    if entry.dist is not None:
        dist, reason = _reversed_dist(entry.dist)
        if dist is None:
            return None, f"reversed view refused: {reason}"
    return CollegeGameEntry(
        league=entry.league, slate_date=entry.slate_date, event_id=entry.event_id,
        home_key=entry.away_key, away_key=entry.home_key, home_name=entry.away_name, away_name=entry.home_name,
        dist=dist, sims=entry.sims, refused=entry.refused, orientation_reversed=True,
    ), None


@dataclass
class CollegeGameProjectionIndex:
    league: str
    entries: list[CollegeGameEntry] = field(default_factory=list)
    source_files: list[str] = field(default_factory=list)

    @property
    def games(self) -> int:
        return len(self.entries)

    @property
    def games_with_dist(self) -> int:
        return sum(1 for e in self.entries if e.dist is not None)

    def lookup(self, home: Any, away: Any, commence_time: Any = None) -> tuple[CollegeGameEntry | None, str | None]:
        """(entry, None) on a match; (None, reason) otherwise."""
        from syndicate.features.shared.team_aliases import chip_join_key

        h = chip_join_key(self.league, str(home or "")) or str(home or "").strip().lower()
        a = chip_join_key(self.league, str(away or "")) or str(away or "").strip().lower()
        central = central_date_from_iso(commence_time) if commence_time else None
        day = central.isoformat() if central is not None else None
        same = [e for e in self.entries if (e.home_key, e.away_key) == (h, a) and (day is None or e.slate_date == day)]
        if same:
            return same[-1], None
        flipped = [e for e in self.entries if (e.home_key, e.away_key) == (a, h) and (day is None or e.slate_date == day)]
        if flipped:
            if not pregame_orientation_enabled():
                return None, REVERSED_REASON
            return reversed_entry(flipped[-1])
        return None, f"no {self.league} pregame sim for this game"


def window_dates(selected_date: str) -> list[str]:
    day = date.fromisoformat(selected_date)
    return [(day + timedelta(days=offset)).isoformat() for offset in (-1, 0, 1)]


def load_college_game_projections(selected_date: str, league: str) -> CollegeGameProjectionIndex:
    from syndicate.features.college_basketball.pregame_sim import artifact_path, read_pregame_sims

    index = CollegeGameProjectionIndex(league=league)
    for day in window_dates(selected_date):
        payload = read_pregame_sims(day, league)
        if not payload:
            continue
        index.source_files.append(str(artifact_path(day, league)))
        for event_id, game in (payload.get("games") or {}).items():
            home, away = game.get("home") or {}, game.get("away") or {}
            index.entries.append(CollegeGameEntry(
                league=league, slate_date=day, event_id=str(event_id),
                home_key=str(home.get("key") or ""), away_key=str(away.get("key") or ""),
                home_name=str(home.get("name") or ""), away_name=str(away.get("name") or ""),
                dist=game.get("dist") if isinstance(game.get("dist"), Mapping) else None,
                sims=game.get("sims_run"), refused=game.get("refused"),
                start_time_utc=str(game.get("start_time_utc") or ""),
            ))
    return index


def _project_row(row: Mapping[str, Any], market: str, segment: str, entry: CollegeGameEntry) -> tuple[dict[str, Any] | None, str | None]:
    if entry.dist is None:
        return None, f"pregame sim refused this game: {entry.refused or 'no distribution'}"
    block = _dist_segment({"dist": entry.dist}, segment)
    if block is None:
        return None, f"no sim histogram for segment {segment}"
    anchor = row.get("rung_anchor") if isinstance(row.get("rung_anchor"), Mapping) else None
    if anchor is not None:
        center = _as_float(anchor.get("center"))
        anchored = _anchored_block(block, market, center) if center is not None and market in {"spreads", "totals"} else None
        if anchored is None:
            return None, "rung row: no anchored histogram"
        projection = _projection_from_dist(row, market, anchored, segment=segment, sims=entry.sims)
        if projection is None:
            return None, f"rung row: sim histogram has no {market} distribution"
        projection.update(source=SOURCE, basis=f"{projection.get('basis')}/anchored_to_main_line",
                          rung_anchor=dict(anchor), margin_scale=pregame_margin_scale() if market == "spreads" else None)
        projection["edge_vs_market_pct"] = None
        projection["edge_unavailable_reason"] = RUNG_EDGE_REASON
        return projection, None
    scale, scaled_applied = pregame_margin_scale(), False
    if scale != 1.0 and segment == "full" and market in {"spreads", "h2h"} and isinstance(block.get("margin"), Mapping):
        scaled = _scaled_margin(block["margin"], scale)
        if scaled is not None:
            block, scaled_applied = {**block, "margin": scaled}, True
    if market in {"spreads", "totals"} and _as_float(row.get("line")) is None:
        return None, "row has no line to price"
    projection = _projection_from_dist(row, market, block, segment=segment, sims=entry.sims)
    if projection is None:
        return None, f"sim histogram for segment {segment} has no {market} distribution"
    projection["source"] = SOURCE
    if scaled_applied:
        projection["margin_scale"] = scale
    prob = projection.get("model_prob_over")
    if market == "h2h":
        # PRICED, like NBA's moneyline (every line is its own decision).
        projection.pop("edge_vs_market_pct", None)
        projection.pop("edge_unavailable_reason", None)
        projection.pop("market_fair_prob_over", None)
    if prob is not None:
        prob, meta = _served(prob, row, market, league=entry.league, game_date=entry.slate_date, segment=segment)
        projection.update(meta)
        _attach_sim_probability_edge(projection, row=row, model_prob=prob)
    return projection, None


def _fill_edge_reason(projection: dict[str, Any]) -> None:
    if projection.get("edge_vs_market_pct") is None and not projection.get("edge_unavailable_reason"):
        reason = projection.get("probability_unavailable_reason")
        projection["edge_unavailable_reason"] = (
            f"no probability to price: {reason}" if reason else "this projection carries no probability, so no edge was priced"
        )


TEAM_TOTAL_ROWS_ENV = "SYNDICATE_COLLEGE_TEAM_TOTAL_ROWS"
TEAM_TOTAL_SOURCE = "college_team_total_rows"
TEAM_TOTAL_SPAN_ENV = "SYNDICATE_COLLEGE_TEAM_TOTAL_SPAN"
_TEAM_TOTAL_SPAN_DEFAULT = 6.0
TEAM_TOTAL_P_BAND = (0.02, 0.98)
TEAM_TOTAL_MIN_SD = 4.0
TEAM_TOTAL_EDGE_REASON = (
    "college team total centred on the game's own main total and spread split per team (market-implied mean), "
    "spread from the pregame sim: no independent model view of the mean, so no edge is published"
)


def team_total_rows_enabled() -> bool:
    """ABSENT = OFF (lane college-team-total-rows, 2026-12-08)."""
    import os

    return str(os.environ.get(TEAM_TOTAL_ROWS_ENV) or "").strip().lower() in {"on", "1", "true", "yes"}


def team_total_span() -> float:
    """Points either side of the club's mean the ladder reaches (default 6: ~13 lines a club; 12-08 replay at 2.5 sd
    was ~89 rows / 83 KB a game, 6.7 MB on an 81-game NCAAB slate). Bounds 1..30; anything else is the default."""
    import os

    try:
        value = float(str(os.environ.get(TEAM_TOTAL_SPAN_ENV) or "").strip())
    except ValueError:
        return _TEAM_TOTAL_SPAN_DEFAULT
    return value if 1.0 <= value <= 30.0 else _TEAM_TOTAL_SPAN_DEFAULT


def _hist_var(dist: Any) -> float | None:
    mean = _hist_mean(dist)
    if mean is None:
        return None
    num = den = 0.0
    for k, v in dist.items():
        value, count = float(k), float(v)
        num, den = num + count * (value - mean) ** 2, den + count
    return num / den if den > 0 else None


def add_college_team_total_rows(grid: list[Any], index: "CollegeGameProjectionIndex", now: Any = None) -> dict[str, Any]:
    """MODEL-ONLY COLLEGE TEAM-TOTAL ROWS (lane college-team-total-rows, 2026-12-08). ABSENT = OFF.

    Polymarket lists NCAAB team totals (`tsc:tt`, 258 unmatched on execution's 12-08 census) and no book we read
    quotes one, so the board had no row for them. With SYNDICATE_COLLEGE_TEAM_TOTAL_ROWS=on every PREGAME, FULL-GAME
    college game with a main total T and main spread M (the most-quoted full-game rows, slate seed rows included)
    gets one `team_totals` row per club per half-point line within `team_total_span()` points (default 6) of the
    club's mean: home (T + M) / 2,
    away (T - M) / 2 (M is the home margin the spread line prices at even). The sd is the pregame sim's own:
    var(team) = (var(total) + var(margin)) / 4 (the two clubs taken as equally variable), floored at 4 points.
    Priced normal, P(over) kept inside [0.02, 0.98]. NO EDGE: the mean is the books' own lines split per team.
    Shape as NBA's (`nba_team_total_rows`): kind game, market team_totals, segment full, `team` spelled exactly as
    `home_team` / `away_team`, sides over/under, one empty `best` slot per side for the venue fan-in."""
    if not team_total_rows_enabled():
        return {"team_total_rows": "off"}
    import math
    from datetime import datetime, timezone

    now = now or datetime.now(timezone.utc)
    span = team_total_span()
    tally: Counter[str] = Counter()
    mains: dict[tuple[Any, Any, Any], dict[str, Mapping[str, Any]]] = {}
    for row in grid:
        if not isinstance(row, Mapping) or str(row.get("kind") or "") != "game" or _segment(row.get("segment")) != "full":
            continue
        market = str(row.get("market") or "").strip().lower()
        if market not in {"spreads", "totals"} or row.get("synthetic") == RUNG_SOURCE or _as_float(row.get("line")) is None:
            continue
        slot = mains.setdefault((row.get("event_id"), row.get("home_team"), row.get("away_team")), {})
        if market not in slot or _books_quoting(row) > _books_quoting(slot[market]):
            slot[market] = row
    existing = {(r.get("event_id"), str(r.get("team") or "").lower(), r.get("line"))
                for r in grid if isinstance(r, Mapping) and str(r.get("market") or "") == "team_totals"}
    new_rows: list[dict[str, Any]] = []
    for (event_id, home, away), slot in mains.items():
        if "spreads" not in slot or "totals" not in slot:
            tally["no_main_lines"] += 1
            continue
        game = slot["totals"]
        try:
            started = datetime.fromisoformat(str(game.get("commence_time")).replace(" ", "T").replace("Z", "+00:00")) <= now
        except (TypeError, ValueError):
            started = True
        if started:
            tally["started"] += 1
            continue
        entry, _reason = index.lookup(home, away, game.get("commence_time"))
        full = _dist_segment({"dist": entry.dist}, "full") if entry is not None and entry.dist is not None else None
        var_t, var_m = (_hist_var(full.get("total")), _hist_var(full.get("margin"))) if full else (None, None)
        if var_t is None or var_m is None:
            tally["no_sim_spread"] += 1
            continue
        sd = max(TEAM_TOTAL_MIN_SD, math.sqrt(max(0.0, (var_t + var_m) / 4.0)))
        total, margin = float(game["line"]), float(slot["spreads"]["line"])
        base = {k: game.get(k) for k in ("sport", "league", "event_id", "home_team", "away_team", "commence_time") if k in game}
        base.update(kind="game", market="team_totals", segment="full", sides=["over", "under"], consensus={}, books=[],
                    books_quoting=0, synthetic=TEAM_TOTAL_SOURCE)
        for team, mean in ((home, (total + margin) / 2.0), (away, (total - margin) / 2.0)):
            for whole in range(math.floor(mean - span) - 1, math.ceil(mean + span) + 1):
                line = whole + 0.5
                if abs(line - mean) > span:
                    continue
                if (event_id, str(team or "").lower(), line) in existing:
                    continue
                p_over = 0.5 * math.erfc((line - mean) / (sd * math.sqrt(2.0)))
                if not (TEAM_TOTAL_P_BAND[0] <= p_over <= TEAM_TOTAL_P_BAND[1]):
                    continue
                projection = {"source": TEAM_TOTAL_SOURCE, "basis": "main_lines_split/sim_sd/normal", "side": "over",
                              "projected": round(mean, 2), "model_prob_over": round(p_over, 4), "team_mean": round(mean, 2),
                              "team_sd": round(sd, 2), "market_fair_prob_over": None, "edge_vs_market_pct": None,
                              "edge_unavailable_reason": TEAM_TOTAL_EDGE_REASON}
                new_rows.append({**base, "team": team, "line": line, "best": {"over": {}, "under": {}},
                                 "projection": refuse_published_certainty(projection)})
                tally["rows"] += 1
        tally["games"] += 1
    grid.extend(new_rows)
    return {"team_total_rows": "on", "team_total_span": span, "team_total_rows_added": tally.pop("rows", 0),
            "team_total_games": tally.pop("games", 0), "team_total_skipped": dict(tally)}


def attach_college_game_projections(grid: Iterable[Mapping[str, Any]], index: CollegeGameProjectionIndex,
                                    now: Any = None) -> dict[str, Any]:
    """Stamp `projection` onto college game rows. Returns the coverage payload board enrichment reports."""
    seed_coverage = (add_college_slate_seed_rows(grid, index, now) if isinstance(grid, list)
                     else {"slate_seed_rows": "grid_not_a_list"})
    rung_coverage = add_college_rung_rows(grid, now) if isinstance(grid, list) else {"rung_rows": "grid_not_a_list"}
    considered = attached = with_probability = with_edge = unmatched = period_rows = unsupported = 0
    reversed_joined = reversed_would_join = 0
    refused: Counter[str] = Counter()
    for row in grid:
        if str(row.get("kind") or "") == "prop":
            continue
        raw_market = str(row.get("market") or "").strip().lower()
        market = _GAME_MARKET_FAMILY.get(raw_market)
        considered += 1
        if market is None:
            unsupported += 1
            refused[f"market not modelled: {raw_market or '?'}"] += 1
            continue
        entry, reason = index.lookup(row.get("home_team"), row.get("away_team"), row.get("commence_time"))
        if entry is None:
            unmatched += 1
            refused[reason or "no match"] += 1
            reversed_would_join += reason == REVERSED_REASON
            continue
        segment = _segment(row.get("segment"))
        projection, reason = _project_row(row, market, segment, entry)
        if projection is None:
            refused[reason or "unknown"] += 1
            continue
        line, projected = _as_float(row.get("line")), _as_float(projection.get("projected"))
        if line is not None and projected is not None and market != "h2h":
            projection["edge_vs_line"] = round(projected - line, 3)
        _fill_edge_reason(projection)
        if entry.orientation_reversed:
            projection["orientation_reversed"] = True
            reversed_joined += 1
        row["projection"] = refuse_published_certainty(projection)  # type: ignore[index]
        attached += 1
        period_rows += segment != "full"
        with_probability += row["projection"].get("model_prob_over") is not None  # type: ignore[index]
        with_edge += row["projection"].get("edge_vs_market_pct") is not None  # type: ignore[index]
    team_total_coverage = (add_college_team_total_rows(grid, index, now) if isinstance(grid, list)
                           else {"team_total_rows": "grid_not_a_list"})
    return {
        "supported": True,
        "source": SOURCE,
        "rows_considered": considered,
        "rows_with_projection": attached,
        "rows_with_probability": with_probability,
        "rows_with_edge": with_edge,
        "unmatched_game_rows": unmatched,
        "unsupported_market_rows": unsupported,
        "unprojected_by_reason": dict(sorted(refused.items())),
        "period_rows_priced": period_rows,
        **rung_coverage,
        **seed_coverage,
        **team_total_coverage,
        "pregame_join_orientation": "on" if pregame_orientation_enabled() else "off",
        "rows_orientation_reversed_joined": reversed_joined,
        "rows_orientation_reversed_would_join": reversed_would_join,
        "games_in_index": index.games,
        "games_with_sim_distribution": index.games_with_dist,
        "source_artifacts": index.source_files,
    }
