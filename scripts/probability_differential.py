#!/usr/bin/env python3
"""Differential test over every PURE probability<->odds converter in the tree.

Program plan Tier 3a. The board-engine audit counted 42 sites that define or
convert a probability -- 18 prob<->odds conversions and 9 `implied_probability`
functions among them. That count is a duplication finding. This harness turns it
into a correctness finding: run every implementation over ONE shared price grid
and diff the results.

**Any disagreement between two implementations at the same input is a live
pricing bug, not a style difference.** Two surfaces can quote the same market and
publish different implied probabilities from the same price, and nothing in the
test suite would notice, because each implementation is only ever tested (if at
all) against the prices its own caller happens to send.

The harness is deliberately I/O-free and import-only. It does not need a slate,
an artifact mirror, or a deployed service, so it stays runnable after this pass
-- the same property that kept `scripts/ask_syndicate_regression.py` useful.

Usage:
    python scripts/probability_differential.py            # table + exit 1 on disagreement
    python scripts/probability_differential.py --json     # machine-readable
    python scripts/probability_differential.py --concept american_to_probability
    python scripts/probability_differential.py --quiet    # disagreements only

Exit code is 1 when any concept has more than one behaviour cluster, so this can
gate a future consolidation. It is NOT wired into `migration_gate.py` yet: the
disagreements it currently reports are real and unfixed, so it would fail the
gate for a condition nobody has agreed to fix.
"""
from __future__ import annotations

import argparse
import importlib
import json
import math
import os
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# ---------------------------------------------------------------------------
# The grid
# ---------------------------------------------------------------------------
# Every value the plan named, plus the two that separate "returns None" from
# "raises": a bare string and a float where an int is expected.
#
# `0` is not a real American price -- there is no such quote -- so the only
# defensible answers are None or a raised exception. An implementation that
# returns a NUMBER at 0 is publishing a probability for a price that does not
# exist, and several do.
#
# The decimal-odds rows (2.5, 1.5) are the cross-convention probe. Decimal 2.5
# is +150 in American; read AS American, +2.5 is a 97.6% favourite. No converter
# can distinguish them from the value alone, so the question is only whether the
# implementation refuses out-of-range American input or silently prices it.

AMERICAN_GRID: list[tuple[str, Any]] = [
    ("zero", 0),
    ("plus_100", 100),
    ("minus_100", -100),
    ("plus_150", 150),
    ("minus_150", -150),
    ("plus_10000", 10000),
    ("minus_10000", -10000),
    ("none", None),
    ("empty_string", ""),
    ("str_plus_150", "+150"),
    ("str_minus_150", "-150"),
    ("dec_2.5_as_amer", 2.5),
    ("dec_1.5_as_amer", 1.5),
    ("float_-110.5", -110.5),
]

# For the inverse direction. 0.0 and 1.0 are the degenerate ends (no finite fair
# price exists at either); 50.0 is the percent-vs-fraction confusion, which is a
# real hazard here because `confidence` is stored 0-100 and probability 0-1 in
# the same rows.
PROBABILITY_GRID: list[tuple[str, Any]] = [
    ("zero", 0.0),
    ("p_0.01", 0.01),
    ("p_0.02", 0.02),
    ("p_0.40", 0.40),
    ("p_0.50", 0.50),
    ("p_0.5238", 0.5238),
    ("p_0.98", 0.98),
    ("p_0.99", 0.99),
    ("one", 1.0),
    ("none", None),
    ("empty_string", ""),
    ("str_0.5", "0.5"),
    ("percent_50.0", 50.0),
]


# ---------------------------------------------------------------------------
# The registry
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Impl:
    """One implementation of one concept."""

    concept: str
    module: str
    attr: str
    note: str = ""
    # Some implementations are vectorized (pandas). The adapter turns them into
    # f(value) without changing what they compute.
    adapter: Callable[[Any, Any], Any] | None = field(default=None, compare=False)

    @property
    def label(self) -> str:
        return f"{self.module}:{self.attr}"


def _series_adapter(fn: Any, value: Any) -> Any:
    """Vectorized converter -> scalar. Preserves the implementation's own
    coercion (`pd.to_numeric(errors='coerce')`), which is the point of testing
    it: that coercion is a behaviour, not a wrapper detail."""
    import pandas as pd  # local import so the harness degrades without pandas

    out = fn(pd.Series([value], dtype="object"))
    result = out.iloc[0]
    try:
        if result is None or (isinstance(result, float) and math.isnan(result)):
            return None
    except TypeError:
        pass
    return float(result)


def _pd_na_refusal_adapter(fn: Any, value: Any) -> Any:
    """A converter whose refusal is pandas' missing scalar -> None.

    `source_cli/cli.py`'s `implied_prob_american` feeds `res['home_ml'].apply(...)`, so it refuses with pd.NA, not
    None. `_normalize` would print that as the string 'NAType:<NA>' and score every refusal as a failure. This reads
    pd.NA as the refusal it is, as `_series_adapter` reads NaN; any number passes through, so a mis-priced 0 still
    reads 1.0."""
    import pandas as pd  # local import so the harness degrades without pandas

    result = fn(value)
    return None if result is pd.NA else result


AMERICAN_TO_PROBABILITY: list[Impl] = [
    # ADDED 2026-09-05 by the unregistered-converter sweep. Genuine scalar
    # american -> probability implementations that the tripwire had caught.
    Impl("american_to_probability", "scripts.assess_wnba_accuracy", "american_to_prob"),
    Impl("american_to_probability", "scripts.backtest_soccer_anchor_vs_outcomes", "american_to_prob"),
    Impl("american_to_probability", "scripts.measure_exchange_prop_option_value", "implied"),
    Impl("american_to_probability", "scripts.nfl_segment_skill", "american_to_prob"),
    # ADDED 2026-12-04 (lane `nhl-period-lines`): the period-line grader from ae3683fe7.
    Impl("american_to_probability", "scripts.nhl_period_grade", "_implied"),
    Impl("american_to_probability", "scripts.prereg_wnba_favourite_lean", "american_to_probability"),
    Impl("american_to_probability", "scripts.refresh_nba_oddsapi_props", "_american_to_probability"),
    Impl("american_to_probability", "scripts.refresh_wnba_oddsapi_props", "_american_to_probability"),
    Impl("american_to_probability", "scripts.report_nfl_props_roi", "american_to_implied"),
    Impl("american_to_probability", "scripts.soccer_market_prices_momentum", "american_to_prob"),
    Impl("american_to_probability", "syndicate.features.ncaaf.prop_model", "american_to_probability"),
    Impl("american_to_probability", "syndicate.features.shared.prophetx_client", "american_to_probability"),
    Impl("american_to_probability", "syndicate.features.shared.venue_basis_edge", "_american_to_probability"),
    Impl("american_to_probability", "syndicate.features.soccer.features.market_odds", "american_to_probability"),
    Impl("american_to_probability", "syndicate.features.shared.opportunity_signals", "implied_probability",
         "float() coercion + zero guard"),
    Impl("american_to_probability", "syndicate.features.shared.quote_enrichment", "_implied_probability",
         "body identical to opportunity_signals, copied not imported"),
    Impl("american_to_probability", "syndicate.features.shared.odds_book_quotes", "_implied_probability",
         "typed `price: int -> float`; NO coercion, NO zero guard"),
    Impl("american_to_probability", "syndicate.features.shared.odds_lifecycle", "_implied_probability_from_american_odds"),
    Impl("american_to_probability", "syndicate.features.shared.odds_refresh_tracking", "_implied_probability_from_american"),
    Impl("american_to_probability", "syndicate.features.shared.intelligence_evaluation", "_implied_probability_from_american"),
    Impl("american_to_probability", "syndicate.features.shared.prop_projections", "_implied"),
    Impl("american_to_probability", "syndicate.features.prediction_ledger", "_implied_from_american"),
    # ADDED 2026-10-22 (lane `register-implied-from-price`): d1a7ffbe (todo #719, live CLV unit fix).
    # ADDED 2026-10-31 (lane `ci-suite-red-697`): four scalar converters that
    # landed unregistered 10-23..10-26 and turned the fleet ci-suite red.
    Impl("american_to_probability", "scripts.e4_combo_correlation", "american_prob"),            # f5a503c6
    Impl("american_to_probability", "scripts.pinnacle_edge_deciles", "implied"),                 # ccf8d612
    Impl("american_to_probability", "scripts.price_bucket_audit", "implied",                     # dbbf3ebe
         "DUAL SCALE: a value strictly inside (0, 1) is a venue contract price, passed through"),
    Impl("american_to_probability", "syndicate.features.shared.decision_record", "american_to_prob"),  # db292883
    Impl("american_to_probability", "syndicate.features.prediction_ledger", "_implied_from_price",
         "DUAL SCALE: a value strictly inside (0, 1) is a venue contract price, passed through as a "
         "probability; anything else goes to `_implied_from_american`. Same boundary as "
         "paper_settlement.profit_per_dollar and execution_ledger._price_as_probability"),
    Impl("american_to_probability", "syndicate.features.bankroll_manager", "_implied_probability_from_odds",
         "NO zero guard"),
    Impl("american_to_probability", "syndicate.features.intelligence", "odds_to_implied_probability",
         "public wrapper of `_american_implied_probability`; NO zero guard"),
    Impl("american_to_probability", "syndicate.features.intelligence", "_american_implied_probability",
         "NO zero guard"),
    Impl("american_to_probability", "syndicate.features.mlb.cards", "_american_implied_prob",
         "int(str(value)) -- rejects any non-integer text"),
    Impl("american_to_probability", "syndicate.features.mlb.hr_targets", "_american_odds_implied_prob",
         "int(value) on the raw object -- TRUNCATES a float"),
    # ADDED 2026-10-16 (lane `ci-suite-red-1015`): the generated MLB live-lens port
    # (329edb1d) carried this converter over from the vendored flask_frontend.py.
    Impl("american_to_probability", "syndicate.features.mlb.live_lens_port.app_slice", "_american_odds_implied_prob"),
    Impl("american_to_probability", "syndicate.features.nba.cards", "_implied_prob_from_american"),
    Impl("american_to_probability", "syndicate.features.wnba.cards", "_implied_prob_from_american"),
    Impl("american_to_probability", "syndicate.features.ncaab.mirror_export", "_american_to_probability",
         "compares the raw argument to 0 -- no coercion"),
    # ADDED 2026-11-03 (lane `ci-suite-red-697`): efc3640d6, the /ncaab parity cards (lane `ncaab-board-slate`).
    Impl("american_to_probability", "syndicate.features.ncaab.source_cards", "_american_prob"),
    Impl("american_to_probability", "syndicate.features.nhl.sim_engine.hockeysim.adapters", "american_to_implied",
         "routes through american_to_decimal: 1/decimal, not the direct form"),
    Impl("american_to_probability", "syndicate.features.nhl.sim_engine.hockeysim.features.market_lines", "_american_to_prob"),
    Impl("american_to_probability", "syndicate.features.shared.basketball_props_tracking", "_american_to_implied",
         "pandas Series in/out", adapter=_series_adapter),
    Impl("american_to_probability", "syndicate.features.shared.recommendation_engine", "_parse_american_odds",
         "NAME SAYS PARSE, BODY RETURNS A PROBABILITY"),
    Impl("american_to_probability", "scripts.refresh_nba_oddsapi_props", "_american_price_to_prob"),
    Impl("american_to_probability", "scripts.refresh_wnba_oddsapi_props", "_american_price_to_prob"),
    Impl("american_to_probability", "scripts.build_soccer_picks", "_american_to_implied_prob"),
    Impl("american_to_probability", "scripts.validate_soccer_vs_market", "_american_to_prob",
         "NO zero guard; 0 falls through the `> 0` branch"),
    Impl("american_to_probability", "scripts.fetch_mlb_oddsapi_local", "_american_implied_prob"),
    Impl("american_to_probability", "scripts.regrade_mlb_game_markets", "_american_to_implied",
         "int(price), no guards at all"),
    # ADDED 2026-09-09. The ONE genuine scalar converter among the six the
    # tripwire caught this round; it meets all five requirements, so it is
    # deliberately NOT in the test's KNOWN_FAILING set.
    Impl("american_to_probability", "scripts.backtest_mlb_first5_vs_market", "implied",
         "str().replace('+') coercion + zero guard; the scalar half of `devig_home`"),
    # ADDED 2026-09-09 by the NESTED sweep. Both were defined inside a function
    # and were therefore invisible to the tripwire rather than merely
    # unregistered; both closed over nothing, so lifting them to module level
    # was behaviour-neutral and made them testable. Both meet all five
    # requirements.
    Impl("american_to_probability", "syndicate.features.shared.live_gameline_ledger", "_implied_prob_from_american",
         "was nested in `_devig_home_prob`"),
    Impl("american_to_probability", "syndicate.features.soccer.cards", "_implied_prob_from_american",
         "was nested in `_game_event_market_data`; coerces via `_safe_float`"),
    # ADDED 2026-10-02 (lane `local-prod-gap-fixes`): the tripwire had 26 unlisted
    # names, red on main; each classified from its BODY. These three are genuine
    # scalar american->probability converters.
    Impl("american_to_probability", "scripts.decompose_movement_clv", "american_to_prob",
         "float() coercion + zero guard"),
    Impl("american_to_probability", "scripts.score_ranking_analysis", "implied",
         "1/decimal_odds(american) via `break_even`; NO zero guard"),
    Impl("american_to_probability", "syndicate.features.shared.polymarket_us_orders", "_implied_probability",
         "DUAL SCALE: passes a value already in (0, 1) through as a probability; refuses |price| < 100"),
    # ADDED 2026-10-03 (lane `probability-differential-backtest-converters`): the
    # per-sport lines/props backtests landed 2026-10-02/03 with their own copies,
    # red on main. Registered from the HARNESS side only -- the scripts belong to
    # their backtest lanes. Classified from each BODY.
    Impl("american_to_probability", "scripts.backtest_mlb_lines_props", "american_to_prob",
         "str().replace('+') coercion + zero guard"),
    Impl("american_to_probability", "scripts.backtest_ncaaf_lines_props", "american_to_prob",
         "`_f` coercion; refuses 0 AND |price| < 100"),
    Impl("american_to_probability", "scripts.backtest_nfl_lines_props", "implied",
         "one-liner; NO coercion, NO zero guard (0 -> 0.0)"),
    Impl("american_to_probability", "scripts.backtest_nhl_props", "_implied",
         "float() coercion; refuses 0 AND |price| < 100 (guarded 2026-10-03)"),
    Impl("american_to_probability", "scripts.backtest_nba_lines_props", "_implied",
         "via _american(): float() coercion; refuses None/''/text/0 AND |price| < 100 (guarded 2026-10-03)"),
    Impl("american_to_probability", "scripts.backtest_wnba_lines_props", "implied",
         "one-liner; NO coercion, NO zero guard (0 -> 0.0)"),
    # `scripts.consensus_movement_by_sport:_implied` was registered here the same
    # day and then DELETED (lane `consensus-movement-implied-guard`): it priced 0
    # as 0.0, and the script now imports the owner, `opportunity_signals.implied_probability`.
    # ADDED 2026-10-15 (lane `probability-differential-sweep-1015`): the tripwire
    # had 39 unlisted names, red on main. Registered from the HARNESS side only --
    # every source file belongs to another lane or is a generated port, and none
    # was edited. Classified from each BODY. The `outer.inner` rows are NESTED
    # defs, run in place by `_resolve_nested`.
    Impl("american_to_probability", "scripts.backtest_ncaaf_attribution_props", "_implied",
         "float() coercion + zero guard"),
    Impl("american_to_probability", "scripts.grade_wnba_served_props", "implied",
         "float() coercion + zero guard"),
    Impl("american_to_probability", "syndicate.features.shared.closing_line_history", "_implied",
         "DUAL SCALE: 1 < price < 100 is read as DECIMAL odds; refuses 0 and the rest of (-100, 100)"),
    Impl("american_to_probability", "syndicate.features.shared.game_chip_detail", "_american_prob",
         "`_num` coercion (None/''/NaN -> None) + zero guard"),
    Impl("american_to_probability", "syndicate.features.shared.cheat_sheets", "implied_from_price",
         "1/decimal_odds(price): refuses None and 0, RAISES on '' (bare float())"),
    # ADDED 2026-10-15 (lane source-cli-implied-prob-zero-guard): landed in d139116c three minutes after the sweep
    # closed, which turned test_every_converter_is_registered_or_excused red on main.
    Impl("american_to_probability", "syndicate.features.shared.play_cards", "_implied",
         "float() coercion, NO zero guard (0 -> -0.0); feeds the pick card's probability chart only"),
    Impl("american_to_probability", "syndicate.features.nba.live_tick.tick", "_american_to_implied_prob",
         "float() coercion + finite + zero guard"),
    Impl("american_to_probability", "syndicate.features.wnba.live_tick.tick", "_american_to_implied_prob",
         "float() coercion + finite + zero guard"),
    Impl("american_to_probability", "syndicate.features.nba.live_tick.tick", "api_live_player_lens._implied_prob_american",
         "NESTED; float() coercion + finite + zero guard"),
    Impl("american_to_probability", "syndicate.features.wnba.live_tick.tick", "api_live_player_lens._implied_prob_american",
         "NESTED; float() coercion + finite + zero guard"),
    Impl("american_to_probability", "syndicate.features.shared.basketball_market_board", "_devig_over.implied",
         "NESTED, the scalar half of `_devig_over`; refuses |price| < 100"),
    Impl("american_to_probability", "syndicate.features.nba.source_cli.cli", "_merge_odds_df.implied_prob_american",
         "NESTED, generated port; pd.NA on refusal; zero guard is a generator EDIT since 2026-10-15 (was 0 -> 1.0)",
         adapter=_pd_na_refusal_adapter),
    Impl("american_to_probability", "syndicate.features.wnba.source_cli.cli", "_merge_odds_df.implied_prob_american",
         "NESTED, generated port; pd.NA on refusal; zero guard is a generator EDIT since 2026-10-15 (was 0 -> 1.0)",
         adapter=_pd_na_refusal_adapter),
    Impl("american_to_probability", "syndicate.features.nba.source_cli.odds_api",
         "consensus_lines_at_close._implied_prob_from_american_or_prob",
         "NESTED, generated port; DUAL SCALE (a value in (0, 1) passes through) and clips to [1e-6, 1-1e-6]"),
    Impl("american_to_probability", "syndicate.features.wnba.source_cli.odds_api",
         "consensus_lines_at_close._implied_prob_from_american_or_prob",
         "NESTED, generated port; DUAL SCALE (a value in (0, 1) passes through) and clips to [1e-6, 1-1e-6]"),

    # ADDED 2026-10-20 by the unregistered-converter sweep (lane
    # `hygiene-guards-1020`). Seventeen converter-shaped functions had
    # accumulated unclassified; these are the ones that really are scalar
    # price/probability converters, so they are REGISTERED rather than excused.
    Impl("american_to_probability",
         "syndicate.features.mlb.native.tools.eval.eval_sim_day_vs_actual", "_implied_prob_from_american",
         "strips a leading '+'; refuses 0, empty and None"),
    Impl("american_to_probability", "syndicate.features.mlb.sim_engine.live_prop_ranking",
         "american_odds_implied_prob",
         "goes through `_safe_int`, so a FLOAT price is TRUNCATED (-110.5 -> -110)"),
    Impl("american_to_probability", "syndicate.features.mlb.sim_engine.market_pitcher_props",
         "american_implied_prob",
         "goes through `_parse_american_odds`, so a FLOAT price is TRUNCATED; accepts 'EVEN'/'EV' as +100"),
    Impl("american_to_probability", "syndicate.features.shared.kalshi_maker_shadow", "american_to_prob",
         "keeps float precision; refuses 0 and NaN"),
    # ADDED 2026-11-29 (lane `ci-full-suite-green`): the tripwire caught it on main.
    Impl("american_to_probability", "scripts.surface_consistency_check", "american_to_prob",
         "float() coercion; refuses None/text/0 AND |price| < 100"),
]

AMERICAN_TO_DECIMAL: list[Impl] = [
    # ADDED 2026-12-07 (lane `bet-slip`): the bet slip's price math.
    Impl("american_to_decimal", "syndicate.features.shared.bet_slip", "american_to_decimal",
         "float() coercion; refuses None/text/NaN AND |price| < 100"),
    Impl("american_to_decimal", "syndicate.features.bankroll_manager", "_american_to_decimal"),
    Impl("american_to_decimal", "syndicate.features.intelligence", "_american_to_decimal",
         "NO zero guard"),
    Impl("american_to_decimal", "syndicate.features.shared.live_lens_local", "_american_to_decimal"),
    Impl("american_to_decimal", "syndicate.features.nhl.sim_engine.hockeysim.adapters", "american_to_decimal"),
    Impl("american_to_decimal", "scripts.build_soccer_picks", "_american_to_decimal"),

    # ADDED 2026-10-20 by the unregistered-converter sweep (lane
    # `hygiene-guards-1020`). Seventeen converter-shaped functions had
    # accumulated unclassified; these are the ones that really are scalar
    # price/probability converters, so they are REGISTERED rather than excused.
    Impl("american_to_decimal", "scripts.ev_overstatement_decomp", "decimal_odds",
         "UNGUARDED `float(american)`, so None/''/0 RAISE rather than refuse"),
    Impl("american_to_decimal", "scripts.regrade_mlb_game_markets", "_american_to_decimal",
         "int(price) then 100/abs(price) -- ZeroDivisionError at 0"),
    # ADDED 2026-09-09 by the NESTED sweep. Was nested in `_settle_game_pick`,
    # and returned 2.0 (even money) on a missing or zero price -- registering it
    # is what put that on the scorecard, and it was FIXED the same day. It
    # refuses now and meets every requirement.
    Impl("american_to_decimal", "syndicate.features.nba.betting_recap", "_settlement_decimal_price",
         "settlement payout multiplier; `_coerce_float` + zero guard"),
    # ADDED 2026-10-02 (lane `local-prod-gap-fixes`), same sweep: four copies of
    # the one-line `1 + (a/100 if a > 0 else 100/-a)`, none guarded.
    Impl("american_to_decimal", "scripts.layer2_live_scorecard", "decimal_odds",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.score_ranking_analysis", "decimal_odds",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.soccer_season_audit.common", "dec_from_american",
         "float() then the one-liner; NO zero guard"),
    Impl("american_to_decimal", "syndicate.features.shared.model_scorecard", "_decimal_odds",
         "copy of `layer2_live_scorecard.decimal_odds`; prices the scorecard's pnl"),
    # ADDED 2026-10-03, same sweep as the backtest american_to_probability rows.
    Impl("american_to_decimal", "scripts.backtest_mlb_lines_props", "american_to_decimal",
         "str().replace('+') coercion + zero guard"),
    Impl("american_to_decimal", "scripts.backtest_nfl_lines_props", "american_to_dec",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.backtest_nhl_props", "_american_to_dec",
         "float() coercion; refuses 0 AND |price| < 100 (guarded 2026-10-03)"),
    Impl("american_to_decimal", "scripts.backtest_nba_lines_props", "_american_to_dec",
         "via _american(): float() coercion; refuses None/''/text/0 AND |price| < 100 (guarded 2026-10-03)"),
    # ADDED 2026-10-15, same sweep as the american_to_probability rows above. Ten
    # more copies of the unguarded one-liner: nine in research/grading scripts, and
    # `daily_optimizer._decimal_odds`, whose only call site skips `price in (None, 0)`
    # first (daily_optimizer.py, `_decimal_odds(float(price))`).
    Impl("american_to_decimal", "scripts.build_ncaaf_recommendation_summary", "_decimal",
         "float() coercion; refuses |price| < 100"),
    Impl("american_to_decimal", "scripts.grade_h7_nba_unders", "decimal",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.mlb_signal_tests", "decimal",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.nba_unders_test", "decimal",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.nhl_saves_lift", "decimal",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.nhl_skater_history_lift", "decimal",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.signal_lift_football", "decimal",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.wnba_signal_tests", "decimal",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "scripts.grade_play_cards", "decimal",
         "float() then the one-liner; NO zero guard"),
    Impl("american_to_decimal", "scripts.news_price_follow", "_decimal",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "syndicate.features.shared.cheat_sheets", "decimal_odds",
         "refuses None and 0; RAISES on '' (bare float())"),
    Impl("american_to_decimal", "syndicate.features.shared.daily_optimizer", "_decimal_odds",
         "one-liner; NO coercion, NO zero guard"),
    Impl("american_to_decimal", "syndicate.features.nba.live_tick.tick", "api_live_player_lens._american_to_decimal",
         "NESTED; float() coercion + finite + zero guard"),
    Impl("american_to_decimal", "syndicate.features.wnba.live_tick.tick", "api_live_player_lens._american_to_decimal",
         "NESTED; float() coercion + finite + zero guard"),
]

def _backfill_card_adapter(fn: Any, value: Any) -> Any:
    """`pipeline/intelligence_state.py::_backfill_layer2_board_columns` carries
    the prob->american formula INLINE -- no named function, so no function-level
    audit counts it and no consolidation would find it. It is still a producer
    of the `fair_price` the board renders, so it is tested through its real
    entry point rather than left out."""
    card: dict[str, Any] = {"quote": {"fair_probability": value}}
    fn(card)
    return card.get("fair_price")


PROBABILITY_TO_AMERICAN: list[Impl] = [
    # ADDED 2026-09-05 by the unregistered-converter sweep.
    Impl("probability_to_american", "scripts.refresh_nba_oddsapi_props", "_probability_to_american"),
    Impl("probability_to_american", "scripts.refresh_wnba_oddsapi_props", "_probability_to_american"),
    Impl("probability_to_american", "syndicate.features.shared.kalshi_client", "probability_to_american"),
    Impl("probability_to_american", "syndicate.features.shared.novig_client", "probability_to_american"),
    Impl("probability_to_american", "syndicate.features.shared.polymarket_client", "probability_to_american"),
    Impl("probability_to_american", "syndicate.features.shared.venue_quote_adapters", "probability_to_american"),
    Impl("probability_to_american", "syndicate.features.shared.opportunity_signals", "american_price",
         "strict 0<p<1; returns int"),
    Impl("probability_to_american", "pipeline.intelligence_state", "_backfill_layer2_board_columns",
         "INLINE copy of the clamped formula; found by tracing the `fair_price` "
         "field, not by grepping for a def", adapter=_backfill_card_adapter),
    Impl("probability_to_american", "syndicate.features.shared.layer2_board", "_american_from_probability",
         "clamps to [0.02, 0.98]"),
    Impl("probability_to_american", "syndicate.features.wnba.cards", "_american_from_prob",
         "clamps to [0.02, 0.98]"),
    Impl("probability_to_american", "syndicate.features.nhl.sim_engine.hockeysim.features.market_lines", "_prob_to_american",
         "clamps to [1e-4, 1-1e-4]"),
    # ADDED 2026-10-15, same sweep.
    Impl("probability_to_american", "syndicate.features.shared.play_cards", "american_from_prob",
         "strict 0<p<1, rounds to int; RAISES on '' (str compared with int)"),
    Impl("probability_to_american", "syndicate.features.nba.source_cli.odds_api",
         "consensus_lines_at_close._american_from_implied_prob",
         "NESTED, generated port; strict 0<p<1; returns an UNROUNDED float"),
    Impl("probability_to_american", "syndicate.features.wnba.source_cli.odds_api",
         "consensus_lines_at_close._american_from_implied_prob",
         "NESTED, generated port; strict 0<p<1; returns an UNROUNDED float"),

    # ADDED 2026-10-20 by the unregistered-converter sweep (lane
    # `hygiene-guards-1020`). Seventeen converter-shaped functions had
    # accumulated unclassified; these are the ones that really are scalar
    # price/probability converters, so they are REGISTERED rather than excused.
    Impl("probability_to_american", "syndicate.features.shared.kalshi_maker_shadow", "prob_to_american",
         "strict 0<p<1 via `num`, so the 50.0 percent-scale input is REFUSED; rounds to int"),
]

REGISTRY: list[Impl] = AMERICAN_TO_PROBABILITY + AMERICAN_TO_DECIMAL + PROBABILITY_TO_AMERICAN

GRIDS: dict[str, list[tuple[str, Any]]] = {
    "american_to_probability": AMERICAN_GRID,
    "american_to_decimal": AMERICAN_GRID,
    "probability_to_american": PROBABILITY_GRID,
}

# Converters that are real but cannot be reached by `getattr(module, attr)` --
# defined inside a function or a class body, so the differential cannot run over
# them. This is a FINDING, not an excuse: the right response to an entry here is
# to lift the function to module level, which is behaviour-neutral whenever it
# closes over nothing.
#
# EMPTIED 2026-09-09. It had been HAND-KEPT and was 2 of 6 -- stale in exactly
# the direction that hides work, because `discover_unregistered` could not see
# nested defs and so nothing ever contradicted it. The sweep is now AST-based
# and covers every scope, so this list is ENFORCED: anything that belongs here
# and is missing fails `test_every_converter_is_registered_or_excused`.
#
# All five nested converters it should have held were resolved rather than
# recorded: three lifted and registered (`live_gameline_ledger`, `soccer.cards`,
# `nba.betting_recap`), one DELETED as a third copy in a module that already had
# a registered module-level twin (`refresh_wnba_oddsapi_props._implied` ->
# `_american_price_to_prob`), and one excused as not a tested concept
# (`intelligence_audit`).
#
# 2026-10-15: a nested def that closes over nothing is now REGISTERED in place
# (`_resolve_nested`), which is what generated ports need -- they cannot be
# lifted. Only a nested converter with free variables still belongs here.
NOT_REACHABLE: list[tuple[str, str]] = []


# ---------------------------------------------------------------------------
# Coverage: catching the 27th implementation before it ships
# ---------------------------------------------------------------------------
# A one-off differential is a snapshot. What makes this worth keeping is the
# sweep below: any NEW module-level function whose name looks like a converter
# must be either registered above or listed here with a reason. Otherwise the
# next duplicate lands silently and the whole exercise repeats.

# The sweep walks the AST, not a regex. It used to be
# `re.compile(r"^def ...", re.MULTILINE)`, anchored at column 0 -- which meant a
# converter defined INSIDE a function was invisible to the tripwire rather than
# merely unregistered. Measured 2026-09-09: five nested converters, one of them
# an unregistered `american_to_probability`, plus one method. The hand-kept
# NOT_REACHABLE list that was supposed to cover exactly this was 2 of 6.
#
# So scope is now part of the KEY, and every scope is swept:
#   module-level  ->  path.py:name          (unchanged, so no existing key churns)
#   nested        ->  path.py:outer.name
#   method        ->  path.py:Class.name

# Converter-SHAPED names that are not scalar prob<->odds converters. Each needs
# a reason, so that "it isn't one" is a claim someone made and not an omission.
NOT_A_SCALAR_CONVERTER: dict[str, str] = {
    # ADDED 2027-01-01 (bet scoring owner): display of the worst price still worth taking.
    "syndicate/features/shared/sport_reason.py:_american": "decimal price in, American price out for the display of the worst price still worth taking on a reason row; no probability is derived from it",
    # ADDED 2026-12-25 (lane scenario-engine): ticket conversation, display and a stateless what-if only.
    "syndicate/features/scenario/hedge.py:american_of_dec": "decimal price in, American price out, for the hedge and cash-out arithmetic shown in the Ask conversation; no probability is derived from it",
    "syndicate/features/scenario/live_nba_talk.py:american_of": "decimal price in, American price out for display text in the live NBA ticket conversation; no probability is derived from it",
    "syndicate/features/scenario/live_nfl_talk.py:implied_of": "American price to implied chance, used only to remove the vig from a typed or quoted live total line and centre the totals answer; display only, never a bet decision",
    "syndicate/features/scenario/ticket_talk.py:american_of": "decimal price in, American price out for display text on the Ask page ticket answer; no probability is derived from it",
    "syndicate/features/scenario/ticket_talk.py:implied": "price in, implied chance out for the Ask page ticket answer (default-off page); the book cut removal is stated in the text and tested in tests/test_ticket_talk.py",
    # ADDED 2026-12-25 (lane most-likely): display only, formats a decimal price as text for the page.
    "syndicate/features/shared/most_likely.py:decimal_to_american_str": "display text only (decimal price in, American price as a string out); no probability is derived from it",
    "syndicate/features/shared/most_likely.py:boosted_decimal": "profit-boost arithmetic on a decimal price (display and planning only); no probability is derived from it",
    "syndicate/features/shared/most_likely.py:boost_break_even_decimal": "price a boosted ticket needs to break even at a chance already chosen (display and planning only); it takes a chance in and returns a price, it derives no probability",
    # ADDED 2026-11-29 (lane `ci-full-suite-green`): five the tripwire caught on main.
    "scripts/grade_suggested_set.py:_decimal": "one-line alias; delegates to daily_optimizer._decimal_odds, which IS registered",
    # ADDED 2026-12-02 (lane `cheat-sheets`): the close-grading helper from 09eed5677 (12-01).
    "scripts/cheat_sheet_scorecard.py:_decimal": "input guard (text / NaN / |price| < 100 -> None); delegates to cheat_sheets.decimal_odds, which IS registered",
    "scripts/s6_adverse_selection.py:_implied": "wraps pinnacle_edge_deciles.implied (registered) and maps TypeError/ValueError to None",
    "scripts/soccer_season_audit/understat_staleness_backtest.py:_devig": "a list of decimal prices in, proportionally de-vigged probabilities out; not scalar",
    "syndicate/features/shared/board_game_picks.py:american_text": "display formatting ('+150'; '-' for no price)",
    "syndicate/features/shared/live_verdict.py:_american": "display formatting ('+150')",
    # ADDED 2026-12-24 (lane `nhl-games-pregame-vs-close`): one-off read script, no betting use.
    "scripts/read_nhl_pregame_vs_close.py:devig_pair": "two-way proportional de-vig of a pair of implied probabilities inside a one-off grading read; no betting use",
    # ADDED 2026-12-03 (lane `live-verdict-price-paid`): the price-paid helper from 8869f8bad.
    "syndicate/features/shared/live_verdict.py:_price_american": "input-unit guard (American passes through; |price| in [1, 100) -> None); its probability branch delegates to venue_quote_adapters.probability_to_american, which IS registered",
    # ADDED 2026-11-17 (lane `ci-suite-red-1116`): scripts/nfl_segment_skill.py (fee389971). Its scalar
    # `american_to_prob` IS registered above.
    "scripts/nfl_segment_skill.py:devig_pair": "two prices in, one proportionally de-vigged P(home/over) out; not scalar (same shape as devig_home). Its scalar half, `american_to_prob`, IS registered",
    # ADDED 2026-10-16 (lane `ci-suite-red-1015`): the generated MLB live-lens port (329edb1d).
    "syndicate/features/mlb/live_lens_port/app_slice.py:_decimal_ip_from_outs": "pitcher outs -> innings pitched (outs / 3); not a price or a probability",
    "syndicate/features/mlb/live_lens_port/app_slice.py:_normalize_american_odds": "coerces a value to a rounded american int; a parser, not a conversion",
    "syndicate/features/mlb/live_lens_port/app_slice.py:_threshold_prob_to_count": "probability x sim_count -> an expected COUNT of sims; not a price",
    "scripts/backtest_mlb_first5_vs_market.py:devig_home": "two/three-way devig; takes an h2h Mapping, returns (prob, was_three_way). Its scalar half, `implied`, IS registered",
    "scripts/backtest_soccer_market_prior.py:_devig": "sequence in, sequence out (same shape as opportunity_signals.devig)",
    "scripts/build_soccer_picks.py:_devig": "normalizes a probability dict; not scalar",
    "scripts/fetch_mlb_oddsapi_local.py:_american_str": "formats a price for display",
    "scripts/probability_differential.py:reference_american_to_probability": "this harness's own reference",
    "scripts/probability_differential.py:reference_american_to_decimal": "this harness's own reference",
    "syndicate/features/intelligence.py:_extract_american_odds_range": "parses a range out of free text",
    "syndicate/features/intelligence.py:_american_odds_match": "preference matcher, returns bool",
    "syndicate/features/intelligence.py:_american_odds_value": "coerces text to a price; the GUARD in front of the unguarded converters",
    "syndicate/features/intelligence.py:_decimal_to_american": "decimal->american; SOLE module-level impl of that direction, so no differential is possible",
    # ADDED 2026-09-09 by the NESTED sweep, which sees nested and method scopes
    # for the first time. Neither of these is one of the three tested concepts,
    # so lifting them would buy nothing.
    "syndicate/features/intelligence_audit.py:_parlay_validation.decimal_to_american": "an audit STUB, nested in `_parlay_validation`; decimal->american returning a FORMATTED STRING, and the harness carries no decimal->american concept to differential it against",
    "syndicate/features/nfl/fantasy_schedule.py:MarketTeamRatings.implied_points": "a method; spread+total -> projected team POINTS, not a probability or a price",
    "syndicate/features/ncaaf/cards.py:_format_decimal": "display formatting",
    "syndicate/features/nhl/sim_engine/hockeysim/features/market_lines.py:_consensus_american": "takes a list",
    "syndicate/features/nhl/sim_engine/hockeysim/market_anchoring.py:devig_two_way_home_prob": "two-sided devig",
    "syndicate/features/prediction_reconciliation.py:_american_profit": "price->profit, not price->probability (3 impls; see the report)",
    "syndicate/features/shared/evaluation_settlement.py:_american_profit": "price->profit (3 impls; see the report)",
    "syndicate/features/shared/ledger_bridge.py:_american_profit": "price->profit (3 impls; see the report)",
    "syndicate/features/shared/layer2_board.py:_fair_devig_method": "env-var reader; returns the NAME of a de-vig method, never a probability",
    "syndicate/features/shared/layer2_board.py:_implied_book_total_pct": "ev_pct->book total, a different concept",
    "syndicate/features/shared/live_gameline_ledger.py:_devig_home_prob": "two-sided devig; takes a consensus Mapping (same shape as market_anchoring.devig_two_way_home_prob)",
    "syndicate/features/shared/live_gameline_ledger.py:_market_fair_prob": "field-precedence read over two Mappings (priced value, else de-vig); not a conversion",
    "syndicate/features/shared/market_inventory.py:join_odds_to_sim": "a join, not a conversion",
    "syndicate/features/shared/opportunity_signals.py:devig": "sequence in, sequence out",
    "syndicate/features/shared/opportunity_signals.py:fair_probability_by_book": "book-keyed, not scalar",
    "syndicate/features/shared/opportunity_signals.py:consensus_fair_probability": "book-keyed, not scalar",
    "syndicate/features/shared/prop_projections.py:_no_vig_over_probability": "takes a row Mapping",
    "syndicate/features/shared/recommendation_engine.py:_market_fair_probability": "takes a candidate Mapping",
    "syndicate/features/shared/recommendation_engine.py:_fair_probability": "takes a candidate Mapping",
    "syndicate/features/soccer/features/market_anchoring.py:devig_decimal_odds": "dict in, dict out",
    "syndicate/features/soccer/props.py:_american_odds_text": "display formatting",
    # ADDED 2026-10-20 by the unregistered-converter sweep (lane
    # `hygiene-guards-1020`). Seventeen converter-shaped functions had
    # accumulated unclassified; six were registered above and these eleven are
    # genuinely not scalar price<->probability converters. Grouped by WHY, since
    # the shape of the excuse is the useful part when the next one lands.
    #
    # Two-sided de-vig: two prices (or two probabilities) in, a normalized
    # probability out. Same shape as `opportunity_signals.devig` and
    # `backtest_mlb_first5_vs_market.devig_home` above.
    "scripts/ev_overstatement_decomp.py:_devig_pair": "two prices -> one normalized probability; its scalar half, `decimal_odds`, IS registered",
    "scripts/inplay_edge_report.py:devig": "two DECIMAL odds -> one normalized probability; not american and not scalar",
    "syndicate/features/mlb/native/tools/daily_update_multi_profile.py:_no_vig_two_way": "two prices -> a PAIR of normalized probabilities",
    "syndicate/features/mlb/native/tools/eval/eval_sim_day_vs_actual.py:_no_vig_two_way": "two PROBABILITIES -> a pair; no price is involved at all",
    "syndicate/features/mlb/sim_engine/market_pitcher_props.py:no_vig_over_prob": "over+under prices -> the de-vigged over probability; its scalar half, `american_implied_prob`, IS registered",
    #
    # Parsers and formatters: price in, price out. These coerce or render, they
    # do not convert between a price and a probability.
    "syndicate/features/mlb/native/tools/daily_update_multi_profile.py:_normalize_american_odds": "coerces a value to a rounded american int; a parser, not a conversion (twin of the live_lens_port entry above)",
    "syndicate/features/mlb/native/tools/oddsapi/backfill_oddsapi_historical_2025.py:_american_str": "formats a price for display; maps 'EVEN' to '+100' (twin of the fetch_mlb_oddsapi_local entry above)",
    "syndicate/features/mlb/sim_engine/market_pitcher_props.py:_parse_american_odds": "coerces a value to an american int and maps 'EVEN'/'EV' to 100; the GUARD in front of the registered `american_implied_prob`",
    #
    # Neither input nor output is a probability.
    "syndicate/features/mlb/native/tools/eval/settle_locked_policy_cards.py:_american_profit": "price + stake -> PROFIT; raises on a missing or zero price (4th impl of that concept; see the three `_american_profit` entries above)",
    "syndicate/features/shared/live_stake_band.py:_american_env": "reads a NEGATIVE american price out of an env var and falls back to a default; an env reader, not a conversion",
    #
    # A real scalar converter of a direction this harness does not carry. Worth
    # a line of its own rather than a shrug: the harness's three concepts are
    # american->probability, american->decimal and probability->american, so
    # decimal->american has NO differential and a second implementation of it
    # would land without anything to compare against. Two are already known
    # (`intelligence.py:_decimal_to_american`, `intelligence_audit` nested).
    "syndicate/features/shared/cross_game_parlays.py:american": "DECIMAL->american, a direction the harness carries no grid for; now the third known impl of it",
    # ADDED 2026-09-05. The tripwire had accumulated 37 unlisted functions; each
    # of these was classified from its SIGNATURE or BODY, never its name.
    "scripts/measure_game_market_option_value.py:implied": "BOUNDED variant -- refuses |price| > MAX_ABS_AMERICAN (1000.0) as a dead price, by design; registering it as the general converter makes it disagree at +10000 where 37 impls agree",
    "pipeline/novig_odds_refresh.py:novig_odds_enabled": "returns bool; a feature flag",
    "pipeline/novig_odds_refresh.py:run_novig_odds_refresh": "a refresh job returning a summary dict",
    "scripts/assess_wnba_accuracy.py:american_profit": "price+outcome->profit, two args (3 impls; see the report)",
    "scripts/report_nfl_props_roi.py:american_to_profit": "price->profit, not price->probability",
    "syndicate/features/shared/paper_settlement.py:american_profit": "price->profit, not price->probability",
    "scripts/backfill_nfl_historical_props.py:_american": "coerces text to an american int; a parser, not a conversion",
    "syndicate/features/ncaaf/props.py:_american": "coerces text to an american int; a parser, not a conversion",
    "scripts/backtest_soccer_anchor_vs_outcomes.py:devigged_h2h": "reads an odds cache off disk and devigs two-sided; (Path, date) -> dict",
    "scripts/watch_clamp_trigger.py:_fair_probabilities": "shortlist in, list of dicts out; not scalar",
    "syndicate/features/nfl/game_context.py:implied_total_ratio": "team totals over prior weeks; a ratio, a different concept entirely",
    "syndicate/features/nfl/props.py:_american_is_better": "compares two prices, returns bool",
    "syndicate/features/shared/novig_client.py:_decimal_or_none": "coercion helper, returns Any",
    # ADDED 2026-09-08 (WP3 feedback sample gate).
    "syndicate/features/bankroll_manager.py:_decimal_price": "coerces a decimal price to float-or-None (refuses <= 1.0); a parser/validator, not a conversion -- the sizer does 1/price inline",
    "syndicate/features/shared/novig_orders.py:novig_submitter": "returns a submitter callable; a factory",
    "syndicate/features/shared/venue_quote_adapters.py:novig_outcome": "(sport, date) -> SourceOutcome; a fetch adapter",
    # SCALE ADAPTERS THAT DELEGATE. Excused because the conversion they perform
    # is `probability_to_american`, which IS registered -- the differential still
    # covers the arithmetic. Their own input is a venue price scale (cents,
    # dollars, a 0-1 outcome price), not a 0-1 probability, so registering them
    # under a probability concept would feed the harness the wrong unit.
    "syndicate/features/shared/kalshi_client.py:cents_to_american": "cents scale; body is probability_to_american(cents_to_probability(cents))",
    "syndicate/features/shared/kalshi_client.py:dollars_to_american": "dollars scale; delegates to probability_to_american",
    "syndicate/features/shared/novig_client.py:cents_to_american": "cents scale; delegates to probability_to_american",
    "syndicate/features/shared/polymarket_client.py:outcome_price_to_american": "raw outcomePrices[i]; body is probability_to_american(_as_probability(value))",
    # ADDED 2026-10-02 (lane `local-prod-gap-fixes`). The tripwire was red on main
    # with 26 names; the 7 real converters are REGISTERED above, these 19 are not
    # one of the three tested concepts. Classified from each BODY.
    "scripts/decompose_movement_clv.py:american_cents": "price -> continuous cents scale (+/-100 -> 0) for movement; not a probability or a decimal price (twin of layer2_board._american_cents)",
    "syndicate/features/shared/layer2_board.py:_american_cents": "price -> continuous cents scale for movement; not a probability or a decimal price",
    "syndicate/features/shared/odds_refresh_tracking.py:american_cents": "price -> continuous cents scale for steam; twin of layer2_board._american_cents",
    "syndicate/features/shared/layer2_board.py:_american_cents_delta": "difference of two prices on the cents scale; two args",
    "syndicate/features/shared/odds_refresh_tracking.py:american_cents_delta": "difference of two prices on the cents scale; two args",
    "syndicate/features/shared/layer2_board.py:_signed_american": "display formatting ('+150')",
    "syndicate/features/shared/layer2_row_context.py:_fmt_american": "display formatting ('+150')",
    "syndicate/features/shared/portfolio_books.py:parse_american_odds": "form-input parser/validator; returns the PRICE, raises InputError",
    "scripts/score_ranking_analysis.py:fee_adjusted_decimal": "takes a ROW Mapping and applies venue fees; not scalar",
    "scripts/soccer_season_audit/common.py:devig": "sequence in, sequence out",
    "scripts/soccer_season_audit/corners_estimators.py:devig": "sequence in, sequence out",
    "scripts/soccer_season_audit/live_corners_book_grade.py:devig_over": "two-sided devig of an over/under pair; two args",
    "scripts/soccer_season_audit/common.py:implied_poisson_goals": "probabilities -> Poisson goal rates by grid search; a different concept",
    "scripts/soccer_season_audit/corners_estimators.py:market_benchmark.implied_mean": "inverts a negative-binomial survival function for a line's mean; a different concept",
    "scripts/soccer_season_audit/forward_grade.py:implied_mean": "inverts a negative-binomial survival function for a line's mean; a different concept",
    "scripts/run_refresh_worker.py:_ncaaf_fcs_market_implied_games": "builds re-sim game rows from market-implied FCS ratings; returns a list of dicts",
    "syndicate/features/ncaaf/live_resim.py:fcs_market_implied_enabled": "env flag; returns bool",
    "syndicate/features/ncaaf/live_resim.py:market_implied_sp_components": "spread+total -> SP+ rating components; not a probability or a price",
    "syndicate/features/shared/venue_scope.py:_min_implied_book_total_pct": "reads a threshold constant; returns a percent, not a conversion",
    # ADDED 2026-10-03 (lane `probability-differential-backtest-converters`). Their
    # scalar halves are REGISTERED above.
    "scripts/backtest_mlb_lines_props.py:devig_two_way": "two-sided proportional devig; two PRICES in, fair P(side A) out. Its scalar half, `american_to_prob`, IS registered",
    "scripts/backtest_ncaaf_lines_props.py:devig_two_way": "two-sided proportional devig; two PRICES in, fair P(side A) out. Its scalar half, `american_to_prob`, IS registered",
    "scripts/backtest_nfl_lines_props.py:_american": "parses and VALIDATES an American price (float-or-None; refuses |price| < 100, None, ''); a parser/validator, not a conversion -- implied/american_to_dec convert after it",
    "scripts/backtest_nba_lines_props.py:_american": "price VALIDATOR, not a converter: an American price in, the same price (float) or None out -- refuses None/''/text/non-finite/|price| < 100; `_implied` and `_american_to_dec` route through it and ARE registered",
    "scripts/backtest_nba_lines_props.py:_devig": "two-sided proportional devig; two PRICES in (refuses None/0 on either side), fair P(side a) out. Its scalar half, `_implied`, IS registered",
    "scripts/backtest_nfl_lines_props.py:devig":"normalizes two PROBABILITIES (p_side / (p_side + p_other)); two args, no price conversion at all",
    # ADDED 2026-10-15 (lane `probability-differential-sweep-1015`). The other 31
    # names that sweep found are REGISTERED above. Classified from each BODY.
    "scripts/backtest_ncaaf_attribution_props.py:_devig": "normalizes two PROBABILITIES (p_yes / (p_yes + p_no)); two args, no price conversion. Its scalar half, `_implied`, IS registered",
    "scripts/basketball_live_checkpoint_backtest.py:_devig": "two-sided proportional devig; two PRICES in, fair P(side a) out. NOTE its inner `imp` carries no name hint, so it is NOT swept -- and it prices 0 as 1.0",
    "scripts/build_ncaab_pbp_corpus.py:_american": "walks a key path through a payload Mapping and parses the price found there; a parser, not a conversion",
    "syndicate/features/shared/basketball_market_board.py:_devig_over": "two-sided proportional devig; two PRICES in, fair P(Over) out. Its scalar half, the nested `implied`, IS registered",
    "syndicate/features/shared/play_cards.py:fmt_american": "display formatting ('+150', '-'); returns a str",
    "syndicate/features/shared/cheat_sheets.py:price_case.american": "NESTED; display formatting ('+130') inside a sentence; returns a str",
    "syndicate/features/nba/live_tick/odds_bovada.py:_extract_period_markets._to_american": "NESTED; parses a Bovada price string to an int ('+150' -> 150); a parser, not a conversion",
    "syndicate/features/wnba/live_tick/odds_bovada.py:_extract_period_markets._to_american": "NESTED; parses a Bovada price string to an int ('+150' -> 150); a parser, not a conversion",
    # ADDED 2026-10-31 (lane `ci-suite-red-697`). Classified from each BODY; the
    # scalar halves of the first three are REGISTERED above.
    "scripts/e4_combo_correlation.py:devig_book": "multiplicative de-vig of ONE book's outcome Mapping; returns a dict, not scalar",
    "scripts/pinnacle_edge_deciles.py:devig": "normalizes two PROBABILITIES (p_us / (p_us + p_them)); two args, no price conversion",
    "syndicate/features/shared/syndicate_fair_runtime.py:_devig": "sequence in, sequence out (Shin, via opportunity_signals.devig)",
    "scripts/sgp_pjoint_calibration.py:devig": "logit recalibration of a market probability by fitted (a, b); two args, probability in AND out",
    "scripts/sgp_pjoint_calibration.py:fit_devig": "fits the (a, b) logistic coefficients over a list of legs; not a conversion",
    "syndicate/features/shared/decision_record.py:_min_implied_book_total_pct": "reads venue_scope's threshold (a percent); same as the venue_scope entry above",
    # ADDED 2026-12-07 (lane `bet-slip`).
    "syndicate/features/shared/bet_slip.py:decimal_to_american": "quotes a take-at BAR, rounded toward the WORSE price on purpose (floor both branches); decimal in, a display price out, never a probability",
    "syndicate/features/shared/bet_slip.py:take_at_decimal": "(probability, min EV %) -> the decimal price that clears the bar; two args, a threshold not a conversion",
    "scripts/write_live_total_lines_ncaab.py:american": "a BOOK decimal price (probe recordings) in, the American price out, rounded to nearest, so the written line matches what the book showed; decimal in, a display price out, never a probability. Not `bet_slip.decimal_to_american`, which floors toward the worse side on purpose for a take-at bar",
    "syndicate/features/ncaab/source_cards.py:_implied_points": "(total, home spread) -> (away, home) implied team POINTS; takes a Mapping, returns a tuple, no price or probability",
}

_NAME_HINT = ("implied", "american", "decimal", "devig", "no_vig", "novig",
              "fair_prob", "prob_to", "odds_to")


def _converter_defs(root: str = ROOT) -> list[tuple[str, str]]:
    """Every converter-SHAPED def in the tree, as (key, scope).

    `scope` is one of "module", "nested", "method". A syntactically unparseable
    file is reported rather than skipped: a file the sweep cannot read is a file
    the sweep is not covering, and silently covering nothing is the failure this
    whole tripwire exists to prevent.
    """
    import ast
    import warnings

    found: list[tuple[str, str]] = []
    for sub in ("syndicate", "pipeline", "scripts"):
        base = os.path.join(root, sub)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames
                           if d not in {"__pycache__", "node_modules", ".venv", "venv"}]
            for filename in sorted(filenames):
                if not filename.endswith(".py"):
                    continue
                full = os.path.join(dirpath, filename)
                rel = os.path.relpath(full, root).replace("\\", "/")
                try:
                    # `utf-8-sig`, not `utf-8`: a file that starts with a BOM imports
                    # fine (Python's own reader strips it) but `ast.parse` rejects the
                    # U+FEFF as a non-printable character. Measured 2026-10-15: the
                    # WNBA recon-tools copy, which carries its vendored source's BOM,
                    # was reported UNPARSEABLE and its defs went unswept.
                    with open(full, encoding="utf-8-sig", errors="replace") as fh:
                        # A file elsewhere in the tree with a stray `\p` is not
                        # this sweep's finding, and surfacing it here would train
                        # the reader to ignore the sweep's output.
                        with warnings.catch_warnings():
                            warnings.simplefilter("ignore", SyntaxWarning)
                            warnings.simplefilter("ignore", DeprecationWarning)
                            tree = ast.parse(fh.read())
                except (OSError, SyntaxError, ValueError) as exc:
                    found.append((f"{rel}:<UNPARSEABLE {type(exc).__name__}>", "module"))
                    continue

                def walk(node: Any, stack: list[tuple[str, str]]) -> None:
                    for child in ast.iter_child_nodes(node):
                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            if not stack:
                                scope, prefix = "module", ""
                            elif stack[-1][0] == "class":
                                scope, prefix = "method", f"{stack[-1][1]}."
                            else:
                                scope, prefix = "nested", f"{stack[-1][1]}."
                            if any(h in child.name.lower() for h in _NAME_HINT):
                                found.append((f"{rel}:{prefix}{child.name}", scope))
                            walk(child, stack + [("func", child.name)])
                        elif isinstance(child, ast.ClassDef):
                            walk(child, stack + [("class", child.name)])
                        else:
                            walk(child, stack)

                walk(tree, [])
    return found


def discover_unregistered(root: str = ROOT) -> list[str]:
    """Converter-shaped defs at ANY scope that are neither registered nor
    explicitly excused. Empty is the passing state.

    A method-scoped def cannot be reached by `getattr(module, attr)`, so it can
    never be REGISTERED -- its only honest homes are `NOT_A_SCALAR_CONVERTER` (it
    is not one) or `NOT_REACHABLE` (it is one, and is untestable where it sits).
    A NESTED def can be registered under its scoped key (`outer.inner`) since
    2026-10-15, when `_resolve_nested` rebuilds it -- but only if it closes over
    nothing; one that does is still a `NOT_REACHABLE` finding, and the right
    response to that is to lift it to module level.
    """
    registered = {f"{i.module.replace('.', '/')}.py:{i.attr}" for i in REGISTRY}
    excused = set(NOT_A_SCALAR_CONVERTER) | {key for key, _why in NOT_REACHABLE}
    return sorted(key for key, _scope in _converter_defs(root)
                  if key not in registered and key not in excused)


# ---------------------------------------------------------------------------
# The reference, and the requirements an owner has to meet
# ---------------------------------------------------------------------------
# A cluster count says implementations differ. It does not say which is right,
# and "the biggest cluster wins" is a vote, not evidence. So the harness carries
# an explicit reference form and an explicit requirement list, and the owner is
# whichever implementation satisfies the requirements. Anyone who disagrees with
# the recommendation has to argue with a named requirement.


def reference_american_to_probability(price: float) -> float:
    """The textbook form, for a price already known to be a valid American
    quote. Deliberately unguarded -- what to do with invalid input is the whole
    argument, and answering it here would prejudge it."""
    return 100.0 / (price + 100.0) if price > 0 else abs(price) / (abs(price) + 100.0)


def reference_american_to_decimal(price: float) -> float:
    return 1.0 + (price / 100.0 if price > 0 else 100.0 / abs(price))


# Each requirement is (name, grid input, expected normalized result, why).
#
# The "why" is the load-bearing part: every one of these is a case the codebase
# actually produces, not a hypothetical.
REQUIREMENTS: dict[str, list[tuple[str, str, Any, str]]] = {
    "american_to_probability": [
        ("refuses_zero", "zero", None,
         "0 is not a quotable American price. Returning a NUMBER here publishes a "
         "probability for a price that does not exist, and 0.0 in particular makes "
         "`model_prob - market_prob` equal the entire model probability."),
        ("refuses_none", "none", None,
         "a missing price must render as absent, not raise -- the board-contract "
         "rule shipped as web 932a1f71 / a86eb4ed."),
        ("refuses_empty_string", "empty_string", None,
         "empty strings arrive from CSV mirrors and from OddsAPI payloads with a "
         "null price; raising takes out the whole row, not the one cell."),
        ("accepts_string_price", "str_plus_150", 0.4,
         "prices arrive as strings from JSON artifacts and CSV mirrors; '+150' is "
         "the wire format, not an edge case."),
        ("accepts_float_price", "float_-110.5", 0.5249406175,
         "consensus/averaged prices are floats. Truncating to int silently "
         "reprices; returning None silently blanks a card."),
    ],
    "american_to_decimal": [
        ("refuses_zero", "zero", None, "as above, and here it is a ZeroDivisionError risk too."),
        ("refuses_none", "none", None, "as above."),
        ("refuses_empty_string", "empty_string", None, "as above."),
        ("accepts_string_price", "str_plus_150", 2.5, "as above."),
        ("accepts_float_price", "float_-110.5", 1.9049773756, "as above."),
    ],
    "probability_to_american": [
        ("refuses_none", "none", None, "a missing probability has no fair price."),
        ("refuses_empty_string", "empty_string", None, "as above."),
        ("refuses_zero", "zero", None,
         "p=0 has no finite fair price. Returning one prints a number on the board "
         "claiming value on an impossibility."),
        ("refuses_one", "one", None, "p=1 likewise."),
        ("refuses_percent_scale", "percent_50.0", None,
         "THE live hazard: `confidence` is stored 0-100 and probability 0-1 in the "
         "same rows. An implementation that CLAMPS turns a unit error into a "
         "plausible-looking price instead of a refusal."),
    ],
}

# Round-trip probes for the inverse direction: f(p) must price back to p.
# A clamp breaks this and a unit error breaks it harder, so it separates the
# implementations without anyone having to prefer one.
ROUNDTRIP_PROBES: list[float] = [0.01, 0.05, 0.25, 0.40, 0.5238, 0.75, 0.95, 0.98, 0.99]
ROUNDTRIP_TOL = 5e-3  # generous: these round to whole American prices


def roundtrip() -> dict[str, dict[str, Any]]:
    """For each probability->american impl, price each probe and read it back
    through the reference. Reports the worst absolute error and where."""
    out: dict[str, dict[str, Any]] = {}
    for impl in PROBABILITY_TO_AMERICAN:
        fn, err = _resolve(impl)
        if err is not None:
            continue
        worst: dict[str, Any] = {"probe": None, "priced": None, "recovered": None, "error": None}
        failures: list[dict[str, Any]] = []
        for probe in ROUNDTRIP_PROBES:
            try:
                priced = impl.adapter(fn, probe) if impl.adapter is not None else fn(probe)
            except Exception as exc:  # noqa: BLE001
                failures.append({"probe": probe, "priced": f"RAISED {type(exc).__name__}"})
                continue
            if priced is None or float(priced) == 0:
                failures.append({"probe": probe, "priced": priced, "recovered": None})
                continue
            recovered = reference_american_to_probability(float(priced))
            err_abs = abs(recovered - probe)
            if worst["error"] is None or err_abs > worst["error"]:
                worst = {"probe": probe, "priced": float(priced),
                         "recovered": round(recovered, 6), "error": round(err_abs, 6)}
            if err_abs > ROUNDTRIP_TOL:
                failures.append({"probe": probe, "priced": float(priced),
                                 "recovered": round(recovered, 6), "error": round(err_abs, 6)})
        out[impl.label] = {"worst": worst, "failures": failures,
                           "passed": len(ROUNDTRIP_PROBES) - len(failures),
                           "probes": len(ROUNDTRIP_PROBES)}
    return out


def scorecard(results: dict[str, dict[str, Any]], concept: str) -> list[dict[str, Any]]:
    """Which implementations meet every stated requirement."""
    reqs = REQUIREMENTS.get(concept, [])
    rows = []
    for label, row in results.items():
        if row.get("_concept") != concept or row.get("_error"):
            continue
        failed = []
        for name, grid_input, expected, _why in reqs:
            actual = row.get(grid_input)
            if isinstance(expected, float) and isinstance(actual, float):
                ok = abs(actual - expected) < 1e-9
            else:
                ok = actual == expected
            if not ok:
                failed.append({"requirement": name, "expected": expected, "actual": actual})
        rows.append({"impl": label, "met": len(reqs) - len(failed),
                     "total": len(reqs), "failed": failed})
    rows.sort(key=lambda r: (-r["met"], r["impl"]))
    return rows


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------
_SENTINEL_IMPORT_FAILED = "IMPORT_FAILED"


def _resolve(impl: Impl) -> tuple[Any | None, str | None]:
    try:
        module = importlib.import_module(impl.module)
    except Exception as exc:  # noqa: BLE001 - reporting, not handling
        return None, f"{type(exc).__name__}: {exc}"
    if "." in impl.attr:
        return _resolve_nested(module, impl.attr)
    fn = getattr(module, impl.attr, None)
    if fn is None:
        return None, f"AttributeError: {impl.attr} not found in {impl.module}"
    return fn, None


def _resolve_nested(module: Any, dotted: str) -> tuple[Any | None, str | None]:
    """A def NESTED in a function, keyed the way the sweep keys it (`outer.inner`,
    the IMMEDIATE parent only), rebuilt from the module's own compiled code and
    bound to the module's globals.

    ADDED 2026-10-15. Lifting a nested converter to module level is the usual
    answer (see NOT_REACHABLE), but the ones the sweep found that day sit in
    GENERATED ports -- `live_tick/tick.py`, `source_cli/*.py` -- whose `--check`
    fails on a hand edit, so they cannot be lifted where they are.

    The code comes from the module's LOADER (`get_code`), the same object the
    import executed, and is searched as a tree: `outer` may itself be nested, and
    may sit under a decorator that hides `__code__` -- `source_cli/cli.py`'s
    `_merge_odds_df` is inside `predict_date_cmd`, a click command.

    Refused, and therefore reported as an import error, rather than guessed at:
    an ambiguous key, a method, a def that closes over the enclosing frame (its
    free variables do not exist outside a call), and one that takes other than
    exactly one positional argument (its defaults live in the enclosing frame).
    """
    import inspect
    import types

    parts = tuple(dotted.split("."))
    if inspect.isclass(getattr(module, parts[0], None)):
        return None, f"NotReachable: {dotted} is a method, not a function"
    try:
        root = module.__spec__.loader.get_code(module.__name__)
    except Exception as exc:  # noqa: BLE001 - reporting, not handling
        return None, f"{type(exc).__name__}: no code for {module.__name__}: {exc}"

    found: list[types.CodeType] = []

    def walk(code: types.CodeType, names: tuple[str, ...]) -> None:
        for const in code.co_consts:
            if isinstance(const, types.CodeType):
                chain = names + (const.co_name,)
                if chain[-len(parts):] == parts:
                    found.append(const)
                walk(const, chain)

    walk(root, ())
    if len(found) != 1:
        return None, f"LookupError: {len(found)} defs match {dotted!r} in {module.__name__}"
    code = found[0]
    if code.co_freevars:
        return None, f"NotReachable: {dotted} closes over {code.co_freevars}"
    if code.co_argcount != 1 or code.co_kwonlyargcount:
        return None, f"NotReachable: {dotted} is not a one-argument function"
    return types.FunctionType(code, vars(module), code.co_name), None


def _normalize(value: Any) -> Any:
    """Round floats so 0.5238095238095238 and 0.52380952380952384 cluster."""
    if isinstance(value, bool):
        return f"bool:{value}"
    if isinstance(value, float):
        if math.isnan(value):
            return "nan"
        if math.isinf(value):
            return "inf" if value > 0 else "-inf"
        return round(value, 10)
    if isinstance(value, int):
        return float(value)
    if value is None:
        return None
    if isinstance(value, str):
        return f"str:{value}"
    return f"{type(value).__name__}:{value}"


def run(registry: Iterable[Impl] = REGISTRY) -> dict[str, Any]:
    results: dict[str, dict[str, Any]] = {}
    import_errors: dict[str, str] = {}

    for impl in registry:
        fn, err = _resolve(impl)
        if err is not None:
            import_errors[impl.label] = err
            results[impl.label] = {"_concept": impl.concept, "_error": _SENTINEL_IMPORT_FAILED}
            continue
        row: dict[str, Any] = {"_concept": impl.concept, "_note": impl.note}
        for name, value in GRIDS[impl.concept]:
            try:
                out = impl.adapter(fn, value) if impl.adapter is not None else fn(value)
                row[name] = _normalize(out)
            except Exception as exc:  # noqa: BLE001 - a raise IS the result
                row[name] = f"RAISED {type(exc).__name__}"
        results[impl.label] = row

    return {"results": results, "import_errors": import_errors}


def cluster(results: dict[str, dict[str, Any]], concept: str) -> list[dict[str, Any]]:
    """Group implementations by identical behaviour across the whole grid."""
    grid_names = [n for n, _ in GRIDS[concept]]
    buckets: dict[tuple, list[str]] = defaultdict(list)
    for label, row in results.items():
        if row.get("_concept") != concept or row.get("_error"):
            continue
        key = tuple(json.dumps(row.get(n), sort_keys=True) for n in grid_names)
        buckets[key].append(label)
    out = []
    for key, labels in buckets.items():
        out.append({
            "members": sorted(labels),
            "size": len(labels),
            "behaviour": {n: json.loads(v) for n, v in zip(grid_names, key)},
        })
    out.sort(key=lambda b: (-b["size"], b["members"][0]))
    return out


def disagreements(results: dict[str, dict[str, Any]], concept: str) -> list[dict[str, Any]]:
    """Per grid point, the distinct answers and who gives each."""
    out = []
    for name, value in GRIDS[concept]:
        by_answer: dict[str, list[str]] = defaultdict(list)
        for label, row in results.items():
            if row.get("_concept") != concept or row.get("_error"):
                continue
            by_answer[json.dumps(row.get(name), sort_keys=True)].append(label)
        if len(by_answer) > 1:
            out.append({
                "input": name,
                "value": repr(value),
                "answers": [
                    {"result": json.loads(k), "count": len(v), "impls": sorted(v)}
                    for k, v in sorted(by_answer.items(), key=lambda kv: -len(kv[1]))
                ],
            })
    return out


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def _short(label: str) -> str:
    """`syndicate.features.shared.foo:bar` -> `shared.foo:bar` for the matrix."""
    module, _, attr = label.partition(":")
    parts = module.split(".")
    if parts[:2] == ["syndicate", "features"]:
        parts = parts[2:]
    if len(parts) > 3:
        parts = parts[-3:]
    return ".".join(parts) + ":" + attr


def _fmt(value: Any) -> str:
    if value is None:
        return "None"
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


def report(payload: dict[str, Any], concepts: list[str], quiet: bool = False) -> int:
    results = payload["results"]
    failures = 0

    for concept in concepts:
        rows = [lbl for lbl, r in results.items() if r.get("_concept") == concept]
        ok = [lbl for lbl in rows if not results[lbl].get("_error")]
        clusters = cluster(results, concept)
        diffs = disagreements(results, concept)
        if len(clusters) > 1:
            failures += 1

        print(f"\n{'=' * 100}")
        print(f"CONCEPT: {concept}")
        print(f"  implementations: {len(rows)}   runnable: {len(ok)}   "
              f"behaviour clusters: {len(clusters)}   disagreeing inputs: {len(diffs)}")
        print("=" * 100)

        if not quiet and ok:
            grid_names = [n for n, _ in GRIDS[concept]]
            width = max(len(_short(lbl)) for lbl in ok)
            print("impl".ljust(width) + " | " + " ".join(n[:13].rjust(13) for n in grid_names))
            print("-" * (width + 3 + 14 * len(grid_names)))
            for lbl in sorted(ok, key=_short):
                row = results[lbl]
                cells = " ".join(_fmt(row.get(n))[:13].rjust(13) for n in grid_names)
                print(_short(lbl).ljust(width) + " | " + cells)

        print(f"\n  -- behaviour clusters ({len(clusters)}) --")
        for i, group in enumerate(clusters, 1):
            print(f"  [{i}] {group['size']} impl(s)")
            for member in group["members"]:
                print(f"        {member}")

        if diffs:
            print(f"\n  -- DISAGREEMENTS ({len(diffs)} grid points) --")
            for diff in diffs:
                print(f"  input {diff['input']} = {diff['value']}")
                for answer in diff["answers"]:
                    impls = [_short(i) for i in answer["impls"]]
                    shown = impls if len(impls) <= 4 else impls[:4] + [f"(+{len(impls) - 4} more)"]
                    print(f"      -> {_fmt(answer['result']):<20} x{answer['count']:<3} {', '.join(shown)}")

        card = scorecard(results, concept)
        reqs = REQUIREMENTS.get(concept, [])
        if card and reqs:
            survivors = [r["impl"] for r in card if r["met"] == r["total"]]
            print(f"\n  -- REQUIREMENTS ({len(reqs)}) --")
            for name, grid_input, expected, why in reqs:
                print(f"  {name}: {grid_input} -> {_fmt(expected)}")
                print(f"      {why}")
            print(f"\n  -- SCORECARD: {len(survivors)}/{len(card)} meet every requirement --")
            for row in card:
                mark = "PASS" if row["met"] == row["total"] else "fail"
                detail = "" if row["met"] == row["total"] else "  <- " + ", ".join(
                    f"{f['requirement']}={_fmt(f['actual'])}" for f in row["failed"])
                print(f"  [{mark}] {row['met']}/{row['total']}  {_short(row['impl'])}{detail}")
            if len(survivors) == 1:
                print(f"\n  OWNER (unique survivor): {survivors[0]}")
            elif survivors:
                print(f"\n  OWNER: {len(survivors)} implementations tie on requirements; "
                      "pick by module ownership, not by behaviour -- they are identical.")
            else:
                print("\n  OWNER: NONE of the current implementations meets every "
                      "requirement. The owner has to be written, not chosen.")

        if concept == "probability_to_american":
            trips = roundtrip()
            print(f"\n  -- ROUND TRIP (price it, read it back through the reference) --")
            for label, res in sorted(trips.items(), key=lambda kv: _short(kv[0])):
                worst = res["worst"]
                print(f"  {res['passed']}/{res['probes']} within {ROUNDTRIP_TOL}  {_short(label)}")
                if worst["error"] is not None:
                    print(f"        worst: p={worst['probe']} -> {_fmt(worst['priced'])} "
                          f"-> {worst['recovered']} (err {worst['error']})")

    if payload["import_errors"]:
        print(f"\n{'=' * 100}\nIMPORT FAILURES ({len(payload['import_errors'])}) "
              f"-- these implementations were NOT tested\n{'=' * 100}")
        for label, err in sorted(payload["import_errors"].items()):
            print(f"  {label}\n      {err}")

    if NOT_REACHABLE:
        print(f"\n-- not module-level, cannot be imported or shared ({len(NOT_REACHABLE)}) --")
        for where, why in NOT_REACHABLE:
            print(f"  {where}\n      {why}")

    missing = discover_unregistered()
    if missing:
        print(f"\n-- UNREGISTERED converter-shaped functions ({len(missing)}) --")
        print("   Add each to REGISTRY, or to NOT_A_SCALAR_CONVERTER with a reason.")
        for key in missing:
            print(f"  {key}")
        failures += 1
    else:
        print("\n-- coverage: every converter-shaped function is registered or excused --")

    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="emit machine-readable results")
    parser.add_argument("--quiet", action="store_true", help="skip the full value matrix")
    parser.add_argument("--concept", action="append", choices=sorted(GRIDS),
                        help="restrict to one concept (repeatable)")
    args = parser.parse_args(argv)

    concepts = args.concept or sorted(GRIDS)
    payload = run([i for i in REGISTRY if i.concept in concepts])

    if args.json:
        out = {
            "grids": {c: [n for n, _ in GRIDS[c]] for c in concepts},
            "results": payload["results"],
            "import_errors": payload["import_errors"],
            "clusters": {c: cluster(payload["results"], c) for c in concepts},
            "disagreements": {c: disagreements(payload["results"], c) for c in concepts},
            "requirements": {c: [
                {"name": n, "input": i, "expected": e, "why": w}
                for n, i, e, w in REQUIREMENTS.get(c, [])] for c in concepts},
            "scorecard": {c: scorecard(payload["results"], c) for c in concepts},
            "roundtrip": roundtrip() if "probability_to_american" in concepts else {},
            "not_reachable": [{"where": w, "why": y} for w, y in NOT_REACHABLE],
        }
        print(json.dumps(out, indent=2, sort_keys=True, default=str))
        failures = sum(1 for c in concepts if len(cluster(payload["results"], c)) > 1)
    else:
        failures = report(payload, concepts, quiet=args.quiet)

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
