"""Board row -> the Polymarket US market quoting it, and that market's price.

--------------------------------------------------------------------------
WHY THIS EXISTS
--------------------------------------------------------------------------

`portfolio_commit._venue_price_resolver` returns `(None, None)` for every venue
but Kalshi (`portfolio_commit.py:170`). So the `paper:polymarket` book has been
priced from the AGGREGATOR, not from Polymarket — a venue label on someone
else's prices. Any historical `paper:polymarket` P&L is not a Polymarket
result, and Stage D cannot rest on it.

This is Kalshi's `kalshi_board_join` for Polymarket, and it deliberately mirrors
that module's shape: two resolvers, keyed on the SAME identity the join matched
on, so a lookup can never pair a row with a price for a different bet.

--------------------------------------------------------------------------
THE SLUG IS A STRUCTURED KEY, AND THAT CHANGES THE JOIN'S CHARACTER
--------------------------------------------------------------------------

Measured 2026-08-24 across the live slate:

    aec-nfl-lac-ten-2025-11-02              moneyline
    asc-nfl-nyg-nyj-2026-08-28-pos-14pt5    spread,  +14.5
    tsc-nfl-tb-jax-2026-08-28-1q-17pt5      total,   1st quarter, 17.5
    astatc-mlb-pit-sd-2026-08-24-hits-jakman-gte2   player prop

`<prefix>-<league>-<away>-<home>-<date>[-<modifiers>]`. So the join is EXACT on
league, teams and date — not a similarity score. That matters because the
game-line join's measured failure mode was `side_not_a_team_in_this_game: 77`,
and a threshold cannot tell a miss from a wrong match. Here an unmatched row is
a fact.

It also means we never needed the teams endpoint, which 404s on this host
anyway.

--------------------------------------------------------------------------
WHAT IS REFUSED, BY NAME
--------------------------------------------------------------------------

Game lines (`h2h`, `spreads`, `totals`), plus the individually-admitted
families: `btts`, corners, and — as of 2026-09-01 — MLB PLAYER PROPS.

Player props were refused wholesale here for as long as resolving a slug token
like `jakman` to a roster name was a guess, because a prop priced by a guessed
player is a real order on the wrong person. That token is a guess NO LONGER:
the encoding was measured against the venue's own `question` text (99 ground
-truth pairs across 8 fixtures, 2026-09-01,
`.syndicate/findings_2026-09-01_polymarket_prop_census.md`) — and `jakman` is
Jake MANGUM, not any of the names a reader might have guessed. See
`_polymarket_player_token` for the rule and `_parse_player_prop` for the
admission bound. The join direction stays exact-or-refuse: we derive the token
from OUR `player_name` and require equality, so a venue token we cannot derive
is a COVERAGE miss, never a wrong-person match. `refusals` counts every drop
by reason, so coverage is diagnosable instead of merely low.
"""

from __future__ import annotations

import contextvars
import datetime as _dt
import re
from functools import lru_cache
from typing import Any, Collection, Iterable, Mapping, Sequence

__all__ = [
    "parse_slug",
    "market_web_url",
    "join_polymarket_to_board",
    "polymarket_price_resolver",
    "polymarket_ticker_resolver",
    "load_polymarket_markets",
    "MARKET_TYPE_TO_BOARD",
]

# The venue's type vocabulary -> the board's market names. Observed values only;
# an unseen type is refused rather than mapped to a plausible neighbour.
#
# DRAWABLE_OUTCOME -> h2h, added 2026-08-25: confirmed live in
# `POLYMARKET_US_GAMES` catalogue logs as a real game-market type (a 3-way
# home/draw/away shape -- soccer's moneyline). It was previously absent from
# this map entirely, which put it in `market_type_not_a_game_line` alongside
# PROP -- 5,810-6,612 of ~12,200-12,900 markets refused that way every cycle,
# the largest refusal bucket measured. Routed to the SAME generic path
# MONEYLINE already uses (`_outcome_probabilities` parses outcomes/prices
# generically; each outcome name is resolved independently via
# `team_aliases.canonical_team` downstream in `venue_quote_adapters`), so no
# type-specific parsing is added on an unconfirmed row shape -- an outcome
# that resolves to a club prices normally, and a "Draw" outcome (which no
# board `h2h` side asks for today) simply never matches anything and is
# dropped, the same way an unresolved club already is.
MARKET_TYPE_TO_BOARD: dict[str, str] = {
    "SPORTS_MARKET_TYPE_MONEYLINE": "h2h",
    "SPORTS_MARKET_TYPE_SPREAD": "spreads",
    "SPORTS_MARKET_TYPE_TOTAL": "totals",
    "SPORTS_MARKET_TYPE_DRAWABLE_OUTCOME": "h2h",
}

# THE BOARD MARKETS THIS JOIN CAN PAIR. `MARKET_TYPE_TO_BOARD.values()` plus
# the families admitted from a slug modifier rather than a venue type.
#
# DERIVED, NOT RETYPED. The board-side gate used to read
# `MARKET_TYPE_TO_BOARD.values()` directly, so admitting BTTS on the venue side
# left the board side still refusing it -- `board_market_not_a_game_line`, one
# half of the join fixed and the other silently not. Both halves now read this
# one name, which is the property this repo keeps insisting on: two guards that
# must agree should not be two literals.
_JOINABLE_BOARD_MARKETS: frozenset[str] = frozenset(MARKET_TYPE_TO_BOARD.values()) | {
    # Polymarket types both of these as PROP. BTTS is admitted by its slug
    # modifier, corners by its question text -- see the branch in the join.
    "btts",
    "alternate_totals_corners",
}

# ALTERNATE GAME LINES -- the board's name for a rung, not the venue's. The
# board splits a game's spreads/totals into the main line and its alternates
# (`spreads_alt` / `totals_alt`); Polymarket lists EVERY rung as its own
# single-line SPREAD/TOTAL market and has no "alt" type. So an alt row is a
# `spreads`/`totals` row at another line, and it pairs by the same line-bearing
# rule: the slug's line must equal the row's line exactly (signed-spread slot
# rule included), never a nearby rung.
#
# MEASURED 2026-10-24 (fleet, board 10-24): treated as spreads/totals, 13 of the
# 23 NBA alt rows in the live Suggested set pair, 271 of 568 NBA full-game alt
# rows on the shortlist. PER LEAGUE, from measurement: that board carried alts
# for NBA and for MLB segments only -- no NHL/NFL/NCAAF alt rows existed to
# replay -- so only NBA is admitted. Another league's alt row refuses by name
# (`alt_line_league_not_measured`) until its rows are replayed against its rungs.
_ALT_GAME_LINE_TO_BASE: dict[str, str] = {
    "spreads_alt": "spreads",
    "totals_alt": "totals",
}
_ALT_GAME_LINE_LEAGUES: frozenset[str] = frozenset({"nba"})
# MORE LEAGUES BY NAME, default none  [2026-12-06, lane portfolio-monitor]. The college and football owners
# now emit MODEL-ONLY rung rows (`synthetic=college_rung_ladder`, football `source=model_rung`) at every half
# point, so a venue rung finally has a board row at its exact line. `SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES`
# (comma list from `_ALT_GAME_LINE_OPT_IN_LEAGUES`) admits a league's alt rows only after its rows were
# replayed against that league's rungs; absent = NBA only, byte for byte. A spread rung still pairs only
# through the signed-spread rule, so ncaab/wncaab also need `SYNDICATE_POLYMARKET_SIGNED_SPREAD_LEAGUES`.
ALT_LINE_LEAGUES_ENV = "SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES"
# `nhl` [2026-12-06, lane nhl-period-lines]: `nhl/model_rungs.py` rows replayed against the 12-06 slate, 4 pregame
# games: off 0 -> 106 matched (66 totals, 40 puck lines), |row - venue| median 0.02-0.03, p90 0.06, 0 over 15 pp.
_ALT_GAME_LINE_OPT_IN_LEAGUES: frozenset[str] = frozenset({"ncaab", "wncaab", "nfl", "ncaaf", "nhl"})


def _alt_game_line_leagues() -> frozenset[str]:
    import os as _os

    raw = str(_os.environ.get(ALT_LINE_LEAGUES_ENV) or "")
    extra = {t.strip().lower() for t in raw.split(",") if t.strip()}
    return _ALT_GAME_LINE_LEAGUES | (extra & _ALT_GAME_LINE_OPT_IN_LEAGUES)


def _alt_game_line_base(market: Any, league: Any) -> str | None:
    """`spreads_alt` -> `spreads` (likewise totals) in an admitted league, else None.

    ONE function for both halves -- the join's board gate and `_resolver_key` --
    so a row the join admits is a row the resolvers can find, and an alt row in
    an unadmitted league can never resolve to a main-line match at the same rung.
    """
    base = _ALT_GAME_LINE_TO_BASE.get(str(market or "").strip().lower())
    if base is None or _norm(league) not in _alt_game_line_leagues():
        return None
    return base

# ---------------------------------------------------------------------------
# MLB PLAYER PROPS -- admitted per FAMILY, per LEAGUE, from measurement.
# ---------------------------------------------------------------------------
#
# Slug grammar, measured on 8 of 8 live fixtures 2026-09-01 against the
# venue's own `question` text (the field `persist_game_slate` drops; fetched
# from the public web gateway -- full evidence with all 98 (token, name)
# pairs in `.syndicate/findings_2026-09-01_polymarket_prop_census.md`;
# the implemented encoder reproduces 97 of 99, and both misses are the
# venue's own collision-extended forms, which fail SAFE -- underivable):
#
#     astatc-mlb-<away>-<home>-<date>-<family>-<playertoken>-gte<N>
#     e.g.  astatc-mlb-sd-cin-2026-09-01-hits-jacmer-gte2
#           "Will Jackson Merrill record at least 2 hits in SD vs CIN?"
#
# `gte<N>` is "at least N", so YES is the board's OVER at line N-0.5 BY THE
# MARKET'S OWN CONSTRUCTION -- the polarity is pinned by the slug the same way
# `_greater_than_line`'s `gt` token pins corners, not by a side constant.
#
# Values are the CANONICAL market keys (`market_keys._MLB`), the vocabulary
# `book_quotes` is keyed on and the board's own rows canonicalise into.
# MLB ONLY: these family tokens were measured on MLB slugs. Another league
# reusing a token (`k-` on cfb, say) stays refused until measured -- admission
# is per (family, league), the same rule BTTS and corners were admitted under.
_PROP_FAMILY_TO_BOARD: dict[str, str] = {
    "hits": "batter_hits",
    "tb": "batter_total_bases",
    "hr": "batter_home_runs",
    "hrr": "batter_hits_runs_rbis",
    "k": "strikeouts",
    "outs": "outs",
    "er": "earned_runs",
    "wa": "walks_allowed",
    "ha": "hits_allowed",
}

# The board-side gate for prop rows. DERIVED, NOT RETYPED -- the same rule
# `_JOINABLE_BOARD_MARKETS` states for game lines: two guards that must agree
# should not be two literals. Kept SEPARATE from the game-line set because a
# prop row must ALSO carry a player and a line; membership alone does not
# admit it (see the board loop).
_JOINABLE_PROP_BOARD_MARKETS: frozenset[str] = frozenset(_PROP_FAMILY_TO_BOARD.values())

# NBA AND NHL PLAYER PROPS  [2026-12-04, lane portfolio-monitor; user report "all props saying polymarket
# doesnt have them BUT they do"]. Measured on the fleet's persisted slate 2026-12-04 ~1:45 PM CST (21,906
# markets): the venue lists both leagues' player props in the SAME grammar as MLB,
# `astatc-<lg>-<away>-<home>-<date>-<family>-<playertoken>-gte<N>` with Yes/No outcomes --
#     nba: reb 158, pts 148, 3pm 125, pra 123, ast 96, stl 46, blk 18
#          e.g. astatc-nba-sa-dal-2026-12-04-pts-devvas-gte10 (Devin Vassell, 10+ points)
#     nhl: goals 263, pts 170, ast 128
#          e.g. astatc-nhl-sj-nyi-2026-12-04-goals-maccel-gte1
# -- and the join refused every one (`board_market_not_a_game_line` 3,274 board rows per build), because
# admission was MLB-only. NOT admitted: nhl `saves-<team>` (a team token, not a player), nba `dd`/`td`
# (no threshold), and every segment / race / margin family.
#
# ADMITTED PER LEAGUE BY `SYNDICATE_POLYMARKET_PROP_LEAGUES` (comma list), DEFAULT EMPTY: absent = MLB only,
# byte for byte today's join. The prop money path stays gated separately
# (`SYNDICATE_POLYMARKET_PROP_RESOLVERS`, off), so a league admitted here feeds the quote capture and the
# board's Polymarket price, never an order by itself.
_PROP_FAMILIES_BY_LEAGUE: dict[str, dict[str, str]] = {
    "mlb": _PROP_FAMILY_TO_BOARD,
    "nba": {
        "pts": "player_points",
        "reb": "player_rebounds",
        "ast": "player_assists",
        "3pm": "player_threes",
        "pra": "player_points_rebounds_assists",
        "stl": "player_steals",
        "blk": "player_blocks",
    },
    "nhl": {
        "goals": "player_goals",
        "pts": "player_points",
        "ast": "player_assists",
    },
    # NFL  [2026-12-06, lane portfolio-monitor]. MEASURED 2026-12-06 ~17:40Z, Sunday slate: ~3,400 NFL
    # `astatc-nfl-*` player props listed, 0 matched, because the league had no family map. Listed then:
    # recyd 530, td 456, rec 359, ryd 234, pyd 195, fpts 99, ptd 88, ratt/patt/pcmp 66 each, scrim 45,
    # int 44, lrec 38 (e.g. `astatc-nfl-jax-chi-2026-12-06-recyd-dswi-gte10`). Every family here is a
    # `gte<N>` count the board prices as over/under N-0.5, keyed to the board's own football vocabulary
    # (`market_keys._FOOTBALL`). NOT admitted: `td` (the board's anytime-TD row is yes/no with no line,
    # so it needs its own side/line rule in the join AND the executor), `int` (no canonical board key
    # yet), `fpts`/`scrim`/`lrec` (no board market). Reaches nothing until `nfl` is named in
    # `SYNDICATE_POLYMARKET_PROP_LEAGUES`.
    # `td` (anytime TD, 456 listed 12-06) is admitted too, as a YES/NO prop: see `YES_NO_PROP_MARKETS`.
    "nfl": {
        "td": "player_anytime_td",
        "recyd": "player_reception_yds",
        "rec": "player_receptions",
        "ryd": "player_rush_yds",
        "pyd": "player_pass_yds",
        "ptd": "player_pass_tds",
        "patt": "player_pass_attempts",
        "ratt": "player_rush_attempts",
        "pcmp": "player_pass_completions",
    },
}
PROP_LEAGUES_ENV = "SYNDICATE_POLYMARKET_PROP_LEAGUES"
# YES/NO PROPS: the board row states no line and a `yes`/`no` side ("Anytime TD", line None, side yes).
# The venue's `td-<player>-gte1` IS that contract: "at least 1" = over 0.5, Yes = yes. Only `gte1` can
# match (a line-less row means exactly one TD); `gte2` (2+ TDs) never does. Read by the join and by
# `execute_portfolio._gte_prop_disagreement` through `prop_row_line` / `prop_side_outcome`.
YES_NO_PROP_MARKETS = frozenset({
    "player_anytime_td", "player_double_double", "player_triple_double",
    "player_goal_scorer_anytime", "player_first_goal_scorer",
})

# NBA DOUBLE-DOUBLE / TRIPLE-DOUBLE, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-06). ABSENT = OFF.
#
# The venue lists them as `<family>-<player>` with NO `gte` token (`astatc-nba-pho-hou-2026-12-06-dd-milbri`,
# Yes/No): 65 dd on the 12-06 slate, plus td. The board carries `player_double_double` /
# `player_triple_double` rows with no line and sides Yes/No (82 + 23 that day), the same contract. The 3-modifier
# `gte` shape cannot read them, so they sat in the out-of-scope census. Read on BOTH roles that decode slugs: the
# join (refresh-worker) and `execute_portfolio._polymarket_gte_prop` (live-odds-worker).
YES_NO_PROP_FAMILIES_ENV = "SYNDICATE_POLYMARKET_NBA_DD_TD"
_YES_NO_PROP_FAMILIES_BY_LEAGUE: dict[str, dict[str, str]] = {
    "nba": {"dd": "player_double_double", "td": "player_triple_double"},
}


# SOCCER PLAYER PROPS, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-06). ABSENT = OFF.
#
# Measured 12-06: Polymarket listed 519 soccer prop markets (mls, sea, lal, lg1, lmx), the board carried 5,306 soccer
# player rows (930 anytime goalscorer, 918 first goalscorer, 530 assists), and 0 matched because no soccer family was
# mapped. The families: `g-<player>-gte1` IS "anytime goalscorer" (Yes = yes; `gte2` has no board row),
# `a-<player>-gte<N>` is assists over N-0.5, `fgs-<player>` (no `gte`) is first goalscorer. Not admitted: `ga`
# (goal or assist), `es` (exact score), `ftts` (first team to score) and `cor` (corners, joined elsewhere).
#
# THE VENUE PREFIXES MOST SOCCER PLAYER TOKENS WITH A COMPETITION CODE: `lalalebae`, `seagonram`, `lg1amigou`, and
# not always its own (`lg1diemor` sits in a `sea` slug), while MLS/Liga MX tokens are plain (`joaval`). The prefix is
# stripped only when what is left is still a full token, so the board's own 3+3 / 4+3 name encoders decide the player.
SOCCER_PROPS_ENV = "SYNDICATE_POLYMARKET_SOCCER_PROPS"
_SOCCER_PROP_FAMILIES: dict[str, str] = {"g": "player_goal_scorer_anytime", "a": "player_assists"}
_SOCCER_YES_NO_FAMILIES: dict[str, str] = {"fgs": "player_first_goal_scorer"}
_SOCCER_TOKEN_PREFIXES = ("lal", "lg1", "sea", "epl", "bun", "ere", "por", "efl", "mls", "lmx", "ucl", "uel")
_NOT_SOCCER_PROP_LEAGUES = frozenset({"cfb", "cbb", "lol", "cs2", "valorant", "dota2", "mlb", "nba", "nfl", "nhl"})


def _soccer_props_on() -> bool:
    import os as _os

    return str(_os.environ.get(SOCCER_PROPS_ENV) or "").strip().lower() in {"1", "on", "true", "yes"}


def _soccer_prop_league(league: Any) -> bool:
    """A slug league token that may carry soccer player props, while the env admits them."""
    token = str(league or "").strip().lower()
    return (
        _soccer_props_on()
        and bool(token)
        and token not in _NON_SOCCER_LEAGUE_TOKENS
        and token not in _NOT_SOCCER_PROP_LEAGUES
        and token not in _PROP_FAMILIES_BY_LEAGUE
    )


def _strip_soccer_token_prefix(token: str) -> str:
    for prefix in _SOCCER_TOKEN_PREFIXES:
        if token.startswith(prefix) and len(token) - len(prefix) >= 5:
            return token[len(prefix):]
    return token


def _yes_no_prop_families(league: Any) -> dict[str, str]:
    import os as _os

    if str(_os.environ.get(YES_NO_PROP_FAMILIES_ENV) or "").strip().lower() not in {"1", "on", "true", "yes"}:
        return {}
    return _YES_NO_PROP_FAMILIES_BY_LEAGUE.get(str(league or "").strip().lower()) or {}


def prop_row_line(market: Any, line: Any) -> float | None:
    """The row's prop line, or 0.5 for a line-less YES/NO prop row; None when unreadable."""
    value = _as_float(line)
    if value is None and str(market or "").strip().lower() in YES_NO_PROP_MARKETS:
        return 0.5
    return value


def prop_side_outcome(side: Any) -> str | None:
    """The `gte` contract's outcome a board side buys: over/yes -> `yes`, under/no -> `no`."""
    return {"over": "yes", "under": "no", "yes": "yes", "no": "no"}.get(str(side or "").strip().lower())
# Resolver lookups key a player prop by its CANONICAL market (`_resolver_key`). DEFAULT ON since the user's
# 2026-12-05 20:25:08Z "Load NHL poly tonight" (loaded by worker restarts, no env change, to spare a full
# down/up on a host under memory pressure). `0`/`off`/`false`/`no` restores the raw-market key.
CANONICAL_PROP_KEY_ENV = "SYNDICATE_POLYMARKET_CANONICAL_PROP_KEY"


def _canonical_prop_key_on() -> bool:
    import os as _os

    return str(_os.environ.get(CANONICAL_PROP_KEY_ENV) or "").strip().lower() not in {"0", "false", "no", "off"}


# NHL PERIOD LINES, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-06). ABSENT = OFF.
#
# Measured 12-06 on the fleet slate: Polymarket lists NHL period spreads (`asc-nhl-...-p1-neg-1pt5`, 40) and
# period totals (`tsc-nhl-...-p2-1pt5`, 84) for every game, and all of them refuse `segment_market_not_full_game`.
# The board's P1-P3 rows (lane nhl-period-lines, batch item Y) are `market` spreads/totals with `segment` p1-p3,
# the same wager on both sides. With this on, a p1-p3 spread or total is indexed under its OWN segment and pairs
# only with a board row carrying that segment, so a full-game row can never see a period contract or the reverse.
#
# NOT the period results (`atc-...-p1-<club>` / `-p1-draw`): that is a 3-way where a tied period loses both club
# legs, and the board's period h2h is a 2-way with the tie refunded. Different bets, so they stay refused.
NHL_PERIOD_LINES_ENV = "SYNDICATE_POLYMARKET_NHL_PERIOD_LINES"
_NHL_PERIOD_TOKENS = frozenset({"p1", "p2", "p3"})
_NHL_PERIOD_MARKETS = frozenset({"spreads", "totals"})


# NBA HALVES AND QUARTERS, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-07). ABSENT = OFF.
#
# Measured 12-07 on the fleet slate (`C:\tmp\pm_deposit\gapcensus.py nba`): Polymarket lists NBA first/second-half and
# quarter spreads and totals (`asc-nba-...-fh-...`, `tsc-nba-...-q3-...`, ~800 markets) and every one refuses
# `segment_market_not_full_game`, while the board carries h1/h2/q1-q4 `spreads`/`totals` rows with alternates (the
# same pairing Kalshi's `SYNDICATE_KALSHI_NBA_SEGMENT_LINES` admits). Half-point lines, so no push. On, the venue's
# `fh`/`sh`/`1h`/`2h`/`h1`/`h2` and `q1`-`q4`/`1q`-`4q` index under the board's spelling and pair only with a row at
# that segment. NOT the segment winners (`atc-...`): a tied half or quarter is a 3-way there.
NBA_SEGMENT_LINES_ENV = "SYNDICATE_POLYMARKET_NBA_SEGMENT_LINES"
_NBA_SEGMENT_TOKENS: dict[str, str] = {
    "fh": "h1", "1h": "h1", "h1": "h1", "sh": "h2", "2h": "h2", "h2": "h2",
    **{f"q{n}": f"q{n}" for n in (1, 2, 3, 4)}, **{f"{n}q": f"q{n}" for n in (1, 2, 3, 4)},
}


# NBA SEGMENT WINNERS, THREE-WAY, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-08). ABSENT = OFF.
#
# The venue lists `atc-nba-<away>-<home>-<date>-fh-<club>` / `-fh-draw` (and `q1`..`q4`, `sh`): one Yes/No binary per
# leg, 36 on 12-08, all refused `segment_market_not_full_game`. A tied half or quarter is the DRAW leg, so this is a
# three-way: it pairs ONLY with the board's book-quoted `h2h_3_way` row at the same segment (never the two-way segment
# `h2h`), leg by slug subject exactly as soccer's full-game three-way. Admitted for the first half and quarters 1-3
# only: the board has no h2 three-way row, and whether the venue's q4 includes overtime is unread (the books differ,
# `bet_status_nba._OVERTIME_RULES`). The Kalshi twin is `kalshi_catalogue.NBA_SEGMENT_WINNERS_ENV`.
NBA_SEGMENT_WINNERS_ENV = "SYNDICATE_POLYMARKET_NBA_SEGMENT_WINNERS"
THREE_WAY_MARKET = "h2h_3_way"
_NBA_THREE_WAY_TOKENS: dict[str, str] = {"fh": "h1", "1h": "h1", "h1": "h1", "q1": "q1", "1q": "q1", "q2": "q2",
                                         "2q": "q2", "q3": "q3", "3q": "q3"}
_NBA_THREE_WAY_SEGMENTS = frozenset(_NBA_THREE_WAY_TOKENS.values())


def nba_segment_winners_on() -> bool:
    import os as _os

    return str(_os.environ.get(NBA_SEGMENT_WINNERS_ENV) or "").strip().lower() in {"1", "on", "true", "yes"}


# NHL THREE-WAYS, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-08; NHL owner's rows ca9cdc659). ABSENT = OFF.
#
# The venue lists the regulation result as `atc-nhl-<away>-<home>-<date>-reg-<club|draw>` and each period's as
# `...-p1-<club|draw>` (12-08: reg 30, p1 30, p2/p3 draw legs only), typed PROP, Yes/No -- the NBA segment-winner
# shape. The NHL owner's `h2h_3_way` rows (`nhl/model_rungs.add_nhl_team_rows`, SYNDICATE_NHL_TEAM_ROWS) carry
# segment `full` for regulation (settled on periods 1-3 by `bet_status_nhl`) and `p1`..`p3`. `reg` maps to the board's
# `full`, so a regulation leg can never key against a period row, nor a period leg against regulation.
NHL_THREE_WAY_ENV = "SYNDICATE_POLYMARKET_NHL_THREE_WAY"
_NHL_THREE_WAY_SEGMENTS = frozenset({"full", "p1", "p2", "p3"})


def nhl_three_way_on() -> bool:
    import os as _os

    return str(_os.environ.get(NHL_THREE_WAY_ENV) or "").strip().lower() in {"1", "on", "true", "yes"}


def three_way_on(league: Any) -> bool:
    """This league's segment three-way switch: NBA `NBA_SEGMENT_WINNERS_ENV`, NHL `NHL_THREE_WAY_ENV`, else off."""
    lg = _norm(league)
    return nba_segment_winners_on() if lg == "nba" else (nhl_three_way_on() if lg == "nhl" else False)


def venue_three_way_segment(league: Any, modifiers: Sequence[str]) -> str | None:
    """The board segment of an admitted segment three-way slug, else None. NBA: one segment token (fh/q1/q2/q3).
    NHL: exactly `reg` (-> `full`) or one of `p1`..`p3`, then the leg. No env check: the executor's reader, on a role
    where the join's switch may not be set."""
    lg = _norm(league)
    tokens = [str(m).strip().lower() for m in modifiers or []]
    segments = [t for t in tokens if _SEGMENT_TOKEN.fullmatch(t)]
    if lg == "nba":
        return _NBA_THREE_WAY_TOKENS.get(segments[0]) if len(segments) == 1 else None
    if lg == "nhl" and len(tokens) == 2:
        if not segments and tokens[0] == "reg":
            return "full"
        if len(segments) == 1 and tokens[0] == segments[0] and segments[0] in {"p1", "p2", "p3"}:
            return segments[0]
    return None


def _venue_nba_three_way_period(parsed: Mapping[str, Any], board_market: Any) -> str | None:
    if not three_way_on(parsed.get("league")) or str(board_market or "") != "h2h":
        return None
    return venue_three_way_segment(parsed.get("league"), parsed.get("modifiers") or [])


def _board_nba_three_way_period(board_row: Mapping[str, Any], sport: Any) -> str | None:
    lg = _norm(board_row.get("sport") or sport)
    if not three_way_on(lg):
        return None
    segment = str(board_row.get("segment") or "").strip().lower()
    if lg == "nhl":
        segment = "full" if segment in {"", "full", "full_game", "game"} else segment
        return segment if segment in _NHL_THREE_WAY_SEGMENTS else None
    return segment if segment in _NBA_THREE_WAY_SEGMENTS else None


def _nba_segment_lines_on() -> bool:
    import os as _os

    return str(_os.environ.get(NBA_SEGMENT_LINES_ENV) or "").strip().lower() in {"1", "on", "true", "yes"}


def _nhl_period_lines_on() -> bool:
    import os as _os

    return str(_os.environ.get(NHL_PERIOD_LINES_ENV) or "").strip().lower() in {"1", "on", "true", "yes"}


def _admitted_period(league: Any, market: Any, modifiers: Sequence[str]) -> str | None:
    """The segment (NHL `p1`..`p3`; NBA `h1`, `h2`, `q1`..`q4`) a venue market or board row settles on, when that
    league's segment lines are admitted. Else None. Returns the BOARD's spelling, so both sides index alike.

    Exactly ONE segment token, and it must be a plain period/half/quarter: `p1` beside a team-total `tt` token, or
    any second segment marker, is not the plain segment line the board carries.
    """
    if str(market or "") not in _NHL_PERIOD_MARKETS:
        return None
    lg = _norm(league)
    if lg == "nhl" and _nhl_period_lines_on():
        allowed = {t: t for t in _NHL_PERIOD_TOKENS}
    elif lg == "nba" and _nba_segment_lines_on():
        allowed = _NBA_SEGMENT_TOKENS
    else:
        return None
    tokens = [str(m).strip().lower() for m in modifiers or []]
    segments = [t for t in tokens if _SEGMENT_TOKEN.fullmatch(t)]
    if len(segments) != 1:
        return None
    return allowed.get(segments[0])


def venue_spread_segment(league: Any, modifiers: Sequence[str]) -> str | None:
    """The board's spelling of a segment slug's ONE segment (NHL `p1`-`p3`; NBA `h1`, `h2`, `q1`-`q4`), whatever this
    role's admission env says, or None. The EXECUTOR's reader: it checks a slug the join already chose, on a role where
    the join's switches may not be set (the same split `ALL_MEASURED_SIGNED_SPREAD_LEAGUES` exists for)."""
    tokens = [str(m).strip().lower() for m in modifiers or []]
    segments = [t for t in tokens if _SEGMENT_TOKEN.fullmatch(t)]
    if len(segments) != 1:
        return None
    lg = _norm(league)
    if lg == "nhl":
        return segments[0] if segments[0] in _NHL_PERIOD_TOKENS else None
    if lg == "nba":
        return _NBA_SEGMENT_TOKENS.get(segments[0])
    return None


def _index_market(market: str, segment: str | None) -> str:
    """The index bucket: the market alone for the full game, `market@segment` for an admitted period."""
    return market if not segment else f"{market}@{segment}"


# NBA TEAM TOTALS, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-07). ABSENT = OFF.
#
# The venue lists one club's points as `tsc-nba-<away>-<home>-<date>-tt-<club>-fg-<line>` (280 on 12-07), typed TOTAL
# like the game total, so `_has_segment` refuses the `tt` token. The board now carries `team_totals` rows (one per
# club per line, `nba_team_total_rows`, `team` = the club's full name, `segment` full or h1). On, the venue market is
# indexed under `totals@tt:<home|away>[:h1]` from the slug's own club token (which must be the slug's away or home
# code: no name matching), and a board `team_totals` row looks up the bucket of its own club's ROLE in the fixture.
# Everything after the index (line agreement, over/under) is the plain totals path.
NBA_TEAM_TOTALS_ENV = "SYNDICATE_POLYMARKET_NBA_TEAM_TOTALS"
_TEAM_TOTAL_SEGMENTS = {"fg": None, "1h": "h1", "fh": "h1", "h1": "h1"}


def _nba_team_totals_on() -> bool:
    import os as _os

    return str(_os.environ.get(NBA_TEAM_TOTALS_ENV) or "").strip().lower() in {"1", "on", "true", "yes"}


# COLLEGE AND NHL TEAM TOTALS, ADMITTED PER LEAGUE (lane portfolio-monitor, 2026-12-08). ABSENT = OFF.
#
# `SYNDICATE_POLYMARKET_TEAM_TOTAL_LEAGUES`, a comma list of `ncaab`, `wncaab`, `nhl`. The same keying as NBA's:
# the slug's own club token picks home/away, the board row's `team` must be its own home_team/away_team.
#   * college: `tsc-cbb-<away>-<home>-<date>-tt-<club>-fg-<N>pt5`, Over/Under (12-08: 258+ on NCAAB), against the
#     college owner's `team_totals` rows (d27f6ac09, SYNDICATE_COLLEGE_TEAM_TOTAL_ROWS).
#   * NHL: `tsc-nhl-<away>-<home>-<date>-tt-<club>-<N>pt5` -- NO segment token, typed PROP with outcomes Yes/No. Yes is
#     OVER: on 12-08 every club's Yes falls as the line rises (veg 0.5 0.99 .. 5.5 0.09, 10 of 10 clubs).
#     Against the NHL owner's `team_totals` rows (ca9cdc659, SYNDICATE_NHL_TEAM_ROWS).
TEAM_TOTAL_LEAGUES_ENV = "SYNDICATE_POLYMARKET_TEAM_TOTAL_LEAGUES"
_TEAM_TOTAL_OPT_IN_LEAGUES = frozenset({"ncaab", "wncaab", "nhl"})
_TEAM_TOTAL_LEAGUE_ALIASES = {"cbb": "ncaab", "wcbb": "wncaab"}


def team_total_league_on(league: Any) -> bool:
    """NBA by `NBA_TEAM_TOTALS_ENV`; ncaab / wncaab / nhl when named in `TEAM_TOTAL_LEAGUES_ENV`; else off."""
    import os as _os

    lg = _norm(league)
    lg = _TEAM_TOTAL_LEAGUE_ALIASES.get(lg, lg)
    if lg == "nba":
        return _nba_team_totals_on()
    raw = str(_os.environ.get(TEAM_TOTAL_LEAGUES_ENV) or "")
    return lg in ({t.strip().lower() for t in raw.split(",") if t.strip()} & _TEAM_TOTAL_OPT_IN_LEAGUES)


def _any_team_totals_on() -> bool:
    return any(team_total_league_on(lg) for lg in ("nba", *_TEAM_TOTAL_OPT_IN_LEAGUES))


def nhl_team_total_yes_line(parsed: Mapping[str, Any]) -> float | None:
    """The line of an NHL Yes/No team-total slug (`tt-<club>-<N>pt5`, Yes = over), else None. No env check."""
    if _norm(parsed.get("league")) != "nhl":
        return None
    tokens = [str(m).strip().lower() for m in parsed.get("modifiers") or []]
    if len(tokens) != 3 or tokens[0] != "tt":
        return None
    return _slug_number(tokens[2])


def _venue_team_total_bucket(parsed: Mapping[str, Any], board_market: Any) -> str | None:
    """`tt:<role>[:h1]` for an admitted team-total slug (NBA, college, NHL), else None."""
    if not team_total_league_on(parsed.get("league")) or str(board_market or "") != "totals":
        return None
    tokens = [str(m).strip().lower() for m in parsed.get("modifiers") or []]
    if tokens.count("tt") != 1:
        return None
    at = tokens.index("tt")
    if _norm(parsed.get("league")) == "nhl":
        # No segment token: `tt-<club>-<N>pt5` and nothing else (the NHL shape is full game only).
        if nhl_team_total_yes_line(parsed) is None:
            return None
        tokens = [tokens[0], tokens[1], "fg", tokens[2]]  # read as the NBA/college shape: tt, club, fg, line
    if len(tokens) < at + 4 or tokens[at + 2] not in _TEAM_TOTAL_SEGMENTS:
        return None
    club = tokens[at + 1]
    role = "home" if club == str(parsed.get("home") or "").lower() else (
        "away" if club == str(parsed.get("away") or "").lower() else None)
    if role is None or str(parsed.get("home") or "").lower() == str(parsed.get("away") or "").lower():
        return None
    # Nothing else may qualify the market: one segment marker at most, and it is the one read above.
    others = [t for i, t in enumerate(tokens) if i not in (at, at + 1, at + 2) and _SEGMENT_TOKEN.fullmatch(t)]
    if others:
        return None
    seg = _TEAM_TOTAL_SEGMENTS[tokens[at + 2]]
    return f"tt:{role}" + (f":{seg}" if seg else "")


_TT_SWAP_LEAGUES = frozenset({"ncaab", "wncaab"})


def _tt_swapped_role_ok(board_row: Mapping[str, Any], parsed: Mapping[str, Any], sport: Any) -> bool:
    """A team-total slug from the OTHER role's bucket is this row's contract only when BOTH hold: the slug's two clubs
    are the board's two clubs in REVERSED order (each code resolves to the opposite role's club), and the slug's own
    club code resolves to this row's `team` and not to the other club. Anything unresolved refuses."""
    try:
        from syndicate.features.shared.team_aliases import teams_match as alias_match
    except Exception:
        return False
    home = board_row.get("home") or board_row.get("home_team")
    away = board_row.get("away") or board_row.get("away_team")
    team = board_row.get("team")
    tokens = [str(m).strip().lower() for m in parsed.get("modifiers") or []]
    if not home or not away or not team or tokens.count("tt") != 1 or tokens.index("tt") + 1 >= len(tokens):
        return False
    club = tokens[tokens.index("tt") + 1]
    other = str(parsed.get("home") or "").lower() if club == str(parsed.get("away") or "").lower() else (
        str(parsed.get("away") or "").lower() if club == str(parsed.get("home") or "").lower() else None)
    if other is None:
        return False
    if not (alias_match(sport, parsed.get("home"), away) and alias_match(sport, parsed.get("away"), home)):
        return False
    other_team = away if _norm(team) == _norm(home) else home
    return bool(alias_match(sport, club, team)) and not alias_match(sport, club, other_team)         and bool(alias_match(sport, other, other_team))


def _tt_role_is_other_club(board_row: Mapping[str, Any], parsed: Mapping[str, Any], sport: Any) -> bool:
    """True when the fixture resolves REVERSED, or the slug's club code resolves to the row's OTHER club."""
    try:
        from syndicate.features.shared.team_aliases import teams_match as alias_match
    except Exception:
        return True
    home = board_row.get("home") or board_row.get("home_team")
    away = board_row.get("away") or board_row.get("away_team")
    team = board_row.get("team")
    if not home or not away or not team:
        return True
    if alias_match(sport, parsed.get("home"), away) and alias_match(sport, parsed.get("away"), home):
        return True
    tokens = [str(m).strip().lower() for m in parsed.get("modifiers") or []]
    if tokens.count("tt") != 1 or tokens.index("tt") + 1 >= len(tokens):
        return True
    other_team = away if _norm(team) == _norm(home) else home
    return bool(alias_match(sport, tokens[tokens.index("tt") + 1], other_team))


# NBA WINNING MARGIN, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-08; basketball owner's rows 146086238).
# ABSENT = OFF. The venue lists `astatc-nba-<away>-<home>-<date>-wm-<club>-<lo>-<hi>` (and `-wm-<club>-21p`), typed PROP,
# Yes/No, 10 legs a game (12-08: 20 unmatched). The owner's `winning_margin` rows carry `team`, `margin_lo`,
# `margin_hi` (None for 21+), sides yes/no. Both sides key `wm:<role>:<lo>-<hi|p>`: the venue's role from the slug's own
# club token (away or home code, no name matching), the board's from `team` against its own home_team/away_team.
NBA_WINNING_MARGIN_ENV = "SYNDICATE_POLYMARKET_NBA_WINNING_MARGIN"
WINNING_MARGIN_MARKET = "winning_margin"


def nba_winning_margin_on() -> bool:
    import os as _os

    return str(_os.environ.get(NBA_WINNING_MARGIN_ENV) or "").strip().lower() in {"1", "on", "true", "yes"}


def venue_winning_margin_bucket(parsed: Mapping[str, Any]) -> str | None:
    """`wm:<role>:<lo>-<hi|p>` for an NBA winning-margin slug, else None. No env check."""
    if _norm(parsed.get("league")) != "nba":
        return None
    tokens = [str(m).strip().lower() for m in parsed.get("modifiers") or []]
    if len(tokens) not in (3, 4) or tokens[0] != "wm":
        return None
    club, home, away = tokens[1], str(parsed.get("home") or "").lower(), str(parsed.get("away") or "").lower()
    if home == away:
        return None
    role = "home" if club == home else ("away" if club == away else None)
    if role is None:
        return None
    if len(tokens) == 4 and tokens[2].isdigit() and tokens[3].isdigit() and int(tokens[2]) <= int(tokens[3]):
        return f"wm:{role}:{int(tokens[2])}-{int(tokens[3])}"
    if len(tokens) == 3 and tokens[2].endswith("p") and tokens[2][:-1].isdigit():
        return f"wm:{role}:{int(tokens[2][:-1])}-p"
    return None


def _board_winning_margin_bucket(board_row: Mapping[str, Any], sport: Any) -> str | None:
    if not nba_winning_margin_on() or _norm(board_row.get("sport") or sport) != "nba":
        return None
    team = _norm(board_row.get("team"))
    home, away = _norm(board_row.get("home_team")), _norm(board_row.get("away_team"))
    role = "home" if team and team == home else ("away" if team and team == away else None)
    if role is None or home == away:
        return None
    try:
        lo = int(board_row.get("margin_lo"))
        hi = None if board_row.get("margin_hi") is None else int(board_row.get("margin_hi"))
    except (TypeError, ValueError):
        return None
    return f"wm:{role}:{lo}-" + ("p" if hi is None else str(hi))


def _board_team_total_bucket(board_row: Mapping[str, Any], sport: Any) -> str | None:
    """`tt:<role>[:h1]` for a board `team_totals` row whose `team` is one of its own clubs, else None."""
    if not team_total_league_on(board_row.get("sport") or sport):
        return None
    team = _norm(board_row.get("team"))
    home, away = _norm(board_row.get("home_team")), _norm(board_row.get("away_team"))
    role = "home" if team and team == home else ("away" if team and team == away else None)
    if role is None or home == away:
        return None
    seg = str(board_row.get("segment") or "full").strip().lower()
    if seg in {"full", "full_game", "game"}:
        return f"tt:{role}"
    return f"tt:{role}:h1" if _NBA_SEGMENT_TOKENS.get(seg) == "h1" else None


def admitted_prop_leagues() -> frozenset[str]:
    """MLB always (today's admission); NBA / NHL only when named in `SYNDICATE_POLYMARKET_PROP_LEAGUES`."""
    import os as _os

    raw = str(_os.environ.get(PROP_LEAGUES_ENV) or "")
    extra = {t.strip().lower() for t in raw.split(",") if t.strip()}
    return frozenset({"mlb"} | (extra & set(_PROP_FAMILIES_BY_LEAGUE)))


# NHL CLUB SAVES, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-06; NHL owner's lead). ABSENT = OFF.
#
# The venue lists `astatc-nhl-<away>-<home>-<date>-saves-<club>-gte<N>` (55 on 12-06), settled on the CLUB's saves
# -- every goalie it dresses. The board priced one goalie (`SAVES`), so these never joined. The NHL owner's
# `team_total_saves` rows (`syndicate/features/nhl/prop_rungs.py`, `team` = the club's full name) are the same bet.
# The club token must be one of the slug's own two club tokens, and the board row's `team` must be its own
# `home_team` or `away_team`: both sides resolve to `club:home` / `club:away`, so no name matching is guessed.
NHL_CLUB_SAVES_ENV = "SYNDICATE_POLYMARKET_NHL_CLUB_SAVES"
NHL_CLUB_SAVES_MARKET = "team_total_saves"


def _nhl_club_saves_on() -> bool:
    import os as _os

    return str(_os.environ.get(NHL_CLUB_SAVES_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def _board_club_token(row: Mapping[str, Any]) -> str | None:
    """`club:home` / `club:away` for a club-saves board row, or None when its `team` is neither club."""
    team = _norm(row.get("team"))
    if not team:
        return None
    sides = [side for side in ("home", "away") if _norm(row.get(f"{side}_team")) == team]
    return f"club:{sides[0]}" if len(sides) == 1 else None


def _prop_board_markets(league: str, leagues: frozenset[str]) -> frozenset[str]:
    if league == "soccer" and _soccer_props_on():
        return frozenset(_SOCCER_PROP_FAMILIES.values()) | frozenset(_SOCCER_YES_NO_FAMILIES.values())
    if league not in leagues:
        return frozenset()
    club = frozenset({NHL_CLUB_SAVES_MARKET}) if league == "nhl" and _nhl_club_saves_on() else frozenset()
    return frozenset((_PROP_FAMILIES_BY_LEAGUE.get(league) or {}).values()) | frozenset(
        _yes_no_prop_families(league).values()
    ) | club

# `gte2` -> 2.0. At-least-N. Distinct from `_GT_TOKEN` (`gt10pt5`, strictly
# more than): both appear in venue slugs and they differ by half a rung.
_GTE_TOKEN = re.compile(r"^gte(?P<num>\d+)$")

# The venue's player token: 3+3 prefix encoding, plus the venue's OWN
# league-wide collision handling (a digit suffix -- `wilcon2` = William
# Contreras beside Willson -- or a longer prefix -- `bretbat` = Brett
# Bateman beside Brett Baty). We never derive those extended forms, so they
# can never match; the pattern still recognises them as player tokens so the
# row indexes and a miss shows up as `no_match` instead of out-of-scope.
_PROP_PLAYER_TOKEN = re.compile(r"^[a-z]{2,12}\d{0,2}$")

# `14pt5` -> 14.5. The venue writes decimals this way in slugs; reading it as an
# integer would price a +14.5 spread at +145.
_SLUG_NUMBER = re.compile(r"^(?P<sign>neg|pos)?(?P<whole>\d+)(?:pt(?P<frac>\d+))?$")

_SLUG_SHAPE = re.compile(
    r"^(?P<prefix>[a-z]+)-(?P<league>[a-z0-9]+)-(?P<away>[a-z0-9]+)-(?P<home>[a-z0-9]+)"
    r"-(?P<date>\d{4}-\d{2}-\d{2})(?:-(?P<rest>.+))?$"
)


def market_web_url(slug: Any) -> str | None:
    """The browsable page for a slug's GAME, or None.

    CONFIRMED BY THE USER 2026-08-25, one example, verbatim:

        slug  tsc-mlb-cin-sf-2026-08-25-7pt5
        url   https://polymarket.us/sports/mlb/mlb-cin-sf-2026-08-25

    So the address is `<league>-<away>-<home>-<date>` under `/sports/<league>/`:
    the slug's PREFIX and its MODIFIERS are both dropped.

    IT ADDRESSES THE GAME, NOT THE MARKET. Every market on one game -- the
    total at 7.5, the spread ladder, each prop -- collapses to this same URL,
    because the modifiers that distinguish them are exactly what the web form
    discards. Good enough to eyeball coverage, and not a per-market link; a
    coverage report that implied otherwise would send someone looking for a
    market the page does not single out.

    THE LEAGUE TOKEN IS POLYMARKET'S OWN, and that is confirmed rather than
    assumed. Both examples came from the user the same day:

        aec/tsc-mlb-cin-sf-2026-08-25    -> /sports/mlb/mlb-cin-sf-2026-08-25
        astatc-epl-cry-mnc-2026-08-28    -> /sports/epl/epl-cry-mnc-2026-08-28

    The second is the one that mattered. Syndicate calls that sport `soccer`
    and Polymarket calls the competition `epl`, so the open question was
    whether the web form spoke our vocabulary or theirs -- and it is theirs,
    unchanged from the slug. That makes every soccer row in the coverage gap
    checkable with a link built from what we already store, including the
    league codes (`lal`, `lg1`, `sea`, `bun`) we do not yet map.

    This repo still never fetches a Polymarket web page -- it has no business
    being that caller -- so a league neither example covers is a CANDIDATE
    built by the same rule, not a verified address.
    """
    parsed = parse_slug(slug)
    if not parsed:
        return None
    league = str(parsed.get("league") or "").strip()
    away = str(parsed.get("away") or "").strip()
    home = str(parsed.get("home") or "").strip()
    date = str(parsed.get("date") or "").strip()
    if not (league and away and home and date):
        return None
    return f"https://polymarket.us/sports/{league}/{league}-{away}-{home}-{date}"


def parse_slug(slug: Any) -> dict[str, Any] | None:
    """`<prefix>-<league>-<away>-<home>-<date>[-<modifiers>]`, or None.

    None on anything that does not match the shape. A slug we cannot parse is
    a market we cannot place, and inventing a parse for it is how a row gets
    joined to the wrong game.
    """
    text = str(slug or "").strip().lower()
    match = _SLUG_SHAPE.match(text)
    if not match:
        return None
    rest = match.group("rest") or ""
    return {
        "prefix": match.group("prefix"),
        "league": match.group("league"),
        "away": match.group("away"),
        "home": match.group("home"),
        "date": match.group("date"),
        "modifiers": [m for m in rest.split("-") if m],
    }


_DOUBLEHEADER_TOKEN = re.compile(r"^dh(?P<number>[1-9])$")


def _doubleheader_number(parsed: Mapping[str, Any]) -> int | None:
    """The `dhN` modifier of a doubleheader slug, or None for an ordinary game.

    Polymarket names each half of a doubleheader in EVERY market family's slug
    -- `aec-mlb-tb-nyy-2026-09-22-dh1`, `asc-...-dh2-neg-1pt5`,
    `tsc-...-dh1-f5-2pt5` (read from production 2026-09-22) -- and that token
    is the only thing that tells the two halves' contracts apart: league,
    date, clubs, market and line are all shared.
    """
    for token in parsed.get("modifiers") or ():
        match = _DOUBLEHEADER_TOKEN.match(str(token or "").strip().lower())
        if match:
            return int(match.group("number"))
    return None


def _slug_number(token: str) -> float | None:
    match = _SLUG_NUMBER.match(str(token or "").strip().lower())
    if not match:
        return None
    whole = match.group("whole")
    frac = match.group("frac") or ""
    try:
        value = float(f"{whole}.{frac}") if frac else float(whole)
    except ValueError:
        return None
    return -value if match.group("sign") == "neg" else value


def _line_from_modifiers(modifiers: Sequence[str]) -> float | None:
    """The LAST numeric modifier is the line, and the token BEFORE it is its sign.

    Two traps, both measured on real slugs:

    `tsc-nfl-tb-jax-2026-08-28-1q-17pt5` carries two numbers -- `1q` is a
    SEGMENT and `17pt5` is the line. Taking the first prices a full-game total
    at the first quarter's number.

    `asc-nfl-nyg-nyj-2026-08-28-pos-14pt5` puts the sign in its OWN token.
    `pos`/`neg` are not prefixes of the number, so a regex that only handles
    `neg14pt5` reads -14.5 as +14.5 -- the opposite side of the same spread, at
    a price that looks entirely reasonable.
    """
    tokens = [str(m).strip().lower() for m in (modifiers or [])]
    for index in range(len(tokens) - 1, -1, -1):
        value = _slug_number(tokens[index])
        if value is None:
            continue
        if index > 0 and tokens[index - 1] == "neg":
            return -abs(value)
        if index > 0 and tokens[index - 1] == "pos":
            return abs(value)
        return value
    return None


# League tokens that are definitively NOT soccer, so a club-code coincidence
# cannot reclassify them. These are the sports Syndicate models with their own
# board rows; anything else still reaches the soccer test below.
_NON_SOCCER_LEAGUE_TOKENS = frozenset({
    "mlb", "nba", "wnba", "nfl", "nhl", "ncaaf", "ncaab", "ncaabb",
})


# Venue league token -> the sport Syndicate's board stamps. Each entry is PROVEN
# by a venue count and a named fixture; see the block inside `_effective_league`.
_VENUE_LEAGUE_ALIASES: dict[str, str] = {
    # 2,194 venue rows vs zero under `ncaaf`, plus a named fixture match
    # (`sacst-emich`). Measured 2026-08-29.
    "cfb": "ncaaf",
    # College basketball, measured on the fleet slate 2026-11-04 17:10Z (lane
    # `polymarket-cbb-pairing`): `cbb` 1,052 markets (moneyline 396, spread 293,
    # total 363) and `wcbb` 410 (moneyline only), zero under `ncaab` / `wncaab`.
    # Named fixtures: `aec-cbb-longwd-stjoe-2026-11-04` ["Lancers","Hawks"] is
    # Longwood @ Saint Joseph's on the NCAAB board (its 150.5 total paired on a
    # read-only fleet join); `aec-wcbb-camp-ncst-2026-11-04` ["Fighting Camels",
    # "Wolfpack"] is Campbell @ NC State on the WNCAAB board, the same game as
    # Kalshi's KXNCAAWBGAME-26NOV04CAMPNCST.
    "cbb": "ncaab",
    "wcbb": "wncaab",
}


def _effective_league(
    parsed: Mapping[str, Any], soccer_tokens: Collection[str] | None = None
) -> str:
    """The slug's own league token, UNLESS both clubs resolve as soccer clubs.

    Measured 2026-08-25: Polymarket lists soccer per COMPETITION (a refused
    production row carried league token `eflc`, EFL Championship) while
    Syndicate stamps every soccer board row `sport="soccer"` uniformly --
    one umbrella sport, ten competitions (`soccer/sources.py`
    `LEAGUE_DISPLAY_NAMES`: epl/la_liga/bundesliga/serie_a/ligue_1/mls/
    eredivisie/primeira_liga/championship/belgian_pro_league), none of which
    is the literal string "soccer". A plain `parsed["league"] == sport`
    compare therefore can never match a soccer row -- the same class of bug
    the KXMLBGAME fix corrected one level down (there, a market key; here, a
    league key) -- and this lane has confirmed only ONE of Polymarket's
    competition tokens, not enough to build a translation table without
    guessing the rest.

    So this asks a question the rest of this module already trusts an answer
    for instead: do both clubs resolve as known soccer clubs via
    `team_aliases.canonical_team`? If so, the row is treated as league
    `"soccer"` regardless of its own token; if either club is unresolved (a
    real, counted gap -- ambiguous cross-league tri-codes are deliberately
    dropped by `_soccer_alias_to_name`) or the sport is not soccer at all,
    the literal token is returned unchanged, so mlb/nfl/nba/wnba/nhl are not
    touched by this at all.
    """
    league = str(parsed.get("league") or "")
    if league == "soccer":
        return league
    # THE VENUE'S NAME FOR A SPORT WE MODEL UNDER A DIFFERENT ONE.
    #
    # Applied BEFORE `_NON_SOCCER_LEAGUE_TOKENS` so the alias resolves rather
    # than being returned verbatim as its own league.
    #
    # PROVEN, NOT GUESSED -- and the first evidence for it was WRONG. The
    # `key_miss` diagnostic reports `market_indexed_under` as `sorted(...)[:4]`,
    # and `cfb` sorts first alphabetically, so it filled the cap on every market
    # it touched. The identical `['cfb|...']` list appeared under `wnba|totals`,
    # where `cfb` cannot possibly be the alias. That is truncation, not
    # attribution, and it was nearly recorded as a finding twice.
    #
    # What settles it, measured 2026-08-29T14:5xZ against the production slate:
    #
    #     cfb    h2h 180 | spreads 1265 | totals 749   = 2,194 rows
    #     ncaaf  nothing, under any market
    #     tsc-cfb-sacst-emich-2026-08-29-total-52pt5
    #
    # That last slug is Sacramento State @ Eastern Michigan -- the exact board
    # fixture in the refusal sample, same date, filed under `cfb`. A named
    # fixture on both sides is evidence a sorted-and-truncated list can never be.
    #
    # ONLY `cfb`. `nba`, `nhl`, `ncaab` and `ncaabb` also show zero venue rows
    # today, and that is AUGUST rather than an alias -- they are out of season,
    # so there is nothing to prove and a guessed mapping would be indistinguish
    # -able from a working one until their season started.
    aliased = _VENUE_LEAGUE_ALIASES.get(league)
    if aliased is not None:
        return aliased

    # A LEAGUE TOKEN WE ALREADY KNOW IS NOT SOCCER ENDS THE QUESTION HERE.
    #
    # This function's own docstring promised exactly that -- "so mlb/nfl/nba/
    # wnba/nhl are not touched by this at all" -- and the code never checked
    # the token. It asked only whether BOTH clubs resolve as soccer clubs, and
    # MLB tri-codes collide with soccer clubs:
    #
    #     min -> Minnesota United FC (MLS)      | Minnesota Twins
    #     ath -> Athletic Club (Bilbao)         | Athletics
    #     sd  -> San Diego FC                   | San Diego Padres
    #
    # So `tsc-mlb-min-ath-2026-08-25-10pt5` was indexed under league `soccer`
    # while its MLB board row looked up `mlb`, and the two could never meet.
    #
    # MEASURED 2026-08-25T18:49:14Z, in production, as a lost position: a
    # `totals under 10.5` on Minnesota Twins @ Athletics reached the placer
    # with `venue_ticker=None` because the join never paired it --
    # `POLYMARKET_NO_SLUG ... (type=NoneType)`. Tampa Bay @ Detroit filled
    # minutes earlier from the same code path, because `tb` and `det` happen
    # not to collide. The bug was invisible for exactly that reason: it hits
    # only the games whose codes overlap, so it reads as intermittent coverage
    # rather than as a rule.
    #
    # An explicit allowlist rather than a soccer denylist: a new Polymarket
    # competition token we have never seen should still be ABLE to reach the
    # soccer test, while a sport we model can never be reclassified out of
    # itself by a club-code coincidence.
    if league in _NON_SOCCER_LEAGUE_TOKENS:
        return league

    # THE COMPETITION WAS ALREADY PROVEN SOCCER BY ITS OWN SIBLING MARKETS.
    #
    # Checked BEFORE the per-row club test, because this is the case the row
    # test cannot answer: an ambiguous tri-code (`fcb` -- Bayern or Barcelona)
    # is deliberately dropped by `_soccer_alias_to_name`, so the row alone
    # looks unidentifiable while its competition is not in doubt. Optional so
    # every existing caller keeps its exact behaviour -- `None` means "no slate
    # in hand", and then this is the same function it always was.
    if soccer_tokens and league in soccer_tokens:
        return "soccer"

    try:
        from syndicate.features.shared.team_aliases import canonical_team
    except Exception:
        return league
    if canonical_team("soccer", parsed.get("home")) and canonical_team("soccer", parsed.get("away")):
        return "soccer"
    return league


def soccer_competition_tokens(markets: Iterable[Mapping[str, Any]]) -> frozenset[str]:
    """League tokens PROVEN to be soccer competitions, from the slate itself.

    THE GAP THIS CLOSES, measured in production 2026-08-27 through the new
    `/api/ops/polymarket/slate` reader:

        h2h markets in the slate      2,486 across 89 league tokens
        reachable by a soccer board row   111   (keyed `soccer`)

    `_effective_league` calls a row soccer only when BOTH clubs resolve via
    `canonical_team`. Any row with one unresolved club keeps its raw
    competition token -- `bun`, `arg2`, `bra`, `alsv` -- and the board, which
    stamps every soccer row `sport="soccer"`, looks up `("soccer", date,
    market)` and never sees it. Two rows on the SAME COMPETITION land in
    different buckets purely because of which clubs are playing:

        atc-lal-cel-osa-2026-08-16-cel   cel + osa resolve      -> "soccer"
        atc-bun-fcb-stu-2026-08-28-fcb   fcb ambiguous, dropped -> "bun"

    And `fcb` is ambiguous ON PURPOSE -- Bayern and Barcelona both claim it, so
    `_soccer_alias_to_name` drops it rather than guess. That refusal is correct
    per row and catastrophic per market: the safety behaviour silently removed
    the market from the board's reach.

    WHY THIS IS NOT THE TRANSLATION TABLE `_effective_league` REFUSED TO GUESS.
    Its docstring declined to hand-write a token->sport map on one confirmed
    example, and it was right to. Nothing here is hand-written. A token earns
    membership only when one of ITS OWN markets has BOTH clubs resolve as
    soccer clubs -- the same `canonical_team` test, the same evidence, just
    asked once per COMPETITION instead of once per ROW. A competition nobody
    can identify never joins the set, and a token invented by the venue
    tomorrow is admitted the moment one of its fixtures is recognisable.

    `_NON_SOCCER_LEAGUE_TOKENS` still short-circuits FIRST and is never
    consulted here, so the measured MLB collision (`min`->Minnesota United,
    `ath`->Athletic Club) cannot be reintroduced: `mlb` can never enter this
    set, whatever its tri-codes look like.

    TWO TESTS, UNIONED -- AND THE SECOND ONE IS WHY MLS WAS INVISIBLE.

    The test above is `canonical_team` on each club SEPARATELY, against the
    flat cross-league map. `_teams_match` already learned that this is too weak
    for soccer and falls back to `soccer_fixture_clubs`, which asks the same
    question as a PAIR: both codes inside ONE league, and exactly one league
    qualifying. That fallback is documented there as able to "add matches and
    never remove one". The identical argument applies one level up, to proving
    a COMPETITION -- and it was never applied here.

    MEASURED 2026-08-28, 9 MLS fixtures taken from the live slate:

        flat, both clubs resolve separately   0 of 9
        pair, `soccer_fixture_clubs`          1 of 9   (`tor-nyc`)

    One is enough: a token earns membership from ANY ONE of its fixtures. So
    `mls` goes from never-proven to proven, and all of its markets -- 30 h2h
    plus its spreads and totals -- become reachable by a board that stamps
    every soccer row `sport="soccer"`. Production before this: `no_match|
    soccer|h2h: 104`, i.e. EVERY soccer h2h row on the board.

    UNION, NOT REPLACEMENT, and that is load-bearing rather than caution. The
    pair test is STRICTER in places, not uniformly stronger: on the same
    sample `elv-lev` passes the flat test and returns None as a pair. Swapping
    one for the other would have bought MLS and silently sold a Bundesliga
    fixture. Either test proving a token is enough; neither can veto the other.
    """
    try:
        from syndicate.features.shared.team_aliases import (
            canonical_team,
            soccer_fixture_clubs,
        )
    except Exception:  # noqa: BLE001 -- the join must survive a missing resolver
        return frozenset()

    proven: set[str] = set()
    alias_table_broken = False
    for row in markets or ():
        parsed = parse_slug(row.get("slug") if isinstance(row, Mapping) else None)
        if parsed is None:
            continue
        league = str(parsed.get("league") or "")
        if (
            not league
            or league == "soccer"
            or league in _NON_SOCCER_LEAGUE_TOKENS
            # An ALIASED token names a sport we model, so it can never be a
            # soccer competition however its tri-codes happen to resolve. Same
            # guarantee `_NON_SOCCER_LEAGUE_TOKENS` gives the literal names, for
            # the tokens that reach the board under a different one.
            or league in _VENUE_LEAGUE_ALIASES
        ):
            continue
        if league in proven:
            continue
        home, away = parsed.get("home"), parsed.get("away")
        # DECLINING AND RAISING ARE DIFFERENT ANSWERS, and only one of them may
        # fall through.
        #
        # A resolver that RETURNS falsy has read the alias table and said "I do
        # not know this club" -- a healthy answer, and exactly the case the
        # pair test exists to take a second look at.
        #
        # A resolver that RAISES means the alias table itself is unreadable. Its
        # sibling lives in the same module and is built from the same artifacts,
        # so asking it next is not a second opinion; it is the same broken
        # source wearing a different name. `test_a_raising_resolver_yields_an_
        # empty_set_not_an_exception` pins this: a broken alias table must admit
        # NOTHING rather than admit tokens on whichever resolver happens to
        # still answer. Caught by that test when the first version of this
        # change fell through on both.
        try:
            if canonical_team("soccer", home) and canonical_team("soccer", away):
                proven.add(league)
            continue
        except Exception:  # noqa: BLE001
            # THE ALIAS TABLE IS UNREADABLE, AND THAT DISQUALIFIES BOTH TESTS.
            # `soccer_fixture_clubs` is built from the same artifacts, so
            # running the second pass now would admit tokens on the strength of
            # a source we have just been told is broken.
            alias_table_broken = True
            break
    if alias_table_broken:
        return frozenset(proven)
    for row in markets or ():
        # SECOND PASS, so the flat test above decides every row before the pair
        # test sees any. Interleaving them would make a token's membership
        # depend on slate order, which is the defect this lane fixed one file
        # over in `spread_sign_test`.
        parsed = parse_slug(row.get("slug") if isinstance(row, Mapping) else None)
        if parsed is None:
            continue
        league = str(parsed.get("league") or "")
        if (
            not league
            or league == "soccer"
            or league in _NON_SOCCER_LEAGUE_TOKENS
            # An ALIASED token names a sport we model, so it can never be a
            # soccer competition however its tri-codes happen to resolve. Same
            # guarantee `_NON_SOCCER_LEAGUE_TOKENS` gives the literal names, for
            # the tokens that reach the board under a different one.
            or league in _VENUE_LEAGUE_ALIASES
        ):
            continue
        if league in proven:
            continue
        try:
            if soccer_fixture_clubs(parsed.get("home"), parsed.get("away")):
                proven.add(league)
        except Exception:  # noqa: BLE001
            continue
    return frozenset(proven)


# `#595` step 2 -- DOES THE PRICE WE ASSIGN TO A SIDE BELONG TO THAT SIDE?
#
# --------------------------------------------------------------------------
# THE ASSUMPTION UNDER TEST, WHICH NOBODY HAS EVER CHECKED
# --------------------------------------------------------------------------
#
# FOUR call sites pair the venue's two arrays positionally -- so every
# Polymarket price in this system rests on `outcomes[i]` naming the club that
# `outcomePrices[i]` prices:
#
#   1x  `polymarket_board_join._outcome_probabilities`  `zip(names, prices)`
#   2x  `venue_quote_adapters._polymarket_sides`        `zip(outcomes, prices)`
#       -- TWO zips in that one function, which is why four sites live in three
#          functions and why "three" read as correct for so long
#   1x  `kalshi_polymarket_arb` (the Kalshi/Polymarket moneyline arb resolver)
#       `[(outcomes[0], price_a), (outcomes[1], price_b)]`
#
#   = 4 call sites across 3 functions. State BOTH numbers when you edit this:
#     the original said "three" and named a function "twice" in prose, so the
#     arithmetic was invisible and the stale total survived a reading by me.
#
# **THE COUNT WAS STALE: FOUR, NOT THREE**
# `[corrected 2026-10-20, lane polymarket-zip-site-enumeration]`. The original
# named sites 1 and 2 correctly -- `_polymarket_sides` really does zip twice --
# and omitted site 3 entirely. Sites 1 and 2 price a row for DISPLAY and
# ranking; **site 3 decides a TRADE across both legs**, so a misalignment there
# buys the wrong team on one side of a position taken specifically because the
# two sides disagreed. It is also the only one that pairs by explicit index
# rather than `zip`, which is why grepping this assumption for `zip` misses it.
#
# **AND THE "UNPROVEN" FRAMING BELOW UNDERSTATES WHAT THIS PACKAGE ALREADY
# KNOWS.** A SIBLING positional assumption on this same venue -- that
# `outcomes[0]` is the YES leg -- has been measured **FALSE**, and the modules
# that measured it say what it cost:
#
#   `polymarket_us_markets` says, in its own words:
#       "outcomes[0] IS NOT THE YES LEG, AND IT COST REAL MONEY"
#       "the YES leg is measurably NOT outcomes[0] (3 of 8 settled)"
#   `polymarket_us_orders` carries `yes_outcome_index()`, whose docstring
#       records a market where the YES leg is NOT `outcomes[0]`.
#
# Those are a different pairing from this one (leg identity, not club<->price),
# so they do not settle it -- but they are the same FAMILY of claim, and on this
# venue that family has a measured counterexample and a loss attached. Read the
# section below as "position is demonstrably unreliable here and this particular
# pairing has one supporting test", not as "nobody has looked".
#
# `tests/test_polymarket_zip_sites.py` pins this list: a FIFTH site fails the
# suite rather than silently joining an unaudited assumption.
#
# **CORRECTION TO THIS COMMENT AS FIRST WRITTEN.** It said the assumption was
# "asserted NOWHERE and proven NOWHERE". That is false and the error was mine:
# I searched `state.md` and `todo.md` and not `learnings.md`, where the proof
# is recorded at lines 3647-3651 (lane `local_bb0d1330`, 2026-08-28). It
# proposed misalignment, then refuted it: a TOTALS market, `under` at index 1
# priced 0.445 against a planned 0.4444, where misalignment would have read
# Over's ~0.555. Alignment proven at both indices, ~0.11 separation.
#
# **SO THE ACCURATE STATEMENT IS NEITHER "UNPROVEN" NOR "SETTLED":**
#
#     tested ONCE, on a TOTALS market, at ~0.11 separation
#     the doubt is a MONEYLINE, at 0.01 separation
#
# Different populations, and neither settles the other. That distinction is
# not pedantic, because THIS CODEBASE ALREADY CONTAINS THAT EXACT SPLIT:
# `_side_to_outcome` maps `over`/`under` BY NAME and measured 9-of-9 correct,
# while team sides had no name to fall back on and measured 3-of-8 WRONG. The
# venue demonstrably treats totals and moneylines differently for the SIDE, so
# assuming it treats them identically for the PRICE is unwarranted in the same
# way. One measurement, taken on the market type least likely to expose the
# failure, stands behind all three zip sites.
#
# The doubt arose when lane `portfolio-venue-and-side-integrity` measured
# `marketSides[].long` varying across `outcomes[0]`/`[1]`, and found one market
# where `marketSides` priced a club at `outcomePrices[0]` while the arrays said
# `[1]`. **Their separation was ONE CENT (0.51 vs 0.50)** and they flagged
# rather than asserted it, correctly -- a penny cannot carry this either.
#
# --------------------------------------------------------------------------
# WHY THIS TEST CAN CARRY IT WHERE A ONE-CENT GAP CANNOT
# --------------------------------------------------------------------------
#
# An inversion is not a small error. If we hand a side the OTHER side's price,
# the number lands near `1 - fair` rather than `fair` -- on a lopsided market
# that is a gap of tens of cents, not one. So the test compares the venue price
# we assigned against the BOOKS' own no-vig probability for the same side
# (`quote.fair_probability`, consensus across every book quoting it, wholly
# independent of Polymarket) and asks which hypothesis it sits closer to.
#
# **IT REFUSES TO SCORE WHAT IT CANNOT SEPARATE**, which is the lesson from
# this lane's spread-sign audit: a comparison whose two hypotheses are a cent
# apart returns ~0.5 forever and looks like weak evidence when it is none.
# Near a coin flip `fair` and `1 - fair` converge, so a market must be lopsided
# by `_ALIGN_MIN_EDGE` before it votes at all, and the winning hypothesis must
# beat the other by `_ALIGN_MIN_MARGIN`. Everything else is `too_close`, which
# is a real answer and is reported.
#
# A normal betting edge is a few points; these thresholds put the two
# hypotheses at least 0.20 apart, so an edge cannot masquerade as an inversion.
_ALIGN_MIN_EDGE = 0.10     # |fair - 0.5|: hypotheses >= 0.20 apart
_ALIGN_MIN_MARGIN = 0.10   # the winner must be closer by at least this much


def _classify_alignment(
    board_row: Mapping[str, Any],
    venue_probability: Any,
    key: str,
    counts: dict[str, int],
    samples: list[dict[str, Any]],
) -> str:
    """Classify one matched row as aligned / inverted / too_close / no_reference.

    RETURNS THE VERDICT NOW, AND THE CALLER REFUSES ON `inverted`. This used to
    say "Never decides", and that was the defect: it detected wrong-side pricing
    and let the order through.

    MEASURED 2026-08-29T19:38:25Z, after the leg fixes made these rows match:

        soccer|h2h|inverted 13  vs aligned 10
        mlb|h2h|inverted     2  ·  soccer|alternate_totals_corners|inverted 3

        'San Jose Earthquakes@Houston Dynamo' side=draw
             venue_p 0.79   book_fair 0.2285   complement 0.7715

    A draw priced at 0.79. `venue_p` tracks the COMPLEMENT, so the order pays
    the opposite outcome's price -- reported by the user as "orders going
    through at non-market prices". The inversion predates this lane (mlb|h2h and
    nfl|totals were inverted at 17:49Z, before any of today's leg work); what
    the leg fixes changed is how MANY rows reach it.

    The thresholds below are why this is safe to act on: a market must be
    lopsided by >= 0.20 before it votes at all, and the winning hypothesis must
    beat the other by >= 0.10, so an ordinary betting edge cannot masquerade as
    an inversion.
    """
    quote = board_row.get("quote") if isinstance(board_row.get("quote"), Mapping) else None
    fair = _as_float((quote or {}).get("fair_probability"))
    p = _as_float(venue_probability)
    if fair is None or p is None or not (0.0 < fair < 1.0) or not (0.0 < p < 1.0):
        counts[f"{key}|no_reference"] = counts.get(f"{key}|no_reference", 0) + 1
        return "no_reference"
    if abs(fair - 0.5) < _ALIGN_MIN_EDGE:
        # Too near a coin flip for `fair` and `1 - fair` to be told apart.
        counts[f"{key}|too_close"] = counts.get(f"{key}|too_close", 0) + 1
        return "too_close"
    d_aligned, d_inverted = abs(p - fair), abs(p - (1.0 - fair))
    if d_aligned + _ALIGN_MIN_MARGIN <= d_inverted:
        verdict = "aligned"
    elif d_inverted + _ALIGN_MIN_MARGIN <= d_aligned:
        verdict = "inverted"
    else:
        verdict = "too_close"
    counts[f"{key}|{verdict}"] = counts.get(f"{key}|{verdict}", 0) + 1
    if verdict == "inverted" and len(samples) < 8:
        samples.append({
            "board": f"{board_row.get('away_team')}@{board_row.get('home_team')}",
            "side": board_row.get("side"),
            "venue_p": round(p, 4),
            "book_fair": round(fair, 4),
            "complement": round(1.0 - fair, 4),
        })
    return verdict


def _canonical_fixture(sport: Any, home: Any, away: Any) -> frozenset[str] | None:
    """The two clubs as an UNORDERED, canonical pair -- or None if unreadable.

    --------------------------------------------------------------------------
    WHY THIS EXISTS AND WHY IT MUST NOT USE `teams_match`
    --------------------------------------------------------------------------

    `POLYMARKET_ORIENTATION` reported `soccer|h2h` flipping 10 of 106 tried, and
    10/106 is NOT the orientation rate. A row can fail to flip-match for a
    reason that has nothing to do with orientation -- most obviously, the venue
    never listed that fixture at all. Those rows sit in the denominator and
    cannot possibly reach the numerator.

    The denominator that makes it a rate is "rows whose fixture the venue lists,
    orientation aside". That question has to be answered WITHOUT the
    orientation-sensitive matcher, or it answers itself: `_teams_match` in
    either orientation is exactly what the flip test already does, so defining
    eligibility that way would make the rate 100% by construction and mean
    nothing.

    So this uses `canonical_team` on each token independently and compares the
    two clubs as a SET. Order cannot affect a set, which is the whole point.

    **IT IS A LOWER BOUND, STATED HERE SO THE NUMBER IS NOT OVER-READ.**
    `canonical_team` is stricter than `teams_match`: measured 2026-08-28,
    `canonical_team('soccer', 'rrc')` is None while
    `teams_match('soccer', 'rrc', 'Real Racing Club de Santander')` is True. A
    fixture whose venue tri-code will not canonicalise returns None here and is
    counted as UNREADABLE rather than as absent -- "listed but we cannot read
    it" and "not listed" are different facts and must not share a bucket, which
    is the same conflation `no_match` itself makes one level up.
    """
    if str(sport or "").strip().lower() != "soccer":
        # Only soccer needs this today, and canonicalising every MLB/NFL market
        # would cost a resolver call per market for a question nobody asks of
        # them. Non-soccer rows report as unreadable, which reads correctly:
        # this counter has nothing to say about them.
        return None
    try:
        from syndicate.features.shared.team_aliases import canonical_team
    except Exception:  # noqa: BLE001
        return None
    try:
        a, b = canonical_team("soccer", home), canonical_team("soccer", away)
    except Exception:  # noqa: BLE001
        return None
    if not a or not b or a == b:
        # `a == b` would collapse a fixture to a one-element set and match any
        # other self-pair, which is a wrong answer rather than a missing one.
        return None
    return frozenset((a, b))


# How far past the board's own date a soccer fixture may be looked up. `#545`
# builds TWO MATCHDAYS per league, and a league matchday cycle is a week, so a
# fortnight covers the horizon with room and still cannot reach a fixture the
# board is not carrying. Bounded rather than unbounded because the slate holds
# futures dated months out.
_FORWARD_HORIZON_DAYS = 14


def _forward_horizon_days(league: str) -> int | None:
    """How far past the board's date this LEAGUE's fixture may be looked up, or None.

    None means the league is never widened. The gate is a SAFETY argument, not a
    coverage one: widening pairs a board row dated today with a market filed
    under the day it is PLAYED, which is only sound where a club pair cannot
    repeat inside the horizon.

      soccer  14  two matchdays per league (`#545`); pairs do not repeat.
      ncaaf    7  one game a week; the board's own football horizon.
      nfl      7  one game a week; the board's own football horizon.
      mlb     --  NEVER. A series plays the SAME pair on consecutive days, so a
                  widened lookup could price tonight's game off tomorrow's market.

    The football numbers are READ from `kalshi_board_join._FORWARD_HORIZON_DAYS`
    rather than retyped, so the two venues' joins cannot disagree about how far
    ahead a football board row reaches. That dict has no MLB entry by design.

    Added 2026-09-11, lane `polymarket-slate-budget`. With this weekend's game
    lines finally stored, every NCAAF and NFL row still read `no_candidates`
    because this gate was soccer-only: `wanted ncaaf|2026-09-10|spreads`,
    `markets_for_our_league_date: []`, while 6,558 NCAAF spreads and 540 NFL
    spreads sat in the slate under Saturday and Sunday.
    """
    if league == "soccer":
        return _FORWARD_HORIZON_DAYS
    if league not in {"ncaaf", "nfl"}:
        return None
    try:
        from syndicate.features.shared.kalshi_board_join import (
            _FORWARD_HORIZON_DAYS as _BY_SPORT,
        )
    except Exception:  # noqa: BLE001 -- a horizon we cannot source is no widening
        return None
    days = _BY_SPORT.get(league)
    return int(days) if days else None


def _resolved_line(
    parsed: Mapping[str, Any],
    row: Mapping[str, Any],
    board_market: str,
    line_source: dict[str, int],
    gap_samples: list[dict[str, Any]],
) -> float | None:
    """The market's line: from the SLUG, else from the row's own `line` field.

    ------------------------------------------------------------------
    WHY A FALLBACK, measured 2026-08-29T16:11:39Z
    ------------------------------------------------------------------

    `no_match|soccer|alternate_totals_corners: 37`, and the sample says why:

        board    Rayo Vallecano @ Barcelona  alternate_totals_corners|over|13.5
        offered  ['lev-bet@None', 'lev-bet@None', ... ]

    `@None` is the candidate's own line. Corners is in
    `_LINE_BEARING_BOARD_MARKETS`, so a candidate with no line is SKIPPED --
    every corners rung was being discarded before it could be compared.

    The slug parser is not at fault: `cor-all-13pt5` resolves to 13.5 correctly.
    These corners slugs simply do not carry the number. The persisted slate row
    DOES keep a `line` field (`polymarket_us_markets._KEEP`), and this join has
    only ever read the slug -- the same shape as the corners `question` route
    and the `refusals`/`reasons` key: a field that exists, populated, unread.

    SLUG WINS WHEN IT HAS ONE. Every match working today is slug-derived, so the
    fallback can only add rows, never re-price an existing one. A disagreement
    between the two is COUNTED rather than silently resolved -- if the venue
    ever ships both and they differ, that is a fact worth a line in the log, not
    a preference buried in a helper.

    SELF-VERIFYING, DELIBERATELY. I cannot read a soccer PROP row from outside
    the worker -- `/api/ops/polymarket/slate` skips PROP before it samples -- so
    whether `row["line"]` is populated for corners is UNMEASURED at the time of
    writing. `line_source` reports where each line came from and
    `line_gap_samples` carries the real slug shape, so the next reading either
    shows the fallback firing or shows this is inert. Four routes this session
    looked installed and could not fire; this one says which it is.
    """
    slug_line = _line_from_modifiers(parsed.get("modifiers") or [])
    row_line = _as_float(row.get("line"))
    if slug_line is not None:
        if row_line is not None and abs(slug_line - row_line) > 1e-9:
            line_source[f"{board_market}|DISAGREE"] = (
                line_source.get(f"{board_market}|DISAGREE", 0) + 1
            )
        line_source[f"{board_market}|slug"] = line_source.get(f"{board_market}|slug", 0) + 1
        return slug_line
    if row_line is not None:
        line_source[f"{board_market}|row_field"] = (
            line_source.get(f"{board_market}|row_field", 0) + 1
        )
        return row_line
    line_source[f"{board_market}|none"] = line_source.get(f"{board_market}|none", 0) + 1
    # THE REAL SLUG SHAPE, for the families that carry no number anywhere. This
    # is the field that would have named the corners format without a guess.
    if len(gap_samples) < 6 and not any(
        g.get("market") == board_market for g in gap_samples
    ):
        gap_samples.append({
            "market": board_market,
            "slug": str(row.get("slug") or "")[:64],
            "row_line_raw": repr(row.get("line"))[:24],
        })
    return None


def _has_segment(modifiers: Sequence[str]) -> bool:
    """A period/quarter/half qualifier. `1q`, `2h`, `1p`, `f5`, `fh`, `sh`.

    Segment markets are refused: the board's `totals` means the FULL GAME, and
    pricing it from a first-quarter market is a different bet at a confident
    -looking number.

    `fh`/`sh` ARE SOCCER HALVES AND THIS SCREEN DID NOT CATCH THEM. Measured
    from `prop_modifier_census` 2026-08-29T04:14:58Z: the venue publishes
    `fh-btts` (62) and `sh-btts` (62) alongside full-game `btts` (62). The old
    pattern only matched a DIGIT-led half (`1h`, `2h`), so `fh` and `sh` fell
    through -- and because this screen runs AFTER the market is assigned, the
    BTTS branch had already keyed on `"btts" in modifiers`, which is true of
    all three. 124 first- and second-half contracts were therefore admitted as
    full-game BTTS.

    That is the same error the corners note one screen up warns about and the
    same one that cost $7.08 in MLB orders on 2026-08-28: a segment priced as
    the full game, at a number that looks entirely reasonable. It shipped in
    the BTTS admission earlier the same day and was invisible until the census
    printed the venue's own vocabulary -- the token set was ASSUMED to be
    digit-led because every previously-read sport's was.

    AND THEN THE VENUE WROTE THEM LETTER-FIRST, and nothing here noticed. Read
    from the fleet slate 2026-10-24T00:3xZ (21,624 markets), every period
    market in the in-season leagues is `<letter><digit>`, and ZERO slugs still
    carried a digit-led token:

        nba  q1..q4   321 totals + 202 spreads  tsc-nba-dal-ind-2026-10-23-q2-60pt5
        nhl  p1..p3   396 totals + 396 spreads  asc-nhl-mon-chi-2026-10-23-p1-neg-1pt5
        mlb  i1..     34 totals                 tsc-mlb-tb-mil-2026-10-23-i1-1pt5

    The old pattern returned False on all of them, so they were indexed as
    FULL-GAME lines. Where a rung collides that is a wrong price, not a miss:
    NHL's first-period `p1-pos-1pt5` sits beside the game's own `pos-1pt5`,
    and TB @ COL `spreads away 1.5` refused `ambiguous_polymarket_match` --
    the visible half. A game whose full-game rung was absent would have priced
    the period contract instead.

    TEAM TOTALS ARE THE SAME ERROR ONE LEVEL OVER. `tt-<club>` (and `tt1h`,
    `tt2h`) is ONE club's points, typed `SPORTS_MARKET_TYPE_TOTAL` exactly like
    the game total: 441 nba, 476 + 447 nfl, 1,427 + 1,278 cfb on the same
    slate. An NCAAF team total of 24.5 and a game total of 24.5 are both live
    rungs, and the board's `totals` means the game. Screened HERE so every
    consumer of this predicate (this join, `venue_quote_adapters`, the slate
    tiering in `polymarket_us_markets`) refuses them together.
    """
    return any(_SEGMENT_TOKEN.fullmatch(str(m).lower()) for m in modifiers or [])


# Board markets whose match REQUIRES the line to agree. `alternate_totals_corners`
# was missing and that was a real defect: a corners total is quoted at many rungs
# per fixture, so without the line every rung matched the same board row and they
# refused each other as ambiguous -- the same failure as the 3-way legs below,
# from the opposite cause.
_LINE_BEARING_BOARD_MARKETS = frozenset({"spreads", "totals", "alternate_totals_corners"})


# Digit-led (`1q`, `2h`, `1p`), letter-led (`q2`, `p1`, `h1`, `i1`), MLB first
# -N (`f5`), soccer halves (`fh`, `sh`) and team totals (`tt`, `tt1h`). See
# `_has_segment` for where each was read.
_SEGMENT_TOKEN = re.compile(
    r"(?:[1-4](?:q|h|p)|q[1-4]|p[1-3]|h[12]|i[1-9]|f[357]|fh|sh|tt(?:[12]h)?)"
)

# The board sides that name a ROLE rather than an outcome. Only these reach the
# subject logic below: `btts` and `totals` name their own outcome (`yes`/`no`,
# `over`/`under`) and the literal compare in `_probability_for_side` already
# resolves them. Routing those through a subject test would break a working
# family to fix a broken one.
_ROLE_SIDES = frozenset({"home", "away", "draw"})


# ---------------------------------------------------------------------------
# SIGNED SPREADS -- whose handicap each outcome is, MEASURED rather than assumed
# ---------------------------------------------------------------------------
#
# The venue names a spread's outcomes by HANDICAP (`["-12.50","+12.50"]`), so
# neither the literal compare nor `teams_match` can place a board side on them
# and every one refused `side_not_an_outcome_of_this_market`. That refusal was
# deliberate while nothing said which club owns which number (state_polymarket
# `STILL FAILING, deliberately: MLB spreads`).
#
# THE VENUE'S OWN CATALOGUE SAYS. `web.polymarket.us ... EventsService/
# GetEvents` returns `marketSides[i].team` and the `question` the slate drops:
#
#     asc-nba-min-orl-2026-10-23-pos-14pt5
#       "Will the MIN Timberwolves cover 14.5 vs the ORL Magic ...?"
#       marketSides ("+14.50", team=min, long), ("-14.50", team=orl)
#
# Read 2026-10-24T00:4xZ over 10 events: 1,442 of 1,442 spread sides (nba 950,
# nfl 246, cfb 154, nhl 72, mlb 20; full game and periods) put `outcomes[0]` on
# the slug's FIRST club at the slug's signed line and `outcomes[1]` on the
# second club at the opposite sign. `pos-12pt5` and `neg-12pt5` are BOTH
# listed, so the rule also decides WHICH market a row needs: a second-club row
# at +12.5 lives in `neg-12pt5` (first club -12.5), never in `pos-12pt5`,
# where +12.5 is the other club's handicap.
#
# Per league, from that measurement: soccer slugs are home-first
# (`_slug_is_home_first`) and ncaab/wnba were not in the sample, so they keep
# refusing until read.
_SIGNED_SPREAD_LEAGUES = frozenset({"mlb", "nba", "nhl", "nfl", "ncaaf"})

# COLLEGE BASKETBALL  [2026-12-06, lane portfolio-monitor]. Not in the 10-24 catalogue sample, so it
# refused. MEASURED 2026-12-06 ~18:20Z on the stored slate, anchored on each game's MONEYLINE (whose
# outcomes name the clubs): reading every `asc-` rung as "outcomes[0] = slug-first club at the slug's
# signed line", the first club's moneyline sat between its best minus rung and its best plus rung
# for exactly the outcome-0 reading in 27 of 27 cbb games and 29 of 29 wcbb games that bracketed one
# reading (control: nba 7 of 7); no game bracketed only the other reading. Every rung's outcomes[0]
# carried the slug's own signed line. ADMITTED ONLY BY NAME in `SYNDICATE_POLYMARKET_SIGNED_SPREAD_LEAGUES`
# (comma list of `ncaab`, `wncaab`), default empty: absent = today's refusal, byte for byte.
SIGNED_SPREAD_LEAGUES_ENV = "SYNDICATE_POLYMARKET_SIGNED_SPREAD_LEAGUES"
_SIGNED_SPREAD_OPT_IN_LEAGUES = frozenset({"ncaab", "wncaab"})
ALL_MEASURED_SIGNED_SPREAD_LEAGUES = _SIGNED_SPREAD_LEAGUES | _SIGNED_SPREAD_OPT_IN_LEAGUES


def _signed_spread_leagues() -> frozenset[str]:
    import os as _os

    raw = str(_os.environ.get(SIGNED_SPREAD_LEAGUES_ENV) or "")
    extra = {t.strip().lower() for t in raw.split(",") if t.strip()}
    return _SIGNED_SPREAD_LEAGUES | (extra & _SIGNED_SPREAD_OPT_IN_LEAGUES)

_SIGNED_HANDICAP = re.compile(r"^[+-]\d+(?:\.\d+)?$")


def _signed_spread_applies(league: Any, outcomes: Any, leagues: Collection[str] | None = None) -> bool:
    """A measured league's spread whose two outcomes are signed handicaps.

    `leagues` defaults to this role's admission (`_signed_spread_leagues`). The EXECUTOR passes every
    measured league instead: it only reads a slug the join already chose, and on live-odds-worker the
    env is not set (the same split that made NBA props refuse there, 12-05)."""
    if _norm(league) not in (_signed_spread_leagues() if leagues is None else leagues):
        return False
    names = [str(name).strip() for name, _ in (outcomes or ())]
    return len(names) == 2 and all(_SIGNED_HANDICAP.match(n) for n in names)


def _signed_spread_slot(side: Any, board_row: Mapping[str, Any]) -> int | None:
    """0 if the board side is the slug's FIRST club, 1 if the second, else None.

    Non-soccer slugs are `<away>-<home>` and `_teams_match` has already
    required the slug's away token to name the row's away club, so the role is
    the slot. A side spelled as a club name is translated through the row's
    own clubs; anything else refuses.
    """
    wanted = str(side or "").strip()
    role = wanted.lower()
    if role not in {"home", "away"}:
        role = ""
        for candidate_role in ("away", "home"):
            if _norm(board_row.get(f"{candidate_role}_team") or board_row.get(candidate_role)) == _norm(wanted):
                role = candidate_role
        if not role:
            return None
    return 0 if role == "away" else 1


def _signed_spread_slug_line(board_line: float, slot: int) -> float:
    """The slug line of the market quoting this club at `board_line`."""
    return board_line if slot == 0 else -board_line


_GT_TOKEN = re.compile(r"^gt(?P<num>\d+(?:pt\d+)?)$", re.IGNORECASE)


def _greater_than_line(parsed: Mapping[str, Any]) -> float | None:
    """The threshold in a `gt<number>` modifier, or None.

    `cor-all-gt10pt5` is "more than 10.5 corners". The `gt` is the venue SAYING
    which direction its `Yes` means, in the slug, and it is the reason the
    over/under map below is not a guess.
    """
    for token in parsed.get("modifiers") or []:
        match = _GT_TOKEN.match(str(token).strip())
        if match:
            return _slug_number(match.group("num"))
    return None


def _is_yes_no_market(outcomes: Any) -> bool:
    """A binary Yes/No contract, as opposed to one naming both teams."""
    return {_norm(name) for name, _ in (outcomes or ())} == {"yes", "no"}


# Name suffixes the venue's token encoding ignores: `fertat` is Fernando Tatis
# Jr., `michar` is Michael Harris II. Measured, not assumed -- see the census.
_PROP_NAME_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})


def _player_name_words(player_name: Any) -> list[str]:
    """The name words BOTH encoders read. One cleaner, not two that drift.

    Drops, in order: parenthetical groups -- our board disambiguates two real
    same-named players with them (`Max Muncy (2002)` is the Athletics' Muncy,
    b. 2002, beside the Dodgers' 1990 one) and the year was surviving cleaning
    to become the "surname" (`max200`, measured in production 2026-09-01
    20:30Z, classified player_not_listed with a token no venue will ever
    write); hyphens to spaces (the venue keys `Crow-Armstrong` off
    `armstrong`); diacritics and punctuation; generational suffixes; and
    pure-digit words, which can never be a name half regardless of where the
    board writes them.
    """
    import unicodedata

    text = str(player_name or "").strip().lower()
    if not text:
        return []
    text = re.sub(r"\([^)]*\)", " ", text)
    text = text.replace("-", " ")
    folded = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in folded if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9 ]", "", stripped)
    return [
        w for w in cleaned.split()
        if w and w not in _PROP_NAME_SUFFIXES and not w.isdigit()
    ]


def _polymarket_player_token(player_name: Any) -> str | None:
    """OUR player's name -> the venue's slug token, or None when underivable.

    The rule, validated on 97 of 99 measured (token, question-name) pairs
    across 8 fixtures on 2026-09-01 (the other 2 are the venue's own
    collision-extended forms, which this NEVER produces -- see below):

        first 3 of the FIRST NAME + first 3 of the SURNAME, lowercased
        - a first name shorter than 3 keeps its length: `tyfra` (Ty France),
          `jjble` (JJ Bleday), `joade` (Jo Adell)
        - suffixes dropped: `fertat` (Fernando Tatis Jr.)
        - the surname is the LAST space- or hyphen-separated word:
          `ellcru` (Elly De La Cruz), `petarm` (Pete Crow-Armstrong),
          `ajsha` (AJ Smith-Shawver)
        - diacritics and punctuation folded: `eugsua` (Eugenio Suarez),
          `julrod` (Julio Rodriguez)
        - board disambiguators dropped: `maxmun` (Max Muncy (2002))

    WHY DERIVE-AND-COMPARE STILL NEEDS A COLLISION GUARD. The venue
    disambiguates its token space LEAGUE-WIDE: `wilcon2` (William Contreras,
    beside Willson) and `bretbat` (Brett Bateman at 4+3, beside Brett Baty).
    We only produce the plain 3+3 form, so an EXTENDED venue token can never
    match ours -- a coverage miss, the refusal this module prefers. But the
    PLAIN form is not safe by construction: whichever of a same-named pair
    owns it at the venue, the OTHER one's name derives to exactly that plain
    token, and when the two appear in ONE fixture (Willson's and William's
    clubs meet repeatedly every season) a plain-token match would price the
    wrong person. That is what `prop_same_name_collision_at_venue` in the
    match loop refuses: both forms coexisting in the matched fixture makes
    the plain form's identity undecidable from our side, so BOTH same-named
    players refuse there. Board-side, two of OUR rows sharing a token in one
    game still refuse via `prop_player_token_ambiguous`.

    NAMED RESIDUAL, not closed: both players in one game, the venue listing
    ONLY the plain-owner, and our board quoting ONLY the extended-owner --
    no variant token exists anywhere to detect, and deciding it needs lineup
    knowledge the join does not have. Refusing every league-ambiguous token
    outright would cost the plain-owner's legitimate matches all season, so
    the fixture-scoped guard is the deliberate stopping point.
    """
    words = _player_name_words(player_name)
    if len(words) < 2:
        # One word cannot fill both halves of the encoding; inventing a
        # repeat would be the guess this function exists to avoid.
        return None
    return words[0][:3] + words[-1][:3]


# THE VENUE'S OTHER TOKEN FORMS, ADMITTED BY ENV (lane portfolio-monitor, 2026-12-06; football PR 184). ABSENT = OFF.
#
# Measured on NFL slugs: `C.J. Stroud` is `cstr` (the text before the first dot, not `cj`), and `Luke Schoonmaker` is
# `lukesch` (4+3). We derive only the plain 3+3 form, so both rows fall to `player_not_listed`. Under this switch a
# prop row that found NO plain-token contract may take a VARIANT token's contract, and only when all of these hold:
#   - the plain token is absent from the fixture's own contracts for that family (else the plain one is ours, or the
#     pair is a same-name collision the guard below must see);
#   - no OTHER board player in the same game derives that variant (plain or variant), so it names exactly one of ours;
#   - exactly one contract carries it at the row's line.
# A variant is never used when the plain token is listed, so every match that exists today is unchanged.
PROP_TOKEN_VARIANTS_ENV = "SYNDICATE_POLYMARKET_PROP_TOKEN_VARIANTS"


def _prop_token_variants_on() -> bool:
    import os as _os

    return str(_os.environ.get(PROP_TOKEN_VARIANTS_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def _polymarket_token_variants(player_name: Any) -> list[str]:
    """The venue's non-plain token forms for OUR name: dotted-initials (`cstr`) and 4+3 (`lukesch`)."""
    words = _player_name_words(player_name)
    if len(words) < 2:
        return []
    plain = words[0][:3] + words[-1][:3]
    out: list[str] = []
    raw_first = str(player_name or "").strip().lower().split()[0] if str(player_name or "").strip() else ""
    if "." in raw_first:
        initial = re.sub(r"[^a-z]", "", raw_first.split(".")[0])
        if initial:
            out.append(initial + words[-1][:3])
    if len(words[0]) > 3:
        out.append(words[0][:4] + words[-1][:3])
    return [t for t in dict.fromkeys(out) if t != plain]


# ONE BAD RUNG, NOT THE WHOLE LADDER, FOR PROPS (lane portfolio-monitor, 2026-12-06; football's MNF lead: Kupp,
# Shaheed and Flowers receiving yards, 29 rows refused by one out-of-order rung each). ABSENT = OFF.
#
# The whole-ladder rule stands for GAME lines: there, two contradicting rungs mean the fixture pairing itself is
# suspect (the 2026-08-29 soccer totals side error). A PROP ladder is keyed by its player token and family, so its
# pairing is exact; an out-of-order rung there is one stale or thin quote. Under this switch the join keeps the
# LARGEST set of rungs that is monotonic within the same 0.02 tolerance and drops the rest, but only when that drops
# at most a third of the ladder (and at least two rungs stay). Anything worse still condemns the whole ladder.
PROP_RUNG_DROP_ENV = "SYNDICATE_POLYMARKET_PROP_RUNG_DROP"
_RUNG_TOLERANCE = 0.02


def _prop_rung_drop_on() -> bool:
    import os as _os

    return str(_os.environ.get(PROP_RUNG_DROP_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


# GAME TOTALS rung drop (lane portfolio-monitor, 2026-12-08). ABSENT = OFF. A game `totals` ladder out of order condemned
# every rung of it; on 12-08 that was 63 of 86 NCAAB totals ladders, each off by 2-8 points at a rung or two of a thin book
# (over and under asks summing to ~1.2). With this on, a game TOTALS ladder drops only its out-of-order rungs, under the
# same cap as props (`_monotonic_rung_keep`: at most a third of the rungs, else the whole ladder still goes), so a ladder
# whose over/under mapping is flipped -- the soccer failure this check was built for -- still refuses whole. Spreads are
# NOT covered: a spread ladder's order also depends on which club the rung names. TEAM TOTALS (`totals@tt:<role>`, one
# club's ladder) are covered by the same switch from 12-08: Boston's 12-08 ladder (19 rungs, 91.5-127.5) went whole for
# stale tail quotes (Over 0.23 at 119.5 then 0.26 at 121.5) while its middle rungs were clean.
GAME_TOTAL_RUNG_DROP_ENV = "SYNDICATE_POLYMARKET_GAME_TOTAL_RUNG_DROP"


def _game_total_rung_drop_on() -> bool:
    import os as _os

    return str(_os.environ.get(GAME_TOTAL_RUNG_DROP_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def _monotonic_rung_keep(ordered: Sequence[tuple[float, float, int]], side: str) -> set[int] | None:
    """Indices of the largest monotonic subset of a line-sorted ladder, or None when too much would go.

    `over` must not rise with the line and `under` must not fall, each step within `_RUNG_TOLERANCE`. Ties in size
    keep the subset found first (lowest lines), which is deterministic.
    """
    n = len(ordered)
    if n < 2:
        return None
    best = [1] * n
    prev = [-1] * n
    for b in range(n):
        for a in range(b):
            rise = (ordered[b][1] - ordered[a][1]) if side == "over" else (ordered[a][1] - ordered[b][1])
            if ordered[b][0] > ordered[a][0] and rise <= _RUNG_TOLERANCE and best[a] + 1 > best[b]:
                best[b], prev[b] = best[a] + 1, a
    end = max(range(n), key=lambda k: (best[k], -k))
    keep: set[int] = set()
    while end != -1:
        keep.add(ordered[end][2])
        end = prev[end]
    dropped = n - len(keep)
    if len(keep) < 2 or dropped * 3 > n:
        return None
    return keep


def _polymarket_token_alt43(player_name: Any) -> str | None:
    """The 4+3 encoding of OUR OWN name, or None when it adds nothing.

    `bretbat` is Brett Bateman at 4+3 because Brett Baty collides at
    `brebat` -- the venue's longer-prefix collision mechanism, beside the
    digit suffix. This exists ONLY for the collision guard: seeing our own
    4+3 beside our plain 3+3 in one fixture proves a same-named pair there.
    It is never used to MATCH -- decoding which player owns which form is
    the guess this file refuses to make.
    """
    words = _player_name_words(player_name)
    if len(words) < 2 or len(words[0]) <= 3:
        return None
    return words[0][:4] + words[-1][:3]


def _parse_player_prop(parsed: Mapping[str, Any], leagues: frozenset[str] | None = None) -> dict[str, Any] | None:
    """`{market, token, line}` for an admitted player-prop slug, or None.

    The shape is exactly `<family>-<playertoken>-gte<N>` -- three modifiers,
    no more, no fewer. `yrfi` (one token), `ftts-tou` (two), `es-3-0`
    (numbers), and inning/segment shapes all fail this bound and stay in the
    out-of-scope census, which is where an unadmitted family must remain
    visible.

    MLB ONLY, by the raw slug league token: the family vocabulary was
    measured on MLB slugs and nowhere else. `k-` on some other league is not
    known to mean strikeouts, and admission-by-analogy is how a segment got
    priced as a full game twice in August.

    The line is `N - 0.5`: "at least N" is the board's OVER of N-0.5. Integer
    thresholds only -- a fractional `gte` has never been observed, and a shape
    we have not seen refuses rather than rounding.
    """
    league = str(parsed.get("league") or "")
    soccer = _soccer_prop_league(league)
    if not soccer and league not in (admitted_prop_leagues() if leagues is None else leagues):
        return None
    families = _SOCCER_PROP_FAMILIES if soccer else (_PROP_FAMILIES_BY_LEAGUE.get(league) or {})
    modifiers = [str(m).strip().lower() for m in (parsed.get("modifiers") or [])]
    if len(modifiers) == 2:
        # `<family>-<player>`: a line-less YES/NO prop (`dd`, `td`, soccer `fgs`), only while its env admits it.
        # Yes = the board's `yes`, at the join's line-less rule of 0.5 (`prop_row_line`).
        family, token = modifiers
        if soccer:
            token = _strip_soccer_token_prefix(token)
        yes_no = _SOCCER_YES_NO_FAMILIES if soccer else _yes_no_prop_families(league)
        board_market = yes_no.get(family)
        if board_market is None or not _PROP_PLAYER_TOKEN.match(token) or _GTE_TOKEN.match(token):
            return None
        return {"market": board_market, "token": token, "line": 0.5}
    if len(modifiers) != 3:
        return None
    family, token, threshold = modifiers
    if soccer:
        token = _strip_soccer_token_prefix(token)
    if league == "nhl" and family == "saves" and _nhl_club_saves_on():
        # `saves-<club>`: the club must be one of the slug's own two clubs (see NHL_CLUB_SAVES_ENV).
        gte = _GTE_TOKEN.match(threshold)
        side = [s for s in ("home", "away") if str(parsed.get(s) or "").strip().lower() == token]
        if not gte or len(side) != 1 or int(gte.group("num")) < 1:
            return None
        return {"market": NHL_CLUB_SAVES_MARKET, "token": f"club:{side[0]}", "line": int(gte.group("num")) - 0.5}
    board_market = families.get(family)
    if board_market is None:
        return None
    if not _PROP_PLAYER_TOKEN.match(token) or _GTE_TOKEN.match(token):
        return None
    gte = _GTE_TOKEN.match(threshold)
    if not gte:
        return None
    try:
        at_least = int(gte.group("num"))
    except ValueError:
        return None
    if at_least < 1:
        return None
    return {"market": board_market, "token": token, "line": at_least - 0.5}


def _prop_probability_for_side(side: Any, candidate: Mapping[str, Any]) -> float | None:
    """P(board side) of a `gte` prop from its Yes/No outcomes, or None.

    `over` -> `Yes` and `under` -> `No` is NOT the fixed-constant trap the
    Kalshi order path fell into: a `gte<N>` market's Yes IS the at-least side
    by the slug's own grammar, the way `_greater_than_line` reads `gt`. A
    market whose outcomes are not literally Yes/No refuses -- never a
    positional pick, and never `1 - p` on a one-sided quote (the venue quotes
    one-sided for real: a missing No is a missing price, not 1 - Yes).
    """
    wanted = prop_side_outcome(_norm(side))
    if wanted is None:
        return None
    for name, probability in candidate.get("outcomes") or ():
        if _norm(name) == wanted:
            return probability
    return None


def _subject_token(parsed: Mapping[str, Any]) -> str:
    """The slug's trailing SUBJECT -- who the Yes/No contract is ABOUT.

    `atc-epl-liv-not-2026-08-29-liv` is "Liverpool win?", `-draw` is "draw?".
    Numbers and period tokens are skipped so a subject is never read off a line
    or a half qualifier.
    """
    for token in reversed(parsed.get("modifiers") or []):
        text = str(token).strip().lower()
        if not text or _slug_number(text) is not None or _SEGMENT_TOKEN.fullmatch(text):
            continue
        return text
    return ""


def _subject_is_side(
    candidate: Mapping[str, Any], board_row: Mapping[str, Any], side: Any, sport: Any
) -> bool:
    """Is this Yes/No contract the one the board's ROLE side is asking about?

    ------------------------------------------------------------------
    WHY THIS EXISTS: soccer h2h is THREE markets, not one.
    ------------------------------------------------------------------

    Polymarket splits a 3-way into one binary per outcome, with the subject in
    the slug. MEASURED 2026-08-29T05:16:29Z, the sample says it literally:

        offered: ['liv-not@None', 'liv-not@None', 'liv-not@None', ...]

    All three carry the same fixture and `line=None`, so all three passed the
    candidate filter, and the ambiguity guard -- correctly -- refused rather
    than picking one by iteration order: `ambiguous_polymarket_match: 186`.

    The guard was never the problem. Nothing was reading the leg.

    AND THE SECOND HALF, which the same fact causes: the outcomes are literally
    `["Yes","No"]`, so `_probability_for_side` could not map a board side onto
    them either -- "Liverpool" is not "Yes". That is
    `side_not_an_outcome_of_this_market`. One root, two counters.

    REFUSES RATHER THAN GUESSING. An unreadable subject returns False, which
    costs a match; assigning a leg positionally would price the wrong team at a
    confident-looking number, and this file already refuses a positional pick in
    `_probability_for_side` and `_side_for_team` for that reason.
    """
    wanted = str(side or "").strip().lower()
    subject = _subject_token(candidate.get("parsed") or {})
    if not subject or wanted not in _ROLE_SIDES:
        return False
    if wanted == "draw" or subject == "draw":
        # A draw contract can only ever be the draw leg, in either direction.
        return wanted == "draw" and subject == "draw"

    # ------------------------------------------------------------------
    # THE BOARD'S OWN TEAM NAMES DECIDE. THE SLUG'S POSITIONS NEVER DO.
    # ------------------------------------------------------------------
    #
    # This used to check `subject == parsed[wanted]` FIRST and return True on
    # it. `parse_slug` documents the shape as `<away>-<home>` and applies it to
    # every sport. MEASURED 2026-08-31, two live orders, both wrong-side:
    #
    #   atc-lal-osa-get-2026-08-31-get   board: Getafe @ CA Osasuna, we bet HOME
    #     parsed as away=osa home=get -> subject 'get' == parsed['home'] -> TRUE
    #     bought GETAFE. Osasuna WON. The bet LOST. -$5.96.
    #   atc-sea-ata-bol-2026-08-31-bol   board: Bologna @ Atalanta, we bet HOME
    #     parsed as away=ata home=bol -> subject 'bol' == parsed['home'] -> TRUE
    #     bought BOLOGNA.
    #
    # SOCCER SLUGS ARE `<home>-<away>`; MLB'S ARE `<away>-<home>`. Verified on
    # MLB from the venue's own outcome order -- `aec-mlb-bal-col` reports
    # away_index=1 = Baltimore Orioles, and `bal` is the FIRST token. So the
    # positional convention is SPORT-DEPENDENT and the parser has one rule.
    #
    # The alias check below was already here, as a third-stage fallback, and it
    # answers all four legs of both fixtures correctly (`get`/Getafe True,
    # `get`/CA Osasuna False, and so on). It never ran, because the positional
    # branch returned first -- and the "definitive NO" branch could not save it
    # either, since that reads the SAME inverted parse and so confirms the wrong
    # answer rather than contradicting it. Two checks, one shared broken input.
    #
    # So the positional parse is gone from this decision entirely. It is not
    # repaired here: `parse_slug`'s soccer orientation is used elsewhere for
    # FIXTURE matching, where both teams are present and the roles do not
    # change which game is found, and widening this fix into that is a
    # different change with a different blast radius.
    #
    # REFUSES WHEN IT CANNOT TELL, which is this file's existing rule and the
    # reason the wrong-side loss was possible at all: a confident answer from a
    # broken input is worse than no answer.
    other = "away" if wanted == "home" else "home"
    ours = _subject_names_team(subject, (board_row or {}).get(f"{wanted}_team"), sport)
    theirs = _subject_names_team(subject, (board_row or {}).get(f"{other}_team"), sport)
    if ours and not theirs:
        return True
    # Names the OTHER side, or names both, or names neither: all refuse. Both
    # is a resolver that cannot separate the teams, and neither is a subject we
    # cannot place -- guessing from either is what this function exists to stop.
    return False


def _subject_names_team(subject: Any, team: Any, sport: Any) -> bool:
    """Does the slug's subject token name THIS team, by the alias resolver?

    False on anything unresolvable -- an absent team, a missing resolver, or a
    raise. The caller treats False as "cannot confirm", and every path that
    cannot confirm refuses.
    """
    if not str(team or "").strip():
        return False
    try:
        from syndicate.features.shared.team_aliases import teams_match as alias_match
    except Exception:  # noqa: BLE001
        return False
    try:
        return bool(alias_match(sport, subject, str(team)))
    except Exception:  # noqa: BLE001
        return False


def _norm(value: Any) -> str:
    return "".join(ch for ch in str(value or "").lower() if ch.isalnum())


def load_polymarket_markets(*, overlay: bool | None = None) -> tuple[list[Mapping[str, Any]], float | None]:
    """The persisted slate, or `([], None)`.

    `overlay` (default: `SYNDICATE_VENUE_WS_OVERLAY`, absent = off) replaces the
    prices of in-play markets with a streamed quote fresher than 20 s
    (`venue_ws_quotes.overlay_polymarket_rows`).

    Reads the ARTIFACT rather than the venue, like every other consumer in this
    layer: a second independent caller per venue is a documented incident class
    (`#139/#144`, `#148`).
    """
    try:
        from syndicate.features.shared.polymarket_us_markets import GAME_SLATE_ARTIFACT
        from syndicate.features.shared.refresh_state_store import read_json_file, reports_root

        payload = read_json_file(reports_root().joinpath(*GAME_SLATE_ARTIFACT))
    except Exception:
        return [], None
    if not isinstance(payload, Mapping):
        return [], None
    rows = payload.get("markets")
    if not isinstance(rows, list):
        return [], None
    fetched_at = payload.get("fetched_at")
    kept = [r for r in rows if isinstance(r, Mapping)]
    try:
        from syndicate.features.shared import venue_ws_quotes

        if venue_ws_quotes.venue_ws_overlay_enabled() if overlay is None else overlay:
            kept = venue_ws_quotes.overlay_polymarket_rows(kept)
    except Exception as exc:  # a broken overlay must never empty the slate
        print(f"[polymarket_board_join] WS_OVERLAY_FAILED {type(exc).__name__}", flush=True)
    return kept, (
        float(fetched_at) if isinstance(fetched_at, (int, float)) else None
    )


def _outcome_probabilities(row: Mapping[str, Any]) -> tuple[list[tuple[str, float]] | None, str]:
    """`([(outcome_name, probability)], reason)`. `reason` is "" on success.

    WHY THIS RETURNS A REASON RATHER THAN JUST None. Measured 2026-08-24, the
    first live run: `outcomes_unreadable: 132` (1.7% of 7,940). That single
    counter lumps four different things together, and they call for opposite
    responses — a market with a missing field is broken, while a market quoted
    on ONE SIDE ONLY is a real, tradeable market this join was silently
    discarding. Naming them is how we find out which.

    A one-sided quote is known to exist on this venue: a logged row carried
    `outcomes=["Yes","No"]` against `outcomePrices=["0.0010"]`, and a parallel
    lane measured 88% of soccer live prop quotes as one-sided.
    """
    import json

    def _list(value: Any) -> list[Any] | None:
        if isinstance(value, list):
            return value
        if isinstance(value, str) and value.strip():
            try:
                parsed = json.loads(value)
            except Exception:
                return None
            return parsed if isinstance(parsed, list) else None
        return None

    raw_names, raw_prices = row.get("outcomes"), row.get("outcomePrices")
    if raw_names in (None, "") or raw_prices in (None, ""):
        return None, "outcomes_field_missing"

    names, prices = _list(raw_names), _list(raw_prices)
    if names is None or prices is None:
        return None, "outcomes_not_a_json_list"
    if not names or not prices:
        return None, "outcomes_empty"
    if len(names) != len(prices):
        # THE ONE-SIDED CASE, and deliberately still a refusal for now.
        # Pairing positionally would assume `prices[0]` belongs to
        # `names[0]` -- plausible, unverified, and wrong half the time if it
        # is not. On a two-outcome market that is a real order on the opposite
        # team. Counted separately so the decision can be made on data.
        return None, "outcomes_count_mismatch"

    out: list[tuple[str, float]] = []
    for name, price in zip(names, prices):
        try:
            out.append((str(name), float(price)))
        except (TypeError, ValueError):
            return None, "price_not_numeric"
    return out, ""


def join_polymarket_to_board(
    markets: Sequence[Mapping[str, Any]],
    board_rows: Sequence[Mapping[str, Any]],
    *,
    sport: str | None = None,
    selected_date: str | None = None,
) -> dict[str, Any]:
    """Pair each board row with the Polymarket market quoting the same bet.

    The body is `_join_polymarket_to_board_impl`. This wrapper gives that one
    call its own `_teams_match` memo (see `_TEAMS_MATCH_MEMO`) and always
    clears it afterwards, so no memoised answer outlives the join -- or the
    alias maps, or a test's monkeypatch -- that produced it.
    """
    token = _TEAMS_MATCH_MEMO.set({})
    learned_token = _LEARNED_PAIRS.set(_learn_moneyline_pairs(markets, board_rows))
    try:
        return _join_polymarket_to_board_impl(
            markets, board_rows, sport=sport, selected_date=selected_date
        )
    finally:
        _LEARNED_PAIRS.reset(learned_token)
        _TEAMS_MATCH_MEMO.reset(token)


def _join_polymarket_to_board_impl(
    markets: Sequence[Mapping[str, Any]],
    board_rows: Sequence[Mapping[str, Any]],
    *,
    sport: str | None = None,
    selected_date: str | None = None,
) -> dict[str, Any]:
    """Pair each board row with the Polymarket market quoting the same bet.

    Every drop is COUNTED BY REASON. A join that reports only its hit count
    cannot be improved: `matched=0` is the same number whether the slugs failed
    to parse, the date was wrong, or the venue simply does not quote the sport.
    """
    refusals: dict[str, int] = {}
    # `dhN` contracts: candidates kept for their own half, and candidates
    # skipped (another half's contract, or a half whose number is unreadable).
    doubleheader_matched = [0]
    doubleheader_refused = {"other_half": 0, "half_unresolved": 0}
    # Shapes behind the parse refusals. A count says how many; only a sample
    # says WHAT, and every unexplained refusal this week needed the sample.
    shapes: list[dict[str, Any]] = []

    def refuse(reason: str) -> None:
        refusals[reason] = refusals.get(reason, 0) + 1

    # THE OUT-OF-SCOPE WORK LIST. Complete counts keyed by (venue type, league)
    # plus one sampled row each -- the same shape that turned Kalshi's
    # `unreadable_title` from a number into an actionable list.
    out_of_scope_counts: dict[str, int] = {}
    out_of_scope_samples: list[dict[str, Any]] = []
    out_of_scope_seen: set[str] = set()

    # A BOARD ROW THE VENUE COULD NOT BE PAIRED WITH -- BOTH SIDES, NOT A COUNT.
    #
    # MEASURED 2026-08-25T18:49:14Z: a `totals under 10.5` position on Minnesota
    # Twins @ Athletics reached the placer with `venue_ticker=None`, because
    # nothing was ever stamped at commit time:
    #
    #   POLYMARKET_NO_SLUG -- venue_ticker unset (type=NoneType)
    #   LIVE_ORDER rejected market=totals side=under line=10.5
    #
    # The order path was right to refuse; the gap is the JOIN. And the join
    # reported it as `no_matching_polymarket_market: 54` -- a number with no
    # way to tell "the venue does not list this game" from "the venue lists it
    # under a name we do not recognise". Those need opposite responses, and
    # guessing between them is what has cost this session repeatedly.
    #
    # `Athletics` is a live example of why the distinction matters: the club
    # moved, so `ATH` / `OAK` / `SAC` are all plausible venue spellings and our
    # club map carries only `ATH`. This prints what the BOARD wanted beside the
    # blobs the VENUE offered for the same league, date and market, so the
    # answer is read rather than inferred.
    unmatched_counts: dict[str, int] = {}
    unmatched_samples: list[dict[str, Any]] = []
    unmatched_seen: set[str] = set()

    # THE COMPLETE CLASSIFICATION beside the bounded sample. The samples above
    # decompose ONE row per (kind, league, market); a RATE needs the whole
    # population, and "2 of 3 samples are rung-misses" is an anecdote wearing a
    # percentage. `<class>|<family>` -> count, counted for EVERY prop no-match
    # row, so `rung_miss|batter_hits / no_match|mlb|batter_hits` is readable
    # from one log line. Invariant, asserted in tests: per family, the class
    # counts sum exactly to `no_match|mlb|<family>`.
    prop_unmatched_classes: dict[str, int] = {}

    # token -> sorted venue lines, for ONE fixture+family. Built at most once
    # per (family, date, fixture) per join and shared by the classifier and
    # the sample builder -- two scanners over the same candidates would be two
    # implementations that must agree, which is the two-guards trap. Cache is
    # naturally bounded by families x dates x fixtures on the slate.
    prop_fixture_profiles: dict[tuple[str, str, str], dict[str, list[float]]] = {}

    def _prop_fixture_profile(
        board_row: Mapping[str, Any],
        board_market: str,
        league: str,
        date: str,
        candidates: Sequence[Mapping[str, Any]],
    ) -> dict[str, list[float]]:
        cache_key = (
            board_market,
            date,
            str(board_row.get("event_id") or "")
            or f"{board_row.get('away_team')}|{board_row.get('home_team')}",
        )
        cached = prop_fixture_profiles.get(cache_key)
        if cached is not None:
            return cached
        profile: dict[str, list[float]] = {}
        for c in candidates:
            cand_prop = c.get("prop")
            if not isinstance(cand_prop, Mapping):
                continue
            cand_token = str(cand_prop.get("token") or "")
            if not cand_token:
                continue
            if not _teams_match(
                board_row, c["parsed"], board_row.get("sport") or sport,
                board_fixtures.get((league, date)),
            ):
                continue
            slot = profile.setdefault(cand_token, [])
            if c.get("line") is not None and float(c["line"]) not in slot:
                slot.append(float(c["line"]))
        for slot in profile.values():
            slot.sort()
        prop_fixture_profiles[cache_key] = profile
        return profile

    def _note_unmatched(
        kind: str,
        board_row: Mapping[str, Any],
        board_market: str,
        league: str,
        date: str,
        candidates: Sequence[Mapping[str, Any]],
        prop_token: str | None = None,
        prop_profile: Mapping[str, Sequence[float]] | None = None,
    ) -> None:
        key = f"{kind}|{league}|{board_market}"
        unmatched_counts[key] = unmatched_counts.get(key, 0) + 1
        if key in unmatched_seen or len(unmatched_samples) >= 10:
            return
        unmatched_seen.add(key)
        sample: dict[str, Any] = {
            "kind": kind,
            "board": f"{board_row.get('away_team')} @ {board_row.get('home_team')}"[:52],
            "want": f"{board_market}|{board_row.get('side')}|{board_row.get('line')}",
            "date": date,
            # WHAT THE VENUE HAD for the same league/date/market. Empty means it
            # listed nothing; a populated list beside a failed match means the
            # game is there and the PAIRING is what failed.
            "offered": [
                f"{c['parsed']['away']}-{c['parsed']['home']}@{c.get('line')}"
                for c in list(candidates)[:5]
            ],
        }
        if prop_token is not None:
            # WHO THE PROP IS ABOUT, because for a prop the fields above name
            # everything EXCEPT the player: `want` is market|side|line and
            # `offered` is fixtures drawn unfiltered from the whole
            # (league, date, market) bucket. Measured 2026-09-01T18:20:10Z:
            # ~230 `no_match|mlb|<prop market>` per cycle, and a token-encoding
            # miss -- `wilcon2` (William Contreras) or `bretbat` (Brett
            # Bateman), the venue's own collision-extended forms our derived
            # 3+3 encoding deliberately never produces -- was indistinguishable
            # in the sample from a rung the venue does not list or a player it
            # does not list. (`prop_modifier_census` cannot see them either:
            # it strips digit-bearing tokens, so `wilcon2`-class rows collapse
            # to bare family shapes there.)
            #
            # `fixture_tokens` is the venue's player tokens for the SAME
            # fixture and family, NEAR tokens first -- collision-extended
            # forms share the 3-char first-name prefix (`wilcon2`/`wilcon`,
            # `bretbat`/`brebat`), so ordering on that prefix keeps them
            # inside the bound instead of truncated behind teammates.
            # `token_lines` is the venue's rungs for OUR token in this
            # fixture. One read now decomposes:
            #   token-miss         near variant in fixture_tokens, ours absent
            #   rung-miss          token_lines non-empty, our line not in them
            #   player-not-listed  fixture_tokens filled by other players only
            #   fixture-miss       offered non-empty, fixture_tokens empty
            #
            # Derived from the SHARED fixture profile (see
            # `_prop_fixture_profile`) when the caller already built one for
            # the complete classifier; the no_candidates call site passes none
            # and the empty-bucket scan below produces empties at zero cost.
            # Profile keys keep candidate insertion order, so near-first here
            # orders identically to the original per-sample scan.
            # Diagnostic only: nothing here changes what is matched.
            if prop_profile is None:
                prop_profile = _prop_fixture_profile(
                    board_row, board_market, league, date, candidates
                )
            near_tokens = [t for t in prop_profile if t[:3] == prop_token[:3]]
            far_tokens = [t for t in prop_profile if t[:3] != prop_token[:3]]
            sample["player"] = str(board_row.get("player_name") or "")[:28]
            sample["token"] = prop_token
            sample["fixture_tokens"] = (near_tokens + far_tokens)[:6]
            sample["token_lines"] = list(prop_profile.get(prop_token) or ())[:6]
        unmatched_samples.append(sample)

    def _note_out_of_scope(venue_type: str, parsed: Mapping[str, Any], row: Mapping[str, Any]) -> None:
        key = f"{venue_type}|{parsed.get('league')}"
        out_of_scope_counts[key] = out_of_scope_counts.get(key, 0) + 1
        if key in out_of_scope_seen or len(out_of_scope_samples) >= 14:
            return
        out_of_scope_seen.add(key)
        out_of_scope_samples.append({
            "key": key,
            "slug": str(row.get("slug") or "")[:64],
            # THE PAGE, so a coverage gap is CHECKABLE rather than just
            # counted. Until the user supplied one confirmed URL on
            # 2026-08-25, this repo had never seen a browsable Polymarket
            # address and the coverage audit refused to construct one -- which
            # left its whole gap table unactionable. It addresses the GAME, not
            # the individual market; see `market_web_url`.
            "url": market_web_url(row.get("slug")),
            # THE QUESTION IS THE PAYLOAD HERE. A slug says which game; only the
            # question says what the bet IS, and that is what decides whether a
            # parser can be written for the family.
            "question": str(row.get("question") or "")[:90],
            "outcomes": str(row.get("outcomes") or "")[:60],
        })

    # Index the venue side once, keyed on what a board row can be asked for.
    index: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    # ONE PASS OVER THE SLATE FIRST, so a competition proven soccer by any of
    # its fixtures is keyed `soccer` for ALL of them -- including the rows whose
    # own tri-codes are ambiguous and deliberately unresolvable. Derived once
    # rather than per row: the test is per COMPETITION, and running it inside
    # the loop would make it depend on iteration order.
    soccer_tokens = soccer_competition_tokens(markets)
    # league token -> a bounded set of its club codes. See the note at the
    # assignment below for why the CODES and not just a count.
    unproven_league_tokens: dict[str, set[str]] = {}
    # `<league>|<market>` -> rows that would pair if the fixture's sides were
    # swapped. Diagnostic only; the flip is never applied.
    orientation_flip_counts: dict[str, int] = {}
    # THE DENOMINATOR. Unmatched rows the flip was actually TRIED on, per
    # `<league>|<market>`. Without it, a sport absent from the rescue counter
    # above is indistinguishable from a sport the flip never ran on.
    orientation_flip_attempts: dict[str, int] = {}
    # THE ELIGIBILITY SPLIT. `listed` is the denominator that makes
    # `flipped` a rate; `not_listed` is coverage; `unreadable` is the
    # honest third bucket where we cannot tell. See `_canonical_fixture`.
    orientation_listed: dict[str, int] = {}
    orientation_not_listed: dict[str, int] = {}
    orientation_unreadable: dict[str, int] = {}
    # HOW listing was established. `by_canonical` is independent of the
    # orientation matcher; `by_flip_only` is not. See the split below.
    orientation_listed_by_canonical: dict[str, int] = {}
    orientation_listed_by_flip_only: dict[str, int] = {}
    # `#595` step 2: does the price we ASSIGN to a side actually belong to it?
    alignment_counts: dict[str, int] = {}
    # Why a `no_candidates` key missed -- see the block that fills it.
    key_miss_samples: list[dict[str, Any]] = []
    # Soccer PROP slug-modifier shapes -- the venue's own vocabulary.
    prop_modifier_census: dict[str, int] = {}
    key_miss_seen: set[str] = set()
    line_source: dict[str, int] = {}
    line_gap_samples: list[dict[str, Any]] = []
    side_gap_samples: list[dict[str, Any]] = []
    ladder_points: dict[tuple[str, str, str], list[tuple[float, float, int]]] = {}
    forward_date_widened: dict[str, int] = {}
    alignment_samples: list[dict[str, Any]] = []
    orientation_flip_samples: list[dict[str, Any]] = []

    # Kill switch for the player-prop admission, ON by default. The prop path
    # feeds the QUOTE CAPTURE; the money path is gated separately and OFF in
    # `portfolio_commit._polymarket_price_resolver`, so this switch exists
    # only to turn the instrumentation off without a code deploy.
    import os as _os

    prop_join_enabled = str(
        _os.environ.get("SYNDICATE_POLYMARKET_PROP_JOIN") or ""
    ).strip().lower() not in {"0", "off", "false", "no"}
    # Which leagues' player props are admitted (MLB always; NBA / NHL by env, default off). Read ONCE per
    # join so the venue side and the board side below can never disagree within one build.
    prop_leagues = admitted_prop_leagues()

    for row in markets:
        parsed = parse_slug(row.get("slug"))
        if parsed is None:
            refuse("slug_unparseable")
            continue
        venue_type = str(row.get("sportsMarketTypeV2") or "").upper()
        board_market = MARKET_TYPE_TO_BOARD.get(venue_type)
        # THE PROP VOCABULARY, CENSUSED SO THE NEXT FAMILY DOES NOT NEED A GUESS.
        #
        # THIS CENSUS IS WHY CORNERS WORKS. The corners route used to key on
        # `row["question"]`, which is NEVER POPULATED in the persisted slate --
        # 14 of 14 sampled questions were the empty string. It was inert, and
        # its 221 `no_candidates` read as "the venue lists no corners", which
        # was never measured. This line measured it: `cor-all`, 434 rows. KEEP
        # IT -- it is the standing instrument for the next unknown family, and
        # it is the reason `fh`/`sh` were caught as unscreened halves too.
        #
        # BTTS was found because its slug carries a plain `-btts` token. This
        # counts the modifier SHAPES on every soccer PROP row so the rest of
        # the vocabulary is readable the same way -- the instrument that made
        # Kalshi's soccer titles fixable rather than guessable.
        #
        # NUMBERS STRIPPED, so `exact-score-0-0` and `exact-score-2-1` collapse
        # to one family instead of one row each. Bounded to 40 shapes.
        #
        # ABOVE THE `board_market is None` REFUSAL, DELIBERATELY. Placed below
        # it the census only ever saw PROP rows already ADMITTED -- `btts` and
        # nothing else -- which makes an instrument for finding UNKNOWN
        # families structurally unable to find one. Same placed-below-the-guard
        # mistake as the fixture matcher earlier today, caught here because the
        # census returned `{'btts': 1}` on a fixture that also contained an
        # exact-score row.
        if venue_type == "SPORTS_MARKET_TYPE_PROP":
            # EVERY SPORT, NOT JUST SOCCER -- and the soccer-only gate is the
            # reason this had to be widened.
            #
            # MEASURED 2026-08-29T19:08:56Z: the venue discards
            # `SPORTS_MARKET_TYPE_PROP|mlb 5000` every cycle -- the LARGEST
            # family it lists -- plus ufc 1039, cfb 556, nfl 119. This census
            # could not see any of it, and the `_note_out_of_scope` sampler caps
            # at 14 keys and never reached MLB. So the platform had a COUNT with
            # NO SHAPE for its biggest discarded family.
            #
            # That is exactly the state corners were in for a day: 221 refusals
            # that read as "the venue does not list them" while it listed 434.
            # A count without a vocabulary cannot answer whether those 5,000 are
            # player lines the board wants or team props nothing asks for, and
            # that question decides whether player props are worth wiring at all.
            #
            # KEYED BY LEAGUE, because the answer differs per sport: soccer's
            # props are team-level (`ftts`, `exact-score`) while MLB's are most
            # likely player lines, and one merged vocabulary would hide that.
            league_key = _norm(_effective_league(parsed, soccer_tokens)) or "?"
            shape = "-".join(
                tok for tok in (parsed.get("modifiers") or [])
                if not any(ch.isdigit() for ch in tok)
            ) or "(no-modifier)"
            key = f"{league_key}|{shape}"
            if key in prop_modifier_census or len(prop_modifier_census) < 60:
                prop_modifier_census[key] = prop_modifier_census.get(key, 0) + 1


        if board_market is None:
            # ONE PROP FAMILY IS ADMITTED BY NAME, AND ONLY BY NAME.
            #
            # Polymarket types BTTS as `SPORTS_MARKET_TYPE_PROP`, so it was
            # refused wholesale with the other 8,029 -- while the board carries
            # 36 `btts` rows it can never reach. MEASURED 2026-08-28, three of
            # them on fixtures this lane has been chasing all day:
            #
            #     astatc-lg1-lil-psg-2026-08-28-btts    Lille v PSG
            #     astatc-sea-mil-ven-2026-08-28-btts    Milan v Venezia
            #     astatc-lal-ala-vil-2026-08-28-btts    Alaves v Villarreal
            #
            # THE SLUG MODIFIER IS THE WHOLE IDENTIFICATION -- `-btts`, a plain
            # token this module already parses. No question text, no grammar.
            #
            # ADMITTED INDIVIDUALLY, NEVER BY OPENING `PROP`. The same bucket
            # holds `exact-score-0-0` and `winner-1h-was`, which MUST keep
            # refusing: an exact-score market is not a board row and a 1H
            # winner is a segment. The module header's refusal of PROP stands;
            # this is one named family stepping out of it with its own
            # evidence, which is how `DRAWABLE_OUTCOME` was admitted in August.
            #
            # `_has_segment` below still screens period variants, so a
            # first-half BTTS cannot be priced as a full-game one.
            if venue_type == "SPORTS_MARKET_TYPE_PROP" and "btts" in (
                parsed.get("modifiers") or []
            ):
                board_market = "btts"
            elif venue_type == "SPORTS_MARKET_TYPE_PROP" and "cor" in (
                parsed.get("modifiers") or []
            ) and "all" in (parsed.get("modifiers") or []):
                # CORNERS, IDENTIFIED FROM THE SLUG MODIFIER `cor-all`.
                #
                # THE PREVIOUS ROUTE KEYED ON `row["question"]` AND COULD NEVER
                # FIRE -- that field is the empty string in every persisted
                # slate row, and `/api/ops/polymarket/slate` exposes only
                # line/orderable/outcomes/slug. It was kept as a named gap with
                # an explicit instruction to DELETE it if the census found no
                # corners family, on the reasoning that 19 sampled PROP slugs
                # showed only ftts/exact-score/btts.
                #
                # THE CENSUS FOUND THE OPPOSITE. `prop_modifier_census`, read
                # 2026-08-29T04:14:58Z:
                #
                #     exact-score 930 · fh-exact-score 496 · cor-all 434
                #     · btts 62 · ftts-none 62 · ...
                #
                # 434 corners rows -- the third-largest soccer PROP family at
                # the venue -- against 239 `alternate_totals_corners` board
                # rows. The 19-slug sample was not a rate; deleting on it would
                # have removed the route to a market the venue lists 434 times
                # and recorded "the venue does not publish corners" as fact.
                #
                # `all` IS REQUIRED, NOT DECORATIVE. It is the full-match
                # qualifier, and it is the only corners shape observed -- there
                # is no bare `cor` in the census. Requiring it means a future
                # period variant refuses rather than being priced as full-game,
                # which is the failure `_has_segment` exists for and which the
                # BTTS branch above shipped for `fh`/`sh` earlier today.
                #
                # ADMITTED INDIVIDUALLY, NEVER BY OPENING `PROP` -- the same
                # rule BTTS was admitted under one branch up. The bucket still
                # holds exact-score and LoL map winners, which must keep
                # refusing.
                #
                # THE LINE STILL COMES FROM THE SLUG (`_line_from_modifiers`,
                # e.g. `cor-all-9pt5` -> 9.5). A corners total without a number
                # would match any corners line at all, so a slug carrying none
                # refuses downstream rather than pricing the wrong contract.
                board_market = "alternate_totals_corners"
        prop_info: dict[str, Any] | None = None
        if (
            board_market is None
            and prop_join_enabled
            and venue_type == "SPORTS_MARKET_TYPE_PROP"
        ):
            # MLB PLAYER PROPS, admitted per family from the measured census
            # -- see `_parse_player_prop` and the constants block. A slug that
            # does not fit the measured three-modifier `gte` shape falls
            # through to the out-of-scope census below, where an unadmitted
            # family stays countable.
            prop_info = _parse_player_prop(parsed, prop_leagues)
            if prop_info is not None:
                board_market = prop_info["market"]
        if (
            board_market is None
            and venue_type == "SPORTS_MARKET_TYPE_PROP"
            and str(parsed.get("prefix") or "") == "atc"
            and three_way_on(parsed.get("league"))
            and venue_three_way_segment(parsed.get("league"), parsed.get("modifiers") or []) is not None
        ):
            # The venue types its NBA segment winners PROP (12-08: all 36). Read as the moneyline family here and
            # re-keyed to `h2h_3_way` at its segment just below (`NBA_SEGMENT_WINNERS_ENV`).
            board_market = "h2h"
        if (
            board_market is None
            and venue_type == "SPORTS_MARKET_TYPE_PROP"
            and str(parsed.get("prefix") or "") == "astatc"
            and nba_winning_margin_on()
            and venue_winning_margin_bucket(parsed) is not None
        ):
            board_market = WINNING_MARGIN_MARKET  # NBA_WINNING_MARGIN_ENV; bucketed just below
        if (
            board_market is None
            and venue_type == "SPORTS_MARKET_TYPE_PROP"
            and str(parsed.get("prefix") or "") == "tsc"
            and team_total_league_on(parsed.get("league"))
            and nhl_team_total_yes_line(parsed) is not None
        ):
            # NHL team totals are typed PROP, Yes/No (`TEAM_TOTAL_LEAGUES_ENV`): the totals family, Yes = over.
            board_market = "totals"
        if board_market is None:
            # PROP lands here -- a real market, deliberately out of scope (see
            # the module header). DRAWABLE_OUTCOME no longer does; it is in
            # `MARKET_TYPE_TO_BOARD` as of 2026-08-25, so this branch is
            # unreachable for it now -- the note below predates that fix.
            #
            # PROP is fetched every cycle and thrown away, so "out of scope"
            # needs to be a MEASURED decision rather than a standing one.
            #
            # WHAT `PROP` ACTUALLY CONTAINS IS NOT OBVIOUS, and assuming it was
            # already produced one wrong claim. Measured 2026-08-25T17:05:02Z:
            #
            #   slug='astatc-lol-bam-gng-2026-08-20-game1'
            #   type='SPORTS_MARKET_TYPE_PROP'
            #   question='Will Baam Esports win Game 1 vs GnG Amazigh?'
            #
            # That is a League of Legends MAP WINNER, not a player prop. So
            # `PROP` is a mixed bucket and the 6,838 cannot be characterised
            # without looking. This samples one row per (type, league) with the
            # slug and the QUESTION -- the question is what names the bet, the
            # slug alone does not -- and counts every one completely, so a
            # family that is absent is distinguishable from one past the cap.
            _note_out_of_scope(venue_type, parsed, row)
            refuse("market_type_not_a_game_line")
            continue
        _three_way_period = _venue_nba_three_way_period(parsed, board_market)
        if _three_way_period is not None:
            board_market = THREE_WAY_MARKET
        _wm_bucket = venue_winning_margin_bucket(parsed) if board_market == WINNING_MARGIN_MARKET else None
        _venue_period = _three_way_period or _wm_bucket or _venue_team_total_bucket(parsed, board_market) or _admitted_period(
            parsed.get("league"), board_market, parsed["modifiers"])
        if _venue_period is None and _has_segment(parsed["modifiers"]):
            _note_out_of_scope(f"{venue_type}|SEGMENT", parsed, row)
            refuse("segment_market_not_full_game")
            continue
        outcomes, outcome_reason = _outcome_probabilities(row)
        if not outcomes:
            refuse(outcome_reason or "outcomes_unreadable")
            # A SAMPLE OF THE SHAPE, not the values -- enough to see what the
            # venue actually sent without turning the log line into the payload.
            if len(shapes) < 6:
                shapes.append({
                    "slug": str(row.get("slug") or "")[:60],
                    "type": str(row.get("sportsMarketTypeV2") or ""),
                    "reason": outcome_reason,
                    "outcomes": str(row.get("outcomes"))[:80],
                    "prices": str(row.get("outcomePrices"))[:80],
                })
            continue
        row_league = _effective_league(parsed, soccer_tokens)
        # THE WORK LIST FOR THE COMPETITIONS STILL OUT OF REACH.
        #
        # A game-line row whose league is neither `soccer` nor a sport we model
        # is a competition NOTHING on the board can ever look up -- the board
        # stamps every soccer row `sport="soccer"`, so a row filed under `nas`
        # or `arg2` is unreachable by construction. That was previously a
        # silence: the rows were indexed under a key no lookup uses and nobody
        # counted them.
        #
        # The CLUB CODES are what make this actionable rather than another
        # count. Both tests in `soccer_competition_tokens` failed for every one
        # of this token's fixtures, and the reason is that Polymarket's
        # tri-codes are its OWN vocabulary, not ESPN's abbreviations -- measured
        # 2026-08-28, `ner dcu sje nas fcc vwh aus sdg lag mim` are absent from
        # the derived alias map entirely. Each code printed here is one
        # confirmable club, which is the ONLY basis on which a vendor alias may
        # be added. Guessing them from the name is how a bet reaches the wrong
        # team, and `_soccer_alias_to_name` drops ambiguous keys precisely to
        # stop that -- so this emits evidence and deliberately does not act.
        if (
            row_league
            and row_league != "soccer"
            and row_league not in _NON_SOCCER_LEAGUE_TOKENS
            and len(unproven_league_tokens) < 40
        ):
            seen = unproven_league_tokens.setdefault(row_league, set())
            if len(seen) < 8:
                seen.update(
                    str(code) for code in (parsed.get("home"), parsed.get("away")) if code
                )
        key = (row_league, parsed["date"], _index_market(board_market, _venue_period))
        index.setdefault(key, []).append(
            {"parsed": parsed, "row": row, "outcomes": outcomes,
             # A prop's line comes from its `gte` token and NOWHERE else --
             # `_resolved_line` would fall back to the row's `line` field,
             # which has never been measured for props, and its counters
             # would drown in per-player noise.
             "prop": prop_info,
             "line": (
                 prop_info["line"] if prop_info is not None
                 else _resolved_line(parsed, row, board_market, line_source, line_gap_samples)
             ),
             # THE FIXTURE AS AN UNORDERED PAIR OF CANONICAL CLUB NAMES, or
             # None when either token will not canonicalise. Computed ONCE per
             # market here rather than per unmatched row, which is the
             # difference between one pass over ~17k markets and a nested scan.
             #
             # Deliberately NOT `teams_match`: see `_canonical_fixture`.
             # `_canonical_fixture` first; the venue tri-code table as a
             # fallback, so a fixture whose codes only Polymarket names still
             # becomes classifiable instead of counting as unreadable forever.
             "canon_pair": _canonical_fixture(
                 row_league, parsed.get("home"), parsed.get("away")
             ) or _venue_canonical_fixture(parsed)}
        )

    # THE SAME MARKETS KEYED WITHOUT THE DATE, for the forward-horizon lookup
    # below. Built once here for the same reason `board_fixtures` is: scanning
    # `index` on every missed row would be O(rows x keys).
    by_league_market: dict[tuple[str, str], list[tuple[str, list[dict[str, Any]]]]] = {}
    for (_lg, _dt_key, _mk), _entries in index.items():
        by_league_market.setdefault((_lg, _mk), []).append((_dt_key, _entries))
    for _slots in by_league_market.values():
        _slots.sort(key=lambda pair: pair[0])

    # BOARD FIXTURES PER (LEAGUE, DATE) -- the "matchups by league" the token
    # elimination below reasons over. Built once; a nested scan per unmatched
    # row would be O(rows x rows) on a 1,300-row board.
    board_fixtures: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for board_row in board_rows:
        bl = _norm(board_row.get("sport") or sport)
        bd = str(
            board_row.get("selected_date") or board_row.get("date") or selected_date or ""
        ).strip()
        bh = board_row.get("home") or board_row.get("home_team")
        ba = board_row.get("away") or board_row.get("away_team")
        if bl and bd and bh and ba:
            pair = (str(bh), str(ba))
            slot = board_fixtures.setdefault((bl, bd), [])
            if pair not in slot:
                slot.append(pair)

    # EACH BOARD EVENT'S DOUBLEHEADER HALF, for the check in the candidate loop:
    # its rank by start among its fixture's DISTINCT events that Eastern date
    # (`shared/doubleheader.doubleheader_event_ranks`). Readable only when BOTH
    # halves are on the board, so `_row_game_number` answers None otherwise and
    # a `dhN` contract is then refused rather than guessed.
    from syndicate.features.shared.doubleheader import doubleheader_event_ranks

    dh_ranks, _dh_unrankable = doubleheader_event_ranks(
        board_rows,
        fixture_of=lambda r: (
            _norm(r.get("sport") or sport),
            str(r.get("home") or r.get("home_team") or ""),
            str(r.get("away") or r.get("away_team") or ""),
        ) if (r.get("home") or r.get("home_team")) and (r.get("away") or r.get("away_team")) else None,
    )

    def _row_game_number(board_row: Mapping[str, Any]) -> int | None:
        return dh_ranks.get(str(board_row.get("event_id") or "").strip())

    # WHICH BOARD PLAYERS SHARE A DERIVED TOKEN, PER GAME. Two of our own
    # players encoding to one token cannot be told apart at the venue, so BOTH
    # refuse -- picking either is the wrong-person order this module exists to
    # prevent. Keyed on the board's own `event_id` (the game IS part of a
    # prop's identity -- learned the hard way, see `_resolver_key`), owners
    # deduplicated through `normalize_person` so two spellings of one player
    # do not read as a collision.
    from syndicate.features.shared.kalshi_board_join import normalize_person as _norm_person
    from syndicate.features.shared.market_keys import canonical_market_key as _canon_market

    prop_token_owners: dict[tuple[str, str], set[str]] = {}
    variant_owner_tokens: dict[str, dict[str, set[str]]] = {}
    prop_variant_matches = [0]
    for board_row in board_rows:
        _raw_mk = str(board_row.get("market") or "").strip().lower()
        _canon_mk = _canon_market(board_row.get("sport"), _raw_mk) or _raw_mk
        if _canon_mk not in _prop_board_markets(_norm(board_row.get("sport") or sport), prop_leagues):
            continue
        if _canon_mk == NHL_CLUB_SAVES_MARKET:
            continue  # a club, not a person: no token-collision bookkeeping
        _tok = _polymarket_player_token(board_row.get("player_name"))
        if not _tok:
            continue
        prop_token_owners.setdefault(
            (str(board_row.get("event_id") or ""), _tok), set()
        ).add(_norm_person(board_row.get("player_name")))

    matches: list[dict[str, Any]] = []
    for board_row in board_rows:
        board_market = str(board_row.get("market") or "").strip().lower()
        is_prop = False
        prop_token: str | None = None
        _tt_bucket: str | None = None
        _three_way_row_period = (
            _board_nba_three_way_period(board_row, sport) if board_market == THREE_WAY_MARKET else None)
        if board_market == WINNING_MARGIN_MARKET and nba_winning_margin_on():
            _three_way_row_period = _board_winning_margin_bucket(board_row, sport)  # same bypass: own bucket, no line
            if _three_way_row_period is None:
                refuse("winning_margin_club_or_bucket_unresolved")
                continue
        if board_market in {"team_totals", "team_total"} and team_total_league_on(board_row.get("sport") or sport):
            _tt_bucket = _board_team_total_bucket(board_row, sport)
            if _tt_bucket is None:
                refuse("team_total_club_or_segment_unresolved")
                continue
            board_market = "totals"  # from here on the plain totals path: line agreement, over/under
        _alt_base = _alt_game_line_base(board_market, board_row.get("sport") or sport)
        if _alt_base is not None:
            # An alt rung IS a spreads/totals row to the venue; from here on it
            # takes the main line's path, line agreement and all.
            board_market = _alt_base
        elif board_market in _ALT_GAME_LINE_TO_BASE:
            refuse("alt_line_league_not_measured")
            continue
        if board_market not in _JOINABLE_BOARD_MARKETS and _three_way_row_period is None:
            # THE PROP GATE. Canonicalised first (`pitcher_strikeouts` and
            # `strikeouts` are one market, `#224`), then bounded exactly the
            # way the venue side is: MLB only, player present, token
            # derivable, token unambiguous among OUR OWN players for this
            # game. Every bound refuses BY NAME -- a prop that stops matching
            # with no reason emitted is indistinguishable from a venue that
            # stopped quoting.
            _canon_mk = _canon_market(board_row.get("sport"), board_market) or board_market
            if (
                prop_join_enabled
                and _canon_mk == NHL_CLUB_SAVES_MARKET
                and _canon_mk in _prop_board_markets(_norm(board_row.get("sport") or sport), prop_leagues)
            ):
                # A CLUB prop (NHL_CLUB_SAVES_ENV): the token is the row's own side of the fixture.
                prop_token = _board_club_token(board_row)
                if not prop_token:
                    refuse("club_saves_team_not_in_fixture")
                    continue
                board_market = _canon_mk
                is_prop = True
            elif (
                prop_join_enabled
                and _canon_mk in _prop_board_markets(_norm(board_row.get("sport") or sport), prop_leagues)
            ):
                if not str(board_row.get("player_name") or "").strip():
                    refuse("prop_row_missing_player")
                    continue
                prop_token = _polymarket_player_token(board_row.get("player_name"))
                if not prop_token:
                    refuse("prop_player_token_underivable")
                    continue
                owners = prop_token_owners.get(
                    (str(board_row.get("event_id") or ""), prop_token)
                ) or set()
                if len(owners) > 1:
                    refuse("prop_player_token_ambiguous")
                    continue
                board_market = _canon_mk
                is_prop = True
            else:
                refuse("board_market_not_a_game_line")
                continue
        # THE MIRROR OF THE VENUE-SIDE GUARD ABOVE. That one refuses a segment
        # MARKET; this refuses a segment ROW. Without both, the only markets in
        # the index are full-game and the only thing a `first3` row can match is
        # the wrong contract -- which is what it did, four times, for real money.
        #
        # Counted rather than dropped: `_resolver_key` now also refuses these,
        # but silently, and a bet that stops being placed with no reason emitted
        # is indistinguishable from a venue that stopped quoting.
        from syndicate.features.shared.kalshi_catalogue import FULL_GAME_SEGMENT

        _row_segment = str(board_row.get("segment") or FULL_GAME_SEGMENT).strip().lower()
        _row_period: str | None = _tt_bucket or _three_way_row_period
        if _row_period is None and _row_segment != FULL_GAME_SEGMENT:
            # An admitted NHL period / NBA half or quarter row looks up its OWN segment's bucket (`_admitted_period`); every other
            # segment row refuses exactly as before.
            _row_period = _admitted_period(board_row.get("sport") or sport, board_market, [_row_segment])
            if _row_period is None:
                refuse("board_row_is_a_segment_bet")
                continue
        index_market = _index_market(board_market, _row_period)
        league = _norm(board_row.get("sport") or sport)
        # THE CALLER'S DATE IS THE FALLBACK, and in practice it is the value
        # that does the work. MEASURED 2026-08-25T01:23:04Z, the first build
        # where game-line rows reached this loop at all:
        #
        #   board_rows=10 matched=0
        #     board_market_not_a_game_line=6
        #     no_polymarket_market_for_league_date_market=4
        #
        # All four game-line rows refused for want of a candidate. Shortlist
        # rows carry neither `selected_date` nor `date` -- `_board_rows_for_join`
        # returns them verbatim from `read_layer2_shortlist` and nothing stamps
        # one on -- so this read produced "" and the index key could never match
        # a slug's real date. The same shape as `apply_venue_quotes` reading a
        # key board rows do not carry, which reported a confident stamped=0
        # earlier the same evening.
        #
        # Row first, so a row that DOES carry its own date still wins; a
        # multi-date board must not be collapsed onto one caller's date.
        date = str(
            board_row.get("selected_date")
            or board_row.get("date")
            or selected_date
            or ""
        ).strip()
        wanted_key = (league, date, index_market)
        candidates = index.get(wanted_key) or []
        # A COLLEGE TEAM TOTAL AT A NEUTRAL SITE (12-08, Houston @ Alabama: our grid has Houston home, the venues list
        # `hou-ala`). The row's own role bucket holds the other club's contracts, so the OTHER role's bucket is read too,
        # and each of those candidates is admitted below only when the fixture matches REVERSED and the slug's club
        # resolves to this row's own team (`_tt_swapped_role_ok`).
        _tt_swapped: set[int] = set()
        if _tt_bucket is not None and league in _TT_SWAP_LEAGUES:
            _role, _, _rest = _tt_bucket[len("tt:"):].partition(":")
            _other = "tt:" + {"home": "away", "away": "home"}.get(_role, _role) + (f":{_rest}" if _rest else "")
            _extra = index.get((league, date, _index_market(board_market, _other))) or []
            _tt_swapped = {id(c) for c in _extra}
            candidates = list(candidates) + list(_extra)
        # ------------------------------------------------------------------
        # THE BOARD DATES BY SLATE; THE VENUE DATES BY FIXTURE.
        # ------------------------------------------------------------------
        #
        # A shortlist row carries no date of its own, so `date` above falls
        # back to `selected_date` -- the date of the FILE being priced, i.e.
        # today. Polymarket's slug carries the date the fixture is PLAYED. For
        # a same-day sport those are the same string and this never fires.
        #
        # The soccer board is not same-day. `#545` widened the card build to
        # TWO MATCHDAYS per league "to cover the board's forward horizon", so
        # most soccer rows describe a fixture that has not happened yet.
        #
        # MEASURED 2026-08-29T04:14:58Z, and it is not a coverage gap:
        #
        #     venue soccer rows      420 h2h + 750 spreads + 868 totals = 2,038
        #     of them on 2026-08-28  0        (`markets_for_our_league_date: []`)
        #     board soccer h2h rows refusing  118 -- i.e. ALL of them
        #
        # 2,038 markets the board cannot see, because every one is filed under
        # the day it is played and the board asked for today.
        #
        # BY SPORT, AND THE GATE IS THE WHOLE SAFETY ARGUMENT -- see
        # `_forward_horizon_days`. MLB plays the SAME FIXTURE on consecutive
        # days -- a three-game series is one club pair on three dates -- so
        # widening by date there could price tonight's game off tomorrow's
        # market, which is a worse bug than the one being fixed. Soccer club
        # pairs do not repeat inside a two-matchday horizon, and NCAAF and NFL
        # play a pair once a week, so those three widen and MLB never does.
        #
        # FORWARD ONLY. `d >= date` excludes SETTLED markets: the slate still
        # carries 2026-08-16 rows, and matching one would price a live board row
        # off a resolved contract at 0.99.
        #
        # NOTHING HERE RELAXES THE FIXTURE TEST. The widened rows go through the
        # same `_teams_match` loop and the same ambiguity refusal below, so a
        # two-legged tie that does repeat a club pair refuses as ambiguous
        # rather than guessing a leg.
        # ...AND WHEN THE BOARD DATE HAS MARKETS, BUT NOT FOR THIS FIXTURE
        # [2026-10-20, user decision "Fix both", lane paper-alongside-live]. The
        # gate used to be `not candidates`: any same-league market on the slate
        # date blocked the lookup. Measured 2026-10-20: three NCAAF games played
        # that Tuesday, so all 414 NCAAF game-line rows (games 10-21..10-24)
        # refused `no_matching_polymarket_market` while their markets sat in the
        # slate under the day they are played. Replayed by game date: 0 -> 35
        # matched. The widened set still holds the same-date candidates and
        # every candidate passes the same fixture test and ambiguity refusal
        # below, so the safety argument in `_forward_horizon_days` is unchanged.
        _horizon_days = _forward_horizon_days(league) if date else None
        # THE ROW'S OWN KICKOFF DECIDES IT WHEN IT CAN: a game whose local
        # calendar dates exclude the board date cannot be listed under it, and
        # its widened window is just those dates. Measured on the 2026-10-20
        # fleet slate, testing every same-date candidate's teams AND scanning
        # the whole 7-day window instead cost 10 s -> 48 s per join. The
        # fixture test remains the fallback for a row with no readable kickoff.
        # Lazy: a league that never widens (MLB) pays nothing here.
        _game_dates: frozenset[str] = frozenset()
        _fixture_absent = False
        if _horizon_days and candidates:
            _game_dates = _row_game_dates(board_row)
            if _game_dates:
                _fixture_absent = date not in _game_dates
            else:
                _fixture_absent = not _candidates_name_fixture(
                    candidates, board_row, board_row.get("sport") or sport,
                    board_fixtures.get((league, date)),
                )
        _widen_days = _horizon_days if (not candidates or _fixture_absent) else None
        if _widen_days:
            try:
                _horizon = (
                    _dt.date.fromisoformat(date) + _dt.timedelta(days=_widen_days)
                ).isoformat()
            except ValueError:
                _horizon = ""
            if _horizon:
                widened: list[dict[str, Any]] = []
                for _cand_date, _entries in by_league_market.get((league, index_market)) or ():
                    if date <= _cand_date <= _horizon and (
                        not (_fixture_absent and _game_dates) or _cand_date in _game_dates
                    ):
                        widened.extend(_entries)
                # Counted only when the window ADDS a market the board date did not
                # already offer (by identity: a narrowed window may exclude them).
                _already = {id(c) for c in candidates}
                if widened and any(id(w) not in _already for w in widened):
                    candidates = widened
                    _wkey = f"{league}|{board_market}" + ("|fixture_absent" if _fixture_absent else "")
                    forward_date_widened[_wkey] = forward_date_widened.get(_wkey, 0) + 1
        if not candidates:
            # WHY THE KEY MISSED, not just that it did.
            #
            # `no_candidates` says the bucket was empty and stops there, which
            # is why BTTS is currently unexplainable: venue BTTS rows ARE
            # indexed (+198 markets on 2026-08-28) and 34 board rows still find
            # nothing, so the two halves are keyed DIFFERENTLY -- and neither
            # key was ever printed. A refusal that cannot say which component
            # disagreed sends the reader to guess between league, date and
            # market.
            #
            # Bounded to six board markets so a slate-wide miss cannot turn the
            # log line into the index. Nothing here changes what is matched.
            if len(key_miss_samples) < 6 and board_market not in key_miss_seen:
                key_miss_seen.add(board_market)
                same_market = sorted(
                    {(k[0], k[1]) for k in index if k[2] == board_market}
                )[:4]
                same_league_date = sorted(
                    {k[2] for k in index if k[0] == league and k[1] == date}
                )[:8]
                key_miss_samples.append({
                    "wanted": f"{league}|{date}|{board_market}",
                    # Which (league, date) DO carry this market -- if this is
                    # non-empty the market is indexed and the league or the
                    # date is the disagreement.
                    "market_indexed_under": [f"{a}|{b}" for a, b in same_market],
                    # Which markets DO exist for our league and date -- if this
                    # is non-empty the fixture bucket exists and the MARKET
                    # name is the disagreement.
                    "markets_for_our_league_date": same_league_date,
                })
            _note_unmatched(
                "no_candidates", board_row, board_market, league, date, [],
                prop_token=prop_token,
            )
            refuse("no_polymarket_market_for_league_date_market")
            continue

        board_line = _as_float(board_row.get("line"))
        side = str(board_row.get("side") or "").strip()
        picked: dict[str, Any] | None = None
        # Whether THIS row's search ended in ambiguity, read as a delta on the
        # shared counter -- the prop no-match path below must not stack a
        # second refusal on a row the ambiguity guard already refused.
        _ambiguous_before = refusals.get("ambiguous_polymarket_match", 0)
        for candidate in candidates:
            if is_prop:
                # A prop's identity is (game, market, PLAYER, line) -- the
                # player and the line are both mandatory, exact, and derived,
                # never fuzzy. A candidate without prop fields is a game-line
                # market sharing nothing but the bucket.
                cand_prop = candidate.get("prop")
                if not isinstance(cand_prop, Mapping):
                    continue
                if str(cand_prop.get("token") or "") != prop_token:
                    continue
                _prop_line = prop_row_line(board_market, board_line)
                if _prop_line is None or candidate["line"] is None:
                    continue
                if abs(float(candidate["line"]) - _prop_line) > 1e-9:
                    continue
            elif board_market in _LINE_BEARING_BOARD_MARKETS:
                if board_line is None or candidate["line"] is None:
                    continue
                wanted_line = float(board_line)
                # A SIGNED SPREAD'S SLUG STATES THE FIRST CLUB'S LINE, so a
                # second-club row needs the market at the OPPOSITE sign. See
                # `_SIGNED_SPREAD_LEAGUES` for the measurement.
                if board_market == "spreads" and _signed_spread_applies(
                    league, candidate["outcomes"]
                ):
                    slot = _signed_spread_slot(side, board_row)
                    if slot is None:
                        continue
                    wanted_line = _signed_spread_slug_line(wanted_line, slot)
                if abs(float(candidate["line"]) - wanted_line) > 1e-9:
                    continue
            # THE LEG, for a venue that splits a 3-way into three binaries.
            # Without this every leg of a soccer h2h matches the same board row
            # and the ambiguity guard refuses all of them -- 186 rows on
            # 2026-08-29T05:16:29Z. Only Yes/No contracts asked about a ROLE
            # side reach this; `btts` (yes/no) and totals (over/under) name
            # their own outcome and are untouched.
            if (
                str(side or "").strip().lower() in _ROLE_SIDES
                and _is_yes_no_market(candidate["outcomes"])
                and not _subject_is_side(
                    candidate, board_row, side, board_row.get("sport") or sport
                )
            ):
                continue
            if id(candidate) in _tt_swapped:
                if not _tt_swapped_role_ok(board_row, candidate["parsed"], board_row.get("sport") or sport):
                    continue
            elif _tt_bucket is not None and league in _TT_SWAP_LEAGUES and _tt_role_is_other_club(
                    board_row, candidate["parsed"], board_row.get("sport") or sport):
                # The same-role contract of a REVERSED fixture is the other club's: never this row's.
                continue
            elif not _teams_match(
                board_row, candidate["parsed"], board_row.get("sport") or sport,
                board_fixtures.get((league, date)),
            ):
                continue
            # A DOUBLEHEADER HALF PAIRS ONLY WITH ITS OWN HALF'S CONTRACT.
            # Measured 2026-09-22, TB @ NYY: the venue lists `dh1` and `dh2`
            # markets that share league, date, clubs, market and (often) line,
            # so a total or spread one half lists at a line the other does not
            # (`tsc-...-dh1-8pt5` vs `tsc-...-dh2-5pt5`) would pair with
            # EITHER half's row -- an order on the other game. The contract's
            # `dhN` must equal the row's game number (its start's rank among
            # the fixture's starts that day); an unreadable number refuses.
            _dh = _doubleheader_number(candidate["parsed"])
            if _dh is not None:
                _row_n = _row_game_number(board_row)
                if _row_n != _dh:
                    doubleheader_refused[
                        "half_unresolved" if _row_n is None else "other_half"
                    ] += 1
                    continue
                doubleheader_matched[0] += 1
            if picked is not None:
                # AMBIGUITY IS A REFUSAL. Two venue markets claiming one board
                # row, resolved by iteration order, is a bet on whichever came
                # first -- confident and wrong half the time.
                picked = None
                refuse("ambiguous_polymarket_match")
                break
            picked = candidate
        if (
            picked is None
            and is_prop
            and board_market != NHL_CLUB_SAVES_MARKET
            and _prop_token_variants_on()
            and refusals.get("ambiguous_polymarket_match", 0) == _ambiguous_before
        ):
            # THE VARIANT RETRY (PROP_TOKEN_VARIANTS_ENV): plain token absent from the fixture, variant unique to us.
            _profile = _prop_fixture_profile(board_row, board_market, league, date, candidates)
            if prop_token not in _profile:
                _event = str(board_row.get("event_id") or "")
                _me = _norm_person(board_row.get("player_name"))
                _others = variant_owner_tokens.get(_event)
                if _others is None:
                    _others = {}
                    for _r in board_rows:
                        if str(_r.get("event_id") or "") != _event or not _r.get("player_name"):
                            continue
                        _who = _norm_person(_r.get("player_name"))
                        for _t in [_polymarket_player_token(_r.get("player_name"))] + _polymarket_token_variants(
                            _r.get("player_name")
                        ):
                            if _t:
                                _others.setdefault(_t, set()).add(_who)
                    variant_owner_tokens[_event] = _others
                _prop_line = prop_row_line(board_market, board_line)
                for _variant in _polymarket_token_variants(board_row.get("player_name")):
                    if _variant not in _profile or (_others.get(_variant, set()) - {_me}):
                        continue
                    _hits = [
                        c for c in candidates
                        if isinstance(c.get("prop"), Mapping)
                        and str(c["prop"].get("token") or "") == _variant
                        and c.get("line") is not None and _prop_line is not None
                        and abs(float(c["line"]) - _prop_line) <= 1e-9
                        and _teams_match(board_row, c["parsed"], board_row.get("sport") or sport,
                                         board_fixtures.get((league, date)))
                    ]
                    if len(_hits) == 1:
                        picked, prop_token = _hits[0], _variant
                        prop_variant_matches[0] += 1
                        break
        if picked is None and is_prop:
            # NO ORIENTATION FORENSICS FOR PROPS. The flip counters below are
            # a calibrated instrument for a soccer GAME-LINE question, read
            # denominator-first in production; letting ~200 prop rows per
            # cycle into `tried` would move every rate it reports without
            # touching the question it answers. A prop that found candidates
            # and paired none is a token, rung, or listing miss -- and which
            # one is readable from the sample: `prop_token` makes
            # `_note_unmatched` print the player, our derived token, and the
            # venue's tokens for this fixture+family beside the rungs it
            # offers for ours. See the decomposition table there.
            #
            # AND COUNTED COMPLETELY, not just sampled. The first production
            # read of the samples (2026-09-01T19:18:45Z) showed 2 rung-misses
            # and 1 player-not-listed -- three rows standing in for ~224, which
            # is a reading, not a rate. The class counter makes the rate: per
            # family, these buckets sum exactly to `no_match|mlb|<family>`.
            # Class order is decisive-first: our token listed at other lines
            # (rung_miss) beats a shared 3-char prefix (near_token, the
            # `wilcon2`-class candidate), beats other players only
            # (player_not_listed), beats a bucket holding no row for OUR
            # fixture at all (fixture_miss).
            if refusals.get("ambiguous_polymarket_match", 0) == _ambiguous_before:
                _profile = _prop_fixture_profile(
                    board_row, board_market, league, date, candidates
                )
                if _profile.get(prop_token):
                    _cls = "rung_miss"
                elif any(t[:3] == prop_token[:3] for t in _profile):
                    _cls = "near_token"
                elif _profile:
                    _cls = "player_not_listed"
                else:
                    _cls = "fixture_miss"
                _cls_key = f"{_cls}|{board_market}"
                prop_unmatched_classes[_cls_key] = (
                    prop_unmatched_classes.get(_cls_key, 0) + 1
                )
                _note_unmatched(
                    "no_match", board_row, board_market, league, date, candidates,
                    prop_token=prop_token, prop_profile=_profile,
                )
                refuse("no_matching_polymarket_market")
            continue
        if picked is None:
            # ----------------------------------------------------------
            # WOULD THIS ROW PAIR IF THE FIXTURE'S SIDES WERE SWAPPED?
            # ----------------------------------------------------------
            #
            # COUNTING ONLY. Nothing below changes what is matched or priced;
            # the row still refuses. This exists because a single fixture
            # suggested an orientation bug and one fixture is an anecdote:
            #
            #   board  'Elche CF @ Real Racing Club de Santander' totals under 2.5
            #   venue  offered rrc-elc@0.5 @1.5 @2.5 @3.5
            #
            # Same two clubs, same line, refused. `parse_slug` reads
            # `<away>-<home>`, so `rrc-elc` gives home=elc / away=rrc while the
            # board has home=Racing / away=Elche. Flipped, it pairs:
            # `teams_match('soccer','rrc','Real Racing Club de Santander')` is
            # True and the same call with `elc` is False.
            #
            # PER SPORT, AND THAT IS THE POINT. MLB and NFL game lines pair
            # correctly today, so they are the control: if the flip rescues
            # soccer and leaves them near zero, the slug order genuinely
            # differs by sport. If it rescues MLB too, the orientation reading
            # is wrong and the cause is elsewhere -- a counter that could only
            # confirm would not be worth printing.
            #
            # THE FLIP IS NOT APPLIED. Acting on a plausible orientation
            # without ground truth is the `pos`/`neg` trap in a new costume: a
            # confident bet on the wrong team. This produces the rate that
            # decides whether the question is worth chasing, and nothing else.
            _row_attempted = False
            _flip_matched = False
            for candidate in candidates:
                if board_market in {"spreads", "totals"}:
                    if board_line is None or candidate["line"] is None:
                        continue
                    if abs(float(candidate["line"]) - float(board_line)) > 1e-9:
                        continue
                parsed_candidate = candidate["parsed"]
                flipped = dict(parsed_candidate)
                flipped["home"], flipped["away"] = (
                    parsed_candidate.get("away"),
                    parsed_candidate.get("home"),
                )
                # THE DENOMINATOR, AND WITHOUT IT THE CONTROL IS NOT ONE.
                #
                # The rescue counter below only ever gains a key when a flip
                # SUCCEEDS, so a sport's absence from it was being read as
                # "tried and never matched". It cannot mean that on its own. An
                # absent key is equally "the flip was never attempted here",
                # and those imply opposite conclusions.
                #
                # WORSE, THE CONTROL WAS SELECTED FOR THE PROPERTY THAT HOLLOWS
                # IT OUT: mlb/nfl are the control BECAUSE they pair correctly
                # today, which is exactly the condition that leaves them almost
                # no unmatched rows to try. The cleaner the control sport
                # pairs, the less its silence proves. Caught by a second reader
                # (`portfolio-endpoint-improvements`) BEFORE the first
                # production run, which is the only reason the first reading is
                # interpretable at all.
                #
                # Counted once per ROW, not per candidate: the question is how
                # many unmatched rows the flip was tried on. `mlb|h2h 0 of 47
                # tried` is a control; `mlb|h2h 0 of 0 tried` is an untested
                # branch, and they must not print the same way.
                if not _row_attempted:
                    _row_attempted = True
                    attempt_key = f"{league}|{board_market}"
                    orientation_flip_attempts[attempt_key] = (
                        orientation_flip_attempts.get(attempt_key, 0) + 1
                    )
                if _teams_match(
                    board_row, flipped, board_row.get("sport") or sport,
                    board_fixtures.get((league, date)),
                ):
                    key = f"{league}|{board_market}"
                    _flip_matched = True
                    orientation_flip_counts[key] = orientation_flip_counts.get(key, 0) + 1
                    if len(orientation_flip_samples) < 8:
                        orientation_flip_samples.append({
                            "board": f"{board_row.get('away_team')}@{board_row.get('home_team')}",
                            # From the ROW. `parse_slug` returns prefix/league/
                            # away/home/date/modifiers and carries no `slug`
                            # key, so reading one there would print an empty
                            # string for every sample and the evidence would be
                            # silently useless.
                            "slug": str((candidate.get("row") or {}).get("slug") or "")[:60],
                            # NAMED NEUTRALLY, BECAUSE THE OLD NAME WAS THE
                            # ASSUMPTION UNDER TEST. This was `slug_away_home`,
                            # which asserts `parse_slug`'s `<away>-<home>`
                            # reading in the very field collected to question
                            # it -- a premise stated as a label, which is how a
                            # wrong one survives review.
                            #
                            # REFUTED FOR SOCCER, 2026-08-28, against ESPN
                            # scoreboards and verified independently in two
                            # sessions:
                            #   eng.1  Manchester City @ Crystal Palace
                            #          slug atc-epl-cry-mnc  -> cry = HOME, FIRST
                            #   fra.1  Paris Saint-Germain @ Lille
                            #          slug atc-lg1-lil-psg  -> lil = HOME, FIRST
                            #   esp.1  Villarreal @ Alaves
                            #          slug atc-lal-ala-vil  -> ala = HOME, FIRST
                            # Our board is CORRECT on all three; the soccer slug
                            # is HOME-first. MLB is away-first (`aec-mlb-lad-det`
                            # = Dodgers @ Tigers) and pairs correctly today, so
                            # the order really does differ by sport.
                            #
                            # Still NOT a licence to flip: see the lane notes on
                            # what the 10-of-106 denominator can and cannot say.
                            "slug_first_second": f"{parsed_candidate.get('away')}-{parsed_candidate.get('home')}",
                            "market": board_market,
                            "line": board_line,
                        })
                    break

            # ---------------------------------------------------------------
            # IS THIS FIXTURE LISTED AT ALL, ORIENTATION ASIDE?
            # ---------------------------------------------------------------
            #
            # The denominator that turns `flipped/tried` into a rate: a row
            # whose fixture the venue never listed sits in `tried` and cannot
            # reach the numerator, so that ratio moves with COVERAGE rather
            # than with orientation.
            #
            # RUNS AFTER THE FLIP LOOP, AND THAT ORDER IS THE FIX. The first
            # version classified BEFORE it and could not use the one piece of
            # hard evidence available: **a flip-match PROVES the fixture is
            # listed.** Production 18:55:16Z returned `flipped={'soccer|h2h':
            # 9}` against `listed={'soccer|h2h': 4}` -- nine rows paired with a
            # fixture the classifier said was absent five times over. The data
            # falsified the instrument on its first run.
            #
            # `flipped <= listed` IS NOW AN INVARIANT rather than a hope, and
            # it is the cheapest self-check this counter can carry: any future
            # regression in the classifier shows up as a violation of an
            # inequality the same log line already prints.
            #
            # AND `not_listed` NEEDS EVERY CANDIDATE READABLE. The first
            # version concluded absence from `elif readable` -- some candidates
            # canonicalised and none matched ours, therefore ours is absent.
            # That does not follow: OUR fixture's candidate may be one of the
            # unreadable ones, and other candidates reading fine says nothing
            # about it. That reproduced, one level down, the exact conflation
            # this counter exists to remove -- `no_match` mixing "listed but
            # unpairable" with "not listed". Absence is now claimed only when
            # the whole bucket canonicalised.
            eligibility_key = f"{league}|{board_market}"
            board_pair = _canonical_fixture(
                board_row.get("sport") or sport,
                board_row.get("home") or board_row.get("home_team"),
                board_row.get("away") or board_row.get("away_team"),
            )
            # SPLIT BY HOW LISTING WAS ESTABLISHED, AND THAT IS THE WHOLE
            # POINT OF THIS BLOCK.
            #
            # `listed` was `flip_matched OR canonical_pair_matched`, reported as
            # one number, and used as the DENOMINATOR for `flipped / listed`.
            # If the canonical test never independently establishes listing,
            # that denominator is just the numerator wearing a denominator's
            # clothes and the rate is 1.0 TAUTOLOGICALLY -- a ratio that cannot
            # come out any other way is not a measurement.
            #
            # MEASURED, and this is why it is being split rather than trusted:
            # two consecutive production readings returned `listed` and
            # `would_match_if_flipped` IDENTICAL -- 5/5, then 24/24. Flagged by
            # a second reader (`layer-2-board-recommendation-engine`) as a
            # coincidence worth distrusting, and they were right. That output
            # cannot distinguish "every identifiable listed fixture is inverted"
            # (the hypothesis) from "the canonical test contributes nothing"
            # (an instrument that always reads 1.0).
            #
            # `by_canonical` is the INDEPENDENT evidence: the fixture was
            # identified by comparing canonical club pairs, without consulting
            # the orientation matcher at all. `by_flip_only` is the dependent
            # kind. A rate computed against `by_canonical` cannot be circular;
            # one computed against the total can be, and now says so.
            canonical_listed = board_pair is not None and any(
                c.get("canon_pair") == board_pair for c in candidates
            )
            if canonical_listed or _flip_matched:
                orientation_listed[eligibility_key] = (
                    orientation_listed.get(eligibility_key, 0) + 1
                )
                bucket = (
                    orientation_listed_by_canonical
                    if canonical_listed
                    else orientation_listed_by_flip_only
                )
                bucket[eligibility_key] = bucket.get(eligibility_key, 0) + 1
            elif board_pair is not None and all(c.get("canon_pair") for c in candidates):
                orientation_not_listed[eligibility_key] = (
                    orientation_not_listed.get(eligibility_key, 0) + 1
                )
            else:
                orientation_unreadable[eligibility_key] = (
                    orientation_unreadable.get(eligibility_key, 0) + 1
                )

            if "ambiguous_polymarket_match" not in refusals or refusals.get("ambiguous_polymarket_match", 0) == 0:
                _note_unmatched(
                    "no_match", board_row, board_market, league, date, candidates
                )
                refuse("no_matching_polymarket_market")
            continue

        if is_prop:
            # THE SAME-NAME COLLISION GUARD, and it runs ONLY on a row that
            # just matched -- a refusal path cannot pick a wrong person. The
            # venue extends a colliding token league-wide (`wilcon2` beside
            # `wilcon`, `bretbat` beside `brebat`); we derive only the plain
            # form, so when BOTH forms sit in the fixture we just matched,
            # the plain rows we picked belong to WHICHEVER of the two the
            # venue keyed plain -- undecidable from our side, and Willson's
            # and William's clubs meet repeatedly every season. Both
            # same-named board rows refuse here; a fixture holding only one
            # form keeps matching exactly as before (test-pinned both ways).
            # FIXTURE-SCOPED deliberately: a variant in another game says the
            # pair exists, not that OUR fixture's plain rows are ambiguous --
            # and refusing league-wide would cost the plain-owner's
            # legitimate matches every day both are listed. The residual this
            # cannot see is named in `_polymarket_player_token`'s docstring.
            _alt43 = _polymarket_token_alt43(board_row.get("player_name"))
            _collision_token = None
            for c in candidates:
                cand_prop = c.get("prop")
                if not isinstance(cand_prop, Mapping):
                    continue
                _ct = str(cand_prop.get("token") or "")
                if not _ct or _ct == prop_token:
                    continue
                _digit_ext = (
                    _ct.startswith(prop_token)
                    and _ct[len(prop_token):].isdigit()
                    and len(_ct) - len(prop_token) <= 2
                )
                if not _digit_ext and _ct != _alt43:
                    continue
                if not _teams_match(
                    board_row, c["parsed"], board_row.get("sport") or sport,
                    board_fixtures.get((league, date)),
                ):
                    continue
                _collision_token = _ct
                break
            if _collision_token is not None:
                refuse("prop_same_name_collision_at_venue")
                continue
            probability = _prop_probability_for_side(side, picked)
        else:
            probability = _probability_for_side(side, picked, board_row.get("sport") or sport, board_row)
        if probability is None:
            # The measured failure of the game-line join, kept as its own
            # counter: the market matched but we cannot place the SIDE.
            #
            # WHAT THE VENUE ACTUALLY OFFERED, because the count alone cannot
            # be acted on. This counter went 30 -> 93 on 2026-08-29T17:49:25Z
            # the moment the corners line fix let 454 corners rungs reach this
            # line: they pair the fixture AND the rung, then fail here. The
            # loss moved downstream rather than closing.
            #
            # THE OBVIOUS READING IS THAT CORNERS ARE `["Yes","No"]` while the
            # board asks `over`/`under`, and mapping over->Yes would close it.
            # THAT IS NOT SHIPPED, DELIBERATELY: if the polarity is reversed --
            # if `Yes` is the UNDER -- the map prices the opposite side of a
            # real bet at a confident-looking number. This file already refuses
            # a positional pick in `_probability_for_side` and `_side_for_team`
            # for exactly that reason, and a wrong-side fill is the single most
            # expensive mistake available here ($7.08 in MLB, 2026-08-28).
            #
            # So this samples the OUTCOME NAMES beside the wanted side and the
            # slug. One reading names the polarity from data instead of from
            # the shape of the words, and then the map is safe to write.
            if len(side_gap_samples) < 8:
                _sg_key = f"{board_market}|{side}"
                if not any(g.get("key") == _sg_key for g in side_gap_samples):
                    side_gap_samples.append({
                        "key": _sg_key,
                        "wanted_side": str(side),
                        "board_line": board_line,
                        "slug": str((picked.get("row") or {}).get("slug") or "")[:56],
                        # The names AND their prices: polarity is readable from
                        # the price when the board's own line is known.
                        "outcomes": [
                            (str(n)[:14], p) for n, p in (picked.get("outcomes") or [])
                        ][:4],
                    })
            refuse("side_not_an_outcome_of_this_market")
            continue

        alignment_verdict = _classify_alignment(
            board_row, probability, f"{league}|{board_market}",
            alignment_counts, alignment_samples,
        )
        if alignment_verdict == "inverted":
            # THE PRICE WE WOULD PAY BELONGS TO THE OTHER OUTCOME. Refuse.
            #
            # REFUSES, DOES NOT FLIP. Taking `1 - p` would assume the complement
            # is the right price, which is a SECOND guess on top of the one that
            # produced this -- and if the real cause is something other than a
            # swap, flipping prices a bet on a number the venue never quoted.
            # A refusal costs the bet; a flip can pay the wrong side twice.
            #
            # THE GATE IS THE BOARD'S OWN FAIR VALUE, per row, and only on
            # markets lopsided enough for `fair` and `1 - fair` to be told apart
            # (>= 0.20). A `too_close` row is NOT refused: the test cannot
            # separate the hypotheses there, and refusing on an unreadable
            # signal would silently drop half the slate.
            refuse("venue_price_inverted_vs_book")
            continue

        # LADDER POINT, for the monotonicity check after the loop. Keyed on the
        # BOARD's own fixture id so two clubs cannot be conflated across dates.
        _lkey = (
            str(board_row.get("event_id") or ""),
            # THE PLAYER IS PART OF A PROP LADDER'S IDENTITY. Without the
            # token, Tatis's hits rungs and Machado's sort into ONE ladder and
            # the monotonicity check compares prices that share no market --
            # condemning ladders that are individually clean. The standing
            # rule (learnings 2026-08-27): a join key for a player prop that
            # omits the player is a defect that looks like a working join.
            f"{board_market}|{prop_token}" if is_prop else index_market,
            str(side or "").strip().lower(),
        )
        if _lkey[0] and board_line is not None and _lkey[2] in {"over", "under"}:
            ladder_points.setdefault(_lkey, []).append(
                (float(board_line), float(probability), len(matches))
            )

        from syndicate.features.shared.venue_quote_adapters import probability_to_american

        matches.append({
            # THE GAME. Carried because the resolvers below key on it -- see
            # `_resolver_key`. Without it a match is `(market, player, line,
            # side)`, which is not an identity on a game line: every MLB h2h
            # home row in a slate collapses to one key.
            "event_id": board_row.get("event_id"),
            # Diagnostics only, never keyed on: `event_id` is exact and these
            # would need aliasing. They are here so a wrong-game slug is
            # READABLE in the artifact rather than needing a second join to spot.
            "home_team": board_row.get("home_team"),
            "away_team": board_row.get("away_team"),
            # The VENUE's market: an alt rung is recorded as `spreads`/`totals`,
            # and `_resolver_key` canonicalises the board row the same way.
            "market": board_market,
            "board_market": str(board_row.get("market") or "").strip().lower(),
            # The period an admitted NHL period match settles on; `_resolver_key` reads it, so the row's own
            # `segment` finds this contract and a full-game row never does. Absent for every full-game match.
            **({"segment": _row_period} if _row_period and _tt_bucket is None and board_market != WINNING_MARGIN_MARKET
               else {}),
            # A WINNING-MARGIN leg keys on its club and bucket (`_resolver_key`), never a segment.
            **({"team": board_row.get("team"), "margin_lo": board_row.get("margin_lo"),
                "margin_hi": board_row.get("margin_hi")} if board_market == WINNING_MARGIN_MARKET else {}),
            # A TEAM TOTAL keys as the BOARD row does: its own market, its own segment, and its club (`_resolver_key`
            # puts the club in the player slot), so the two clubs' rungs at one line never share a key.
            **({"market": "team_totals", "team": board_row.get("team"),
                **({"segment": _row_segment} if _row_segment != FULL_GAME_SEGMENT else {})}
               if _tt_bucket is not None else {}),
            "sport": board_row.get("sport") or sport,
            "side": side,
            "line": board_line,
            "player_name": board_row.get("player_name"),
            "polymarket_slug": str(picked["row"].get("slug") or ""),
            "polymarket_probability": probability,
            "polymarket_american": probability_to_american(probability),
            "tick_size": picked["row"].get("orderPriceMinTickSize"),
            "minimum_trade_qty": picked["row"].get("minimumTradeQty"),
        })

    # ----------------------------------------------------------------------
    # LADDER MONOTONICITY -- the one check that works where the fair-value
    # alignment gate is BLIND.
    # ----------------------------------------------------------------------
    #
    # On ONE fixture, P(over) must not RISE as the line rises: over 3.5 goals
    # cannot be likelier than over 2.5 in the same match. P(under) must not
    # FALL. That is arithmetic, not a model opinion, so it needs no fair value
    # and no reference book -- which is exactly why it can see what
    # `_classify_alignment` cannot.
    #
    # WHY IT WAS BUILT, measured 2026-08-29:
    #
    #     soccer|totals|over   7      mlb|totals|under  4
    #     soccer|totals|under  1      mlb|totals|over   2
    #
    # Soccer totals ran 7:1 OVER while MLB stayed balanced, on a day down
    # $42.80. The alignment gate votes only when the book is lopsided by >=0.20
    # from a coin flip, and a 2.5-goal total sits ON the coin flip: every soccer
    # total classified `too_close`, zero aligned, zero inverted. A systematic
    # side error had nowhere to show up.
    #
    # A VIOLATION CONDEMNS THE WHOLE LADDER, not the rung that trips it. If two
    # rungs of one fixture contradict each other, the pairing that produced them
    # is not trustworthy at ANY rung, and picking which of the two is "right"
    # would be the same guess this file refuses everywhere else. So every match
    # on that fixture/market/side is dropped.
    ladder_counts: dict[str, int] = {}
    ladder_samples: list[dict[str, Any]] = []
    drop_indices: set[int] = set()
    rung_drops = [0]
    for (event_id, market_name, side_name), points in ladder_points.items():
        if len({round(line, 6) for line, _p, _i in points}) < 2:
            continue
        ordered = sorted(points, key=lambda t: t[0])
        # `over` must be non-increasing in the line; `under` non-decreasing.
        worst = 0.0
        for (l_a, p_a, _ia), (l_b, p_b, _ib) in zip(ordered, ordered[1:]):
            delta = (p_b - p_a) if side_name == "over" else (p_a - p_b)
            if delta > worst:
                worst = delta
        # The COUNT aggregates per market -- a prop ladder key carries its
        # player token (`batter_hits|jacmer`), and per-player count keys would
        # turn this summary into a roster. The LADDER key keeps the token; the
        # counter drops it.
        league_key = f"{market_name.split('|')[0]}|{side_name}"
        # A tolerance, because two rungs quoted a tick apart are noise rather
        # than a contradiction. Anything above it is an ORDERING error.
        if worst > 0.02:
            ladder_counts[f"{league_key}|non_monotonic"] = (
                ladder_counts.get(f"{league_key}|non_monotonic", 0) + 1
            )
            # PROP LADDERS ONLY, behind PROP_RUNG_DROP_ENV: drop just the rungs out of order, when that is few.
            _keep = _monotonic_rung_keep(ordered, side_name) if (
                ("|" in market_name and _prop_rung_drop_on())
                or ((market_name == "totals" or market_name.startswith("totals@tt:")) and _game_total_rung_drop_on())
            ) else None
            if _keep is not None:
                _bad = [i for _l, _p, i in ordered if i not in _keep]
                drop_indices.update(_bad)
                rung_drops[0] += len(_bad)
            else:
                drop_indices.update(i for _l, _p, i in points)
            if len(ladder_samples) < 6:
                ladder_samples.append({
                    "event_id": event_id[:12],
                    "market": market_name,
                    "side": side_name,
                    "worst_rise": round(worst, 4),
                    "ladder": [(l, round(p, 4)) for l, p, _i in ordered][:6],
                })
        else:
            ladder_counts[f"{league_key}|monotonic"] = (
                ladder_counts.get(f"{league_key}|monotonic", 0) + 1
            )
    if drop_indices:
        for idx in drop_indices:
            refuse("ladder_not_monotonic")
        matches = [m for i, m in enumerate(matches) if i not in drop_indices]

    return {
        "matched": len(matches),
        "matches": matches,
        "board_rows": len(board_rows),
        "polymarket_markets": len(markets),
        "indexed": sum(len(v) for v in index.values()),
        "refusals": refusals,
        # Prop rungs dropped one by one instead of their whole ladder (PROP_RUNG_DROP_ENV); 0 while it is off.
        "ladder_rungs_dropped": rung_drops[0],
        # Zero on a day with no doubleheader; absence of the FIELD means the
        # code is not deployed.
        "doubleheader_candidates_kept": doubleheader_matched[0],
        "doubleheader_candidates_skipped": dict(doubleheader_refused),
        "unreadable_shapes": shapes,
        # What we FETCH and discard, by (venue type, league). Complete counts
        # plus one sampled row each, so "out of scope" is a decision that can
        # be revisited from data rather than a standing assumption.
        "out_of_scope_counts": dict(
            sorted(out_of_scope_counts.items(), key=lambda kv: -kv[1])
        ),
        "out_of_scope_samples": out_of_scope_samples,
        # Board rows the venue could not be paired with, both sides shown.
        "unmatched_counts": dict(
            sorted(unmatched_counts.items(), key=lambda kv: -kv[1])
        ),
        "unmatched_samples": unmatched_samples,
        # The COMPLETE prop no-match classification (`<class>|<family>` ->
        # count). Per family these sum exactly to `no_match|mlb|<family>`
        # above, so class/family IS a rate, not a sampled reading.
        "prop_unmatched_classes": dict(
            sorted(prop_unmatched_classes.items(), key=lambda kv: -kv[1])
        ),
        # Rows matched through a venue token variant (PROP_TOKEN_VARIANTS_ENV); 0 while it is off.
        "prop_variant_token_matches": prop_variant_matches[0],
        # One per board market that found an empty bucket, with the
        # neighbouring index keys that say WHICH component disagreed.
        "key_miss_samples": key_miss_samples,
        # WHERE EACH MARKET'S LINE CAME FROM. `|row_field` non-zero proves the
        # fallback fires; `|none` with a slug sample names the format that
        # carries no number at all; `|DISAGREE` is the one that would matter.
        "line_source": dict(sorted(line_source.items(), key=lambda kv: -kv[1])),
        "line_gap_samples": line_gap_samples,
        # WHY A MATCHED MARKET COULD NOT PLACE THE SIDE -- outcome names and
        # prices beside the side we wanted. Names the polarity from data.
        "side_gap_samples": side_gap_samples,
        # P(over) must not rise with the line on one fixture. Works where the
        # fair-value gate is blind, which is precisely soccer totals.
        "ladder_counts": dict(sorted(ladder_counts.items(), key=lambda kv: -kv[1])),
        "ladder_samples": ladder_samples,
        # HOW MANY BOARD ROWS ONLY FOUND CANDIDATES BY LOOKING FORWARD. This is
        # the reachability reading for the slate/fixture date split: zero with
        # soccer still refusing means the diagnosis was wrong, and a non-zero
        # count that does NOT reduce `no_candidates|soccer|*` means the rows
        # were found and then lost further down.
        "forward_date_widened": dict(
            sorted(forward_date_widened.items(), key=lambda kv: -kv[1])
        ),
        # What soccer PROP markets Polymarket actually publishes, by
        # slug-modifier shape. `btts` was found this way; corners has
        # not been found at all yet.
        "prop_modifier_census": dict(
            sorted(prop_modifier_census.items(), key=lambda kv: -kv[1])
        ),
        # Rows that refused on fixture pairing but WOULD pair with the
        # slug's two sides swapped. Per sport deliberately: MLB and NFL
        # pair correctly today and act as the control.
        "orientation_flip_counts": dict(
            sorted(orientation_flip_counts.items(), key=lambda kv: -kv[1])
        ),
        "orientation_flip_attempts": dict(
            sorted(orientation_flip_attempts.items(), key=lambda kv: -kv[1])
        ),
        # THE INVARIANT, CARRIED IN THE PAYLOAD. `flipped <= listed` per key,
        # because a flip-match proves the fixture is listed. Violated on the
        # counter's first production run (`flipped 9 > listed 4`, 18:55:16Z),
        # which is how the classifier's defect was found. Reported rather than
        # asserted: a diagnostic must never take down a board build, and a
        # `False` here on the same log line is as loud as a traceback and does
        # not cost a slate.
        # `#595` step 2. `<league>|<market>|aligned|inverted|too_close` --
        # whether the venue price we assign to a side tracks the BOOKS'
        # independent no-vig probability for that same side, or its complement.
        "price_alignment": dict(sorted(alignment_counts.items())),
        "price_alignment_samples": alignment_samples,
        "orientation_invariant_ok": all(
            orientation_listed.get(k, 0) >= v for k, v in orientation_flip_counts.items()
        ),
        "orientation_fixture_listed": dict(
            sorted(orientation_listed.items(), key=lambda kv: -kv[1])
        ),
        # THE NON-CIRCULAR DENOMINATOR. `flipped / listed` can be 1.0 by
        # construction when every listing was established BY the flip;
        # `flipped / listed_by_canonical` cannot.
        "orientation_listed_by_canonical": dict(
            sorted(orientation_listed_by_canonical.items(), key=lambda kv: -kv[1])
        ),
        "orientation_listed_by_flip_only": dict(
            sorted(orientation_listed_by_flip_only.items(), key=lambda kv: -kv[1])
        ),
        "orientation_fixture_not_listed": dict(
            sorted(orientation_not_listed.items(), key=lambda kv: -kv[1])
        ),
        "orientation_fixture_unreadable": dict(
            sorted(orientation_unreadable.items(), key=lambda kv: -kv[1])
        ),
        "orientation_flip_samples": orientation_flip_samples,
        # Competitions no board row can reach, with the club codes that would
        # settle each one. Sorted so the list is stable across builds.
        "soccer_tokens_proven": sorted(soccer_tokens),
        "unproven_league_tokens": {
            token: sorted(codes)
            for token, codes in sorted(unproven_league_tokens.items())
        },
    }


# POLYMARKET'S OWN CLUB TRI-CODES, KEYED BY COMPETITION.
#
# --------------------------------------------------------------------------
# EVERY ENTRY IS PROVEN BY A NAMED FIXTURE. NONE ARE GUESSED.
# --------------------------------------------------------------------------
#
# `_soccer_alias_to_name` is DERIVED from the team artifacts and deliberately
# drops a token that names two clubs. That is correct and must stay -- but it
# leaves Polymarket's vocabulary unreachable, because its tri-codes are its own
# and are not ESPN's abbreviations. MEASURED 2026-08-28: of 17 codes seen on
# the live slate, 13 resolve through neither the flat nor the per-league map.
#
# The consequence was not a missing club, it was a missing MEASUREMENT: with
# these unresolved, `POLYMARKET_ORIENTATION` could classify only 5 of 71
# unmatched soccer rows, and `not_listed` came back EMPTY -- we could not prove
# a single fixture absent because we could not read the candidates.
#
# EACH ROW BELOW WAS READ OFF ESPN'S OWN SCOREBOARD for that competition and
# date, using the slug's home-first ordering (itself established against ESPN
# the same day). The fixture is recorded beside the code so the evidence
# travels with the claim, exactly as `_SOCCER_VENDOR_NAME_ALIASES` does.
#
# --------------------------------------------------------------------------
# KEYED BY (COMPETITION, CODE) AND NOT BY CODE ALONE -- THIS IS LOAD-BEARING
# --------------------------------------------------------------------------
#
# A flat table would reintroduce the exact bug the derived map avoids:
#
#   `mil`  serie_a -> AC Milan, championship -> Millwall   (both in OUR maps)
#   `fcb`  Bayern in `bun`; Barcelona is the other claimant, and this module's
#          own history records `fcb` as the canonical ambiguous token
#
# Evidence for `mil` and `fcb` covers ONE competition each, so the entry is
# scoped to that competition and says nothing about any other. A code seen in a
# competition not listed here resolves to nothing and the row stays counted as
# unreadable, which is the honest outcome.
_VENUE_TRI_CODES: dict[tuple[str, str], str] = {
    ("ligpor", "bra"): "Braga",          # atc-ligpor-bra-gil-2026-08-16  Gil Vicente @ Braga
    ("ligpor", "rav"): "Rio Ave",        # atc-ligpor-rav-spo-2026-08-28  Sporting CP @ Rio Ave
    ("ligpor", "spo"): "Sporting CP",    # atc-ligpor-rav-spo-2026-08-28  Sporting CP @ Rio Ave
    ("bun", "fcb"): "Bayern Munich",     # asc-bun-fcb-stu-2026-08-28     VfB Stuttgart @ Bayern Munich
    ("bun", "stu"): "VfB Stuttgart",     # asc-bun-fcb-stu-2026-08-28     VfB Stuttgart @ Bayern Munich
    ("sea", "mil"): "AC Milan",          # asc-sea-mil-ven-2026-08-28     Venezia @ AC Milan
    ("eflch", "wre"): "Wrexham",         # atc-eflch-wre-bir-2026-08-28   Birmingham City @ Wrexham
}


def _club_token_names(token: Any, club: Any) -> bool:
    """Does `token` prefix this club's name, or one of its words?

    Conservative on purpose -- see the call site. `ala`/"Alaves" and
    `hof`/"1899 Hoffenheim" match; `mnc`/"Manchester City" does not.

    MEMOISED for string arguments -- lane `web-restart-healthz` `[2026-10-07]`. A
    pure function of its two strings (`fold_accents` reads no state), called for
    every token x fixture on every board row: py-spy on the fleet refresh-worker
    2026-10-07 11:3x CT had `portfolio_commit` (normally 10-50 s) 8+ minutes in
    here, re-folding the same club names.
    """
    if type(token) is str and type(club) is str:
        return _club_token_names_cached(token, club)
    return _club_token_names_uncached(token, club)


@lru_cache(maxsize=65536)
def _club_token_names_cached(token: str, club: str) -> bool:
    return _club_token_names_uncached(token, club)


def _club_token_names_uncached(token: Any, club: Any) -> bool:
    tok = "".join(ch for ch in str(token or "").lower() if ch.isalnum())
    if len(tok) < 2:
        return False
    raw = str(club or "")
    try:
        from syndicate.features.shared.team_aliases import fold_accents
        raw = fold_accents(raw) or raw
    except Exception:  # noqa: BLE001
        pass
    low = raw.lower()
    flat = "".join(ch for ch in low if ch.isalnum())
    if flat.startswith(tok):
        return True
    if any(
        "".join(ch for ch in word if ch.isalnum()).startswith(tok)
        for word in low.split()
        if word
    ):
        return True
    # INITIALS, which is the OTHER shape the venue actually uses and is not
    # fuzzy: `psg`->Paris Saint Germain, `whu`->West Ham United,
    # `rrc`->Real Racing Club de Santander. Taken as a PREFIX of the word
    # initials so a trailing "de Santander" does not defeat it.
    #
    # Still refuses `mnc`->Manchester City ("mc"), which is neither a prefix
    # nor initials. That stays refused rather than reached for with a looser
    # rule: `mnc` would subsequence-match Manchester UNITED too, and a club
    # match that can name the wrong team is worth less than no match.
    initials = "".join(w[0] for w in low.split() if w and w[0].isalnum())
    return len(tok) >= 2 and initials.startswith(tok)


def _fixture_tokens_name_matchup(
    token_a: Any, token_b: Any, board_home: Any, board_away: Any
) -> bool:
    """Do the slug's two tokens name this board fixture, in EITHER order?

    Both clubs must be named and the two tokens must name DIFFERENT clubs --
    otherwise one token matching both sides of a fixture would pair anything.
    """
    if not (board_home and board_away):
        return False
    a_home, a_away = _club_token_names(token_a, board_home), _club_token_names(token_a, board_away)
    b_home, b_away = _club_token_names(token_b, board_home), _club_token_names(token_b, board_away)
    return bool((a_home and b_away and not a_away) or (a_away and b_home and not a_home))


def _slug_is_home_first(parsed: Mapping[str, Any], sport: Any) -> bool:
    """Does this competition list the HOME club first in its slug?

    SOCCER ONLY, and stated as a per-sport fact rather than a global rule
    because the two known answers DIFFER: soccer is home-first (three ESPN
    fixtures, two sessions), MLB is away-first and pairs correctly today. A
    single global ordering would be wrong for one of them whichever way it was
    written.

    Keyed on the SPORT rather than the competition token because the evidence
    spans five competitions (`epl`, `lg1`, `lal`, `eflch`, `mlp`) and both slug
    prefixes with no counterexample -- narrowing it per competition would
    refuse the ones nobody has checked yet, for no measured reason. A
    competition that turns out to differ shows up as a soccer row matching
    NORMALLY, which is the falsifier named at the call site.
    """
    return str(sport or "").strip().lower() == "soccer"


def _venue_canonical_fixture(parsed: Mapping[str, Any]) -> frozenset[str] | None:
    """The fixture as an unordered canonical pair, via the venue tri-codes.

    The eligibility classifier's fallback. Without it a fixture Polymarket
    names in its own vocabulary stays `unreadable` even once we can read it,
    and the denominator never improves.
    """
    a = _venue_club(parsed, (parsed or {}).get("home"))
    b = _venue_club(parsed, (parsed or {}).get("away"))
    if not a or not b or a == b:
        return None
    return frozenset((a, b))


def _venue_club(parsed: Mapping[str, Any], token: Any) -> str | None:
    """Polymarket's tri-code -> a canonical club, scoped to its competition.

    Returns the CANONICAL name (through `canonical_team`) so this cannot become
    a second vocabulary alongside the alias map -- the failure this repo keeps
    paying for is two resolvers disagreeing, not one resolver missing a key.
    """
    league = str((parsed or {}).get("league") or "").strip().lower()
    name = _VENUE_TRI_CODES.get((league, str(token or "").strip().lower()))
    if not name:
        return None
    try:
        from syndicate.features.shared.team_aliases import canonical_team
    except Exception:  # noqa: BLE001
        return None
    return canonical_team("soccer", name)


# ONE JOIN'S MEMO OF `_teams_match`. `join_polymarket_to_board` sets a fresh dict
# for the length of one call and resets it after; everywhere else it is None and
# nothing is cached.
#
# MEASURED 2026-09-11T04:07:31Z. Once the slate carried nine days of game lines
# the join took `elapsed_s=94.91`, against 0.71-0.8 on the old slate, and
# `portfolio_commit` went from 59-95 s to 150.71 s. Each widened row walks every
# candidate its (league, market) holds across the horizon, and unmatched rows walk
# them a second time for the orientation count. `teams_match` costs 11.3 us a call
# (`canonical_team` 5.7), so 94.9 s is ~8.4M calls -- nearly all of them the SAME
# few thousand (token, club) questions asked again.
#
# `_teams_match_uncached` is a pure function of the key below within one join: the
# alias maps are fixed for the process and `fixtures` is one join's list, keyed by
# identity because it is built once per (league, date) and never mutated while
# rows are matched.
_TEAMS_MATCH_MEMO: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "polymarket_teams_match_memo", default=None
)


# COLLEGE BASKETBALL'S SLUG CODES ARE POLYMARKET'S OWN AND RESOLVE TO NOTHING.
#
# `csunr`, `wichst`, `longwd`, `stjoe`: `teams_match` is False for all four on
# the 2026-11-04 fleet slate, so 0 of 50 men's shortlist rows paired here while
# the venue fan-in, which learns the pair from the MONEYLINE's mascots, priced
# them. This is that same learning, `venue_quote_adapters._polymarket_pair_games`
# -- one method, both consumers -- consulted only after `teams_match` fails.
#
# ONLY THESE SPORTS. This path places orders; NCAAF and the pro leagues keep
# exactly today's matching until their own reading says otherwise. Lane
# `polymarket-cbb-pairing`, `#755`.
_LEARNED_PAIR_SPORTS = frozenset({"ncaab", "wncaab"})

# {sport: {(away_code, home_code): (our game, {outcome name: "home" | "away"})}},
# set for one `join_polymarket_to_board` call like `_TEAMS_MATCH_MEMO`.
_LEARNED_PAIRS: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "polymarket_learned_pairs", default=None
)


def _learn_moneyline_pairs(
    markets: Sequence[Mapping[str, Any]], board_rows: Sequence[Mapping[str, Any]]
) -> dict[str, dict]:
    """Each `_LEARNED_PAIR_SPORTS` sport's learned pairs over this join's own board games."""
    games: dict[str, dict[str, dict[str, Any]]] = {}
    for row in board_rows or ():
        if not isinstance(row, Mapping):
            continue
        sport = str(row.get("sport") or "").strip().lower()
        event_id = str(row.get("event_id") or "").strip()
        if sport not in _LEARNED_PAIR_SPORTS or not event_id:
            continue
        if row.get("home_team") and row.get("away_team"):
            games.setdefault(sport, {}).setdefault(
                event_id,
                {"event_id": event_id, "home_team": row["home_team"], "away_team": row["away_team"]},
            )
    if not games:
        return {}
    try:
        from syndicate.features.shared.venue_quote_adapters import _polymarket_pair_games
    except Exception:  # noqa: BLE001 -- no learning means today's matching, unchanged
        return {}
    return {
        sport: _polymarket_pair_games(markets, sport, list(by_event.values()))
        for sport, by_event in games.items()
    }


def _learned_pair(sport: Any, parsed: Mapping[str, Any]) -> tuple[Mapping[str, Any], Mapping[str, str]] | None:
    """The learned (game, sides) for this slug's club codes, or None.

    In the slug's OWN order only: a game's markets share it, while a reversed
    pair is the return fixture, a different game.
    """
    learned = (_LEARNED_PAIRS.get() or {}).get(str(sport or "").strip().lower())
    if not learned:
        return None
    return learned.get((str(parsed.get("away") or ""), str(parsed.get("home") or "")))


def _row_game_dates(board_row: Mapping[str, Any]) -> frozenset[str]:
    """The local calendar dates this row's kickoff can carry; empty = unknown.

    ONE definition with the venue fan-in's date guard (6fb473e1), imported rather
    than restated, so the two venues' joins cannot disagree about a game's day.
    """
    try:
        from syndicate.features.shared.venue_quote_fanin import _row_game_dates as _dates
    except Exception:  # noqa: BLE001 -- unknown dates fall back to the fixture test
        return frozenset()
    try:
        return frozenset(_dates(board_row))
    except Exception:  # noqa: BLE001
        return frozenset()


def _candidates_name_fixture(
    candidates: Sequence[Mapping[str, Any]],
    board_row: Mapping[str, Any],
    sport: Any,
    fixtures: Any,
) -> bool:
    """Does any candidate's slug name this row's two clubs, in either orientation?

    The same `_teams_match` the matching loop uses, plus the home/away flip that
    loop retries -- so "this date lists our fixture" means exactly what the match
    below would find, and nothing narrower.
    """
    for candidate in candidates:
        parsed = candidate.get("parsed") if isinstance(candidate, Mapping) else None
        if not isinstance(parsed, Mapping):
            continue
        if _teams_match(board_row, parsed, sport, fixtures):
            return True
        flipped = dict(parsed)
        flipped["home"], flipped["away"] = parsed.get("away"), parsed.get("home")
        if _teams_match(board_row, flipped, sport, fixtures):
            return True
    return False


def _teams_match(
    board_row: Mapping[str, Any],
    parsed: Mapping[str, Any],
    sport: Any,
    fixtures: Sequence[tuple[str, str]] | None = None,
) -> bool:
    """`_teams_match_uncached`, memoised within one `join_polymarket_to_board` call."""
    memo = _TEAMS_MATCH_MEMO.get()
    if memo is None:
        return _teams_match_uncached(board_row, parsed, sport, fixtures)
    key = (
        str(sport or "").strip().lower(),
        parsed.get("league"),
        parsed.get("prefix"),
        parsed.get("home"),
        parsed.get("away"),
        board_row.get("home") or board_row.get("home_team"),
        board_row.get("away") or board_row.get("away_team"),
        id(fixtures) if fixtures is not None else None,
        # The learned-pair answer is per GAME (`_LEARNED_PAIR_SPORTS`), so two
        # games between the same names must not share a memoised answer.
        board_row.get("event_id") if str(sport or "").strip().lower() in _LEARNED_PAIR_SPORTS else None,
    )
    if key not in memo:
        memo[key] = _teams_match_uncached(board_row, parsed, sport, fixtures)
    return memo[key]


def _teams_match_uncached(
    board_row: Mapping[str, Any],
    parsed: Mapping[str, Any],
    sport: Any,
    fixtures: Sequence[tuple[str, str]] | None = None,
) -> bool:
    """Both clubs, or no match.

    THROUGH `team_aliases`, NOT STRING CONTAINMENT. The venue writes
    abbreviations -- `sd`, `lac`, `nyg`, `jax` -- and "sd" is not a substring of
    "sandiegopadres". A containment test silently matched nothing here, which is
    the failure mode this repo keeps paying for: a join that returns zero and
    looks like "the venue does not quote this".

    It is also the same resolver `_side_for_team` uses, so the two halves of a
    join can never end up on different vocabularies.

    Matching on ONE club would pair a row with that team's OTHER fixture -- a
    real risk on a doubleheader, which is exactly the case `#117` found stale by
    21.7 hours.
    """
    try:
        from syndicate.features.shared.team_aliases import teams_match as alias_match
    except Exception:
        return False

    home = board_row.get("home") or board_row.get("home_team")
    away = board_row.get("away") or board_row.get("away_team")
    if not home or not away:
        return False
    if alias_match(sport, parsed.get("home"), home) and alias_match(
        sport, parsed.get("away"), away
    ):
        return True

    # COLLEGE BASKETBALL: THE PAIR THE MONEYLINE NAMED. Both outcome names matched
    # one of OUR games, so the fixture is that game or no game -- see
    # `_LEARNED_PAIR_SPORTS`. Empty for every other sport.
    learned = _learned_pair(sport, parsed)
    if learned is not None:
        event_id = str(board_row.get("event_id") or "").strip()
        return bool(event_id) and str(learned[0].get("event_id") or "").strip() == event_id

    # FALLBACK: RESOLVE THE FIXTURE AS A PAIR. Soccer only, and only after the
    # normal path has already failed, so this can add matches and never remove
    # one.
    #
    # MEASURED 2026-08-27, after the competition fold made the venue's soccer
    # markets reachable: 119 h2h rows still refused as `no_match`, because
    # `team_aliases` drops club tokens that name two clubs ACROSS leagues --
    # `fcb` is Bayern and Barcelona, `stl` is Standard Liege and St. Louis. The
    # drop is correct and must stay: a confidently wrong club is a real bet on
    # the wrong team.
    #
    # Asked as a PAIR the ambiguity mostly disappears, because only one league
    # contains both clubs of a real fixture. On 295 sampled venue fixtures the
    # global map resolved 50 and the pair resolved 93 -- 43 rescued that were
    # previously unjoinable.
    #
    # STRICTER, NOT LOOSER: `soccer_fixture_clubs` requires both codes to
    # resolve inside ONE league and exactly one league to qualify, so an
    # unresolvable pair still refuses rather than guessing.
    if str(sport or "").strip().lower() != "soccer":
        return False

    # BEFORE THE CANONICALISATION GUARD BELOW, DELIBERATELY.
    #
    # This path compares the slug's tokens against the board's RAW club names
    # and never calls `canonical_team`, so gating it behind that resolver would
    # refuse exactly the population it exists to serve: fixtures our alias map
    # cannot name. Measured tonight, that is 76 of 80 unmatched `soccer|h2h`
    # rows. Placing it after the guard made it unreachable for all of them --
    # a fix that only helps the rows that were never broken.
    if str(sport or "").strip().lower() == "soccer":
        # ------------------------------------------------------------------
        # THE PAIR RESOLVER IS AUTHORITATIVE, AND IT RUNS FIRST.
        # ------------------------------------------------------------------
        #
        # `soccer_fixture_clubs` requires BOTH slug codes to resolve inside the
        # SAME league and exactly ONE league to satisfy that. When it answers,
        # it has named the COMPETITION as well as the clubs -- which is the
        # check this function could not otherwise make, because the board stamps
        # every soccer row `sport="soccer"` and never carries its league here.
        #
        # WHY IT IS A REFUSAL AND NOT JUST A MATCH. The wrong-game bet of
        # 2026-08-29 (filled $5.20: board `Nice @ Paris FC`, Ligue 1, placed
        # against `tsc-sea-juv-par`, Serie A) happened because ELIMINATION ran
        # and this did not. The resolver knew the answer the whole time:
        #
        #     soccer_fixture_clubs('juv','par') -> ('juventus', 'parma')
        #
        # Juventus and Parma, unambiguously, in Serie A. Nothing consulted it,
        # so a club-token prefix collision (`par` prefixes both "Paris FC" and
        # "Parma") was allowed to decide the fixture instead.
        #
        # So: if the resolver names the pair and it is NOT this board row's
        # fixture, refuse outright. No later rule may rescue it -- that is the
        # whole point of putting it first.
        #
        # COMPARED AS AN UNORDERED PAIR, because slug order and board order are
        # a separate question this function has its own handling for; a
        # wrong-GAME check must not be entangled with a wrong-SIDE one.
        #
        # AND IT RESTORES THE `mnc` FAMILY the first fix traded away:
        # `soccer_fixture_clubs('cry','mnc')` resolves to
        # ('crystal palace', 'manchester city'), so that pair now matches HERE
        # rather than needing elimination to carry a token naming nothing.
        try:
            from syndicate.features.shared.team_aliases import (
                canonical_team as _canon,
                soccer_fixture_clubs as _pair,
            )
            resolved = _pair(parsed.get("home"), parsed.get("away"))
        except Exception:  # noqa: BLE001 -- a dark resolver must not decide
            resolved = None
        if resolved:
            try:
                board_pair = {
                    _norm(_canon("soccer", home) or home),
                    _norm(_canon("soccer", away) or away),
                }
            except Exception:  # noqa: BLE001
                board_pair = None
            slug_pair = {_norm(resolved[0]), _norm(resolved[1])}
            if board_pair:
                # A named pair that is not this fixture is a DIFFERENT GAME.
                return board_pair == slug_pair
        if _fixture_tokens_name_matchup(
            parsed.get("home"), parsed.get("away"), home, away
        ):
            return True
        # ELIMINATION ACROSS THE LEAGUE'S MATCHUPS FOR THAT DATE.
        #
        # A token that names exactly ONE fixture in the slate determines the
        # other club even when the other token names nothing. That is how
        # `mnc` (neither a prefix nor initials of "Manchester City") gets
        # resolved: `cry` names Crystal Palace and no other fixture that day,
        # so the slug is that fixture and `mnc` is its opponent.
        #
        # THE GUARD IS "EXACTLY ONE". If the token names two fixtures it
        # discriminates nothing and this refuses -- the same rule as
        # `_soccer_alias_to_name` dropping a code that names two clubs, and the
        # reason a bare token cannot pair a row on its own.
        if fixtures:
            for token, other in (
                (parsed.get("home"), parsed.get("away")),
                (parsed.get("away"), parsed.get("home")),
            ):
                named = [
                    (fh, fa) for fh, fa in fixtures
                    if _club_token_names(token, fh) or _club_token_names(token, fa)
                ]
                if len(named) == 1 and (str(named[0][0]), str(named[0][1])) == (str(home), str(away)):
                    # THE OTHER TOKEN MUST POSITIVELY NAME THE OTHER SIDE.
                    #
                    # This used to accept `not (hit_h or hit_a)` -- an opponent
                    # token that names NOTHING was read as "does not contradict".
                    # That is `unknown defaulting permissive`, and it placed a
                    # REAL BET ON THE WRONG GAME.
                    #
                    # MEASURED 2026-08-29, user-reported, order filled $5.20:
                    #
                    #   board row   Nice @ Paris FC          (Ligue 1)
                    #   slug        tsc-sea-juv-par-...-2pt5 (Serie A, Juventus-Parma)
                    #   ledger      "totals over 2.5 · Nice @ Paris FC"
                    #   Polymarket  "Over 2.5 total goals — Juventus FC vs Parma"
                    #
                    # `par` is a prefix of BOTH "Paris FC" and "Parma", so it
                    # named exactly one fixture on OUR board and looked
                    # decisive. `juv` then matched neither Nice nor Paris FC --
                    # and naming nothing was treated as consent. Two clubs, two
                    # competitions, one bet on the wrong match.
                    #
                    # THE COST OF THE FIX IS THE `mnc` CASE the note above
                    # describes: a slug whose second token resolves to nothing
                    # no longer pairs by elimination alone. That is coverage,
                    # and coverage is the cheaper thing to lose. A wrong-game
                    # fill cannot be unwound.
                    fh, fa = named[0]
                    hit_h, hit_a = _club_token_names(other, fh), _club_token_names(other, fa)
                    if (_club_token_names(token, fh) and hit_a) or (
                        _club_token_names(token, fa) and hit_h
                    ):
                        return True


    try:
        from syndicate.features.shared.team_aliases import (
            canonical_team,
            soccer_fixture_clubs,
        )
    except Exception:
        return False
    board_home = canonical_team("soccer", home)
    board_away = canonical_team("soccer", away)
    if not board_home or not board_away:
        return False

    # POLYMARKET'S OWN TRI-CODES, tried before the pair resolver. Additive and
    # last-resort: reached only after `alias_match` has already declined both
    # clubs, so it can add a pairing and can never remove one. Scoped to the
    # slug's competition -- see `_VENUE_TRI_CODES` for why a flat table would
    # be wrong.
    venue_home = _venue_club(parsed, parsed.get("home"))
    venue_away = _venue_club(parsed, parsed.get("away"))
    if venue_home and venue_away:
        return bool(venue_home == board_home and venue_away == board_away)

    # ----------------------------------------------------------------------
    # IDENTIFY THE FIXTURE FROM THE BOARD'S OWN MATCHUP, NOT FROM AN ALIAS
    # ----------------------------------------------------------------------
    #
    # The alias route does not scale and the numbers say so: seven tri-codes
    # verified one fixture at a time against ESPN moved `unreadable` for
    # `soccer|h2h` from 80 to 76. Polymarket's club vocabulary is its own and
    # there are hundreds of codes across ten competitions.
    #
    # But the pairing question never needed the vocabulary. The board row
    # ALREADY NAMES THE FIXTURE -- `home_team` and `away_team` -- and the index
    # has already narrowed candidates to the same `(league, date, market)`. So
    # the only question left is whether this slug's two tokens are consistent
    # with THIS matchup, and that can be answered against the board's own club
    # names with no alias map at all.
    #
    # ORDER-INDEPENDENT, WHICH SUBSUMES THE ORIENTATION QUESTION ENTIRELY.
    # Soccer slugs are home-first and MLB's are away-first (both measured
    # against ESPN, 2026-08-28), and a matcher that compares the two clubs as
    # an unordered pair does not care. That is strictly better than swapping
    # per sport: it needs no per-competition ordering rule and cannot be wrong
    # about one. The board row supplies home/away afterwards, and it is
    # correct -- verified on three ESPN fixtures.
    #
    # PREFIX MATCHING ONLY, DELIBERATELY CONSERVATIVE. A token counts as naming
    # a club when it prefixes the club's normalised name or one of its words.
    # `ala`->Alaves, `vil`->Villarreal, `juv`->Juventus, `hof`->Hoffenheim all
    # resolve; `mnc`->Manchester City does NOT and is refused. Subsequence or
    # initials matching would catch `mnc` and would also let `mnc` name
    # Manchester United -- a fuzzy club match is how a bet reaches the wrong
    # team, which is the one outcome this module refuses everywhere else.
    # Recovering fewer fixtures correctly beats recovering more on a guess.
    #
    # BOTH CLUBS MUST MATCH, and ambiguity is already refused one level up:
    # `join_polymarket_to_board` counts `ambiguous_polymarket_match` when a
    # board row is claimed by two candidates rather than resolving by order.
    pair = soccer_fixture_clubs(parsed.get("home"), parsed.get("away"))
    if not pair:
        return False
    return bool(pair[0] == board_home and pair[1] == board_away)


def _probability_for_side(
    side: str,
    candidate: Mapping[str, Any],
    sport: Any,
    board_row: Mapping[str, Any] | None = None,
) -> float | None:
    """Which outcome is this board side? None if we cannot tell.

    None is the important return, for the same reason `_side_for_team`'s is:
    assigning a side positionally is a bet on the wrong team half the time, at
    a price that looks confident.

    Over/Under name themselves; team outcomes go through `team_aliases` for the
    same reason `_teams_match` does -- the venue writes "Padres" where the board
    writes "San Diego Padres", and on some rows an abbreviation.
    """
    wanted = str(side or "").strip()
    if not wanted:
        return None
    role = wanted.lower()

    # A SIGNED SPREAD: the outcome is the HANDICAP and its SLOT names the club
    # (`_SIGNED_SPREAD_LEAGUES`). Position AND number must both agree with the
    # row -- the board line in the club's slot, and the slug stating the line
    # that slot implies -- so a reordered array refuses instead of buying the
    # other club's handicap.
    if _signed_spread_applies(sport, candidate.get("outcomes")):
        board_line = None if board_row is None else _as_float(board_row.get("line"))
        slot = _signed_spread_slot(side, board_row or {})
        slug_line = _as_float(candidate.get("line"))
        if board_line is None or slot is None or slug_line is None:
            return None
        if abs(slug_line - _signed_spread_slug_line(board_line, slot)) > 1e-9:
            return None
        name, probability = list(candidate.get("outcomes"))[slot]
        if abs(float(str(name).strip()) - board_line) > 1e-9:
            return None
        return probability

    # A YES/NO CONTRACT PRICES ITS SUBJECT, NOT A NAMED TEAM.
    #
    # Polymarket splits a soccer 3-way into three binaries whose outcomes are
    # literally `["Yes","No"]`, so neither the literal compare nor `teams_match`
    # below can ever place a board side on them -- "Liverpool" is not "Yes".
    # That was `side_not_an_outcome_of_this_market`.
    #
    # THE SUBJECT IS RE-VERIFIED HERE rather than trusted from the candidate
    # filter. This function's whole contract is "None if we cannot tell", and a
    # helper that returns the Yes price on the strength of a check made
    # somewhere else would hand a confident price to any future caller that
    # skipped it -- the inert-route failure this lane has now hit four times.
    if str(side or "").strip().lower() in _ROLE_SIDES and _is_yes_no_market(
        candidate.get("outcomes")
    ):
        if not _subject_is_side(candidate, board_row or {}, side, sport):
            return None
        for name, probability in candidate.get("outcomes") or ():
            if _norm(name) == "yes":
                return probability
        return None

    # A ROLE IS NOT AN OUTCOME NAME. The board keys a moneyline side as
    # `home`/`away`; this venue names the CLUB. Neither the literal compare nor
    # `teams_match` below can bridge that -- "home" is not a club and resolves
    # to nothing -- so every game-line row refused `side_not_an_outcome_of_this
    # _market` once the date fix let them reach this function at all
    # (measured 2026-08-25, the refusal that replaced
    # `no_polymarket_market_for_league_date_market`).
    #
    # Translate the role into the row's OWN team first, then fall through to
    # the existing name matching. Same fix as `venue_quote_adapters`
    # `_polymarket_sides` -- the board and this venue describe a side two
    # different ways and exactly one place should reconcile them per consumer.
    #
    # Refuses rather than guessing when the row does not name that team: an
    # unresolvable role must not fall through to a positional pick.
    if wanted.lower() in {"home", "away"}:
        team = (board_row or {}).get(f"{wanted.lower()}_team")
        if not str(team or "").strip():
            return None
        wanted = str(team).strip()

    outcomes = candidate.get("outcomes") or []

    # A `gt<line>` YES/NO CONTRACT PRICES "OVER", AND SAYS SO IN THE SLUG.
    #
    # MEASURED 2026-08-29T18:33:49Z via `side_gap_samples`, which exists because
    # guessing this polarity is the one mistake here that costs money rather
    # than coverage:
    #
    #   astatc-mls-sdg-lag-2026-08-29-cor-all-gt10pt5  board over 10.5
    #                                                  Yes 0.41  No 0.67
    #   astatc-sea-juv-par-2026-08-29-cor-all-gt7pt5   board under 7.5
    #                                                  Yes 0.76  No 0.26
    #
    # TWO INDEPENDENT CONFIRMATIONS, which is why this is now safe to write:
    #
    #   1. THE TOKEN. `gt10pt5` is "greater than 10.5". The venue states the
    #      direction in the slug; nothing is being inferred from word order.
    #   2. THE PRICE. `Yes` on the 7.5 line is 0.76. Over 7.5 corners is the
    #      likely side of a ~10-corner match and under would be ~0.24, so `Yes`
    #      tracks OVER at a magnitude the reverse reading cannot explain.
    #
    # GATED ON THE `gt` TOKEN, NOT ON "Yes/No + a line". A Yes/No contract with
    # no stated direction gets no map and keeps refusing: the gate IS the
    # evidence, so a family that never carried `gt` can never be silently
    # assigned a polarity it did not declare.
    #
    # AND THE THRESHOLD MUST EQUAL THE BOARD'S LINE. `gt10pt5` against a board
    # row on 9.5 is a different contract, and pricing one as the other is the
    # rung-mismatch this file already refuses everywhere else.
    if str(side or "").strip().lower() in {"over", "under"} and _is_yes_no_market(outcomes):
        threshold = _greater_than_line(candidate.get("parsed") or {})
        if threshold is None and team_total_league_on("nhl"):
            threshold = nhl_team_total_yes_line(candidate.get("parsed") or {})
        board_line = None if board_row is None else _as_float(board_row.get("line"))
        if (
            threshold is not None
            and board_line is not None
            and abs(threshold - board_line) <= 1e-9
        ):
            want_yes = str(side).strip().lower() == "over"
            for name, probability in outcomes:
                if _norm(name) == ("yes" if want_yes else "no"):
                    return probability
            return None

    for name, probability in outcomes:
        if _norm(name) == _norm(wanted):
            return probability

    try:
        from syndicate.features.shared.team_aliases import teams_match as alias_match
    except Exception:
        return None

    hits = [p for name, p in outcomes if alias_match(sport, name, wanted)]
    if not hits and role in {"home", "away"}:
        # A COLLEGE MASCOT ("Lancers") names no club on its own; the learned pair
        # recorded which of THIS game's teams it is. Same game or nothing.
        learned = _learned_pair(sport, candidate.get("parsed") or {})
        event_id = str((board_row or {}).get("event_id") or "").strip()
        if learned is not None and event_id and str(learned[0].get("event_id") or "").strip() == event_id:
            hits = [p for name, p in outcomes if learned[1].get(str(name)) == role]
    # UNIQUE or nothing. Two outcomes both resolving to the board side means we
    # cannot tell them apart, and picking one is a coin flip on a real order.
    return hits[0] if len(hits) == 1 else None


def _resolver_key(record: Mapping[str, Any]) -> tuple[str, str, str, float | None, str, str] | None:
    """`(event_id, market, player, line, side, segment)`, or None when not an identity.

    --------------------------------------------------------------------------
    THE GAME IS PART OF THE KEY. IT WAS NOT, AND THAT BOUGHT THE WRONG GAME.
    --------------------------------------------------------------------------

    MEASURED 2026-08-25 14:57:34Z, three attempted purchases:

      board row                                       stamped slug
      totals under 8.5 · Cincinnati Reds @ SF Giants  tsc-mlb-bal-stl-2026-08-25-8pt5
      h2h home · Texas Rangers @ Chicago White Sox    aec-mlb-pit-sd-2026-08-25

    BAL@STL on a CIN@SF row. PIT@SD on a TEX@CWS row. Both resolvers keyed on
    `(market, player_name, line, side)` and a GAME LINE HAS NO PLAYER, so every
    MLB h2h home row in the slate hashed to `("h2h", "", None, "home")` and the
    index kept whichever game was written last. Same for `("totals", "", 8.5,
    "under")`.

    The JOIN was never wrong -- it matches each row through `_teams_match` and
    refuses ambiguity. The defect was entirely in flattening that per-row result
    into a key that no longer said which row it came from. The price resolver's
    own docstring claimed "a lookup cannot be looser than the join"; it was
    looser than the join, and that sentence is why nobody looked.

    **THE ORDER DID NOT GO THROUGH, AND THAT WAS LUCK, NOT DESIGN.** It failed
    at `polymarket_us_orders`' `market_unresolved_for_position` because the
    submit-time resolver was rebuilt from a slate that happened to hold fewer
    matches. Had it held one for that key, the order would have been submitted
    against a different game's contract at a price quoted for that other game.

    `event_id` rather than the team names: it is exact, it is on every published
    board row (`layer2_board.py:1825`), and matching on names here would need an
    alias table -- which is the machinery `build_live_gameline_index` refuses for
    exactly this reason.

    **A ROW WITH NO `event_id` RETURNS None AND IS NEVER INDEXED.** An empty
    string would restore the collision under a different spelling, which is the
    failure mode this function exists to end: not indexed means not resolved
    means no order, and that is the direction that fails safe.
    """
    from syndicate.features.shared.kalshi_board_join import normalize_person
    from syndicate.features.shared.kalshi_catalogue import FULL_GAME_SEGMENT

    event_id = str(record.get("event_id") or "").strip()
    if not event_id:
        return None
    # WHICH PORTION OF THE GAME. Absent means the whole game, which is what a
    # board row without an explicit segment has always meant AND what every
    # match record is -- the venue side of this join refuses a segment market
    # outright (`segment_market_not_full_game`, ~200 lines above), so an indexed
    # Polymarket market is guaranteed full-game. That guarantee is exactly what
    # made the omission here dangerous rather than merely incomplete: a first3
    # row could not match a CORRECT contract, only a wrong one.
    #
    # MEASURED 2026-08-28, real money, four orders: `first3`/`first5` h2h rows
    # resolved to full-game slugs `aec-mlb-lad-det-2026-08-28`,
    # `aec-mlb-tex-mil-2026-08-28`, `aec-mlb-pit-stl-2026-08-28` at +199/+160/
    # +208/+106. Same defect Kalshi had the same day (`#601`); the board's own
    # dedupe key (`layer2_board.py:623`) has always counted `segment` as part of
    # a row's identity and both venue resolvers dropped it.
    segment = str(record.get("segment") or FULL_GAME_SEGMENT).strip().lower()
    # AN ALT RUNG KEYS AS ITS BASE MARKET, because the join recorded its match
    # that way. Only in an admitted league: elsewhere `spreads_alt` stays its
    # own name and cannot find a main-line match that merely shares the rung.
    market = str(record.get("market") or "").strip().lower()
    market = _alt_game_line_base(market, record.get("sport")) or market
    # A PLAYER PROP KEYS AS ITS CANONICAL MARKET, behind `CANONICAL_PROP_KEY_ENV` (default off). The join
    # records a prop match under the canonical name (`board_market = _canon_mk` in the prop gate), but a
    # board row is looked up by its RAW market. MEASURED 2026-12-05 16:24Z: NHL props reach the board as
    # both `player_assists` and the label `ASSISTS` (1,040 NHL prop rows: GOALS 479, ASSISTS 171, SOG 162,
    # POINTS 108, player_goals 82, player_assists 23), and all 13 NHL props in Suggested were labels. The
    # join matched e.g. Matt Coronato assists over 0.5, but the Suggested row asked for `assists`, missed,
    # and refused `venue_not_quoting` ("Polymarket doesn't list it"). Canonicalising both sides is
    # symmetric: a match's market is already canonical, so only the row's spelling moves.
    # A TEAM TOTAL HAS NO PLAYER BUT HAS A CLUB, behind `NBA_TEAM_TOTALS_ENV` (absent = off): the club takes the player
    # slot, or both clubs' rungs at one line collapse to one key and one club's contract prices the other's row.
    if market == WINNING_MARGIN_MARKET and nba_winning_margin_on():
        team = _norm(record.get("team"))
        if not team or record.get("margin_lo") is None:
            return None
        return (event_id, market, f"team:{team}:{record.get('margin_lo')}-{record.get('margin_hi')}", None,
                str(record.get("side") or "").strip().lower(), segment)
    if market in {"team_totals", "team_total"} and _any_team_totals_on():
        team = _norm(record.get("team"))
        if not team:
            return None
        return (event_id, "team_totals", f"team:{team}", _as_float(record.get("line")),
                str(record.get("side") or "").strip().lower(), segment)
    if _canonical_prop_key_on() and str(record.get("player_name") or "").strip():
        from syndicate.features.shared.market_keys import canonical_market_key

        market = canonical_market_key(record.get("sport"), market) or market
    return (
        event_id,
        market,
        normalize_person(record.get("player_name")),
        _as_float(record.get("line")),
        str(record.get("side") or "").strip().lower(),
        segment,
    )


def polymarket_price_resolver(matches: Sequence[Mapping[str, Any]]):
    """Board row -> Polymarket's own American price. Mirrors Kalshi's.

    Keyed by `_resolver_key`, the SAME tuple the ticker resolver uses. Two
    resolvers keyed by two slightly different tuples would pair a row with one
    market's price and another's contract -- a bet placed at a price that was
    never quoted for it, which is the hazard `kalshi_board_join._match_key`
    states and the reason this is one shared function rather than two copies.
    """
    index: dict[tuple[str, str, str, float | None, str, str], float] = {}
    for match in matches:
        price = match.get("polymarket_american")
        key = _resolver_key(match)
        if price is None or key is None:
            continue
        index[key] = float(price)

    def resolve(row: Mapping[str, Any]) -> float | None:
        key = _resolver_key(row)
        return index.get(key) if key else None

    resolve.market_count = len(index)  # type: ignore[attr-defined]
    return resolve


def polymarket_ticker_resolver(matches: Sequence[Mapping[str, Any]]):
    """Board row -> the Polymarket market to BUY, or None.

    Separate from the price resolver rather than folded into its return type,
    for the reason Kalshi's docstring gives: a function returning either a
    float or a dict is one every caller must shape-test, and the caller that
    forgets places an order priced by a dict.
    """
    index: dict[tuple[str, str, str, float | None, str, str], dict[str, Any]] = {}
    for match in matches:
        slug = str(match.get("polymarket_slug") or "")
        key = _resolver_key(match)
        if not slug or key is None:
            continue
        index[key] = {
            "slug": slug,
            # Carried because `order_body` REFUSES to infer them, so a caller
            # that has the ticker also has everything the order needs.
            "tick_size": match.get("tick_size"),
            "minimum_trade_qty": match.get("minimum_trade_qty"),
        }

    def resolve(row: Mapping[str, Any]) -> dict[str, Any] | None:
        key = _resolver_key(row)
        return index.get(key) if key else None

    resolve.market_count = len(index)  # type: ignore[attr-defined]
    return resolve


def _as_float(value: Any) -> float | None:
    try:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
