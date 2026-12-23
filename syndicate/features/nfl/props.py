"""NFL player props -- Layer 1 inventory rows (folded into
syndicate.features.nfl.cards.build_nfl_market_board) and a Layer 2 ranked
"props ladder" page, both built on real season-to-date player rates
(syndicate.features.nfl.player_stats) rather than a trained model -- see
that module's docstring and this session's plan notes for why (no
NBA/WNBA-style trained per-player model exists or is being built here).

Real player-prop ODDS (data/nfl_source/oddsapi_player_props_{season}_wk{week}.csv)
are populated for very few weeks (the-odds-api's live-odds-only fetch
script has no historical-backfill capability) -- both entry points here
degrade gracefully to empty output for any week without real rows, rather
than erroring or fabricating.
"""

from __future__ import annotations

import json
from datetime import datetime
from datetime import timezone

import csv
import math
import os
import statistics
from functools import lru_cache
from pathlib import Path
from typing import Any

from syndicate.features.nfl.player_stats import STAT_KEYS
from syndicate.features.nfl.game_context import favoured_by_delta, implied_total_ratio
from syndicate.features.nfl.player_stats import anytime_td_rate, player_team_by_week
from syndicate.features.nfl.player_stats import player_rate
from syndicate.features.nfl.player_stats import anytime_td_rate_with_prior
from syndicate.features.nfl.player_stats import player_rate_with_prior
from syndicate.features.nfl.player_stats import player_team_with_prior
from syndicate.features.nfl.player_stats import qb_starts_refused
from syndicate.features.nfl.player_stats import QB_STARTS_ONLY_RATE_STATS, qb_starts_only_rate, qb_starts_only_rate_enabled
from syndicate.features.nfl.player_stats import resolve_player_id
from syndicate.features.shared.team_aliases import canonical_team
from syndicate.features.shared.atomic_artifact_write import atomic_write_text
from syndicate.features.nfl.player_stats import resolve_player_id_for_game
from syndicate.features.nfl.player_stats import resolve_player_id_with_prior
from syndicate.features.nfl.sources import nfl_artifact_output_root
from syndicate.features.nfl.sources import nfl_source_roots
from syndicate.features.nfl.sources import nfl_props_path
from syndicate.features.nfl.sources import nfl_roster_snapshot_path
from syndicate.features.football.features.team_identity import canonical_team_abbr
from syndicate.features.shared.market_inventory import join_odds_to_sim
from syndicate.features.shared.rank_board import build_rank_page_context

_NFL_PROP_MARKET_TO_STAT: dict[str, str] = {
    "Passing Yards": "passing_yards",
    "Passing Attempts": "passing_attempts",
    "Passing TDs": "passing_tds",
    "Rushing Yards": "rushing_yards",
    "Rushing Attempts": "rushing_attempts",
    "Receptions": "receptions",
    "Anytime TD": "anytime_td",
    # Added 2026-08-03, when this map was found to be dropping two markets the
    # fetcher requested. CORRECTION 2026-08-20: the note here used to say "real
    # odds rows for these two markets reached the CSV and were discarded" --
    # they never did. The keys the fetcher asked OddsAPI for were themselves
    # invalid (`player_rec_yds`, `player_interceptions`; the real keys are
    # `player_reception_yds` and `player_pass_interceptions`), so both markets
    # 422'd at the API and no row was ever produced to drop. Adding them here
    # was still correct -- it is what makes them usable now that the fetcher
    # asks for keys that exist.
    "Receiving Yards": "receiving_yards",
    "Interceptions": "interceptions",
}


def nfl_props_available_weeks(season: int) -> list[int]:
    """Weeks that actually have real (non-empty) player-prop rows -- most
    weeks are header-only stubs (see module docstring), so this is NOT
    the same as "every oddsapi_player_props_*.csv file that exists on
    disk"."""
    import re

    # `#441`: globbing ONE root -- and specifically the one
    # `default_nfl_source_root()` picks by probing for `upcoming_recs_*.csv` --
    # enumerated the ephemeral CHECKOUT. A week is only visible there if git
    # happens to track a stub for it, so a week captured to the mounted disk
    # after the last mirror refresh could never be listed, no matter how much
    # real market it held. Union the candidate roots instead; the content check
    # below is what decides, and `_nfl_raw_player_props` now resolves per file.
    weeks: list[int] = []
    for root in nfl_source_roots():
        try:
            paths = list(root.glob(f"oddsapi_player_props_{season}_wk*.csv"))
        except OSError:
            continue
        for path in paths:
            match = re.search(r"_wk(\d+)\.csv$", path.name)
            if not match:
                continue
            week = int(match.group(1))
            if week in weeks:
                continue
            if _nfl_raw_player_props(season, week):
                weeks.append(week)
    return sorted(set(weeks))


def nfl_props_key(away_full_name: str, home_full_name: str) -> str:
    return f"{away_full_name.strip()}|{home_full_name.strip()}"


def _props_path(season: int, week: int) -> Path:
    """`#441`, fourth call site -- see `nfl_props_path`'s docstring.

    This used to be `default_nfl_source_root() / ...`, which resolves a root by
    probing for the UNRELATED `upcoming_recs_*.csv` family. git ships 5 of those
    and the mounted disk has none, so it always chose the ephemeral checkout --
    where this same file is tracked as a 5-BYTE HEADER-ONLY STUB. The real
    42,753-byte week-1 capture on the mounted disk was never read by anything.
    """
    return nfl_props_path(season, week)


@lru_cache(maxsize=16)
def _nfl_raw_player_props(season: int, week: int) -> tuple[dict[str, Any], ...]:
    """Real quoted player-prop rows for this week -- () for any week the
    real odds feed was never populated for (the common case today, not an
    error)."""
    path = _props_path(season, week)
    if not path.exists():
        return ()
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = tuple(row for row in csv.DictReader(handle) if row.get("player") and row.get("market"))
    return rows


# STARTED GAMES ARE NOT A PREGAME LINE (lane `nfl-props-kickoff`, 2026-12-11).
#
# The props fetcher keeps a game in scope for `ODDS_API_LIVE_LOOKBACK_HOURS`
# (4.5 h) after kickoff and rewrites the week CSV every refresh, so once a game
# starts its rows hold IN-PLAY lines. Nothing here knew that. A started game's
# row joined the PREGAME sim to a live line. Measured: same game, CSV median vs
# the quote log's last pregame quote, n=358, 20.7% are 5 yd or more apart
# (`.syndicate/findings_2026-12-11_nfl_live_props.md`).
#
# With the switch on:
# - a row whose kickoff has passed is dropped, and so is a row with no parseable
#   kickoff (unknown is not "not started");
# - every odds row carries `commence_time`, the real kickoff, because the venue
#   pregame guards trust that field.
# Both readers of the raw CSV (`_best_price_player_props` and the card build)
# go through `_week_prop_rows`. ABSENT MEANS OFF, and off is today's behaviour
# exactly. Turning it on changes which prop edges exist, so it is a betting
# change and loads in a window.
DROP_STARTED_ENV = "SYNDICATE_NFL_PROPS_DROP_STARTED"


def drop_started_enabled(env: Any = None) -> bool:
    raw = str((os.environ if env is None else env).get(DROP_STARTED_ENV) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def prop_kickoff_utc(row: Any) -> datetime | None:
    """The row's kickoff from the CSV's `game_time` (OddsAPI commence_time), else None."""
    raw = str(row.get("game_time") or "").strip() if isinstance(row, dict) else ""
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def _pregame_rows(rows: Any, *, now: datetime | None = None) -> tuple[list[dict[str, Any]], int, int]:
    """(rows not yet started, dropped as started, dropped with no kickoff)."""
    current = now or datetime.now(timezone.utc)
    kept: list[dict[str, Any]] = []
    started = unknown = 0
    for row in rows:
        kickoff = prop_kickoff_utc(row)
        if kickoff is None:
            unknown += 1
        elif kickoff <= current:
            started += 1
        else:
            kept.append(row)
    return kept, started, unknown


def _week_prop_rows(season: int, week: int, *, now: datetime | None = None) -> Any:
    """The week's raw quoted rows; with the switch on, only games not yet started."""
    rows: Any = _nfl_raw_player_props(season, week)
    if not drop_started_enabled():
        return rows
    kept, started, unknown = _pregame_rows(rows, now=now)
    if started or unknown:
        print(f"NFL_PROPS_DROP_STARTED season={season} week={week} kept={len(kept)} "
              f"started={started} no_kickoff={unknown}", flush=True)
    return kept


def _best_price_player_props(season: int, week: int, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """One row per selection, at the BEST price any book quoted.

    THE COMPATIBILITY SEAM for the multi-book capture. The CSV now carries every
    bookmaker (see `fetch_nfl_oddsapi_props_local.parse_events_to_rows`), which
    is what price shopping needs -- but every consumer of
    `nfl_props_rows_for_week` was written against a file that held exactly one
    book, and would otherwise start counting the same bet once per book. The ROI
    report's 64,007-bet denominator is the reading that would have moved most,
    and a denominator that changes for a reason unrelated to the thing being
    measured is how a model looks like it improved.

    Best price is chosen PER SIDE independently: the book with the best `over`
    is frequently not the book with the best `under`, and taking both from one
    row would quietly re-impose the single-book choice this change removes.

    Higher american odds pay more on the same stake on both sides of zero, so
    `max` is correct without converting to decimal.
    """
    best: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in _week_prop_rows(season, week, now=now):
        player = str(row.get("player") or "").strip()
        market = str(row.get("market") or "").strip()
        if not player or not market:
            continue
        line = _safe_float(row.get("line"))
        key = (player, market, "" if line is None else f"{line:g}")
        current = best.get(key)
        if current is None:
            best[key] = dict(row)
            continue
        for side in ("over_price", "under_price"):
            incoming = _safe_float(row.get(side))
            if incoming is None:
                continue
            held = _safe_float(current.get(side))
            if held is None or incoming > held:
                current[side] = row.get(side)
                current[f"{side}_book"] = row.get("book")
    return list(best.values())


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or str(value).strip() == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


# `#471` defect 1: `_nfl_prop_model_probability`'s plain Normal-CDF cover
# probability is overconfident near its own mean (predicts ~50% cover
# where NFL's real, right-skewed box-score distributions actually cover
# ~37-44%) -- a Normal is symmetric by construction and real yardage/count
# stats have a hard floor at 0 plus occasional big games, so mean >
# median. `scripts/compare_nfl_cover_probability_models.py` measured that
# a PURE log-normal correction (method-of-moments, same mean/stdev inputs)
# OVERCORRECTS on 4 of 8 markets -- the mid-decile gap often flips sign
# and grows rather than shrinks. `scripts/calibrate_nfl_cover_probability_
# blend.py` found the right answer is a PER-MARKET BLEND weight `w` in
# [0, 1] between the current Normal probability and the log-normal one,
# with a closed-form Brier-minimizing solution (Brier is convex in a
# linear blend of two fixed probabilities), TUNED out-of-sample (selected
# on 2022-2023, only ever reported on 2024-2025 -- never re-selected
# there): passing_attempts got the largest correction (w=1.0, clipped from
# an unclipped optimum of 1.14 -- the data wanted MORE than pure
# log-normal, capped at the model actually validated), receptions/
# receiving_yards the smallest real ones (w=0.137/0.216). `passing_tds`
# and `interceptions` showed NO real out-of-sample benefit (improvement
# -0.0009 and -0.0002, both roughly noise-sized next to the ~+0.002 to
# +0.006 improvements elsewhere) and are deliberately left at w=0 (today's
# Normal-only behavior) rather than shipping a fitted correction that
# didn't generalize. Full sweep: reports/nfl_cover_probability_blend_
# calibration.json.
# RE-FITTED 2026-09-28 ON THE NEW SPREAD -- AND THE FIRST TWO RE-FITS WERE INERT.
#
# `docs/ai_context/model_engine_standard.md` requires that adding a mechanism to
# a calibrated engine re-fits the rates that were absorbing it. `player_rate`
# moved `pstdev` -> `stdev` and gained a usage-scaled shrinkage, so this table
# had to be re-derived.
#
# **A FIRST VERSION OF THIS COMMENT CLAIMED THE RE-FIT HAD RUN AND CHANGED
# NOTHING. THAT WAS FALSE AND IS CORRECTED HERE.**
# `calibrate_nfl_cover_probability_blend.py` reads the model through
# `backtest_nfl_props.collect_raw` -> `_rate_from_log`, a LOCAL COPY of
# `player_rate` whose docstring said "identical math" and which still called
# `pstdev`. Two re-fits therefore measured the OLD spread and returned numbers
# identical to SIX DECIMAL PLACES across all eight markets -- which is what
# exposed it, because two runs over a 3-5x wider sd cannot agree that exactly.
# `_rate_from_log` now calls `player_stats.shrink_spread` instead of
# re-implementing it.
#
# THE REAL RE-FIT (fit 2022-23, scored 2024-25, harness verified to see the new
# spread first):
#
#     market             shipped   refit    OOS improvement
#     passing_yards       0.689    0.4994      -0.000403   REJECTED
#     passing_attempts    1.000    0.9480      +0.003151   adopted
#     passing_tds         0.000    0.2667      -0.000758   REJECTED
#     rushing_yards       0.573    0.5212      +0.004816   adopted
#     rushing_attempts    0.550    0.4971      +0.002270   adopted
#     receptions          0.137    0.1540      +0.000050   adopted
#     receiving_yards     0.216    0.2872      +0.000355   adopted
#     interceptions       0.000    0.2707      +0.000523   adopted
#
# Six adopted, two REJECTED because they lose on the held-out seasons -- taking a
# weight that won in fit and lost out of sample is the exact failure the
# select-on-fit / score-on-held-out split exists to prevent.
#
# THE DIRECTION IS COHERENT, which is the reassuring part: the three
# highest-dispersion markets (`passing_attempts`, `rushing_yards`,
# `rushing_attempts`) all want ~0.05 LESS log-normal now, because a wider Normal
# already supplies some of the right-skew the blend was buying. `receiving_yards`
# and `interceptions` want more.
_STARTS_ONLY_BLEND_WEIGHT: dict[str, float] = {"passing_yards": 0.0, "passing_attempts": 0.16}

_COVER_PROBABILITY_BLEND_WEIGHT: dict[str, float] = {
    "passing_yards": 0.689,      # re-fit 0.4994 REJECTED, worse out of sample
    # RE-FITTED AGAIN 2026-09-28 after `passing_attempts` took a k=2 spread
    # override: 0.9480 -> 0.9449, OOS +0.004144. Every OTHER market came back
    # unchanged to four decimals, which is the check that the re-fit isolated
    # the one market whose spread moved rather than drifting the whole table.
    # RE-FITTED 2026-10-08 ON OFFICIAL ATTEMPTS (sacks excluded, CV 0.4281, k=4; lane
    # `nfl-passing-yards-prop-coin`): 0.9449 -> 0.8987, OOS +0.003046. Every other market came back
    # unchanged to four decimals (the isolation check).
    "passing_attempts": 0.8987,
    # DEAD AS OF THE DISCRETE BRANCH. `passing_tds` and `interceptions` now
    # return from `_DISCRETE_COUNT_STATS` before any blend is consulted, so these
    # two weights are unreachable. Kept rather than deleted so the re-fit history
    # above stays readable against a complete table, and so re-enabling the
    # continuous path (by removing a market from `_DISCRETE_COUNT_STATS`) does
    # not silently fall back to a weight nobody re-derived.
    "passing_tds": 0.0,          # UNUSED: discrete. re-fit 0.2667 was REJECTED.
    "interceptions": 0.2707,     # UNUSED: discrete.
    "rushing_yards": 0.5212,
    "rushing_attempts": 0.4971,
    "receptions": 0.154,
    "receiving_yards": 0.2872,
}


def _lognormal_params_from_moments(mean: float, stdev: float) -> tuple[float, float] | None:
    """Method-of-moments fit: the (mu, sigma) of the log-normal
    distribution with the SAME mean and variance `player_rate` already
    computes -- no new upstream data needed. None when undefined: mean<=0
    (can only happen if a player's ENTIRE prior sample for this stat is
    0 -- e.g. a pure rusher's passing_yards -- no log-normal has that
    mean) or the moment equations degenerate."""
    if mean is None or mean <= 0 or stdev is None or stdev <= 0:
        return None
    variance = stdev * stdev
    sigma_sq = math.log(1.0 + variance / (mean * mean))
    if sigma_sq <= 0:
        return None
    mu = math.log(mean) - sigma_sq / 2.0
    return mu, math.sqrt(sigma_sq)


def _lognormal_cover_probability(mean: float, stdev: float, line: float) -> float | None:
    if line <= 0:
        return None  # no real NFL prop line is <= 0; caller falls back to the Normal-only probability
    params = _lognormal_params_from_moments(mean, stdev)
    if params is None:
        return None
    mu, sigma = params
    z = (math.log(line) - mu) / sigma
    return 1.0 - statistics.NormalDist(0.0, 1.0).cdf(z)


#: Markets modelled as a DISCRETE COUNT rather than a continuous cover
#: probability, because their outcome space is a handful of integers and a
#: continuous CDF cannot be calibrated against that at any spread.
#:
#: MEASURED on the graded population (high-usage, 2024-25): `interceptions` has
#: FIVE distinct outcomes with P(0)=0.52, `passing_tds` has SIX with P(0)=0.18 --
#: against 57 for `passing_attempts` and 198 for `receiving_yards`. They were the
#: two markets still failing the `#499` bar after the spread was fixed (0.2577
#: and 0.1570 against 0.150), and per-market shrinkage moved BOTH the wrong way
#: (0.2613, 0.1672), which is what identified the family as the problem rather
#: than the tuning.
#:
#: POISSON, AND THE DATA CHOSE IT. Over 1,976 real QB games 2022-2025
#: (>= 8 games and >= 100 attempts, so genuine starters):
#:
#:     passing_tds     pooled mean 1.414  var 1.308  var/mean 0.925
#:     interceptions   pooled mean 0.655  var 0.691  var/mean 1.054
#:
#: with per-QB-season medians of 0.872 and 1.000. A variance-to-mean ratio of 1
#: IS the Poisson assumption, so a negative binomial would be fitting an
#: overdispersion that is not there -- `passing_tds` is if anything slightly
#: UNDER-dispersed, which makes Poisson mildly conservative rather than wrong.
#:
#: `anytime_td` is the precedent in this same function: a market whose outcome
#: space made a distribution the wrong tool, handled as a rate instead.
_DISCRETE_COUNT_STATS = frozenset({"passing_tds", "interceptions"})

#: League per-game rate, from the FIT SEASONS ONLY (2022-2023), over real
#: starters (>= 100 attempts in the season). 2024-2025 stayed held out.
_DISCRETE_COUNT_PRIOR_RATE: dict[str, float] = {
    "passing_tds": 1.3013,
    "interceptions": 0.6932,
}

#: Gamma-Poisson shrinkage of the RATE, `(n*raw + k*prior)/(n+k)` -- `#471`'s own
#: formula, and conjugate for a Poisson rather than merely analogous.
#:
#: IT IS NEEDED because the raw rolling rate over-predicts badly on the
#: population the board quotes. Measured held out, unshrunk: every calibration
#: bucket above 0.1 realised BELOW its prediction (0.350 -> 0.136, 0.650 ->
#: 0.432), with lambda spanning 0.8-2.5 against a league rate of 0.655 -- the
#: usage filter selects quarterbacks whose recent rate was high, and it regresses.
#:
#: THE TWO MARKETS ARE NOT THE SAME KIND OF NUMBER, and that distinction is the
#: point of this comment.
#:
#: `passing_tds` k=8 is a GENUINE INTERIOR MINIMUM on the fit seasons -- 0.150778
#: at k=8, rising monotonically to 0.156263 at k=128 -- which is the standard
#: `#471` set for accepting a constant at all. Held out: Brier 0.172346 ->
#: 0.165922, worst powered bucket 0.1286 -> 0.0318.
#:
#: `interceptions` k=32 IS NOT A FITTED OPTIMUM AND MUST NOT BE READ AS ONE. Its
#: fit Brier declines MONOTONICALLY out to k=128 (0.136599 -> 0.133599) and is
#: still falling -- exactly the "more shrinkage is free" artifact `#471` refused.
#: k -> infinity means lambda -> the league rate, so what the sweep is really
#: reporting is that **a quarterback's own interception rate carries no
#: measurable predictive signal beyond the league average**. 32 is chosen as the
#: point where the held-out bucket gap reaches its floor and STAYS there (0.0690
#: at k=32, 48, 64, 96, 128), not as a minimum. k=24 was rejected despite being
#: the grid-edge pick of an earlier sweep: its held-out gap was 0.1474, the WORST
#: of every k tried, i.e. a noisy point on a flat slope.
#:
#: CONSEQUENCE, recorded because it bears on whether this market should be
#: priced at all: at k=32 every quarterback gets nearly the same probability for
#: a given line, so any "edge" this market produces is the MARKET's deviation
#: from the league rate, not a model insight about the player.
_DISCRETE_COUNT_SHRINKAGE_K: dict[str, float] = {
    "passing_tds": 8.0,
    "interceptions": 32.0,
}


def _discrete_count_rate(stat: str, mean: float, n: int) -> float:
    """The Poisson rate to price with: the player's own, pulled toward the league.

    Applied HERE rather than in `player_rate` so the displayed `projected` stays
    the player's own observed rate while the PROBABILITY uses the shrunk
    posterior. They answer different questions -- "what has he been doing" and
    "what should I bet" -- and collapsing them would hide the shrinkage from a
    reader looking at the card.
    """
    prior = _DISCRETE_COUNT_PRIOR_RATE.get(stat)
    k = _DISCRETE_COUNT_SHRINKAGE_K.get(stat)
    if prior is None or k is None or n <= 0:
        return mean
    return (n * float(mean) + k * prior) / (n + k)


def _poisson_cover_probability(mean: float, line: float) -> float | None:
    """`P(X > line)` for an integer-valued count with rate `mean`.

    THE LINE IS A THRESHOLD ON AN INTEGER, which is the whole reason this exists.
    A quoted `1.5` means "two or more", so the probability is
    `1 - P(X <= 1)` -- summed exactly over the integers rather than integrated
    over a continuum that the outcome cannot occupy. `floor` handles a whole
    number line correctly too: at `line = 1`, "over" is still `X >= 2`.
    """
    if mean is None or mean < 0 or line is None or line < 0:
        return None
    try:
        lam = float(mean)
        upto = math.floor(float(line))
    except (TypeError, ValueError):
        return None
    if lam == 0.0:
        # A rate of exactly zero puts all mass on 0, so anything above 0 is
        # impossible. Returned rather than refused: it is a real answer, and the
        # caller's own `refuse_published_certainty` decides what to publish.
        return 0.0
    # Cumulative sum, not a closed form: the support here is 0..6 in practice and
    # an explicit sum cannot silently lose the tail to floating point the way a
    # survival-function identity can near lam -> 0.
    term = math.exp(-lam)
    cdf = term
    for k in range(1, upto + 1):
        term *= lam / k
        cdf += term
    return max(0.0, min(1.0, 1.0 - cdf))


def _nfl_prop_model_probability(*, stat: str, mean: float | None, stdev: float | None, n: int, line: float | None) -> float | None:
    """Real season-to-date rate, converted to a probability -- a blended
    Normal/log-normal cover probability for count/yardage stats with a
    real quoted line (see `_COVER_PROBABILITY_BLEND_WEIGHT`'s comment for
    why it's a blend, not either model alone), or the player's own
    per-game hit rate directly for anytime_td (a one-sided market with no
    line -- the rate itself IS the probability of scoring, no distribution
    needed). For anytime_td, `mean` is expected to already be the SHRUNK
    rate (`player_stats.anytime_td_rate`, not the raw `player_rate`) --
    see `#471`: the raw MLE rate reads 0% for a player with 2-4 scoreless
    games, when the real hit rate for that exact bucket is ~13-14%. This
    function stays a thin pass-through/clamp for anytime_td either way;
    the shrinkage itself lives in player_stats.py where the
    population-level prior is computed."""
    if n < 2 or mean is None:
        return None
    if stat == "anytime_td":
        return max(0.0, min(1.0, mean))
    if stat in _DISCRETE_COUNT_STATS:
        # BEFORE the `stdev` guard on purpose. A Poisson has ONE parameter: the
        # rate fixes the variance, so there is no spread to require and a market
        # with a valid rate must not be refused for want of one. It also means
        # the spread shrinkage and the log-normal blend are both inapplicable
        # here rather than merely unused -- see `_DISCRETE_COUNT_STATS`.
        if line is None:
            return None
        return _poisson_cover_probability(_discrete_count_rate(stat, mean, n), line)
    if line is None or stdev is None or stdev <= 0:
        return None
    normal_prob = 1.0 - statistics.NormalDist(mean, stdev).cdf(line)
    weight = _COVER_PROBABILITY_BLEND_WEIGHT.get(stat, 0.0)
    if stat in QB_STARTS_ONLY_RATE_STATS and qb_starts_only_rate_enabled():
        # Re-fitted ON TOP OF the starts-only rate on REAL quotes (passing_yards on 2023: 0.0;
        # passing_attempts on 2023+2024 pooled: 0.16). Switched on the same flag as the rate so
        # they cannot ship apart -- see player_stats.QB_STARTS_ONLY_RATE_STATS.
        weight = _STARTS_ONLY_BLEND_WEIGHT[stat]
    if weight <= 0.0:
        return normal_prob
    lognormal_prob = _lognormal_cover_probability(mean, stdev, line)
    if lognormal_prob is None:
        return normal_prob  # log-normal undefined for this row (e.g. mean<=0) -- fall back rather than guess
    return (1.0 - weight) * normal_prob + weight * lognormal_prob


def _nfl_prop_line_token(line: Any) -> str:
    """Canonical line text for a join key. `None` (anytime_td) -> "".

    `%g` so 1.5 and 1.50 and 1.5000000001 cannot become different keys -- the
    odds feed and the model must agree on this string exactly or the join
    silently finds nothing, which looks identical to "no projection exists".
    """
    value = _safe_float(line)
    return "" if value is None else f"{value:g}"


def _nfl_prop_join_market_key(stat: str, player_name: str, line: Any = None) -> str:
    """The DISPLAY stat ("receptions", "anytime_td") is shared by every
    player who has that prop -- every player on the board legitimately has
    their own anytime_td row simultaneously. If that shared stat were used
    directly as the join key, market_inventory.join_odds_to_sim's
    needs-resim check ("does a DIFFERENT entity have sim coverage for this
    exact market?") would misfire for every player whose own rate didn't
    resolve, as soon as ANY other player at the same game had one -- same
    real bug class MLB's _mlb_prop_join_market_key was written to fix for
    hitter RBI props (confirmed empirically there: 56 false "needs resim"
    rows from two hitters sharing a market label). Disambiguate the JOIN
    key by the player themselves (never the display label, which is
    relabeled back after the join via nfl_prop_display_stat) -- no
    reliable "slot" concept exists for NFL skill-position props the way
    MLB's starting-pitcher side does, so every player simply gets their
    own slot, same as MLB's hitter-prop case.

    THE LINE IS PART OF THE KEY, ADDED 2026-09-08, and leaving it out was a
    live scoring bug rather than a tidiness problem. `_nfl_prop_model_probability`
    is called with `line=` and returns P(over THAT line), so a player quoted at
    two numbers produces two DIFFERENT probabilities -- but both rows were
    stored under `stat::player`, so `join_odds_to_sim` matched whichever it
    found and applied it to every line of that market.

    MEASURED on the served board: **371 of 371 (player, market, side) groups
    with more than one quoted line showed an IDENTICAL model probability across
    all of them -- 924 cards, 56% of the board.** Justin Herbert passing TDs
    printed 15.4% for Over 1.5 when the artifact holds 0.5580 for that line and
    0.1536 for Over 2.5; the 2.5 figure was being shown against the 1.5 price,
    manufacturing a "+46.1% edge" on the Under. Bhayshul Tuten rushing yards
    read 95.5% under 47.5, 50.5 AND 51.5, which is arithmetically impossible.

    `anytime_td` has no line and keeps its two-segment key, so nothing about
    that market changes."""
    token = _nfl_prop_line_token(line)
    if not token:
        return f"{stat}::{player_name.strip().casefold()}"
    return f"{stat}::{player_name.strip().casefold()}::{token}"


def nfl_prop_display_stat(market_key: str) -> str:
    """Strips the ::player disambiguator back off a joined row's market
    field -- the inverse of _nfl_prop_join_market_key, called once after
    join_odds_to_sim runs."""
    return str(market_key or "").split("::", 1)[0]


# `#471` follow-up: per-market game-context coefficients, FITTED on 2023-2024
# and reported on a 2025 holdout by `scripts/fit_nfl_props_game_context.py`.
# (alpha, beta) in `mean * ratio**alpha * exp(beta * spread_delta)`, where both
# ratio and delta are normalised against the PLAYER'S OWN history -- see
# game_context.py for why that self-normalisation is what stops this
# double-counting an effect the rolling mean already absorbed
# (model_engine_standard.md 4.4).
#
# Measured, paired on the 16,906 bets both variants graded:
#   baseline      hit 49.39%  brier 0.30273  ROI -7.44%
#   game context  hit 50.05%  brier 0.30054  ROI -6.26%
#
# TWO MARKETS SHIP UNCHANGED AT (0.0, 0.0), each for a stated reason -- the same
# discipline `#471`'s blend fix used when a market showed no real OOS benefit:
#
#   rushing_attempts  the ONE market whose holdout MAE got WORSE (+0.0030), and
#                     its fitted alpha was ~0.00 anyway. Carries are driven by
#                     game script, not scoring environment.
#   anytime_td        THE FIT AND PRODUCTION USE DIFFERENT ESTIMATORS. The fit
#                     ran on the raw per-player rate; this module uses `#471`'s
#                     Gamma-Poisson SHRUNK `anytime_td_rate`. An alpha of 1.20
#                     fitted against the raw rate is not a coefficient for the
#                     shrunk one, and shipping it would apply a number nothing
#                     measured. Needs a re-fit against the shrunk estimator.
_NFL_GAME_CONTEXT_PARAMS: dict[str, tuple[float, float]] = {
    "passing_yards": (0.40, -0.005),
    "passing_attempts": (0.20, -0.010),
    "passing_tds": (0.80, -0.005),
    "interceptions": (0.60, -0.020),
    "rushing_yards": (0.20, 0.010),
    "rushing_attempts": (0.0, 0.0),
    "receptions": (0.30, -0.005),
    "receiving_yards": (0.60, -0.010),
    "anytime_td": (0.0, 0.0),
}


def _nfl_game_context_enabled() -> bool:
    raw = os.environ.get("SYNDICATE_NFL_PROPS_GAME_CONTEXT", "on")
    return str(raw).strip().lower() not in {"0", "off", "false", "no"}


def nfl_game_context_multiplier(season: int, week: int, player_id: str, stat: str) -> float:
    """Multiplier on a player's projected mean for THIS week's game context.

    Returns exactly 1.0 -- a real no-op -- when the feature is off, when the
    market ships unchanged, or when the context cannot be resolved. That last
    case is a deliberate choice and not a neutral default in the sense
    model_engine_standard.md 4.2 warns about: `implied_total_ratio` returns None
    rather than 1.0 for an unknown lookup, so "unfed" is distinguishable HERE at
    the one place that can decide what to do about it, instead of being smeared
    into every downstream number.
    """
    if not _nfl_game_context_enabled():
        return 1.0
    alpha, beta = _NFL_GAME_CONTEXT_PARAMS.get(stat, (0.0, 0.0))
    if alpha == 0.0 and beta == 0.0:
        return 1.0
    by_week = player_team_by_week(season).get(player_id) or {}
    prior_weeks = [w for w in by_week if w < int(week)]
    if len(prior_weeks) < 2:
        return 1.0
    ratio = implied_total_ratio(season, week, by_week, prior_weeks=prior_weeks)
    delta = favoured_by_delta(season, week, by_week, prior_weeks=prior_weeks)
    if ratio is None or delta is None:
        return 1.0
    return float(ratio ** alpha) * math.exp(beta * float(delta))


def nfl_prop_projection_artifact_path(season: int, week: int) -> Path:
    """Where the precomputed prop projections for *season*/*week* actually ARE.

    `#441`, AND THE PROPS TWIST. This deliberately does not use
    `default_nfl_source_root()`, which resolves a root by probing for the
    UNRELATED `upcoming_recs_*.csv` family: git ships 5 of those and the mounted
    disk has none, so it always picks the ephemeral CHECKOUT. That is exactly
    how a real 42,753-byte week-1 prop capture on the mounted disk went unread
    while `/nfl/api/props` served its empty state -- see `nfl_props_path`.

    Same contract as that function: prefer a root whose copy HAS ROWS, then one
    where the file merely exists, then a concrete path under the WRITE root so a
    diagnostic still names a location rather than returning None. A
    zero-row artifact must not shadow a populated one on another root.
    """
    relative = Path(f"nfl_prop_projections_{season}_wk{week}.json")
    first_existing: Path | None = None
    for root in nfl_source_roots():
        candidate = root / relative
        try:
            if not candidate.is_file():
                continue
        except OSError:
            continue
        if _prop_projection_row_count(candidate) > 0:
            return candidate
        if first_existing is None:
            first_existing = candidate
    if first_existing is not None:
        return first_existing
    return nfl_artifact_output_root() / relative


def _prop_projection_row_count(path: Path) -> int:
    """Rows in a prop-projection artifact, 0 for anything unreadable.

    The content probe that defeats a stub. Cheap enough to run per candidate
    root because the artifact carries its own `row_count`.
    """
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            payload = json.load(handle)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    rows = payload.get("sim_rows")
    if isinstance(rows, list):
        return len(rows)
    try:
        return int(payload.get("row_count") or 0)
    except (TypeError, ValueError):
        return 0


def read_nfl_prop_projection_artifact(season: int, week: int) -> list[dict[str, Any]] | None:
    """Precomputed sim rows, or None when the artifact is absent/unreadable.

    WHY THIS EXISTS -- a SERVICE-BOUNDARY problem, not a modelling one.
    MEASURED on production 2026-09-08 from web's own request log, with the
    week-1 cold-start fix already live:

        [nfl_props] JOIN season=2026 week=1 odds_rows=2455 sim_rows=0
                    refused_wrong_team=0 refused_unknown_team=0

    BOTH refusal counters at zero prove nothing reached the team check, so the
    loop exited at the only `continue` above it -- `player_id is None` -- on all
    2,455 rows. That requires `player_name_index` to be empty for BOTH 2026 and
    2025, and both are derived from play-by-play. **web has no pbp.**

    refresh-worker does: its projection artifact carries
    `rating_source=nflverse_pbp_epa_rolling[...]`. Three services, three disks
    (`CLAUDE.md`: cross-disk access is a hard requirement) -- the prop model was
    being computed on the one WITHOUT the data, which is also the one `CLAUDE.md`
    says must do no heavy computation.

    None is NOT "no props": it means this reader cannot answer and the caller
    computes instead. A missing artifact must never be mistaken for a quoted
    market having no projection.
    """
    path = nfl_prop_projection_artifact_path(season, week)
    try:
        if not path.is_file():
            return None
        with path.open("r", encoding="utf-8-sig") as handle:
            payload = json.load(handle)
    except Exception:
        return None
    rows = payload.get("sim_rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return None
    return [row for row in rows if isinstance(row, dict)]


def write_nfl_prop_projection_artifact(
    season: int, week: int, sim_rows: list[dict[str, Any]]
) -> Path:
    """Write the artifact under the WRITE root and return its path.

    `nfl_artifact_output_root()` rather than the read resolver, for the reason
    `#389`/`#441` record: the root a reader PICKS and the root a writer SHOULD
    USE are different questions, and conflating them is how output lands
    somewhere nothing reads.

    Written to a private temp file and `os.replace`d (`atomic_write_text`), so
    a reader sees the old artifact or the new one, never a partial one.
    Measured 2026-11-15 19:33:51.681Z: the old in-place write (`path.open("w")`
    + `json.dump`) was read 7 ms before it finished -- `prop_evidence` football
    logged a `JSONDecodeError` at char 229,616 -- and this module's own reader
    turns any such read into None, which on web means "no projection".
    """
    path = nfl_artifact_output_root() / f"nfl_prop_projections_{season}_wk{week}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "season": int(season),
        "week": int(week),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sim_rows": sim_rows,
        "row_count": len(sim_rows),
    }
    # Serialised BEFORE the write: a failure in json.dumps leaves the previous
    # artifact in place rather than a truncated one.
    atomic_write_text(path, json.dumps(payload))
    return path


def nfl_props_rows_for_week(
    season: int, week: int, *, use_artifact: bool = True
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Real odds + real-rate-based sim rows for every quoted player prop
    this week. Entity = player's real full name (as quoted by the odds
    feed); market = the stat key disambiguated by player (see
    _nfl_prop_join_market_key). A real quoted line is always included
    even when the player's rate can't be resolved yet (too few games,
    or a name the pbp data has no record of) -- never silently dropped."""
    # THE ARTIFACT IS PREFERRED, AND COMPUTING IS THE FALLBACK -- not the other
    # way round. On web the compute path cannot answer at all (no pbp), and on
    # the worker it can; one code path serves both because the artifact is
    # simply absent where it has not been produced yet.
    artifact_rows = read_nfl_prop_projection_artifact(season, week) if use_artifact else None

    odds_rows: list[dict[str, Any]] = []
    sim_rows: list[dict[str, Any]] = []
    # Counted, not silent: "the join found nobody" and "the join worked and
    # these players are genuinely on other teams" produce the same empty board.
    # TWO REFUSALS, TWO COUNTERS. "this player is on another team" and "this
    # player's team cannot be established" are different facts with different
    # fixes, and a pooled counter whose populations differ in eligibility
    # cannot be read -- I pooled them on the first cut and immediately misread
    # 194 unknowns as 194 wrong-team joins.
    refused_wrong_team = 0
    refused_unknown_team = 0
    refused_qb_starts = 0
    for row in _best_price_player_props(season, week):
        stat = _NFL_PROP_MARKET_TO_STAT.get(str(row.get("market") or "").strip())
        if stat is None:
            continue
        player_name = str(row.get("player") or "").strip()
        # LINE FIRST: it is part of the join key now. Reading it after building
        # the key is how the two rows for one market ended up indistinguishable.
        line = _safe_float(row.get("line"))
        join_market = _nfl_prop_join_market_key(stat, player_name, line)
        # Keyed by real team full names (not a game_pk) -- this feed carries
        # no game id of its own, and callers that need to attach these rows
        # to a specific game-board entry (build_nfl_market_board) match on
        # this same away/home pair, then remap to that game's real game_id
        # before joining -- see nfl_props_key().
        game_id = nfl_props_key(str(row.get("away_team") or ""), str(row.get("home_team") or ""))
        over_odds = _safe_float(row.get("over_price"))
        under_odds = _safe_float(row.get("under_price"))
        _odds_count_before = len(odds_rows)

        if stat == "anytime_td":
            if over_odds is not None:
                odds_rows.append({"game_id": game_id, "market": join_market, "period": "full_game", "entity": player_name, "side": "over", "odds": over_odds, "market_type": "prop"})
        else:
            if over_odds is not None:
                odds_rows.append({"game_id": game_id, "market": join_market, "period": "full_game", "entity": player_name, "side": "over", "line": line, "odds": over_odds, "market_type": "prop"})
            if under_odds is not None:
                odds_rows.append({"game_id": game_id, "market": join_market, "period": "full_game", "entity": player_name, "side": "under", "line": line, "odds": under_odds, "market_type": "prop"})
        if drop_started_enabled():
            _kickoff = prop_kickoff_utc(row)
            if _kickoff is not None:
                for _odds_row in odds_rows[_odds_count_before:]:
                    _odds_row["commence_time"] = _kickoff.strftime("%Y-%m-%dT%H:%M:%SZ")

        # PRIOR-SEASON FALLBACK, because week 1 has no current-season plays.
        # `player_name_index(2026)` held 0 names on 2026-09-08 while 2025 held
        # 574, so every one of the 5,929 real quotes failed here and the board
        # served 0 cards. The team path has done this since it was built
        # (`_team_rating` -> `prior_season_fallback`); the player path had no
        # equivalent, so props were structurally dead every week 1 and would
        # have started working in week 2 with nobody knowing why.
        # RESOLVED AGAINST THIS GAME'S TWO CLUBS (lane `nfl-prop-name-resolution`,
        # 2026-10-07): a short name two players share, a suffix ("M.Jr.") or a
        # multi-word surname ("A.Brown" for St. Brown) no longer drops the player;
        # exactly one candidate on one of these two teams must qualify.
        _game_teams = {
            canonical_team("nfl", str(row.get("away_team") or "")),
            canonical_team("nfl", str(row.get("home_team") or "")),
        }
        _game_teams.discard(None)
        player_id, id_source = resolve_player_id_for_game(
            season, week, player_name, _game_teams, lambda team: canonical_team("nfl", team)
        )
        if player_id is None:
            continue
        # THE TEAM CHECK. A resolved id is not yet the right human.
        #
        # `player_name_index`'s collision guard only sees players who appear in
        # play-by-play, so a DEFENDER quoted for anytime TD is absent from the
        # index, triggers no collision, and inherits the one offensive player
        # sharing his short name. Measured on this exact capture 2026-09-08:
        # "Cam Brown" (LB) and "Chase Brown" (RB) both resolve to
        # `00-0038597`, `c.brown` is NOT flagged as a collision, and Chase
        # Brown's 0.518 anytime-TD rate rendered as a **+47.5% edge on a +2200
        # line**.
        #
        # The odds row names both clubs, so the resolved player's own club
        # settles it. REFUSE ON UNKNOWN: a player whose team cannot be
        # established does not get a projection. `unknown -> permissive` is the
        # documented trap here, and this is precisely the join it would let
        # through.
        #
        # THE ODDS ROW SURVIVES EITHER WAY -- the contract is that a real quoted
        # line is never silently dropped. What is withheld is the MODEL's
        # opinion, which is the thing that could be wrong about a person.
        if artifact_rows is not None:
            # The artifact already carries every sim row; the loop still runs to
            # build the ODDS rows, which are cheap and come from the CSV.
            continue
        player_team, player_team_source = player_team_with_prior(season, week, player_id)
        canon_player = canonical_team("nfl", player_team) if player_team else None
        canon_game = {
            canonical_team("nfl", str(row.get("away_team") or "")),
            canonical_team("nfl", str(row.get("home_team") or "")),
        }
        canon_game.discard(None)
        if canon_player is None:
            refused_unknown_team += 1
            continue
        if canon_game and canon_player not in canon_game:
            refused_wrong_team += 1
            continue
        rate_source = "no_data"
        if stat == "anytime_td":
            # `#471` shrinkage -- see player_stats.anytime_td_rate's
            # docstring. stdev is meaningless for this market
            # (_nfl_prop_model_probability's anytime_td branch never reads
            # it), so it is not computed here.
            mean, n, rate_source = anytime_td_rate_with_prior(season, week, player_id)
            stdev = None
        else:
            mean, stdev, n, rate_source = player_rate_with_prior(season, week, player_id, stat)
            # UNDER-2-STARTS REFUSAL (lane `nfl-passing-yards-prop-coin`): a QB whose
            # as-of log is mostly relief/mop-up games is priced at P(over) ~0.07 for a
            # START and goes over ~half the time -- 5% of FIT rows carrying 68% of the
            # excess log-loss. The quoted line survives; the model's opinion does not.
            if mean is not None and qb_starts_refused(season, week, player_id, stat, rate_source):
                refused_qb_starts += 1
                continue
            if mean is not None and stat in QB_STARTS_ONLY_RATE_STATS and qb_starts_only_rate_enabled():
                # The line is for a START: rate from full starts only (>= 2 guaranteed by the refusal above).
                mean, stdev, n = qb_starts_only_rate(season, week, player_id, stat, rate_source)
        # Game context. Applied to the MEAN only: the rolling stdev describes
        # this player's own game-to-game spread and a scoring-environment shift
        # is not evidence about that dispersion.
        if mean is not None:
            mean = float(mean) * nfl_game_context_multiplier(season, week, player_id, stat)
        model_prob = _nfl_prop_model_probability(stat=stat, mean=mean, stdev=stdev, n=n, line=line)
        if model_prob is None:
            continue
        # THE SOURCE TRAVELS WITH THE ROW. A projection off last season's rate
        # is a different claim from one off this season's form, and a card that
        # cannot say which is a card that quietly overstates what it knows.
        # `nfl_season_rate` is preserved verbatim for the current-season case so
        # nothing downstream that pins that string changes meaning.
        sim_rows.append({
            "game_id": game_id, "market": join_market, "period": "full_game", "entity": player_name,
            "sim_projection": model_prob, "projected_value": mean,
            "sim_source": "nfl_season_rate" if rate_source == "current_season_rolling" else f"nfl_{rate_source}",
            # DISPLAY ONLY (lane `prop-evidence-parity`): the spread and sample the
            # probability above was priced from, so Ask can show a mean WITH its
            # uncertainty and its game count. `model_prob` is unchanged by these.
            "projected_sd": round(float(stdev), 4) if stdev is not None else None,
            "sample_games": int(n) if isinstance(n, (int, float)) and not isinstance(n, bool) else None,
            "rate_source": rate_source,
            "player_id_source": id_source,
            "player_team": player_team,
            "player_team_source": player_team_source,
        })
    if artifact_rows is not None:
        sim_rows = artifact_rows
    print(
        f"[nfl_props] JOIN season={season} week={week} "
        f"sim_source={'artifact' if artifact_rows is not None else 'computed'} "
        f"odds_rows={len(odds_rows)} "
        f"sim_rows={len(sim_rows)} refused_wrong_team={refused_wrong_team} "
        f"refused_unknown_team={refused_unknown_team} refused_qb_starts={refused_qb_starts}",
        flush=True,
    )
    return odds_rows, sim_rows


def _format_stat_label(stat: str) -> str:
    return {value: key for key, value in _NFL_PROP_MARKET_TO_STAT.items()}.get(stat, stat.replace("_", " ").title())


def _rate_basis_label(sim_source: Any) -> str:
    """Human label for which season a projection's rate came from.

    READS `sim_source`, NOT `rate_source`, AND THAT IS THE WHOLE POINT.
    `join_odds_to_sim` copies an explicit whitelist off the sim row --
    `sim_projection`, `projected_value`, `sim_source` -- and nothing else. A
    first cut of this read `row["rate_source"]`, which the join does not carry,
    so it was None on every row and the ternary rendered "Season to date" for
    every week-1 card: prior-season form displayed as current form, which is
    the opposite of what this label exists to say.

    UNKNOWN IS ITS OWN ANSWER. An unrecognised source says so rather than
    falling into either real branch -- if the join ever stops carrying
    `sim_source` this reads "Unknown" instead of silently asserting the
    reassuring one.
    """
    text = str(sim_source or "")
    if text.endswith("prior_season_fallback"):
        return "Prior season"
    if text == "nfl_season_rate":
        return "Season to date"
    return "Unknown"


# RATE-VIEW HOLD ON GRADED-LOSING MARKETS (lane surface-consistency-oversight, 2026-12-11; the page half of board PR 276).
# The football owner graded the NFL pregame prop model against the de-vigged pregame book, weeks 4-14: it loses on
# receiving, rushing and passing yards and on receptions (dBrier +0.014 to +0.055, CIs clear of zero), yet this page
# ranked 2,739 cards by "Rate edge" (up to +43.8%). With the board's own switch, `SYNDICATE_NFL_PROP_MODEL_HOLD`
# (`graded` / `1` = those four; or a comma list of OddsAPI keys), a held card keeps its line, price, market-implied and
# season value, but shows no model probability or edge and sorts below every card that still has one. Absent = OFF.
_NFL_RATE_HOLD_ODDSAPI_TO_STAT = {
    "player_reception_yds": "receiving_yards",
    "player_rush_yds": "rushing_yards",
    "player_pass_yds": "passing_yards",
    "player_receptions": "receptions",
}


# PAGE-ONLY GRADE LABEL (lane nfl-props-owner, 2026-12-23). `SYNDICATE_NFL_PROPS_PAGE_LABEL` (absent = ON; `off` turns it off) is a
# DISPLAY-ONLY switch read by the web role alone: it touches no board row, stake or order, so unlike
# `SYNDICATE_NFL_PROP_MODEL_HOLD` (which also holds the board's rows) it is not a betting change. On, the page
# (1) holds the six pregame markets the 2026 weeks 4-14 grade (.syndicate/findings_2026-12-11_nfl_pregame_props_2026.md,
# 145 games) found WORSE than the de-vigged close, CIs clear of zero, and (2) tags the markets that showed no
# difference with an "unproven" badge and a plain-English grade line. Every card, held or not, says which it is.
_NFL_PAGE_LABEL_LOSES = frozenset({
    "passing_yards", "rushing_yards", "receiving_yards", "receptions", "passing_attempts", "rushing_attempts",
})
_NFL_PAGE_LABEL_UNPROVEN = {
    "passing_tds": "Over 141 games our numbers were no better or worse than the books'.",
    "interceptions": "Over 141 games our numbers were no better or worse than the books'.",
    "anytime_td": "Our numbers lean slightly better than the books' (736 lines, 100 games) but that is not yet proven.",
}
_NFL_PAGE_LABEL_LOSES_TEXT = ("Not a bet. Our numbers for this market have been worse than the books' this season "
                              "(weeks 4-14, 145 games), so no model number or edge is shown.")
_NFL_PAGE_LABEL_UNPROVEN_TEXT = "Not proven yet. Don't bet this on our number alone."


def _page_label_on() -> bool:
    # DEPARTS FROM THE DEFAULT-OFF RULE ON PURPOSE (coordinator + fleet ops 2026-12-23): a web reload carries new
    # code but not a new env key, so the label is ON when the key is absent and the key only turns it OFF.
    # Safe because it is display only: no board row, stake or order reads it.
    return str(os.environ.get("SYNDICATE_NFL_PROPS_PAGE_LABEL") or "").strip().lower() not in {"0", "off", "false", "no"}


def _rate_view_held_stats() -> frozenset:
    held = _NFL_PAGE_LABEL_LOSES if _page_label_on() else frozenset()
    raw = str(os.environ.get("SYNDICATE_NFL_PROP_MODEL_HOLD") or "").strip().lower()
    if raw in {"", "0", "off", "false", "no"}:
        return frozenset(held)
    if raw in {"1", "on", "true", "yes", "graded"}:
        return frozenset(held) | frozenset(_NFL_RATE_HOLD_ODDSAPI_TO_STAT.values())
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return frozenset(held) | frozenset(_NFL_RATE_HOLD_ODDSAPI_TO_STAT.get(part, part) for part in parts)


def build_nfl_props_page_context(season: int, week: int) -> dict[str, Any]:
    """Ranked props ladder -- one card per real quoted prop with a
    resolved real-rate model probability, sorted by edge (model
    probability minus the odds' own single-sided implied probability --
    labeled as market-implied, not no-vig, same honesty
    syndicate.features.mlb.hr_targets.py already uses for the same
    reason)."""
    odds_rows, sim_rows = nfl_props_rows_for_week(season, week)
    inventory = join_odds_to_sim(odds_rows, sim_rows)

    held_stats = _rate_view_held_stats()
    page_label = _page_label_on()
    cards: list[dict[str, Any]] = []
    for row in inventory:
        sim_projection = row.get("sim_projection")
        odds = row.get("odds")
        if sim_projection is None or odds is None:
            continue
        implied_prob = (100.0 / (odds + 100.0)) if odds > 0 else ((-odds) / ((-odds) + 100.0))
        side = str(row.get("side") or "").title()
        # THE UNDER SIDE GETS 1 - P(over), AND IT DID NOT BEFORE.
        #
        # `_nfl_prop_model_probability` returns `1 - CDF(line)`, i.e. P(OVER),
        # and there is exactly ONE sim row per player+market -- which
        # `join_odds_to_sim` attaches to BOTH the over and the under odds row.
        # Without this flip an under card displayed the OVER's probability and
        # subtracted the UNDER's implied price from it.
        #
        # MEASURED on the 2026 week-1 capture the moment the page had cards to
        # show: Kyler Murray rushing yards read `model 99.1%` on Under 20.5,
        # Under 21.5 AND Over 22.5 simultaneously -- three incoherent claims
        # from one number -- and produced a **+50.3% edge** on a bet the model
        # actually rates at ~0.9%. Six cards exceeded |50%| edge.
        #
        # This defect is OLDER than the prior-season fallback that exposed it:
        # the page served 0 cards on every week 1, so nothing ever rendered an
        # under card for anyone to check. A fake edge on a longshot is the exact
        # failure `player_name_index`'s docstring records costing real money.
        #
        # anytime_td is one-sided (no line, over only), so it never reaches the
        # flip and its `#471` shrinkage is untouched.
        model_prob = sim_projection if side.lower() != "under" else (1.0 - sim_projection)
        edge = model_prob - implied_prob
        stat_label = _format_stat_label(nfl_prop_display_stat(row.get("market")))
        line = row.get("line")
        line_text = f"{line:g}" if isinstance(line, (int, float)) else "-"
        away_name, _, home_name = str(row.get("game_id") or "").partition("|")
        cards.append({
            "title": f"{row.get('entity')} — {stat_label}",
            # #861 step 1f: this is the season-rate view, not the board's pick, and its edge is against the price
            # with the vig left in (the board's EV is against a no-vig fair). Measured 2026-11-27: the top 50 read
            # +43% to +51% here and the board suggested none of them.
            "eyebrow": "Rate view · NFL Props",
            "badge": f"Rate edge {edge:+.1%}",
            "source": "rate",
            "line_key": {
                "away": away_name.strip(), "home": home_name.strip(), "player": str(row.get("entity") or ""),
                "market": stat_label,
                # The board's one-sided anytime TD side is "yes"; this page's is "over".
                "side": "yes" if (stat_label.lower() == "anytime td" and side.lower() == "over") else side.lower(),
                "line": line,
            },
            "meta": f"{side} {line_text}" if line is not None else side,
            "metrics": [
                {"label": "Real rate model", "value": f"{model_prob:.1%}"},
                {"label": "Market implied", "value": f"{implied_prob:.1%}"},
                {"label": "Real odds", "value": f"{odds:+.0f}" if odds is not None else "-"},
                # THE BASIS, ON THE CARD, because the edge is not readable
                # without it. A week-1 projection is LAST SEASON's usage: it
                # cannot know about a depth-chart move, a rookie promoted to
                # starter, or a free-agent signing. Measured on the 2026 week-1
                # board, the largest surviving "edges" are all UNDER on low
                # lines for players the market now prices as starters --
                # Bhayshul Tuten, George Holani, Rhamondre Stevenson. That is
                # the MODEL being stale about a role, not the book being wrong,
                # and a reader who cannot see the basis has no way to tell.
                {"label": "Rate basis", "value": _rate_basis_label(row.get("sim_source"))},
                {"label": "Season-to-date value", "value": f"{row.get('projected_value'):.1f}" if row.get("projected_value") is not None else "-"},
            ],
            "summary": f"{row.get('entity')}'s real season-to-date rate implies {sim_projection:.1%} on this {stat_label.lower()} line, vs. a market-implied {implied_prob:.1%}.",
            "list_items": [],
            "_edge": edge,
        })
        if str(nfl_prop_display_stat(row.get("market")) or "").strip().lower() in held_stats:
            card = cards[-1]
            reason = ("Model held: this market's pregame model graded worse than the no-vig book over weeks 4-14, so "
                      "its probability and edge are not shown.")
            card["badge"] = "Not a bet" if page_label and str(
                nfl_prop_display_stat(row.get("market")) or "").strip().lower() in _NFL_PAGE_LABEL_LOSES else "Rate edge held"
            card["rate_edge_held"] = True
            card["metrics"] = [m for m in card["metrics"] if m.get("label") != "Real rate model"]
            card["summary"] = (f"{row.get('entity')}'s {stat_label.lower()} line at a market-implied {implied_prob:.1%}. "
                               + reason)
            card["list_items"] = [reason]
            card["_edge"] = float("-inf")
            if page_label:
                card["grade_label"] = "model_loses"
                card["metrics"].append({"label": "Our grade", "value": "Not a bet"})
                card["list_items"] = [_NFL_PAGE_LABEL_LOSES_TEXT]
        elif page_label:
            stat_key = str(nfl_prop_display_stat(row.get("market")) or "").strip().lower()
            note = _NFL_PAGE_LABEL_UNPROVEN.get(stat_key)
            card = cards[-1]
            if note is None:
                note = "We have not graded this market against the closing price yet."
            card["grade_label"] = "unproven"
            card["badge"] = card["badge"] + " · Not proven yet"
            card["metrics"].append({"label": "Our grade", "value": _NFL_PAGE_LABEL_UNPROVEN_TEXT})
            card["list_items"] = [_NFL_PAGE_LABEL_UNPROVEN_TEXT + " " + note]
    cards.sort(key=lambda card: card.pop("_edge"), reverse=True)

    return build_rank_page_context(
        selected_date=f"{season}-01-{week:02d}",
        route_path="/nfl/props",
        intro_title="NFL Props",
        intro_body="Real quoted player-prop lines ranked by edge against a real season-to-date rate baseline (not a trained model) -- see the module docstring for why, and note most weeks have no real prop odds populated yet.",
        aria_label="NFL props ladder",
        source_path=str(_props_path(season, week)),
        source_title="Real OddsAPI player-prop snapshot",
        source_date_display=f"{season} Week {week}",
        rank_cards=cards,
        using_sample_data=False,
        header_stats=[
            {"label": "Cards", "value": str(len(cards))},
            {"label": "Season", "value": str(season)},
            {"label": "Week", "value": str(week)},
        ],
        module_links=[{"label": "Market Board", "href": f"/nfl/market-board?season={season}&week={week}", "active": False}],
        control_label="Week",
        control_type="number",
        control_name="week",
        control_value=str(week),
        hidden_fields=[{"name": "season", "value": str(season)}],
        empty_state=None if cards else {
            "eyebrow": "NFL props",
            "title": "No real player-prop lines available for this week",
            "body": "The real OddsAPI player-props snapshot has no rows for this season/week -- this feed only ever captures whatever is live/upcoming when it's refreshed, so most historical weeks have none.",
            "list_items": [f"Season: {season}", f"Week: {week}"],
        },
    )


# The board's own pick cards sit on the same page as the rate cards. Their EV is `fair x payout - 1` against the
# market's de-vigged fair (`quote.fair_probability`); the model's number (the "Board win%" metric) is not in it. Checked
# 2026-12-23 on all 9 live cards (EV recomputed from Fair and Price within 0.1 pt). Said in one line so a hand bettor
# does not read "Not a bet" on a rate card and "EV +5%" on a pick as contradictions. Display only: the pick, EV and
# stake are untouched. The scorecard's 28-day price return for pregame NFL props is unproven either way (no cell's
# CI clears zero), so the line makes no profit claim.
_BOARD_PRICE_EDGE_LINE = ("Price edge only: this book pays more than the market's fair price. It is not based on our own "
                          "numbers, and it is not proven to make money yet.")


def _label_board_pick_cards(context: dict[str, Any]) -> None:
    groups: list[Any] = [context.get("rank_cards")]
    for section in context.get("card_sections") or []:
        if isinstance(section, dict):
            groups.extend([section.get("rank_cards"), section.get("cards")])
    seen: set[int] = set()
    for group in groups:
        for card in group if isinstance(group, list) else []:
            if not isinstance(card, dict) or card.get("source") != "board" or id(card) in seen:
                continue
            seen.add(id(card))
            items = [i for i in (card.get("list_items") or []) if i != _BOARD_PRICE_EDGE_LINE]
            card["list_items"] = [*items[:1], _BOARD_PRICE_EDGE_LINE, *items[1:]]
            card["price_edge_basis"] = "market_fair_price"


def attach_board_verdicts(context: dict[str, Any], board: Any) -> dict[str, Any]:
    """#861 step 1f (web routes only): the board's NFL prop picks for this page's games lead the page, and every rate
    card carries the board's verdict on the same line of the same game (`board_verdict`, first in `list_items`).

    `board` is a `board_game_picks.SportBoardView` (normally `upcoming_view("nfl")`). Nothing is recomputed: the
    verdict, price and EV are the board's own row."""
    from syndicate.features.shared import board_game_picks
    from syndicate.features.shared.prop_grade_notes import prop_grade_note

    cards = context.get("rank_cards") if isinstance(context.get("rank_cards"), list) else []
    games: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    on_board = picks = 0
    for card in cards:
        key = card.get("line_key") if isinstance(card, dict) else None
        if not isinstance(key, dict) or not (key.get("away") and key.get("home")):
            continue
        pair = (str(key["away"]), str(key["home"]))
        if pair not in seen:
            seen.add(pair)
            games.append(pair)
        grade = prop_grade_note("nfl", key.get("market"), "pregame")  # 2026-12-08, off unless the switch is on
        if grade:
            card["price_edge_note"] = grade
            card["list_items"] = [*[i for i in (card.get("list_items") or []) if i != grade], grade]
        if not board.ok:
            continue
        line = board.find_prop(key.get("player"), key.get("market"), key.get("side"), key.get("line"),
                               away=pair[0], home=pair[1])
        verdict = board.verdict(line, pair[0], pair[1])
        card["board_verdict"] = verdict
        card["board_pick"] = bool(line is not None and line.suggested)
        card["list_items"] = [verdict, *[i for i in (card.get("list_items") or []) if i != verdict]]
        on_board += line is not None
        picks += bool(line is not None and line.suggested)
    page_board = board.only_games(games, kind="prop")
    note = (
        "Real quoted player-prop lines ranked by a RATE EDGE: the season-to-date rate model minus the price's own "
        "implied probability, with the vig left in. It is not the board's EV, and it is not a trained model. Each card "
        "says what the board makes of the same line"
        + (f" ({on_board} of {len(cards)} are on the board, {picks} of them board picks)." if board.ok else ".")
    )
    board_game_picks.lead_with_board_picks(
        context, page_board, sport_label="NFL prop", other_title="Rate view: not the board's picks", other_note=note,
    )
    context["intro_body"] = (
        "The board's NFL prop picks for this week's games lead this page. The season-rate ladder follows, labelled as "
        "the rate view, with the board's verdict on each line."
    )
    if _page_label_on():
        _label_board_pick_cards(context)
    return context


# --------------------------------------------------------------------------
# Player -> team side attribution for the game cards.
#
# `nfl/cards.py` left `prop_recommendations` unset for as long as NFL cards
# have existed, and its comment gave an honest reason: the prop feed carries a
# player's NAME but not which of the two teams he plays for, while
# `_build_prop_rows` needs rows already split into "away"/"home" lists. That
# reason was true when written and is no longer true -- not because the feed
# improved (measured 2026-08-27: `team` is empty in 0 of 294 real week-1 rows,
# exactly as documented) but because a real per-player team artifact is now
# built, published and present on the web service's disk.
#
# THE RULE THIS CODE IS BUILT AROUND, taken from `player_name_index`'s
# docstring in player_stats.py: "An unresolvable name costs us one bet. A
# wrongly resolved name prices a projection against a different human being,
# which is worse than no bet at any stake." Every branch below refuses rather
# than guesses, and the refusals are counted so a caller can report the
# coverage it is losing instead of silently dropping rows.
# --------------------------------------------------------------------------


def _normalized_player_name(value: Any) -> str:
    """Lowercased, punctuation-free player name for joining two real feeds.

    OddsAPI writes "A.J. Brown" and the nflverse roster writes "A.J. Brown" but
    also "Marquise Brown"/"Hollywood Brown" style variants elsewhere, and
    suffixes drift ("Michael Pittman Jr." vs "Michael Pittman"). Periods and
    the common generational suffixes are removed so the join does not fail on
    typography alone -- but nothing FUZZY happens here: two different humans
    never normalize together unless they genuinely share a name, and that case
    is handled by dropping the name entirely (see `nfl_player_team_index`).
    """
    text = str(value or "").strip().lower()
    if not text:
        return ""
    for char in (".", ",", "'", "`", "-"):
        text = text.replace(char, " " if char == "-" else "")
    parts = [part for part in text.split() if part]
    while parts and parts[-1] in {"jr", "sr", "ii", "iii", "iv", "v"}:
        parts.pop()
    return " ".join(parts)


@lru_cache(maxsize=4)
def nfl_player_team_index(season: int) -> dict[str, str]:
    """{normalized player name: canonical team abbr} from the roster snapshot.

    AMBIGUOUS NAMES ARE OMITTED, not resolved by preference. If two players on
    two different teams normalize to the same name, there is no evidence here
    for choosing between them, and choosing wrong puts a real prop on the wrong
    team's card. Omitting costs those rows; guessing corrupts them.

    Returns {} when the artifact is absent -- an empty index makes every lookup
    refuse, which degrades the card to the same honest "no props" state it has
    shown all along, rather than failing the whole card build.
    """
    path = nfl_roster_snapshot_path(season)
    try:
        if not path.is_file():
            return {}
        with path.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, UnicodeDecodeError):
        return {}

    teams_by_name: dict[str, set[str]] = {}
    for row in rows:
        name = _normalized_player_name(row.get("player_name") or row.get("player_display_name"))
        if not name:
            continue
        team = canonical_team_abbr(row.get("team_abbr") or row.get("team") or row.get("team_name") or "")
        if not team:
            continue
        teams_by_name.setdefault(name, set()).add(team)
    return {name: next(iter(teams)) for name, teams in teams_by_name.items() if len(teams) == 1}


def nfl_player_team_collisions(season: int) -> dict[str, frozenset[str]]:
    """Names the index above had to drop, so coverage loss can be REPORTED
    rather than inferred from a smaller number than expected."""
    path = nfl_roster_snapshot_path(season)
    try:
        if not path.is_file():
            return {}
        with path.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, UnicodeDecodeError):
        return {}
    teams_by_name: dict[str, set[str]] = {}
    for row in rows:
        name = _normalized_player_name(row.get("player_name") or row.get("player_display_name"))
        team = canonical_team_abbr(row.get("team_abbr") or row.get("team") or row.get("team_name") or "")
        if name and team:
            teams_by_name.setdefault(name, set()).add(team)
    return {name: frozenset(teams) for name, teams in teams_by_name.items() if len(teams) > 1}


# Only markets a card can render as a one-line pick. `is_ladder` alternate
# lines are excluded upstream by the capture; this is the display filter.
# Half of _build_prop_rows' hard cap of 8, so away cannot starve home.
_NFL_CARD_PROP_ROWS_PER_SIDE = 4

_NFL_CARD_PROP_PRIORITY = (
    "Anytime TD",
    "Passing Yards",
    "Passing TDs",
    "Rushing Yards",
    "Receiving Yards",
    "Receptions",
)


def _nfl_card_prop_projection_index(season: int, week: int) -> dict[str, float]:
    """{join_market_key: projected_value} from the precomputed prop artifact.

    Keyed on the artifact MTIME so a republish invalidates it: the file is
    rewritten out of band (the producer is an offline run -- refresh-worker
    cannot build it, see build_nfl_prop_projections.py), and a plain lru_cache
    would pin the first copy this process ever read for the life of the dyno.
    An absent artifact yields an empty dict, so cards fall back to odds-only
    rows -- the pre-existing behaviour, not an error.

    projected_value, NOT sim_projection, and the distinction is load-bearing.
    For passing_yards::patrick mahomes the artifact carries
    projected_value=256.2 (the projected stat) and sim_projection=0.716
    (P(over) for ONE quoted line). The artifact has no line field and several
    rows share a market key with different lines, so a sim_projection cannot be
    attributed to the line a card happens to show -- rendering it would put a
    probability next to the wrong number. Only projected_value is well defined
    per (player, market); for anytime_td the two are equal anyway.
    """
    try:
        path = nfl_prop_projection_artifact_path(season, week)
        stamp = path.stat().st_mtime_ns if path.is_file() else 0
    except Exception:
        stamp = 0
    return _nfl_card_prop_projection_index_cached(season, week, stamp)


@lru_cache(maxsize=8)
def _nfl_card_prop_projection_index_cached(
    season: int, week: int, _mtime_ns: int
) -> dict[str, float]:
    # KEYED ON `stat::player`, DELIBERATELY WITHOUT THE LINE. The cards show
    # `projected_value` -- the projected STAT (256.2 passing yards), which is a
    # property of the player and identical across every line they are quoted at.
    # Only `sim_projection` is line-specific, and the cards do not render it.
    # So this collapses the (now line-keyed) artifact rows back to two segments.
    index: dict[str, float] = {}
    for row in read_nfl_prop_projection_artifact(season, week) or []:
        key = "::".join(str(row.get("market") or "").strip().split("::")[:2])
        value = _safe_float(row.get("projected_value"))
        if key and value is not None:
            index.setdefault(key, value)
    return index


def _nfl_card_prop_rows_balanced(
    entries: list[dict[str, Any]], limit: int
) -> list[dict[str, Any]]:
    """Round-robin across MARKETS instead of draining the highest-priority one.

    MEASURED on production 2026-09-08: all 16 week-1 cards showed 8 rows and
    all 128 were Anytime TD. Not a data gap -- the artifact carries 9 markets --
    but a sort. The selection was ordered by (priority_index, price) and
    _build_prop_rows caps at 8, so the first market in _NFL_CARD_PROP_PRIORITY
    consumed every slot on every card, every time. A strict priority order over
    a hard cap is a filter, not a ranking.

    Within a market the incoming order is preserved (shortest price first), so
    this changes WHICH markets appear, never which row represents a market.
    """
    by_market: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        by_market.setdefault(str(entry.get("market") or ""), []).append(entry)
    queues = [by_market[m] for m in _NFL_CARD_PROP_PRIORITY if by_market.get(m)]
    queues.extend(
        rows for market, rows in by_market.items()
        if market not in _NFL_CARD_PROP_PRIORITY
    )
    # ONE ROW PER PLAYER, so four slots buy four players and not one QB four
    # times. Round-robin over markets alone still concentrates: passing yards,
    # passing TDs and rushing yards are all led by the SAME starting
    # quarterback, so the first cut returned Drake Maye three times out of four
    # on NE@SEA. A card with four rows has room for four names.
    #
    # Fallback is deliberate: if skipping duplicates cannot fill the limit
    # (a side with very few quoted players), the skipped rows are added back
    # rather than leaving the panel short -- a thinner card is worse than a
    # repeated player.
    ordered: list[dict[str, Any]] = []
    seen_players: set[str] = set()
    deferred: list[dict[str, Any]] = []
    while queues and len(ordered) < limit:
        for queue in list(queues):
            if len(ordered) >= limit:
                break
            if queue:
                entry = queue.pop(0)
                player = str(entry.get("player") or "").strip().casefold()
                if player and player in seen_players:
                    deferred.append(entry)
                else:
                    seen_players.add(player)
                    ordered.append(entry)
            if not queue:
                queues.remove(queue)
    for entry in deferred:
        if len(ordered) >= limit:
            break
        ordered.append(entry)
    return ordered


def nfl_prop_recommendations_for_matchup(
    season: int,
    week: int,
    *,
    away_full_name: str,
    home_full_name: str,
) -> dict[str, list[dict[str, Any]]]:
    """`prop_recommendations` for ONE game, split into away/home lists.

    The shape `game_board_contract._build_prop_rows` consumes: a dict with
    "away" and "home" keys, each a list of row dicts. It reads at most 8 rows
    total across both sides, so this returns a bounded, priced, best-price
    selection rather than every quote.

    THE SIDE SPLIT IS A JOIN, NEVER A GUESS. Three independent refusals, each
    of which drops the row instead of placing it somewhere plausible:

      1. the player's name does not resolve to exactly one team in the roster
         snapshot (unknown, or a genuine name collision), or
      2. the player's team is neither of THIS game's two teams -- a stale
         roster row, or a name that collided with a player elsewhere in the
         league. Placing him would put a real prop on a card he has nothing to
         do with, which is the failure the old comment refused to risk, and
      3. the row carries no usable price.

    Refusal 2 is what makes mis-attribution structurally impossible rather than
    merely unlikely: a player can only ever land on a card whose own two teams
    include the team the roster says he plays for.
    """
    away_abbr = canonical_team_abbr(away_full_name)
    home_abbr = canonical_team_abbr(home_full_name)
    if not away_abbr or not home_abbr or away_abbr == home_abbr:
        return {"away": [], "home": []}

    team_index = nfl_player_team_index(season)
    projection_index = _nfl_card_prop_projection_index(season, week)
    game_key = nfl_props_key(away_full_name, home_full_name)

    # Best price per (player, market, line, side): the capture may now carry
    # several books for the same selection, and a card must show one row --
    # the BEST one, which is the whole point of keeping every book.
    best: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in _week_prop_rows(season, week):
        if str(row.get("is_ladder") or "").strip().lower() == "true":
            continue
        market = str(row.get("market") or "").strip()
        if market not in _NFL_CARD_PROP_PRIORITY:
            continue
        if nfl_props_key(str(row.get("away_team") or ""), str(row.get("home_team") or "")) != game_key:
            continue
        player = str(row.get("player") or "").strip()
        if not player:
            continue
        team = team_index.get(_normalized_player_name(player))
        if team not in (away_abbr, home_abbr):
            continue
        price = _safe_float(row.get("over_price"))
        if price is None:
            continue
        line = _safe_float(row.get("line"))
        key = (player, market, "" if line is None else f"{line:g}")
        current = best.get(key)
        if current is None or _american_is_better(price, current["_price"]):
            best[key] = {
                "_price": price,
                "_team": team,
                "player": player,
                "market": market,
                "line": line,
                "price": int(price),
                "book": str(row.get("book") or "").strip(),
                "selection": "over",
                "display_pick": _nfl_card_prop_display_pick(market, line),
                # The MODEL number, so a card row is a projection and not just a
                # price. Without it every field _build_prop_rows maps onto
                # `projected` is absent and the panel renders odds only --
                # measured 2026-09-08, `projected` and `confidence` were null on
                # all 128 served rows while /nfl/props showed a real edge for the
                # same players in the same week.
                "projected": projection_index.get(
                    _nfl_prop_join_market_key(
                        _NFL_PROP_MARKET_TO_STAT.get(market, ""), player
                    )
                ),
            }

    # PER SIDE, AND CAPPED PER SIDE. _build_prop_rows walks away first and
    # returns as soon as it holds 8 rows, so any away list of 8 or more leaves
    # the home team with NOTHING. Measured 2026-09-08: 0 of 16 cards showed a
    # single home prop -- all 128 served rows were the away team's. Returning at
    # most half the contract's budget per side makes both teams appear without
    # touching _build_prop_rows, which every other sport shares.
    by_side: dict[str, list[dict[str, Any]]] = {"away": [], "home": []}
    for entry in sorted(
        best.values(),
        key=lambda item: -item["_price"] if item["_price"] < 0 else item["_price"],
    ):
        by_side["away" if entry["_team"] == away_abbr else "home"].append(entry)

    rows_by_side: dict[str, list[dict[str, Any]]] = {"away": [], "home": []}
    for side, entries in by_side.items():
        rows_by_side[side] = [
            {key: value for key, value in entry.items() if not key.startswith("_")}
            for entry in _nfl_card_prop_rows_balanced(
                entries, _NFL_CARD_PROP_ROWS_PER_SIDE
            )
        ]
    return rows_by_side


def _american_is_better(candidate: float, incumbent: float) -> bool:
    """Higher american odds pay more on the same stake, on both sides of zero
    (+240 beats +180; -105 beats -130). A single `>` is correct here precisely
    because american odds are already monotonic in payout -- no conversion to
    decimal is needed, and adding one would be a place to introduce a bug."""
    return candidate > incumbent


def _nfl_card_prop_display_pick(market: str, line: float | None) -> str:
    if market == "Anytime TD":
        return "Anytime TD"
    if line is None:
        return market
    return f"Over {line:g} {market}"
