"""hockeysim's pregame predictions joined onto the NHL Layer 1 board.

WHY THIS EXISTS. NHL Layer 1 reported `no_projection_source_for_sport` and the
Proj/Edge columns stayed dead, while `predictions_<date>.csv` was being written
and published the whole time -- verified on production 2026-09-26, HTTP200,
14 games carrying `p_home_ml`, `model_total`, `model_spread` and puckline
probabilities. `_attach_projections_by_sport` simply had no `nhl` branch, so the
default arm returned `{"supported": False}`. This was a JOIN that was never
wired, not a missing sim, and prices with no model are an odds screen rather
than a betting board.

WHY IT IS NOT `ncaaf_game_projections` WITH A SPORT ARGUMENT -- the same rule
that module states for itself. It hardcodes `source: "ncaaf_smartsim2"`, and its
caveats describe a football margin model measured against the closing line.
Reusing it would stamp NHL rows with another sport's provenance, which
`learnings.md` 2026-08-21 makes FORBIDDEN: a value published under a name that
describes a different quantity. The genuinely generic pieces ARE shared and not
copied -- `_no_vig_over_probability`, `live_edge_unavailable_reason` and
`refuse_published_certainty` are imported.

THE CENTRAL RULE HERE: A PROJECTION IS LINE-INDEPENDENT, A PROBABILITY IS NOT.

`model_total` (6.7993) and `model_spread` (the home margin) are the model's view
of the game and stay true whatever number a book hangs. `p_over` is the
probability of going over ONE SPECIFIC NUMBER -- `totals_line_used` -- and
against a board row at any other line it answers a different question. So every
matched game publishes a projection, and a probability is published only where
the model priced that exact line. Everything else is projection-only with the
refusal named: shown on the board, NOT priced. That is the posture WNBA's live
tier and NFL already take.

THE ZERO THAT MUST NEVER BE PUBLISHED. When hockeysim runs with no market
available it writes `anchor_state=no_market`, leaves `totals_line_used` empty,
and writes `p_over = p_under = p_push_total = 0.0`. Those zeros are MISSING
VALUES WEARING A NUMBER'S CLOTHES. Measured across four dates:

    2026-09-26  14 games   anchored  0/14    p_over != 0   0/14
    2026-09-25   4 games   anchored  4/4     p_over != 0   4/4
    2026-09-24  11 games   anchored 11/11    p_over != 0  11/11
    2026-09-23   4 games   anchored  2/4     p_over != 0   2/4   <- MIXED IN ONE FILE

So the refusal is per-GAME and conditional, never a per-file or hardcoded
switch. Publishing `p_over = 0.0` would tell the board the under is a certainty
and hand `edge_vs_market_pct` a fabricated edge on every totals row of a
14-game slate.

ONLY ONE PUCKLINE IS PRICED. `p_home_pl_-1.5` and `p_away_pl_+1.5` are exact
complements (0.18635 / 0.81365 on 2026-09-26) -- the same bet stated twice, not
two lines. P(home covers +1.5) needs the probability of losing by exactly one
goal, which this artifact does not carry. So a puckline probability is published
on the home -1.5 / away +1.5 market and nowhere else; the projected margin still
goes out on every spread row.

THE ROW'S `line` IS THE AWAY TEAM'S POINT, NOT THE HOME TEAM'S
`[2026-10-15, lane nhl-puckline-orientation]`. `book_grid._canonical_line`
(`#262`) states every spreads row from the away side, so home -1.5 / away +1.5
arrives as `line = +1.5`, and `line = -1.5` is the OTHER market, away -1.5 /
home +1.5. This module used to match `line == -1.5`, which put P(home -1.5) on
the away -1.5 market framed on home: the board then served P(home -1.5) on home
+1.5 and its complement P(away +1.5) on away -1.5. Measured by lane
`sim-gap-ev-study` on 42 rows over 21 games (09-30..10-14), all of them
away-favoured: sim(away -1.5) 0.764 against the sim's OWN away moneyline 0.543,
higher in 21 of 21 games -- impossible, since winning by two implies winning.
The market hockeysim actually prices was refused on every game. Every other
spreads producer prices "home covers when margin > L" in this frame; this was
the only one that hard-coded a line.

SKILL IS UNMEASURED, AND THAT IS SAID RATHER THAN IMPLIED. Unlike NCAAF's model,
which is measured as LOSING to the close, hockeysim has no powered market
backtest -- it is an EV/Poisson approximation per period and the sample is
n=14-15 games. `model_skill` therefore reports "unmeasured", which is a third
value beside good and bad, and a reader must not infer either.

THE LIVE RULE IS THE SHARED ONE, and this module adds nothing to it.
`live_edge_unavailable_reason` (`#340`) alone decides whether a row may carry an
edge. A per-sport belt lived here briefly on 2026-09-26, reading `commence_time`
off the row, because NHL GAME STATE WAS WRONG: the board reported `pregame`
fifteen hours after puck drop, so the shared guard could not fire and this join
published `edge_vs_market_pct +54.83` against a settled market quoting
+800/-750. The state defect was fixed in `0c9b6329`, and the belt was REMOVED
only after the shared guard was MEASURED doing the job by itself -- 18:33Z that
day, a finished 2026-09-25 slate read `states={'final': 4}` and
`live_edge_unavailable_reason` returned "game is final" for 23 of 23 rows, while
that day's 8 genuinely pregame games correctly still allowed an edge.

If NHL state ever regresses, the edges come back wrong HERE. The guard to fix is
the state join, not this file.
"""

from __future__ import annotations

import csv
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from syndicate.features.shared.probability_refusal import refuse_published_certainty
from syndicate.features.shared.timezone import central_date_from_iso

_LOGGER = logging.getLogger(__name__)

SOURCE = "nhl_hockeysim"

PUCKLINE = 1.5

# ANY-LINE PRICING `[2026-12-02, todo #751, lane nhl-any-line-pricing]`. hockeysim's predictions now
# carry the served run's SETTLED total-goals and home-margin distributions (`settled_total_pmf`,
# `settled_margin_pmf`). With this switch on, a totals or spreads row at a number the model did not
# price directly is priced from them: P(total > L) and P(home margin > L), the same draws and the same
# strict-inequality convention as the published `p_over` / `p_home_pl_-1.5` (which stay the number
# served at their own line). ABSENT = OFF: pricing more lines changes which NHL lines the model can bet,
# so it is a betting change and loads only in a window. Off is byte-identical to the pre-switch join.
ENV_ANY_LINE = "SYNDICATE_NHL_ANY_LINE_PRICING"


def any_line_pricing_enabled() -> bool:
    return str(os.environ.get(ENV_ANY_LINE) or "").strip().lower() in {"1", "on", "true", "yes"}


def _parse_pmf(value: Any) -> dict[int, float] | None:
    """`{"5": 0.12, ...}` -> {5: 0.12}; None for a missing, malformed or non-normalised column."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        raw = json.loads(text)
        pmf = {int(k): float(v) for k, v in dict(raw).items()}
    except (TypeError, ValueError):
        return None
    if not pmf or any(v < 0.0 or v != v for v in pmf.values()) or abs(sum(pmf.values()) - 1.0) > 1e-6:
        return None
    return pmf


# PERIOD LINES, DISPLAY ONLY `[2026-12-04, lane nhl-period-lines, user "Approved on all"]`. When the
# predictions file carries `period_pmfs` (hockeysim, behind SYNDICATE_NHL_PERIOD_PMFS), a P1-P3 h2h /
# spreads / totals row gets the model's number for THAT period, read off the period's own total and
# home-margin distributions. It is published as `display_prob_over`, NOT `model_prob_over`, with the edge
# refused by name: period skill is unmeasured, every downstream ranker and the money path read
# `model_prob_over`, and turning a period price into a bet is a betting change (a graded forward window
# first, then a window and the user's LOAD YES). Without the column nothing changes: the row is skipped and
# counted in `rows_non_full_segment` exactly as before, and the payload carries no new key.
PERIOD_SEGMENTS = ("p1", "p2", "p3")
REASON_PERIOD_DISPLAY_ONLY = "nhl_period_display_only"


def _parse_period_pmfs(value: Any) -> dict[str, dict[str, dict[int, float]]] | None:
    """`{"p1": {"total": {...}, "margin": {...}}, ...}` -> parsed pmfs; None if any part is malformed."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        raw = json.loads(text)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    out: dict[str, dict[str, dict[int, float]]] = {}
    for seg in PERIOD_SEGMENTS:
        parts = raw.get(seg)
        if not isinstance(parts, dict):
            return None
        total = _parse_pmf(json.dumps(parts.get("total") or {}))
        margin = _parse_pmf(json.dumps(parts.get("margin") or {}))
        if total is None or margin is None:
            return None
        out[seg] = {"total": total, "margin": margin}
    return out


def _parse_team_goal_pmfs(value: Any) -> dict[str, Any] | None:
    """`{"home": pmf, "away": pmf, "reg": {"home","tie","away"}}` (hockeysim, SYNDICATE_NHL_TEAM_GOAL_PMFS) -> parsed;
    None if any part is malformed. Lane nhl-period-lines, 2026-12-07: the input for team-total and regulation rows."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        raw = json.loads(text)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    home = _parse_pmf(json.dumps(raw.get("home") or {}))
    away = _parse_pmf(json.dumps(raw.get("away") or {}))
    reg = raw.get("reg")
    if home is None or away is None or not isinstance(reg, dict):
        return None
    try:
        reg3 = {k: float(reg[k]) for k in ("home", "tie", "away")}
    except (KeyError, TypeError, ValueError):
        return None
    if any(v < 0.0 or v != v for v in reg3.values()) or abs(sum(reg3.values()) - 1.0) > 1e-6:
        return None
    return {"home": home, "away": away, "reg": reg3}


def _tail_above(pmf: dict[int, float], line: float) -> float:
    """P(X > line), strict -- an integer line's push mass is on neither side, as for `p_over`."""
    return float(sum(p for k, p in pmf.items() if k > line))


def _as_float(value: Any) -> float | None:
    try:
        if value is None or str(value).strip() == "":
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _norm_team(name: Any) -> str:
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


def _skill_note() -> dict[str, Any]:
    """NOT a disclaimer -- the honest state of the evidence.

    "Unmeasured" is a third value beside good and bad. hockeysim's market
    backtest is unpowered (n=14-15), so a claim in either direction would be
    invented.
    """
    return {
        "state": "unmeasured",
        "note": (
            "hockeysim has no powered market backtest (EV/Poisson per period, n=14-15 games); "
            "this projection is neither validated nor disproven against the close"
        ),
    }


@dataclass
class NhlGameProjectionEntry:
    home: str
    away: str
    p_home_ml: float | None
    model_total: float | None
    model_spread: float | None
    p_home_pl_minus_1_5: float | None
    p_over: float | None
    totals_line_used: float | None
    anchor_state: str
    orientation_flipped: bool = False
    # In hockeysim's frame as read; `oriented` restates the margin in the board's frame.
    total_pmf: dict[int, float] | None = None
    margin_pmf: dict[int, float] | None = None
    # Lane nhl-period-lines: {"p1": {"total": pmf, "margin": pmf}, ...}; margin is home - away in the period.
    period_pmfs: dict[str, dict[str, dict[int, float]]] | None = None
    # Lane nhl-period-lines 12-07: {"home": pmf, "away": pmf, "reg": {"home","tie","away"}}, settled goals per club.
    team_goal_pmfs: dict[str, Any] | None = None

    def oriented(self, *, flipped: bool) -> "NhlGameProjectionEntry":
        """Restate every number in the BOARD's home/away frame.

        A silent frame mismatch is the worst failure available here: it does not
        blank a column, it publishes a confident number for the other team.
        """
        if not flipped:
            return self
        return NhlGameProjectionEntry(
            home=self.away,
            away=self.home,
            p_home_ml=None if self.p_home_ml is None else 1.0 - self.p_home_ml,
            model_total=self.model_total,
            model_spread=None if self.model_spread is None else -self.model_spread,
            # hockeysim's home is the board's AWAY here, so this number is
            # P(board away -1.5), and the board's home -1.5 is not its
            # complement (see the module docstring). Spreads are framed on the
            # board's home, so it is dropped rather than re-framed. A wrong
            # puckline is worse than no puckline.
            p_home_pl_minus_1_5=None,
            p_over=self.p_over,
            totals_line_used=self.totals_line_used,
            anchor_state=self.anchor_state,
            orientation_flipped=True,
            total_pmf=self.total_pmf,
            # The board's home margin is minus hockeysim's: unlike the single published puckline
            # number, a whole distribution CAN be restated in the other frame.
            margin_pmf=None if self.margin_pmf is None else {-k: p for k, p in self.margin_pmf.items()},
            period_pmfs=None if self.period_pmfs is None else {
                seg: {"total": parts["total"], "margin": {-k: p for k, p in parts["margin"].items()}}
                for seg, parts in self.period_pmfs.items()
            },
            team_goal_pmfs=None if self.team_goal_pmfs is None else {
                "home": self.team_goal_pmfs["away"], "away": self.team_goal_pmfs["home"],
                "reg": {"home": self.team_goal_pmfs["reg"]["away"], "tie": self.team_goal_pmfs["reg"]["tie"],
                        "away": self.team_goal_pmfs["reg"]["home"]},
            },
        )


@dataclass
class NhlGameProjectionIndex:
    date: str
    by_pair: dict[tuple[str, str], NhlGameProjectionEntry] = field(default_factory=dict)

    @property
    def games(self) -> int:
        return len(self.by_pair)

    def lookup(self, home: Any, away: Any) -> NhlGameProjectionEntry | None:
        h, a = _norm_team(home), _norm_team(away)
        if not h or not a:
            return None
        entry = self.by_pair.get((h, a))
        if entry is not None:
            return entry.oriented(flipped=False)
        entry = self.by_pair.get((a, h))
        if entry is not None:
            return entry.oriented(flipped=True)
        return None


def load_nhl_game_projections(selected_date: str) -> NhlGameProjectionIndex:
    """Read `predictions_<date>.csv` into a date-scoped index.

    A missing file is an EMPTY index, not an exception: the caller then reports
    "no projections for this date", which is a different and less alarming
    statement than "the join failed".
    """
    from syndicate.features.nhl.sources import processed_path

    index = NhlGameProjectionIndex(date=str(selected_date)[:10])
    path = processed_path("predictions_" + index.date + ".csv")
    try:
        if not path.exists():
            return index
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except OSError:
        _LOGGER.exception("NHL_GAME_PROJECTIONS_READ_FAILED date=%s path=%s", index.date, path)
        return index

    for raw in rows:
        home = str(raw.get("home") or "").strip()
        away = str(raw.get("away") or "").strip()
        if not home or not away:
            continue
        anchor_state = str(raw.get("anchor_state") or "").strip().lower()
        totals_line = _as_float(raw.get("totals_line_used"))
        p_over = _as_float(raw.get("p_over"))
        # THE REFUSAL, per game. `no_market` means hockeysim priced no total at
        # all and wrote 0.0; keeping that would publish a certainty.
        if anchor_state != "anchored" or totals_line is None:
            p_over = None
            totals_line = None
        index.by_pair[(_norm_team(home), _norm_team(away))] = NhlGameProjectionEntry(
            home=home,
            away=away,
            p_home_ml=_as_float(raw.get("p_home_ml")),
            model_total=_as_float(raw.get("model_total")),
            model_spread=_as_float(raw.get("model_spread")),
            p_home_pl_minus_1_5=_as_float(raw.get("p_home_pl_-1.5")),
            p_over=p_over,
            totals_line_used=totals_line,
            anchor_state=anchor_state,
            total_pmf=_parse_pmf(raw.get("settled_total_pmf")),
            margin_pmf=_parse_pmf(raw.get("settled_margin_pmf")),
            period_pmfs=_parse_period_pmfs(raw.get("period_pmfs")),
            team_goal_pmfs=_parse_team_goal_pmfs(raw.get("team_goal_pmfs")),
        )
    return index


def _game_projection(
    row: Mapping[str, Any], market: str, entry: NhlGameProjectionEntry, *, any_line: bool = False
) -> dict[str, Any] | None:
    """The model's view of one full-game row, already in the row's frame.

    `model_prob_over` follows the grid convention every game producer uses: the
    HOME side for h2h and spreads, the OVER for totals.
    """
    line = _as_float(row.get("line"))
    home_name = str(row.get("home_team") or "").strip()
    common: dict[str, Any] = {"source": SOURCE, "model_skill": _skill_note()}
    if entry.orientation_flipped:
        common["orientation_flipped"] = True

    if market == "h2h":
        if entry.p_home_ml is None:
            return None
        return {
            **common,
            "model_prob_over": round(entry.p_home_ml, 4),
            "side": home_name,
            # A win probability is not a projected STAT; the board reads its
            # Win% column from `model_prob_over`.
            "projected": None,
            "basis": "hockeysim_home_ml",
        }

    if market == "totals":
        if entry.model_total is None:
            return None
        projection: dict[str, Any] = {
            **common,
            "projected": round(entry.model_total, 3),
            "side": "over",
            "basis": "hockeysim_model_total",
            "model_prob_over": None,
        }
        if line is not None:
            projection["edge_vs_line"] = round(entry.model_total - line, 3)
        # A probability ONLY at the number the model actually priced -- or, with any-line pricing on,
        # from the settled total distribution of that same run.
        at_anchor = (entry.p_over is not None and line is not None and entry.totals_line_used is not None
                     and abs(line - entry.totals_line_used) <= 1e-9)
        if any_line and not at_anchor and line is not None and entry.total_pmf is not None:
            projection["model_prob_over"] = round(_tail_above(entry.total_pmf, line), 4)
            projection["basis"] = "hockeysim_total_distribution"
        elif entry.p_over is None:
            projection["probability_unavailable_reason"] = (
                "no over probability: hockeysim ran with no market for this game "
                "(anchor_state=" + (entry.anchor_state or "unknown") + "), so its p_over is an unset 0.0"
            )
        elif line is None:
            projection["probability_unavailable_reason"] = "no over probability: the row carries no line"
        elif entry.totals_line_used is None or abs(line - entry.totals_line_used) > 1e-9:
            projection["probability_unavailable_reason"] = (
                "no over probability at " + str(line) + ": hockeysim priced only "
                + str(entry.totals_line_used) + ", and P(over) at another number is a different question"
            )
        else:
            projection["model_prob_over"] = round(entry.p_over, 4)
        return projection

    if market == "spreads":
        if entry.model_spread is None:
            return None
        projection = {
            **common,
            "projected": round(entry.model_spread, 3),
            "side": home_name,
            "basis": "hockeysim_model_spread",
            "model_prob_over": None,
        }
        if line is not None:
            # `line` is the AWAY point, so home covers when margin > line and
            # this is the home side's projected cover margin.
            projection["edge_vs_line"] = round(entry.model_spread - line, 3)
        at_published = (line is not None and abs(line - PUCKLINE) <= 1e-9
                        and entry.p_home_pl_minus_1_5 is not None)
        if any_line and not at_published and line is not None and entry.margin_pmf is not None:
            # Home covers when its margin exceeds the row's (away-point) line, in the board's frame.
            projection["model_prob_over"] = round(_tail_above(entry.margin_pmf, line), 4)
            projection["basis"] = "hockeysim_margin_distribution"
        elif line is not None and abs(line - PUCKLINE) <= 1e-9:
            # Away +1.5 is home -1.5: the one puckline this artifact prices. The
            # board serves the away leg 1 - p, which IS `p_away_pl_+1.5`.
            if entry.p_home_pl_minus_1_5 is not None:
                projection["model_prob_over"] = round(entry.p_home_pl_minus_1_5, 4)
            elif entry.orientation_flipped:
                projection["probability_unavailable_reason"] = (
                    "no cover probability at home -1.5 / away +1.5: the board's home is hockeysim's away, "
                    "and hockeysim prices only its own home -1.5"
                )
            else:
                projection["probability_unavailable_reason"] = (
                    "no cover probability at home -1.5 / away +1.5: hockeysim wrote no p_home_pl_-1.5 for this game"
                )
        elif line is not None and abs(line + PUCKLINE) <= 1e-9:
            projection["probability_unavailable_reason"] = (
                "no cover probability at away -1.5 / home +1.5: hockeysim prices only the home -1.5 "
                "puckline, and P(away wins by 2+) needs P(away wins by exactly 1), which it does not carry"
            )
        elif line is None:
            projection["probability_unavailable_reason"] = "no cover probability: the row carries no line"
        else:
            projection["probability_unavailable_reason"] = (
                "no cover probability at away " + str(line) + ": hockeysim prices only the home -1.5 "
                "puckline, not alternate lines"
            )
        return projection

    return None


def _period_projection(row: Mapping[str, Any], market: str, segment: str, entry: NhlGameProjectionEntry) -> dict[str, Any] | None:
    """The model's number for one P1-P3 row, in the row's frame (home for h2h / spreads, over for totals).

    DISPLAY ONLY: the number rides as `display_prob_over`; `model_prob_over` stays None so nothing ranks or
    bets it. A period moneyline settles on that period's goals with a tie refunded on a 2-way price, so the
    2-way number is P(home wins the period | not tied).
    """
    parts = (entry.period_pmfs or {}).get(segment)
    if not parts:
        return None
    line = _as_float(row.get("line"))
    margin, total = parts["margin"], parts["total"]
    common: dict[str, Any] = {
        "source": SOURCE,
        "model_skill": {
            "state": "unmeasured",
            "note": "hockeysim period lines are ungraded; shown for display beside the book until a forward grade",
        },
        "segment": segment,
        "model_prob_over": None,
        "display_only": True,
        "probability_unavailable_reason": REASON_PERIOD_DISPLAY_ONLY + ": period skill unmeasured, shown, not priced",
    }
    if entry.orientation_flipped:
        common["orientation_flipped"] = True
    mean_margin = sum(k * p for k, p in margin.items())
    mean_total = sum(k * p for k, p in total.items())
    if market == "h2h":
        win = sum(p for k, p in margin.items() if k > 0)
        lose = sum(p for k, p in margin.items() if k < 0)
        if win + lose <= 0.0:
            return None
        return {**common, "side": str(row.get("home_team") or "").strip(), "projected": None,
                "display_prob_over": round(win / (win + lose), 4), "period_tie_prob": round(1.0 - win - lose, 4),
                "basis": "hockeysim_period_margin_tie_refunded"}
    if line is None:
        return None
    if market == "totals":
        return {**common, "side": "over", "projected": round(mean_total, 3),
                "edge_vs_line": round(mean_total - line, 3),
                "display_prob_over": round(_tail_above(total, line), 4), "basis": "hockeysim_period_total_distribution"}
    if market == "spreads":
        return {**common, "side": str(row.get("home_team") or "").strip(), "projected": round(mean_margin, 3),
                "edge_vs_line": round(mean_margin - line, 3),
                "display_prob_over": round(_tail_above(margin, line), 4), "basis": "hockeysim_period_margin_distribution"}
    return None


def _price_against_market(row: Mapping[str, Any], projection: dict[str, Any], no_vig_over) -> None:
    """Stamp the market fair and the edge -- or the NAMED reason there is none.

    Includes the live rule (`#340`): a PREGAME projection priced against a
    market that has already watched the game is not an edge, it is the score.
    """
    from syndicate.features.shared.live_edge_policy import live_edge_unavailable_reason

    fair = no_vig_over(row)
    projection["market_fair_prob_over"] = round(float(fair), 4) if fair is not None else None
    prob = projection.get("model_prob_over")
    live_reason = live_edge_unavailable_reason(row)
    if live_reason:
        projection["edge_vs_market_pct"] = None
        projection["edge_unavailable_reason"] = live_reason
    elif prob is not None and fair is not None:
        projection["edge_vs_market_pct"] = round((float(prob) - float(fair)) * 100.0, 2)
    elif prob is None:
        projection["edge_vs_market_pct"] = None
        projection["edge_unavailable_reason"] = (
            projection.get("probability_unavailable_reason") or "no model probability"
        )
    else:
        projection["edge_vs_market_pct"] = None
        projection["edge_unavailable_reason"] = "no no-vig fair: the market is not quoted on both sides"


def attach_nhl_game_projections(
    grid: Iterable[Mapping[str, Any]],
    index: NhlGameProjectionIndex,
    *,
    selected_date: str | None = None,
) -> dict[str, Any]:
    """Stamp `projection` onto NHL full-game h2h/spreads/totals rows.

    `selected_date` SCOPES THE COUNTERS. The index is date-scoped, and a row
    belonging to another date is not a miss on THIS date -- counting it as one
    is what made a healthy NCAAF join read as a near-total failure (9.3%
    against a re-derived 47%).
    """
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    considered = 0
    attached = 0
    unmatched = 0
    non_full_segment = 0
    priced = 0
    refusals: dict[str, int] = {}
    # PROP AND OTHER-MARKET ROWS ARE COUNTED, NOT JUST SKIPPED `[2026-09-29,
    # lane nhl-prop-counter-honesty]`. They used to be `continue`d BEFORE
    # `considered += 1`, so they were invisible to the denominator rather than
    # refused-and-counted -- the payload could not even say "0 of 459". That
    # made a HEALTHY game join (10/10) read as 10 of 834 candidates, i.e. as a
    # near-total collapse, and sent a diagnosis at the join and the artifact read
    # when neither was at fault. The two skips are counted SEPARATELY because a
    # player prop (no NHL prop model exists) and an unsupported game market (a
    # segment or an exotic) are different gaps with different owners.
    prop_rows = 0
    other_market_rows = 0
    any_line = any_line_pricing_enabled()
    priced_from_distribution = 0
    period_shown = 0
    period_rows_seen = 0
    period_source = any(entry.period_pmfs for entry in index.by_pair.values())

    for row in grid:
        # DATE SCOPING MOVED AHEAD OF THE MARKET CHECKS so the prop denominator
        # is scoped the same way the game denominator is. Behaviour-preserving
        # for `considered`: a row failing the date check was skipped in either
        # order. Without this, `prop_rows` would span the whole multi-date grid
        # while `considered` covered one date -- two populations in one payload,
        # which is the exact defect this lane exists to remove.
        if selected_date:
            # CENTRAL date, not the UTC prefix `[2026-10-02, lane layer2-freshness-1h]`.
            # `predictions_<date>.csv` is a Central slate, and a 7pm CT puck drop is
            # already the next day in UTC -- so this skipped every evening game as
            # "another date". Measured on the fleet board 2026-10-02 15:43Z: DET
            # 5:40p and CAR 6:10p projected; WPG 7:10p, DAL 8:10p, VGK 9:10p not,
            # with all five in that night's predictions file.
            row_day = central_date_from_iso(row.get("commence_time"))
            row_date = row_day.isoformat() if row_day is not None else ""
            if row_date and row_date != str(selected_date)[:10]:
                continue
        if str(row.get("kind") or "") == "prop":
            prop_rows += 1
            continue
        market = str(row.get("market") or "").strip().lower()
        if market not in {"h2h", "spreads", "totals"}:
            other_market_rows += 1
            continue
        considered += 1
        segment = str(row.get("segment") or "full").strip().lower()
        if segment not in {"", "full"}:
            # A period market is a different bet: priced from the period's own distribution when the artifact
            # carries one (display only), otherwise skipped and counted as before.
            non_full_segment += 1
            if period_source and segment in PERIOD_SEGMENTS:
                period_rows_seen += 1
                entry = index.lookup(row.get("home_team"), row.get("away_team"))
                shown = _period_projection(row, market, segment, entry) if entry is not None else None
                if shown is not None:
                    fair = _no_vig_over_probability(row)
                    shown["market_fair_prob_over"] = round(float(fair), 4) if fair is not None else None
                    shown["edge_vs_market_pct"] = None
                    shown["edge_unavailable_reason"] = shown["probability_unavailable_reason"]
                    row["projection"] = refuse_published_certainty(shown)  # type: ignore[index]
                    period_shown += 1
            continue
        entry = index.lookup(row.get("home_team"), row.get("away_team"))
        if entry is None:
            unmatched += 1
            continue
        projection = _game_projection(row, market, entry, any_line=any_line)
        if projection is None:
            unmatched += 1
            continue
        _price_against_market(row, projection, _no_vig_over_probability)
        row["projection"] = refuse_published_certainty(projection)  # type: ignore[index]
        attached += 1
        if projection.get("model_prob_over") is not None:
            priced += 1
            if str(projection.get("basis") or "").endswith("_distribution"):
                priced_from_distribution += 1
        else:
            reason = str(projection.get("probability_unavailable_reason") or "unknown").split(":")[0]
            refusals[reason] = refusals.get(reason, 0) + 1

    return {
        "supported": True,
        # `rows_considered` / `rows_with_projection` KEEP THEIR MEANING (game
        # rows only) so existing readers are unaffected; the split keys below are
        # additive and are what the cross-sport coverage contract reads.
        "rows_considered": considered,
        "rows_with_projection": attached,
        # THE SPLIT, matching the convention NFL/NCAAF/WNBA already emit, so
        # `coverage_contract` resolves NHL at the same grain as every other sport
        # instead of falling back to a combined count or reading `not_reported`.
        "game_rows_considered": considered,
        "game_rows_with_projection": attached,
        "prop_rows_considered": prop_rows,
        "prop_rows_with_projection": 0,
        # A ZERO WITH A STATED REASON, which is the whole point: NHL player props
        # have no projection source at ANY stage -- hockeysim's artifact is
        # full-game only and there is no NHL branch in `prop_projections`. That
        # is a MODEL gap, not a join failure, and it must not read as one.
        "prop_coverage": {
            "supported": False,
            "rows_considered": prop_rows,
            "rows_with_projection": 0,
            "reason": (
                "no NHL player-prop projection source: hockeysim publishes "
                "full-game outputs only and prop_projections has no NHL branch"
            ),
        },
        # Unsupported GAME markets (segments, exotics) -- a different gap from
        # props, so it gets its own counter rather than being folded in.
        "rows_unsupported_game_market": other_market_rows,
        # Attached but UNPRICED is the population this join deliberately
        # creates: a projection shown on the board with no probability behind
        # it. Counting it separately is what keeps that visible.
        "rows_with_probability": priced,
        "rows_unmatched": unmatched,
        "rows_non_full_segment": non_full_segment,
        "probability_refusals": refusals,
        # Todo #751: the switch as this build read it, and the rows it priced. Absent from the
        # payload when off, so an off build is byte-identical to the pre-switch join.
        **({"any_line_pricing": {"enabled": True, "rows_priced_from_distribution": priced_from_distribution}}
           if any_line else {}),
        # Lane nhl-period-lines: present only when the artifact carries period distributions.
        **({"period_display": {"rows_considered": period_rows_seen, "rows_shown": period_shown, "priced": 0}}
           if period_source else {}),
        "games_in_artifact": index.games,
        "artifact_date": index.date,
    }
